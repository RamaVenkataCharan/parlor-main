"""Regression tests for pre-pilot honesty, feature truthfulness, privacy lock, eligibility, and pilot gate."""

from __future__ import annotations

import asyncio
import http.server
import json
import subprocess
import sys
import threading
from pathlib import Path
from unittest.mock import patch

import pytest
from playwright.sync_api import Browser, expect
from starlette.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import analyze_calibration
import check_pilot_gate
import evaluate_ema
from parlor import db, reasoner
from parlor.fusion import FeatureFusionEngine
from parlor.pipeline import NO_SPEECH_RE, StreamParser, strip_transcript_prefixes
from parlor.server import app
from parlor.study import StudyStorage, StudyValidationError
from parlor.triggers import TriggerManager
from parlor.wellness import WellnessService


def _run(coro):
    """Run an async test helper safely even when Playwright holds a main-thread loop."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)

    outcome: dict = {}

    def _thread_runner():
        try:
            outcome["value"] = asyncio.run(coro)
        except BaseException as exc:  # pragma: no cover
            outcome["error"] = exc

    worker = threading.Thread(target=_thread_runner)
    worker.start()
    worker.join()
    if "error" in outcome:
        raise outcome["error"]
    return outcome.get("value")


# ── 1. Honest Model Failure & Trigger Hold ───────────────────────────────────


@pytest.mark.parametrize(
    "raw_reply,expected_reason",
    [
        ("not json at all {{{", "malformed_json"),
        ('{"stress_level": "Low (Tier 0)"}', "missing_required_keys"),
        (
            '{"stress_level": "Extreme (Tier 9)", "primary_drivers": ["AU04"], '
            '"explainable_reasoning": "x", "confidence_score": 0.9}',
            "unknown_stress_tier",
        ),
        (
            '{"stress_level": "High (Tier 2)", "primary_drivers": "AU04", '
            '"explainable_reasoning": "x", "confidence_score": 0.9}',
            "invalid_primary_drivers",
        ),
        (
            '{"stress_level": "High (Tier 2)", "primary_drivers": ["AU04"], '
            '"explainable_reasoning": "valid", "confidence_score": 1.4}',
            "confidence_out_of_bounds",
        ),
        (
            '{"stress_level": "High (Tier 2)", "primary_drivers": ["AU04"], '
            '"explainable_reasoning": "valid", "confidence_score": true}',
            "invalid_confidence_type",
        ),
    ],
)
def test_honest_model_failure_never_defaults_to_tier0_calm(tmp_path: Path, raw_reply: str, expected_reason: str):
    test_db = str(tmp_path / "honest_fail.db")
    db.init_db(test_db)
    assessments = []
    interventions = []

    service = WellnessService(
        cycle_interval_sec=1.0,
        on_assessment=lambda a: assessments.append(a),
        on_intervention=lambda i: interventions.append(i),
    )
    service.set_sensitivity("balanced")  # N=3 consecutive cycles required
    service.concurrency_mitigation_enabled = False
    service.fusion_engine.add_frame(
        {"face_detected": True, "confidence": 0.95, "au04_brow_furrow": 0.85},
        {"speech_detected": True, "rms_energy": 0.05, "f0_mean_hz": 195.0},
    )

    valid_high = json.dumps({
        "stress_level": "High (Tier 2)",
        "primary_drivers": ["AU04 Brow Furrow=0.85"],
        "explainable_reasoning": "Sustained elevated brow furrow and vocal pitch shift.",
        "confidence_score": 0.91,
        "ambiguity_note": None,
    })

    async def _scenario():
        with patch("parlor.db.DEFAULT_DB_PATH", test_db), patch("parlor.llama.is_healthy", return_value=True):
            # 2 valid high-stress cycles -> consecutive_count == 2
            with patch("parlor.llama.chat_blocking", return_value=valid_high):
                assert await service.step_cycle() is None
                assert await service.step_cycle() is None
            assert service.trigger_manager.consecutive_high_stress_count == 2

            # Invalid SLM response -> must NOT reset counter, must NOT count as calm, must NOT fire
            with patch("parlor.llama.chat_blocking", return_value=raw_reply):
                res_bad = await service.step_cycle()
            assert res_bad is None
            assert len(interventions) == 0
            assert service.trigger_manager.consecutive_high_stress_count == 2

            bad_pkg = assessments[-1]
            assert bad_pkg["stress_level"] == "assessment unavailable"
            assert bad_pkg["assessment_unavailable"] is True
            assert bad_pkg["insufficient_signal"] is False
            assert bad_pkg["tier"] == -2
            assert bad_pkg["confidence_score"] is None
            assert bad_pkg["unavailable_reason"] == expected_reason
            assert bad_pkg["trigger_decision"] is False

            # Next valid high-stress cycle resumes from held count (2 -> 3) and fires
            with patch("parlor.llama.chat_blocking", return_value=valid_high):
                res_next = await service.step_cycle()
            assert res_next is not None
            assert len(interventions) == 1
            assert assessments[-1]["tier"] == 2
            assert assessments[-1]["assessment_unavailable"] is False
            assert assessments[-1]["trigger_decision"] is True

    _run(_scenario())

    rows = db.get_recent_history(limit=10, db_path=test_db)
    assert any(r["stress_level"] == "assessment unavailable" and r["numeric_score"] == -2.0 and r["confidence"] is None for r in rows)


def test_engine_offline_and_both_sensors_absent_distinct(tmp_path: Path):
    test_db = str(tmp_path / "engine_offline.db")
    db.init_db(test_db)
    assessments = []

    service = WellnessService(cycle_interval_sec=1.0, on_assessment=lambda a: assessments.append(a))
    service.concurrency_mitigation_enabled = False

    async def _scenario():
        with patch("parlor.db.DEFAULT_DB_PATH", test_db):
            # 1. Sensors present, llama offline -> assessment unavailable
            service.fusion_engine.add_frame(
                {"face_detected": True, "confidence": 0.95, "au04_brow_furrow": 0.4},
                {"speech_detected": False},
            )
            with patch("parlor.llama.is_healthy", return_value=False):
                await service.step_cycle()
            assert assessments[-1]["assessment_unavailable"] is True
            assert assessments[-1]["insufficient_signal"] is False
            assert assessments[-1]["tier"] == -2
            assert assessments[-1]["unavailable_reason"] == "engine_unavailable"

            # 2. Both sensors absent -> insufficient signal (separate identity)
            service.fusion_engine.clear()
            await service.step_cycle()
            assert assessments[-1]["insufficient_signal"] is True
            assert assessments[-1]["assessment_unavailable"] is False
            assert assessments[-1]["tier"] == -1
            assert assessments[-1]["confidence_score"] == 0.0

    _run(_scenario())


def test_trigger_manager_holds_on_unknown_tier():
    mgr = TriggerManager(consecutive_required=3)
    mgr.evaluate({"stress_level": "High (Tier 2)"})
    mgr.evaluate({"stress_level": "Moderate (Tier 1)"})
    assert mgr.consecutive_high_stress_count == 2

    fire, cat, meta = mgr.evaluate({"stress_level": "Unknown Tier 99"})
    assert fire is False
    assert cat == "none"
    assert meta["reason"] == "assessment_unavailable_held"
    assert mgr.consecutive_high_stress_count == 2


# ── 2. Truthful Feature-to-Prompt Regression ─────────────────────────────────


def test_fusion_prompt_truthful_features_units_and_missing_modality():
    engine = FeatureFusionEngine(window_size=3, f0_baseline_hz=150.0)
    engine.add_frame(
        {
            "face_detected": True,
            "confidence": 0.96,
            "au04_brow_furrow": 0.72,
            "au07_lid_tightener": 0.55,
            "au15_lip_depressor": 0.31,
            "au20_lip_stretcher": 0.64,
            "ear": 0.25,
            "head_pitch": -3.5,
            "head_yaw": 1.2,
            "head_roll": 0.4,
        },
        {
            "speech_detected": True,
            "rms_energy": 0.072,
            "f0_mean_hz": 195.0,
            "f0_std_hz": 28.5,
            "jitter_local": 2.5,
            "shimmer_local": 3.0,
            "speech_pace_relative": 4.2,
            "pause_ratio": 0.18,
            "vocal_tension_index": 0.62,
        },
    )
    prompt = engine.format_prompt()
    assert "Jaw Tension" not in prompt
    assert "AU20 Lip Stretcher (Horizontal Lip Stretch): 0.64" in prompt
    assert "Speech Pace (Energy-Envelope Syllable Burst Rate): 4.2 bursts/s" in prompt
    assert "Voice Steadiness Index (Derived from Jitter & Shimmer): 0.81" in prompt
    assert "Baseline Pitch Shift Delta: +45.0 Hz" in prompt
    assert "Pitch Variability (Within-Window F0 SD): 28.5 Hz" in prompt

    # Missing facial modality case
    engine.clear()
    engine.add_frame(
        {"face_detected": False},
        {"speech_detected": True, "f0_mean_hz": 170.0, "f0_std_hz": 18.0, "jitter_local": 1.0, "shimmer_local": 1.5, "speech_pace_relative": 3.1},
    )
    missing_face_prompt = engine.format_prompt()
    assert "NOT DETECTED" in missing_face_prompt
    assert "Status: DETECTED" in missing_face_prompt
    assert "3.1 bursts/s" in missing_face_prompt


# ── 3. Strict-Local Privacy Defense Lock ─────────────────────────────────────


def test_server_side_strict_local_blocks_external_delegation(monkeypatch):
    monkeypatch.setenv("PARLOR_STRICT_LOCAL", "1")
    monkeypatch.setattr(reasoner, "API_KEY", "sk-test-should-be-blocked")
    assert reasoner.strict_local_locked() is True
    assert reasoner.enabled() is False

    with pytest.raises(RuntimeError, match="PARLOR_STRICT_LOCAL"):
        reasoner.ask("current weather in Paris")

    client = TestClient(app)
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "get_system_status"})
        st = ws.receive_json()
        assert st["type"] == "system_status"
        assert st["strict_local"] is True
        assert st["research_opt_in"] is False
        assert st["research_configured"] is False

        ws.send_json({"type": "set_research_opt_in", "enabled": True})
        resp = ws.receive_json()
        assert resp["type"] == "research_opt_in_changed"
        assert resp["enabled"] is False
        assert resp["strict_local"] is True


# ── 4. Study Eligibility, Repeated Session Pairing & Exclusions ──────────────


def test_study_pilot_group_and_no_fake_likert_defaults(tmp_path: Path):
    storage = StudyStorage(data_dir=tmp_path / "study_data")
    ok, warn = storage.register_participant("PILOT01", "pilot", role="team", is_adult=True, consent_given=True)
    assert ok is True
    assert warn == ""

    with pytest.raises(StudyValidationError, match="already registered in 'pilot' group"):
        storage.register_participant("PILOT01", "validation", role="team", is_adult=True, consent_given=True)

    # Partial EMA without q2/q3 must NOT fabricate default 1 scores
    storage.log_ema_response({"participant_code": "PILOT01", "step": "rest", "q1_emotional_tension": 2})
    saved = json.loads(storage.ema_file.read_text(encoding="utf-8").strip().splitlines()[0])
    assert "composite_score" not in saved
    assert "mapped_tier" not in saved


def test_evaluate_ema_reconciles_registry_excludes_invalid_and_pairs_sessions(tmp_path: Path):
    study_dir = tmp_path / "study_data"
    storage = StudyStorage(data_dir=study_dir)

    # Valid repeated validation participant with 2 distinct sessions + legitimate 0 values
    storage.register_participant("P01", "validation", role="external", is_adult=True, consent_given=True)
    storage.register_participant("CAL01", "calibration", role="external", is_adult=True, consent_given=True)
    storage.register_participant("PIL01", "pilot", role="team", is_adult=True, consent_given=True)

    # Session A -> rest Tier 0, EMA mapped_tier=0 (legitimate 0 preserved!)
    storage.log_observation_window({
        "session_id": "sess_A", "timestamp": 100.0, "participant_code": "P01", "group": "validation",
        "step": "rest", "face_detected": True, "model_tier": 0, "confidence": 0.9, "trigger_decision": False,
    })
    storage.log_ema_response({
        "response_id": "ema_A_rest", "session_id": "sess_A", "timestamp": 120.0, "participant_code": "P01",
        "group": "validation", "step": "rest", "q1_emotional_tension": 1, "q2_perceived_demand": 1, "q3_somatic_symptoms": 1,
    })

    # Session B (repeated session for P01 on same 'rest' step!) -> Tier 2 windows must NOT cross-pair with Session A
    storage.log_observation_window({
        "session_id": "sess_B", "timestamp": 500.0, "participant_code": "P01", "group": "validation",
        "step": "rest", "face_detected": True, "model_tier": 2, "confidence": 0.92, "trigger_decision": True,
    })
    storage.log_ema_response({
        "response_id": "ema_B_rest", "session_id": "sess_B", "timestamp": 520.0, "participant_code": "P01",
        "group": "validation", "step": "rest", "q1_emotional_tension": 4, "q2_perceived_demand": 5, "q3_somatic_symptoms": 4,
    })

    # Calibration, pilot, synthetic, unregistered, missing-group (no default 'validation'), and missing-score EMAs
    storage.log_ema_response({"response_id": "ema_cal", "timestamp": 200.0, "participant_code": "CAL01", "step": "rest", "q1_emotional_tension": 1, "q2_perceived_demand": 1, "q3_somatic_symptoms": 1})
    storage.log_ema_response({"response_id": "ema_pil", "timestamp": 210.0, "participant_code": "PIL01", "step": "rest", "q1_emotional_tension": 1, "q2_perceived_demand": 1, "q3_somatic_symptoms": 1})
    storage.log_ema_response({"response_id": "ema_syn", "timestamp": 220.0, "participant_code": "P01", "group": "validation", "step": "rest", "is_simulated": True, "q1_emotional_tension": 1, "q2_perceived_demand": 1, "q3_somatic_symptoms": 1})
    storage.log_ema_response({"response_id": "ema_unreg", "timestamp": 230.0, "participant_code": "GHOST", "group": "validation", "step": "rest", "q1_emotional_tension": 1, "q2_perceived_demand": 1, "q3_somatic_symptoms": 1})
    storage.log_ema_response({"response_id": "ema_badscore", "timestamp": 240.0, "participant_code": "P01", "group": "validation", "step": "speech", "q1_emotional_tension": 2})

    records, _, audit = evaluate_ema.load_dataset_with_audit(study_dir)
    assert len(records) == 2
    by_id = {r["record_id"]: r for r in records}
    assert by_id["ema_A_rest"]["ground_truth_tier"] == 0
    assert by_id["ema_A_rest"]["system_assessment"]["tier"] == 0
    assert by_id["ema_A_rest"]["is_developer"] is False
    assert by_id["ema_B_rest"]["ground_truth_tier"] == 2
    assert by_id["ema_B_rest"]["system_assessment"]["tier"] == 2

    assert audit["excluded_calibration"] == 1
    assert audit["excluded_pilot"] == 1
    assert audit["excluded_test_synthetic"] == 1
    assert audit["excluded_unregistered"] == 1
    assert audit["excluded_missing_scores"] == 1

    # Calibration analyzer excludes non-calibration cohorts cleanly
    assert analyze_calibration.run_analysis(storage.windows_file, tmp_path / "cal_rep.md", tmp_path / "plots", allow_small_n=True) is False
    storage.log_observation_window({
        "timestamp": 250.0, "participant_code": "CAL01", "group": "calibration",
        "step": "rest", "face_detected": True, "au04": 0.12, "model_tier": 0, "confidence": 0.9, "trigger_decision": False,
    })
    storage.log_observation_window({
        "timestamp": 260.0, "participant_code": "CAL01", "group": "calibration",
        "step": "stressor", "face_detected": True, "au04": 0.65, "model_tier": 1, "confidence": 0.85, "trigger_decision": False,
    })
    assert analyze_calibration.run_analysis(storage.windows_file, tmp_path / "cal_rep.md", tmp_path / "plots", allow_small_n=True) is True


def test_evaluate_ema_legacy_json_rejects_permissive_defaults(tmp_path: Path):
    legacy_path = tmp_path / "legacy_ema.json"
    legacy_path.write_text(json.dumps([
        # Missing group, consent, is_adult -> must be excluded (never default to validation / True)
        {"record_id": "bad1", "participant_id": "P90", "timestamp": 100.0, "ground_truth_tier": 1, "system_assessment": {"tier": 1}},
        {"record_id": "bad_minor", "participant_id": "P91", "timestamp": 100.0, "group": "validation", "consent_given": True, "is_adult": False, "ground_truth_tier": 1, "system_assessment": {"tier": 1}},
        {"record_id": "bad_pilot", "participant_id": "P92", "timestamp": 100.0, "group": "pilot", "consent_given": True, "is_adult": True, "ground_truth_tier": 1, "system_assessment": {"tier": 1}},
        {"record_id": "ok_zero", "participant_id": "P93", "timestamp": 0, "group": "validation", "consent_given": True, "is_adult": True, "ground_truth_tier": 0, "is_developer": False, "system_assessment": {"tier": 0}},
    ]), encoding="utf-8")
    records, _, audit = evaluate_ema.load_dataset_with_audit(legacy_path)
    assert len(records) == 1
    assert records[0]["record_id"] == "ok_zero"
    assert audit["excluded_unknown_group"] == 1
    assert audit["excluded_minor"] == 1
    assert audit["excluded_pilot"] == 1


# ── 5. Tightened Pilot Gate (Tier 0 trigger=false PASS & Exact 5% Dup FAIL) ──


def _write_pilot_windows(study_dir: Path, participant: str, windows: list[dict], session_id: str = "sess_pilot_01"):
    storage = StudyStorage(data_dir=study_dir)
    storage.register_participant(participant, "pilot", role="team", is_adult=True, consent_given=True)
    for w in windows:
        row = dict(w)
        if session_id and "session_id" not in row:
            row["session_id"] = session_id
        storage.log_observation_window(row)
    for st in ("rest", "speech", "stressor", "recovery"):
        ema = {
            "participant_code": participant, "group": "pilot", "step": st,
            "q1_emotional_tension": 1, "q2_perceived_demand": 1, "q3_somatic_symptoms": 1,
        }
        if session_id:
            ema["session_id"] = session_id
        storage.log_ema_response(ema)


def _make_unique_window(i: int, dup_mode: bool = False, session_id: str = "sess_pilot_01") -> dict:
    steps = ("rest", "speech", "stressor", "recovery")
    st = steps[i // 26] if i < 104 else "recovery"
    speaking = (st == "speech") or (st == "stressor" and i % 3 == 0)
    seed = 0 if dup_mode else i
    row = {
        "participant_code": "PILOT01",
        "group": "pilot",
        "step": st,
        "face_detected": True,
        "speech_detected": speaking,
        "au04": round(0.05 + 0.004 * (seed % 50), 4),
        "au07": round(0.04 + 0.002 * (seed % 40), 4),
        "pitch_hz": 145.0 + (seed % 20) * 0.5 if speaking else 0.0,
        "jitter_pct": 0.9 + 0.03 * (seed % 10) if speaking else 0.0,
        "shimmer_pct": 1.6 + 0.04 * (seed % 10) if speaking else 0.0,
        "steadiness": round(0.90 - 0.003 * (seed % 10), 3) if speaking else 0.0,
        "speech_pace": round(3.0 + 0.05 * (seed % 10), 2) if speaking else 0.0,
        "model_tier": 0,
        "confidence": round(0.75 + 0.01 * (seed % 20), 3),
        "insufficient_signal": False,
        "assessment_unavailable": False,
        "trigger_decision": False,
    }
    if session_id:
        row["session_id"] = session_id
    return row


def test_pilot_gate_allows_tier0_false_trigger_and_fails_exact_5pct_dups(tmp_path: Path):
    # 1. All Tier 0 + trigger_decision=False -> MUST PASS (no high tier forced)
    dir_t0 = tmp_path / "tier0_pass"
    wins_t0 = [_make_unique_window(i) for i in range(101)]
    _write_pilot_windows(dir_t0, "PILOT01", wins_t0)
    ok_t0, sum_t0, fail_t0 = check_pilot_gate.evaluate_pilot_gate(dir_t0, participant_code="PILOT01")
    assert ok_t0 is True, f"Expected Tier 0 session to pass, got failures: {fail_t0}"
    assert sum_t0["distinct_tiers"] == [0]
    assert sum_t0["trigger_true_count"] == 0
    assert sum_t0["duplicate_consecutive_frac"] == 0.0

    # 2. Exact 5.0% duplicate consecutive transitions (5 duplicates out of 100 transitions) -> MUST FAIL
    dir_5pct = tmp_path / "exact_5pct"
    wins_5pct = [_make_unique_window(i) for i in range(101)]
    for idx in (10, 20, 40, 70, 90):
        wins_5pct[idx] = dict(wins_5pct[idx - 1])
    _write_pilot_windows(dir_5pct, "PILOT01", wins_5pct)
    ok_5, sum_5, fail_5 = check_pilot_gate.evaluate_pilot_gate(dir_5pct, participant_code="PILOT01")
    assert ok_5 is False
    assert sum_5["duplicate_consecutive_frac"] == pytest.approx(0.05)
    assert any("strictly < 5%" in f for f in fail_5)

    # 3. Separate counts for abstentions (assessment_unavailable), insufficient_signal, missing assessments, and invalid fields
    dir_mix = tmp_path / "mixed_states"
    wins_mix = [_make_unique_window(i) for i in range(101)]
    wins_mix[5]["model_tier"] = -2
    wins_mix[5]["assessment_unavailable"] = True
    wins_mix[5]["confidence"] = None
    wins_mix[5]["trigger_decision"] = False
    wins_mix[6]["model_tier"] = -1
    wins_mix[6]["insufficient_signal"] = True
    wins_mix[6]["face_detected"] = False
    wins_mix[6]["speech_detected"] = False
    wins_mix[7]["model_tier"] = None  # missing assessment on active signal
    wins_mix[7]["confidence"] = None
    wins_mix[8]["confidence"] = 1.8  # invalid confidence out of bounds on assessed row
    _write_pilot_windows(dir_mix, "PILOT01", wins_mix)
    ok_m, sum_m, fail_m = check_pilot_gate.evaluate_pilot_gate(dir_mix, participant_code="PILOT01")
    assert ok_m is False
    assert sum_m["abstention_count"] == 1
    assert sum_m["insufficient_signal_count"] == 1
    assert sum_m["missing_assessment_count"] == 1
    assert sum_m["invalid_assessed_rows"] == 1
    assert any("invalid_assessed_rows=1" in f for f in fail_m)


# ── 6. StreamParser Duplicate Prefix Regression ──────────────────────────────


def test_stream_parser_strips_duplicated_transcript_nospeech_marker():
    p = StreamParser(expect_transcript=True)
    spoken = p.feed("###TRANSCRIPT: ###TRANSCRIPT: (no speech)\nWhat would you like to talk about? ")
    tail, transcript = p.finalize()
    assert transcript == "(no speech)"
    assert NO_SPEECH_RE.match(transcript)
    assert strip_transcript_prefixes("###TRANSCRIPT: ###TRANSCRIPT: (no speech)") == "(no speech)"
    assert spoken + tail == ["What would you like to talk about?"]


class _StaticHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT / "src" / "parlor" / "web"), **kwargs)

    def log_message(self, *args):
        pass


def test_ui_wellness_unavailable_and_study_payload_states(browser: Browser):
    srv = http.server.HTTPServer(("127.0.0.1", 0), _StaticHandler)
    port = srv.server_port
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        ctx = browser.new_context(viewport={"width": 1280, "height": 800})
        page = ctx.new_page()
        page.goto(f"http://127.0.0.1:{port}/")

        # Verify 'pilot' group option & AU15 QA prompt in DOM
        opts = page.locator("#studyParticipantGroup option").all_text_contents()
        assert any("Pilot" in o for o in opts)
        qa_text = page.locator(".qa-prompts-list").inner_text()
        assert "AU15" in qa_text

        # Verify assessment_unavailable renders cleanly without activating Low Signal or Relaxed
        page.evaluate("""() => {
            window.updateWellnessOverview({
                tier: -2,
                stress_level: 'assessment unavailable',
                assessment_unavailable: true,
                unavailable_reason: 'malformed_json',
                explainable_reasoning: 'Assessment unavailable (malformed_json); previous state held.',
                confidence_score: null,
                insufficient_signal: false,
                trigger_decision: false
            });
        }""")
        expect(page.locator("#wellnessStateTier")).to_contain_text("Assessment Unavailable")
        assert "tier-unavailable" in (page.locator("#wellnessStateTier").get_attribute("class") or "")
        for seg in ("#tierSegmentRelaxed", "#tierSegmentElevated", "#tierSegmentHigh", "#tierSegmentInsufficient"):
            assert "active" not in (page.locator(seg).get_attribute("class") or "")

        # Verify buildStudyWindowPayload preserves session_id and distinguishes unavailable / missing / insufficient
        payloads = page.evaluate("""() => {
            const sState = { participantCode: 'PIL01', group: 'pilot', role: 'team', sessionId: 'sess_123', currentStepIndex: 2, stepNames: ['rest','speech','stressor','recovery'] };
            const face = { face_detected: true, au04_brow_furrow: 0.4, _receivedAt: Date.now() };
            const vocal = { speech_detected: true, f0_mean_hz: 165.0, _receivedAt: Date.now() };
            const pUnavail = window.buildStudyWindowPayload(face, vocal, { tier: -2, assessment_unavailable: true, unavailable_reason: 'engine_unavailable', stress_level: 'assessment unavailable', trigger_decision: false }, sState, false);
            const pMissing = window.buildStudyWindowPayload(face, vocal, null, sState, false);
            const pInsuff = window.buildStudyWindowPayload({ face_detected: false }, { speech_detected: false }, { tier: -1, insufficient_signal: true }, sState, false);
            return { pUnavail, pMissing, pInsuff };
        }""")
        assert payloads["pUnavail"]["session_id"] == "sess_123"
        assert payloads["pUnavail"]["assessment_unavailable"] is True
        assert payloads["pUnavail"]["insufficient_signal"] is False
        assert payloads["pUnavail"]["model_tier"] == -2
        assert payloads["pUnavail"]["confidence"] is None

        assert payloads["pMissing"]["assessment_unavailable"] is False
        assert payloads["pMissing"]["insufficient_signal"] is False
        assert payloads["pMissing"]["model_tier"] is None
        assert payloads["pMissing"]["confidence"] is None

        assert payloads["pInsuff"]["insufficient_signal"] is True
        assert payloads["pInsuff"]["assessment_unavailable"] is False
        assert payloads["pInsuff"]["model_tier"] == -1
        ctx.close()
    finally:
        srv.shutdown()


def test_action_decider_parses_spaced_transcript_and_sanitizes_missing_tag():
    from parlor import actions

    captured_prompts = []

    def fake_chat(messages, max_tokens=512, temperature=0.0, json_schema=None):
        captured_prompts.append(messages[0]["content"])
        return json.dumps({"timer_seconds": 0, "timer_label": "", "mode": "translate", "research_task": ""})

    msgs_spaced = [
        {"role": "user", "content": [{"type": "text", "text": "Begin your reply with one line: ###TRANSCRIPT: followed by the exact words"}]},
        {"role": "assistant", "content": "### TRANSCRIPT : Please translate everything I say.\nI will translate everything you say into English."},
    ]
    with patch("parlor.llama.chat_blocking", side_effect=fake_chat):
        dec = actions.decide_after(msgs_spaced, "conversation")
    assert dec.mode == "translate"
    assert "User: Please translate everything I say." in captured_prompts[-1]

    msgs_no_tag = [
        {"role": "user", "content": [{"type": "text", "text": "Begin your reply with one line: ###TRANSCRIPT: followed by exact words"}]},
        {"role": "assistant", "content": "Okay, I will translate everything you say into English."},
    ]
    with patch("parlor.llama.chat_blocking", side_effect=fake_chat):
        dec2 = actions.decide_after(msgs_no_tag, "conversation")
    assert dec2.mode == "translate"
    assert "Begin your reply with one line" not in captured_prompts[-1]


def test_analyze_calibration_session_isolation_alerts_and_ema_separation(tmp_path: Path):
    study_dir = tmp_path / "cal_fixture"
    storage = StudyStorage(data_dir=study_dir)

    storage.register_participant("PILOT01", "pilot", role="team", is_adult=True, consent_given=True)
    storage.register_participant("CAL01", "calibration", role="team", is_adult=True, consent_given=True)
    storage.register_participant("CAL02", "calibration", role="external", is_adult=True, consent_given=True)
    storage.register_participant("CAL03", "calibration", role="external", is_adult=True, consent_given=True)

    def _w(p, sid, ts, step, tier, *, insuf=False, unavail=False, trig=False, au04=0.10, df0=2.0, grp="calibration", sim=False):
        rec = {
            "window_id": f"w_{p}_{sid}_{int(ts)}",
            "session_id": sid,
            "timestamp": float(ts),
            "participant_code": p,
            "group": grp,
            "role": "external",
            "step": step,
            "face_detected": not insuf,
            "speech_detected": (step in ("speech", "stressor")) and not insuf,
            "au04": 0.0 if insuf else au04,
            "au07": 0.05 if not insuf else 0.0,
            "au15": 0.03 if not insuf else 0.0,
            "au20": 0.08 if not insuf else 0.0,
            "pose_pitch": 1.0,
            "pitch_delta_hz": 0.0 if insuf else df0,
            "jitter_pct": 1.0 if (step in ("speech", "stressor") and not insuf) else 0.0,
            "shimmer_pct": 1.8 if (step in ("speech", "stressor") and not insuf) else 0.0,
            "steadiness": 0.88 if (step in ("speech", "stressor") and not insuf) else 0.0,
            "speech_pace": 3.4 if (step in ("speech", "stressor") and not insuf) else 0.0,
            "model_tier": tier,
            "confidence": None if unavail else (0.0 if insuf else 0.90),
            "insufficient_signal": insuf,
            "assessment_unavailable": unavail,
            "trigger_decision": trig,
        }
        if sim:
            rec["is_simulated"] = True
        return rec

    def _e(p, sid, ts, step, q1, q2, q3):
        storage.log_ema_response({
            "response_id": f"ema_{p}_{sid}_{step}_{int(ts)}",
            "session_id": sid,
            "timestamp": float(ts),
            "participant_code": p,
            "group": "calibration",
            "role": "external",
            "step": step,
            "q1_emotional_tension": q1,
            "q2_perceived_demand": q2,
            "q3_somatic_symptoms": q3,
        })

    # Pilot & simulated entries must be excluded
    storage.log_observation_window(_w("PILOT01", "s_pil", 10, "rest", 2, trig=True, grp="pilot", au04=0.95))
    storage.log_observation_window(_w("CAL01", "s_c1a", 5, "rest", 2, trig=True, sim=True, au04=0.95))

    # CAL01 Session A: 0..1800s (0.500 hr)
    for row in [
        _w("CAL01", "s_c1a", 0, "rest", 0, au04=0.08),
        _w("CAL01", "s_c1a", 200, "rest", 1, au04=0.48),  # isolated elevated window -> 0 rest alerts
        _w("CAL01", "s_c1a", 400, "rest", 0, au04=0.10),
        _w("CAL01", "s_c1a", 500, "speech", -1, insuf=True),
        _w("CAL01", "s_c1a", 650, "speech", 0, au04=0.12),
        # Stressor: 2 T1, -1 HOLD, -2 HOLD, 3rd T1 fires #1; Tier 2 + T1 during 300s cooldown suppressed; reset & 3x T1 fires #2
        _w("CAL01", "s_c1a", 700, "stressor", 1, au04=0.62),
        _w("CAL01", "s_c1a", 710, "stressor", 1, au04=0.64),
        _w("CAL01", "s_c1a", 720, "stressor", -1, insuf=True),
        _w("CAL01", "s_c1a", 730, "stressor", -2, unavail=True),
        _w("CAL01", "s_c1a", 740, "stressor", 1, trig=True, au04=0.68),
        _w("CAL01", "s_c1a", 800, "stressor", 2, au04=0.97, df0=92.0),  # Tier 2 suppressed by cooldown
        _w("CAL01", "s_c1a", 840, "stressor", 1, au04=0.70),
        _w("CAL01", "s_c1a", 860, "stressor", 1, au04=0.69),
        _w("CAL01", "s_c1a", 1050, "stressor", 0, au04=0.22),
        _w("CAL01", "s_c1a", 1100, "stressor", 1, au04=0.66),
        _w("CAL01", "s_c1a", 1120, "stressor", 1, au04=0.68),
        _w("CAL01", "s_c1a", 1140, "stressor", 1, trig=True, au04=0.71),
        _w("CAL01", "s_c1a", 1550, "recovery", 0, au04=0.14),
        # Trailing 2 elevated windows at end of s_c1a must NOT leak into s_c1b!
        _w("CAL01", "s_c1a", 1780, "recovery", 1, au04=0.52),
        _w("CAL01", "s_c1a", 1800, "recovery", 1, au04=0.54),
    ]:
        storage.log_observation_window(row)
    _e("CAL01", "s_c1a", 410, "rest", 1, 1, 1)
    _e("CAL01", "s_c1a", 660, "speech", 1, 1, 1)
    _e("CAL01", "s_c1a", 1460, "stressor", 3, 4, 3)  # Tier 1
    _e("CAL01", "s_c1a", 1810, "recovery", 1, 1, 1)

    # CAL01 Session B: 1850..2750s (0.250 hr); 3x rest Tier 1 fires 1 rest alert w/ Calm EMA
    for row in [
        _w("CAL01", "s_c1b", 1850, "rest", 1, au04=0.50),
        _w("CAL01", "s_c1b", 1870, "rest", 1, au04=0.52),
        _w("CAL01", "s_c1b", 1900, "rest", 1, trig=True, au04=0.55),
        _w("CAL01", "s_c1b", 2100, "speech", 0, au04=0.12),
        _w("CAL01", "s_c1b", 2300, "stressor", 1, au04=0.60),
        _w("CAL01", "s_c1b", 2750, "recovery", 0, au04=0.11),
    ]:
        storage.log_observation_window(row)
    _e("CAL01", "s_c1b", 1910, "rest", 1, 1, 1)      # Calm EMA -> Rest Alert contradicts self-report
    _e("CAL01", "s_c1b", 2310, "stressor", 2, 2, 2)  # Elevated EMA -> missed (no alert)

    # CAL02 Session A: 3000..4800s (0.500 hr); Rest Alert where participant rated EMA Tier 1!
    for row in [
        _w("CAL02", "s_c2a", 3000, "rest", 1, au04=0.51),
        _w("CAL02", "s_c2a", 3020, "rest", 1, au04=0.53),
        _w("CAL02", "s_c2a", 3040, "rest", 1, trig=True, au04=0.57),
        _w("CAL02", "s_c2a", 3500, "speech", 0, au04=0.14),
        _w("CAL02", "s_c2a", 4800, "recovery", 0, au04=0.10),
    ]:
        storage.log_observation_window(row)
    _e("CAL02", "s_c2a", 3050, "rest", 3, 2, 2)      # Tier 1 EMA -> agrees with alert during rest!

    # CAL03 Session A: 5000..5900s (0.250 hr); 0 alerts
    for row in [
        _w("CAL03", "s_c3a", 5000, "rest", 0, au04=0.07),
        _w("CAL03", "s_c3a", 5400, "stressor", 1, au04=0.58),
        _w("CAL03", "s_c3a", 5900, "recovery", 0, au04=0.09),
    ]:
        storage.log_observation_window(row)
    _e("CAL03", "s_c3a", 5410, "stressor", 2, 2, 2)  # Tier 1 EMA -> missed

    report_out = tmp_path / "cal_report.md"
    plots_out = tmp_path / "cal_plots"
    assert analyze_calibration.run_analysis(storage.windows_file, report_out, plots_out, allow_small_n=False) is True
    assert (plots_out / "calibration_feature_distributions.png").exists()

    report_text = report_out.read_text(encoding="utf-8")
    assert "'excluded_pilot': 1" in report_text
    assert "'excluded_test_synthetic': 1" in report_text
    assert "| CAL01 | s_c1a | 30.00m / 0.500h | 20 / 12 [11/1] / 2 / 1 | 2 | 2 | 4.00 | 0 |" in report_text
    assert "| CAL01 | s_c1b | 15.00m / 0.250h | 6 / 4 [4/0] / 0 / 0 | 1 | 1 | 4.00 | 1 |" in report_text
    assert "| Production Balanced (Tier>=1, N=3, 300s CD) | 20 | 4 | 2.67 | 2 | 1 | 1 | 3 | 0 | 2 | 1 |" in report_text
    assert "| Sensitive Tier>=1 (N=2, 180s CD) | 20 | 5 | 3.33 | 2 | 1 | 2 | 3 | 0 | 2 | 3 |" in report_text
    assert "| Sustained Tier 2 Only (N=3, 300s CD) | 1 | 0 | 0.00 | 0 | 0 | 0 | 0 | 0 | 4 | 0 |" in report_text


def test_calibration_simulator_matches_production_trigger_manager():
    seq = [
        {"window_id": "w1", "timestamp": 100.0, "step": "rest", "model_tier": 1},
        {"window_id": "w2", "timestamp": 110.0, "step": "rest", "model_tier": 0},
        {"window_id": "w3", "timestamp": 200.0, "step": "stressor", "model_tier": 1},
        {"window_id": "w4", "timestamp": 210.0, "step": "stressor", "model_tier": -1, "insufficient_signal": True},
        {"window_id": "w5", "timestamp": 220.0, "step": "stressor", "model_tier": -2, "assessment_unavailable": True},
        {"window_id": "w6", "timestamp": 230.0, "step": "stressor", "model_tier": 1},
        {"window_id": "w7", "timestamp": 240.0, "step": "stressor", "model_tier": 1},  # fire #1
        {"window_id": "w8", "timestamp": 300.0, "step": "stressor", "model_tier": 2},  # cooldown
        {"window_id": "w9", "timestamp": 320.0, "step": "stressor", "model_tier": 1},  # cooldown
        {"window_id": "w10", "timestamp": 550.0, "step": "stressor", "model_tier": 0},
        {"window_id": "w11", "timestamp": 560.0, "step": "stressor", "model_tier": 1},
        {"window_id": "w12", "timestamp": 570.0, "step": "stressor", "model_tier": 1},
        {"window_id": "w13", "timestamp": 580.0, "step": "stressor", "model_tier": 1},  # fire #2
    ]

    sim = analyze_calibration.simulate_trigger_rule_on_session(
        seq, min_consecutive=3, cooldown_sec=300.0, tier_min=1, include_ema_shortcut=True, burnout_cycles_threshold=15
    )

    mgr = TriggerManager(consecutive_required=3, cooldown_sec=300.0, burnout_cycles_threshold=15)
    tier_map = {
        -2: {"stress_level": "assessment unavailable", "assessment_unavailable": True},
        -1: {"stress_level": "insufficient signal"},
        0: {"stress_level": "Low (Tier 0)"},
        1: {"stress_level": "Moderate (Tier 1)"},
        2: {"stress_level": "High (Tier 2)"},
    }
    prod_fired_ids = []
    for item in seq:
        with patch("parlor.triggers.time.time", return_value=item["timestamp"]):
            fired, _, _ = mgr.evaluate(tier_map[item["model_tier"]])
        if fired:
            prod_fired_ids.append(item["window_id"])

    assert [e["window_id"] for e in sim["events"]] == prod_fired_ids == ["w7", "w13"]


def test_explanation_grounding_validator_strips_unmeasured_and_mismatched_claims():
    from parlor.wellness import validate_explanation_grounding, validate_slm_output

    agg = {
        "face_detected": True,
        "au04_brow_furrow": 0.96,
        "au07_lid_tightener": 0.92,
        "au15_lip_depressor": 0.45,
        "au20_lip_stretcher": 0.58,
        "ear": 0.21,
        "head_pitch": -4.0,
        "head_yaw": 1.5,
        "head_roll": 0.5,
        "speech_detected": True,
        "rms_energy": 0.085,
        "f0_mean_hz": 238.0,
        "f0_baseline_hz": 145.0,
        "f0_delta_hz": 93.0,
        "f0_std_hz": 41.2,
        "jitter_local_pct": 5.4,
        "shimmer_local_pct": 5.9,
        "voice_steadiness": 0.607,
        "speech_pace_relative": 4.9,
        "pause_ratio": 0.34,
        "vocal_tension_index": 0.94,
    }
    drivers = ["AU04 Brow Furrow (0.96)", "Vocal Tension Index (0.94)", "Baseline Pitch Shift Delta (+93.0 Hz)"]

    # 1. Valid explanation referencing thresholds (>0.5, Normal <1.5%, >1kHz) + matching metrics stays clean
    clean_slm = {
        "stress_level": "High (Tier 2)",
        "primary_drivers": list(drivers),
        "explainable_reasoning": (
            "Elevated AU04 Brow Furrow (0.96, vs >0.5 threshold) and Vocal Tension Index (>1kHz ratio: 0.94) "
            "co-occur with Baseline Pitch Shift Delta (+93.0 Hz) and Local Jitter (5.4%, Normal <1.5%)."
        ),
        "confidence_score": 0.95,
        "ambiguity_note": None,
    }
    ok, v_clean, err = validate_slm_output(clean_slm, agg_features=agg)
    assert ok is True and err is None and v_clean is not None
    assert v_clean["grounding_valid"] is True
    assert v_clean["ungrounded_claims"] == []
    assert v_clean["primary_drivers"] == drivers

    # 2. Unmeasured autonomic/hormonal/cardiovascular/jaw claims stripped while keeping primary_drivers intact
    autonomic_slm = {
        "stress_level": "High (Tier 2)",
        "primary_drivers": list(drivers),
        "explainable_reasoning": (
            "Sustained AU04 Brow Furrow (0.96) and Vocal Tension Index (0.94) reflect high behavioral strain "
            "with possible sympathetic nervous system activation. "
            "Increased cortisol and jaw tension are also evident."
        ),
        "confidence_score": 0.92,
        "ambiguity_note": "No ambiguity; heart rate variability elevated.",
    }
    res_auto = validate_explanation_grounding(autonomic_slm, agg_features=agg)
    assert res_auto["grounding_valid"] is False
    assert any("sympathetic_nervous_system" in f for f in res_auto["ungrounded_claims"])
    assert any("stress_hormones" in f for f in res_auto["ungrounded_claims"])
    assert any("jaw_tension_unmeasured" in f for f in res_auto["ungrounded_claims"])
    assert any("cardiovascular" in f for f in res_auto["ungrounded_claims"])
    assert "sympathetic" not in res_auto["explainable_reasoning"].lower()
    assert "cortisol" not in res_auto["explainable_reasoning"].lower()
    assert "jaw tension" not in res_auto["explainable_reasoning"].lower()
    assert "AU04 Brow Furrow (0.96)" in res_auto["explainable_reasoning"]
    assert res_auto["primary_drivers"] == drivers
    assert "heart rate" not in (res_auto.get("ambiguity_note") or "").lower()

    # Idempotent check: validating the stripped output a second time keeps flags & grounding_valid=False
    res_again = validate_explanation_grounding(res_auto, agg_features=agg)
    assert res_again["grounding_valid"] is False
    assert res_again["ungrounded_claims"] == res_auto["ungrounded_claims"]

    # 3. Numeric hallucination mismatch is stripped & flagged, while primary_drivers stay preserved
    bad_num_slm = {
        "stress_level": "High (Tier 2)",
        "primary_drivers": list(drivers),
        "explainable_reasoning": "AU04 Brow Furrow (0.12) remained flat while Baseline Pitch Shift Delta (-30.0 Hz) dropped.",
        "confidence_score": 0.90,
        "ambiguity_note": None,
    }
    res_num = validate_explanation_grounding(bad_num_slm, agg_features=agg)
    assert res_num["grounding_valid"] is False
    assert any("numeric_mismatch:au04" in f for f in res_num["ungrounded_claims"])
    assert res_num["primary_drivers"] == drivers
    assert "Grounded measured drivers:" in res_num["explainable_reasoning"]

    # 4. Missing-modality hallucination when speech_detected=False or face_detected=False
    no_speech_agg = {**agg, "speech_detected": False, "f0_mean_hz": 0.0, "f0_delta_hz": 0.0, "jitter_local_pct": 0.0}
    halluc_speech = {
        "stress_level": "Moderate (Tier 1)",
        "primary_drivers": ["AU04 Brow Furrow (0.96)"],
        "explainable_reasoning": "AU04 Brow Furrow (0.96) is elevated. Local Jitter and Speech Pace indicate vocal strain.",
        "confidence_score": 0.85,
        "ambiguity_note": None,
    }
    res_nomod = validate_explanation_grounding(halluc_speech, agg_features=no_speech_agg)
    assert res_nomod["grounding_valid"] is False
    assert any("missing_modality_vocal" in f for f in res_nomod["ungrounded_claims"])
    assert "AU04 Brow Furrow (0.96)" in res_nomod["explainable_reasoning"]
    assert "Local Jitter" not in res_nomod["explainable_reasoning"]
    assert res_nomod["primary_drivers"] == ["AU04 Brow Furrow (0.96)"]


def test_breathing_card_and_ui_consistency():
    from parlor.interventions import InterventionGenerator

    gen = InterventionGenerator()
    pkg = gen.generate(
        "guided_breathing",
        {"stress_level": "Moderate (Tier 1)", "primary_drivers": ["AU04 Brow Furrow=0.72"], "explainable_reasoning": "Elevated brow furrow."},
    )
    assert pkg["title"] == "2-Minute Box Breathing"
    assert pkg["action_label"] == "Start 2-Min Box Breathing"
    assert len(pkg["steps"]) == 4
    joined_steps = " ".join(pkg["steps"]).lower()
    assert "4 seconds" in joined_steps
    assert "7 cycles" in joined_steps or "2 minutes" in joined_steps
    assert "4-7-8" not in joined_steps and "7 seconds" not in joined_steps and "8 seconds" not in joined_steps

    html_text = (ROOT / "src" / "parlor" / "web" / "index.html").read_text(encoding="utf-8")
    js_text = (ROOT / "src" / "parlor" / "web" / "static" / "app.js").read_text(encoding="utf-8")
    assert "2-Minute Box Breathing" in html_text
    assert "4-7-8" not in html_text
    assert "data.action_label" in js_text
    assert "startBreathingExercise(120)" in js_text
    assert "4-7-8" not in js_text


def test_pilot_gate_single_session_isolation_and_ambiguity(tmp_path: Path):
    """SIMULATED: Pilot gate requires one traceable (participant_code, session_id) pair and rejects pooled sessions."""
    pilot_cli = str(ROOT / "scripts" / "pilot_check.py")

    def _run_cli(study_dir: Path, *extra_args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, pilot_cli, "--study-dir", str(study_dir), *extra_args],
            capture_output=True,
            text=True,
            check=False,
        )

    # 1. One complete session passes through the existing command (without --session-id)
    one_dir = tmp_path / "one_complete"
    _write_pilot_windows(one_dir, "PILOT01", [_make_unique_window(i, session_id="sess_complete") for i in range(104)], session_id="sess_complete")
    res_one = _run_cli(one_dir, "--participant", "PILOT01")
    assert res_one.returncode == 0, res_one.stdout + res_one.stderr
    assert "participant=PILOT01, session_id=sess_complete" in res_one.stdout
    assert "[PILOT GATE PASSED]" in res_one.stdout

    # 2. Two incomplete sessions under PILOT01 (sess_A: rest+speech, sess_B: stressor+recovery)
    #    Combined totals meet thresholds (>=100 windows, 4 steps, 4 surveys), yet BOTH pooled and individual runs must FAIL.
    two_dir = tmp_path / "two_incomplete"
    st2 = StudyStorage(data_dir=two_dir)
    st2.register_participant("PILOT01", "pilot", role="team", is_adult=True, consent_given=True)
    wins_all = [_make_unique_window(i) for i in range(104)]
    for i, w in enumerate(wins_all):
        sid = "sess_A" if w["step"] in ("rest", "speech") else "sess_B"
        w_copy = dict(w)
        w_copy["session_id"] = sid
        w_copy["timestamp"] = (1000.0 if sid == "sess_A" else 5000.0) + i * 2.5
        st2.log_observation_window(w_copy)
    for step_name, sid in (("rest", "sess_A"), ("speech", "sess_A"), ("stressor", "sess_B"), ("recovery", "sess_B")):
        st2.log_ema_response({
            "response_id": f"ema_{sid}_{step_name}",
            "session_id": sid,
            "participant_code": "PILOT01",
            "group": "pilot",
            "step": step_name,
            "q1_emotional_tension": 1,
            "q2_perceived_demand": 1,
            "q3_somatic_symptoms": 1,
        })

    # 2a. Combined pass blocked; lists both IDs and requires --session-id
    res_pool = _run_cli(two_dir, "--participant", "PILOT01")
    assert res_pool.returncode != 0
    assert "[PILOT GATE FAILED]" in res_pool.stdout
    assert "sess_A" in res_pool.stdout and "sess_B" in res_pool.stdout
    assert "--session-id" in res_pool.stdout

    # 2b. Selecting sess_A or sess_B individually fails completeness
    res_a = _run_cli(two_dir, "--participant", "PILOT01", "--session-id", "sess_A")
    assert res_a.returncode != 0
    assert "session_id=sess_A" in res_a.stdout
    assert "total_windows=52 < 100" in res_a.stdout
    assert "ema_count=2 < 4" in res_a.stdout

    res_b = _run_cli(two_dir, "--participant", "PILOT01", "--session-id", "sess_B")
    assert res_b.returncode != 0
    assert "session_id=sess_B" in res_b.stdout
    assert "total_windows=52 < 100" in res_b.stdout
    assert "ema_count=2 < 4" in res_b.stdout

    # 2c. Unknown session ID fails clearly with nonzero exit
    res_unk = _run_cli(two_dir, "--participant", "PILOT01", "--session-id", "sess_UNKNOWN")
    assert res_unk.returncode != 0
    assert "Unknown or empty session_id 'sess_UNKNOWN'" in res_unk.stdout
    assert "sess_A, sess_B" in res_unk.stdout

    # 3. Survey from a different session (or missing session_id) cannot complete the selected session
    cross_dir = tmp_path / "cross_survey"
    st3 = StudyStorage(data_dir=cross_dir)
    st3.register_participant("PILOT01", "pilot", role="team", is_adult=True, consent_given=True)
    for i in range(104):
        w = _make_unique_window(i, session_id="sess_MAIN")
        st3.log_observation_window(w)
    for step_name in ("rest", "speech", "stressor"):
        st3.log_ema_response({
            "session_id": "sess_MAIN",
            "participant_code": "PILOT01",
            "group": "pilot",
            "step": step_name,
            "q1_emotional_tension": 1,
            "q2_perceived_demand": 1,
            "q3_somatic_symptoms": 1,
        })
    st3.log_ema_response({
        "session_id": "sess_OTHER",
        "participant_code": "PILOT01",
        "group": "pilot",
        "step": "recovery",
        "q1_emotional_tension": 1,
        "q2_perceived_demand": 1,
        "q3_somatic_symptoms": 1,
    })
    ok_cross, sum_cross, fail_cross = check_pilot_gate.evaluate_pilot_gate(
        cross_dir, participant_code="PILOT01", session_id="sess_MAIN"
    )
    assert ok_cross is False
    assert sum_cross["excluded_other_session_surveys"] == 1
    assert any("ema_count=3 < 4" in f for f in fail_cross)
    # Without --session-id, cross_dir must also fail listing both sess_MAIN and sess_OTHER
    ok_cross_auto, _, fail_cross_auto = check_pilot_gate.evaluate_pilot_gate(cross_dir, participant_code="PILOT01")
    assert ok_cross_auto is False
    assert any("sess_MAIN" in f and "sess_OTHER" in f for f in fail_cross_auto)

    # 4. Two incomplete runs stripped of session_id cannot pass even with --allow-legacy-missing-session:
    #    both A and B fail individually; stripping their session_ids keeps diagnostic counts visible while withholding exit 0.
    legacy_dir = tmp_path / "legacy_two_untagged"
    st_leg = StudyStorage(data_dir=legacy_dir)
    st_leg.register_participant("PILOT01", "pilot", role="team", is_adult=True, consent_given=True)
    # Even a single study_sessions summary entry or registry entry cannot establish which run produced untagged rows
    st_leg.log_session_summary({"session_id": "sess_placeholder_only", "participant_code": "PILOT01", "group": "pilot"})
    for raw_w in two_dir.joinpath("observation_windows.jsonl").read_text(encoding="utf-8").splitlines():
        w_obj = json.loads(raw_w)
        w_obj.pop("session_id", None)
        st_leg.log_observation_window(w_obj)
    for raw_e in two_dir.joinpath("ema_responses.jsonl").read_text(encoding="utf-8").splitlines():
        e_obj = json.loads(raw_e)
        e_obj.pop("session_id", None)
        st_leg.log_ema_response(e_obj)

    res_leg = _run_cli(legacy_dir, "--participant", "PILOT01")
    assert res_leg.returncode != 0
    assert "[PILOT GATE PASSED]" not in res_leg.stdout
    assert "missing session_id" in res_leg.stdout

    res_leg_diag = _run_cli(legacy_dir, "--participant", "PILOT01", "--allow-legacy-missing-session")
    assert res_leg_diag.returncode != 0
    assert "[PILOT GATE PASSED]" not in res_leg_diag.stdout
    assert "[PILOT GATE FAILED]" in res_leg_diag.stdout
    assert "total_windows" in res_leg_diag.stdout and "104" in res_leg_diag.stdout
    assert "ema_count" in res_leg_diag.stdout and "windows_per_step" in res_leg_diag.stdout
    assert "unverifiable session linkage" in res_leg_diag.stdout

    # Mixed named session + untagged survey is ambiguous by default, and selecting the named session excludes untagged surveys
    mixed_dir = tmp_path / "mixed_missing"
    st4 = StudyStorage(data_dir=mixed_dir)
    st4.register_participant("PILOT01", "pilot", role="team", is_adult=True, consent_given=True)
    for i in range(104):
        st4.log_observation_window(_make_unique_window(i, session_id="sess_MAIN"))
    for step_name in ("rest", "speech", "stressor"):
        st4.log_ema_response({
            "session_id": "sess_MAIN", "participant_code": "PILOT01", "group": "pilot",
            "step": step_name, "q1_emotional_tension": 1, "q2_perceived_demand": 1, "q3_somatic_symptoms": 1,
        })
    st4.log_ema_response({
        "participant_code": "PILOT01", "group": "pilot",
        "step": "recovery", "q1_emotional_tension": 1, "q2_perceived_demand": 1, "q3_somatic_symptoms": 1,
    })
    ok_mix_auto, _, fail_mix_auto = check_pilot_gate.evaluate_pilot_gate(mixed_dir, participant_code="PILOT01")
    assert ok_mix_auto is False
    assert any("Ambiguous session records" in f for f in fail_mix_auto)
    # Isolating sess_MAIN explicitly drops the untagged recovery survey -> ema_count=3 < 4
    ok_mix_iso, sum_mix_iso, fail_mix_iso = check_pilot_gate.evaluate_pilot_gate(
        mixed_dir, participant_code="PILOT01", session_id="sess_MAIN"
    )
    assert ok_mix_iso is False
    assert sum_mix_iso["excluded_other_session_surveys"] == 1
    assert any("ema_count=3 < 4" in f for f in fail_mix_iso)
    # Adding the genuine sess_MAIN 4th survey makes --session-id sess_MAIN pass while still excluding the untagged row
    st4.log_ema_response({
        "session_id": "sess_MAIN", "participant_code": "PILOT01", "group": "pilot",
        "step": "recovery", "q1_emotional_tension": 1, "q2_perceived_demand": 1, "q3_somatic_symptoms": 1,
    })
    res_mix_ok = _run_cli(mixed_dir, "--participant", "PILOT01", "--session-id", "sess_MAIN")
    assert res_mix_ok.returncode == 0
    assert "[PILOT GATE PASSED]" in res_mix_ok.stdout
    assert "excluded_other_session_surveys  : 1" in res_mix_ok.stdout

