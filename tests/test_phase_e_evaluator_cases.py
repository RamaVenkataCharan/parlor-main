"""Hand-calculated offline regression tests for Phase D readiness & Phase E EMA evaluator."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import evaluate_ema  # noqa: E402
from parlor.study import StudyStorage  # noqa: E402
from parlor.triggers import TriggerManager  # noqa: E402


def _make_record(
    pid: str,
    rec_id: str,
    gt: int,
    pred: int | None,
    *,
    is_dev: bool | None = False,
    role: str | None = None,
    session_id: str | None = None,
    ts: float = 100.0,
    stress_level: str | None = None,
    unavail: bool = False,
) -> dict:
    resolved_role = role if role is not None else ("team" if is_dev is True else ("external" if is_dev is False else None))
    rec = {
        "record_id": rec_id,
        "participant_id": pid,
        "session_id": session_id or f"sess_{pid}",
        "timestamp": ts,
        "consent_given": True,
        "is_adult": True,
        "group": "validation",
        "ground_truth_tier": gt,
        "system_assessment": (
            None
            if pred is None and not unavail and stress_level is None
            else {
                "tier": pred,
                "stress_level": stress_level or f"Tier {pred}",
                "assessment_unavailable": unavail,
            }
        ),
    }
    if resolved_role is not None:
        rec["role"] = resolved_role
    if is_dev is not None:
        rec["is_developer"] = is_dev
    return rec


def test_section_3c1_golden_metric_case_exact_numbers(capsys):
    """Section 3.C.1: GT [0,1,2,1], Pred [0,2,2,0] across 2 participants."""
    records = [
        _make_record("V01", "g1", 0, 0, session_id="s_v01", ts=100.0),
        _make_record("V01", "g2", 1, 2, session_id="s_v01", ts=200.0),
        _make_record("V02", "g3", 2, 2, session_id="s_v02", ts=300.0),
        _make_record("V02", "g4", 1, 0, session_id="s_v02", ts=400.0),
    ]
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "golden_3c1.json"
        p.write_text(json.dumps(records), encoding="utf-8")
        res = evaluate_ema.evaluate(p)
        out = capsys.readouterr().out

    assert res["status"] == "ok"
    assert res["participant_count"] == 2
    assert res["session_count"] == 2
    assert res["eligible_ema_count"] == 4
    assert res["paired_count"] == 4
    assert res["exact_acc"] == pytest.approx(50.0)        # 2/4
    assert res["tol_acc"] == pytest.approx(100.0)         # 4/4
    assert res["majority_class"] == 1
    assert res["majority_pct"] == pytest.approx(50.0)     # 2/4
    assert res["kappa_w"] == pytest.approx(2.0 / 3.0, abs=1e-6)
    assert res["confusion_matrix"].tolist() == [
        [1, 0, 0],
        [1, 0, 1],
        [0, 0, 1],
    ]
    assert res["safety_all"]["fpr"] == pytest.approx(100.0 / 3.0, abs=1e-6)  # 1/3
    assert res["safety_all"]["fnr"] == pytest.approx(0.0)                   # 0/1
    assert res["exact_bootstrap"]["seed"] == 42
    assert res["exact_bootstrap"]["total_resamples"] == 1000
    assert res["exact_bootstrap"]["distinct_participants"] == 2
    assert res["exact_bootstrap"]["usable_resamples"] == 1000
    assert "(2 Participants, 2 Distinct Sessions, 4 Eligible Surveys, 4 Paired Assessments)" in out
    assert "33.3% (1/3 non-Tier 2 trials)" in out
    assert "0.0% (0/1 Tier 2 trials)" in out


def test_section_3c2_degenerate_single_class_all_tier0_not_estimable(capsys):
    """Section 3.C.2: GT [0,0], Pred [0,0] -> exact 2/2, kappa & Tier 2 FNR not estimable."""
    records = [
        _make_record("V01", "d1", 0, 0, session_id="s1", ts=100.0),
        _make_record("V02", "d2", 0, 0, session_id="s2", ts=200.0),
    ]
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "degenerate_3c2.json"
        p.write_text(json.dumps(records), encoding="utf-8")
        res = evaluate_ema.evaluate(p)
        out = capsys.readouterr().out

    assert res["status"] == "ok"
    assert res["exact_acc"] == pytest.approx(100.0)  # 2/2
    assert res["paired_count"] == 2
    assert res["kappa_w"] is None
    assert "not estimable" in res["kappa_status"]
    assert res["kappa_ci"] == (None, None)
    assert res["safety_all"]["fpr"] == pytest.approx(0.0)
    assert res["safety_all"]["fnr"] is None
    assert "Exact Tier Agreement      : 100.0%" in out
    assert "Quadratic-Weighted Kappa  : not estimable" in out
    assert "not estimable (0/0 Tier 2 reference cases)" in out


def test_case_e1_single_class_all_tier0_kappa_and_fnr_not_estimable(capsys):
    records = [
        _make_record(pid, f"r_{pid}_{i}", 0, 0, ts=100.0 + i)
        for pid in ("V01", "V02", "V03")
        for i in range(4)
    ]
    res = evaluate_ema.compute_evaluation_metrics(records)
    assert res["status"] == "ok"
    assert res["participant_count"] == 3
    assert res["session_count"] == 3
    assert res["paired_count"] == 12
    assert res["eligible_ema_count"] == 12
    assert res["coverage_pct"] == pytest.approx(100.0)
    assert res["exact_acc"] == pytest.approx(100.0)
    assert res["tol_acc"] == pytest.approx(100.0)
    assert res["majority_pct"] == pytest.approx(100.0)
    assert res["kappa_w"] is None
    assert "not estimable" in res["kappa_status"]
    assert res["kappa_ci"] == (None, None)
    assert res["safety_all"]["fpr"] == pytest.approx(0.0)
    assert res["safety_all"]["fnr"] is None

    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "e1.json"
        p.write_text(json.dumps(records), encoding="utf-8")
        evaluate_ema.evaluate(p)
        out = capsys.readouterr().out
    assert "(3 Participants, 3 Distinct Sessions, 12 Eligible Surveys, 12 Paired Assessments)" in out
    assert "Exact Tier Agreement      : 100.0%" in out
    assert "Quadratic-Weighted Kappa  : not estimable" in out
    assert "False Negative Rate (FNR): not estimable (0/0 Tier 2 reference cases)" in out


def test_case_e2_single_gt_class_mixed_predictions_zero_kappa_and_bootstrap_retention(capsys):
    # Pooled GT=[0,0,0,0], Pred=[0,0,1,1] -> O=E -> kappa_w == 0.0 (NOT suppressed!)
    # V01=[(0,0),(0,0)] draws [V01,V01] are genuinely undefined (den=0 -> excluded),
    # whereas [V01,V02] & [V02,V02] yield 0.0 (retained!).
    records = [
        _make_record("V01", "r1", 0, 0, ts=100.0),
        _make_record("V01", "r2", 0, 0, ts=110.0),
        _make_record("V02", "r3", 0, 1, ts=100.0),
        _make_record("V02", "r4", 0, 1, ts=110.0),
    ]
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "e2_zero_kappa.json"
        p.write_text(json.dumps(records), encoding="utf-8")
        res = evaluate_ema.evaluate(p)
        out = capsys.readouterr().out

    assert res["exact_acc"] == pytest.approx(50.0)
    assert res["tol_acc"] == pytest.approx(100.0)
    assert res["majority_pct"] == pytest.approx(100.0)
    assert res["kappa_w"] == pytest.approx(0.0)
    assert res["kappa_status"] == "0.000"
    assert res["kappa_warning"] == "Limited class coverage: only ground-truth Tier 0 observed."
    assert 0 < res["kappa_bootstrap"]["usable_resamples"] < 1000
    assert res["kappa_ci"] == (pytest.approx(0.0), pytest.approx(0.0))
    assert res["safety_all"]["fnr"] is None
    assert "Quadratic-Weighted Kappa  : 0.000 (95% participant CI: [0.000, 0.000]" in out
    assert "Class Coverage Note       : Limited class coverage: only ground-truth Tier 0 observed." in out


def test_kappa_acceptance_matrix_constant_predictions_and_cli_zero_formatting(capsys):
    # Direct assess_quadratic_weighted_kappa acceptance matrix (fixed tiers [0, 1, 2])
    assert evaluate_ema.assess_quadratic_weighted_kappa([0, 0, 0, 0], [0, 0, 1, 1]) == (0.0, "0.000")
    assert evaluate_ema.assess_quadratic_weighted_kappa([0, 1, 2], [1, 1, 1]) == (0.0, "0.000")
    k_deg, s_deg = evaluate_ema.assess_quadratic_weighted_kappa([0, 0], [0, 0])
    assert k_deg is None and "not estimable" in s_deg
    k_empty, s_empty = evaluate_ema.assess_quadratic_weighted_kappa([], [])
    assert k_empty is None and "not estimable" in s_empty
    k_gold, s_gold = evaluate_ema.assess_quadratic_weighted_kappa([0, 1, 2, 1], [0, 2, 2, 0])
    assert k_gold == pytest.approx(2.0 / 3.0, abs=1e-6) and s_gold == "0.667"

    # End-to-end constant predictions [0,1,2] vs [1,1,1] with one undefined cluster ([V01,V01]) + defined clusters
    records = [
        _make_record("V01", "c1", 1, 1, ts=100.0),
        _make_record("V01", "c2", 1, 1, ts=110.0),
        _make_record("V02", "c3", 0, 1, ts=100.0),
        _make_record("V02", "c4", 1, 1, ts=110.0),
        _make_record("V02", "c5", 2, 1, ts=120.0),
    ]
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "const_pred.json"
        p.write_text(json.dumps(records), encoding="utf-8")
        res = evaluate_ema.evaluate(p)
        out = capsys.readouterr().out

    assert res["kappa_w"] == pytest.approx(0.0)
    assert res["kappa_status"] == "0.000"
    assert res["kappa_warning"] == "Limited class coverage: constant system predictions on Tier 1 only."
    assert 0 < res["kappa_bootstrap"]["usable_resamples"] < 1000
    assert res["kappa_ci"] == (pytest.approx(0.0), pytest.approx(0.0))
    # Verify both overall (section 2) and External-only (section 2b) print 0.000 cleanly without suppressing it
    assert out.count("Quadratic-Weighted Kappa  : 0.000 (95% participant CI: [0.000, 0.000]") == 2
    assert out.count("Class Coverage Note       : Limited class coverage: constant system predictions on Tier 1 only.") == 2


def test_case_e3_zero_tier2_gt_with_varied_tiers01_hand_calculated_kappa_and_fnr():
    # V01: (0,0), (0,1); V02: (1,1), (1,2); V03: (0,0), (1,1) -> N=6, 0 GT Tier 2
    records = [
        _make_record("V01", "r1", 0, 0, ts=10.0),
        _make_record("V01", "r2", 0, 1, ts=20.0),
        _make_record("V02", "r3", 1, 1, ts=30.0),
        _make_record("V02", "r4", 1, 2, ts=40.0),
        _make_record("V03", "r5", 0, 0, ts=50.0),
        _make_record("V03", "r6", 1, 1, ts=60.0),
    ]
    res = evaluate_ema.compute_evaluation_metrics(records)
    assert res["participant_count"] == 3
    assert res["paired_count"] == 6
    assert res["exact_acc"] == pytest.approx(4 / 6 * 100.0, abs=1e-6)
    assert res["tol_acc"] == pytest.approx(100.0)
    assert res["majority_pct"] == pytest.approx(50.0)
    # Hand calculation: num = 0.50, den = 1.25 -> kappa_w = 1 - 0.50/1.25 = 0.600
    assert res["kappa_w"] == pytest.approx(0.600, abs=1e-6)
    assert res["kappa_ci"][0] is not None and res["kappa_ci"][1] is not None
    assert res["confusion_matrix"].tolist() == [[2, 1, 0], [0, 2, 1], [0, 0, 0]]
    assert res["safety_all"]["fpr"] == pytest.approx(1 / 6 * 100.0, abs=1e-6)
    assert res["safety_all"]["fnr"] is None


def test_section_3c3_coverage_one_quarter_with_visible_exclusions(tmp_path: Path, capsys):
    """Section 3.C.3: 4 eligible surveys -> 1 valid, 1 insufficient (-1), 1 unavailable (-2), 1 missing."""
    study_dir = tmp_path / "study_3c3"
    storage = StudyStorage(data_dir=study_dir)
    storage.register_participant("VAL01", "validation", role="external", is_adult=True, consent_given=True)

    storage.log_observation_window({"session_id": "s1", "timestamp": 100.0, "participant_code": "VAL01", "group": "validation", "step": "rest", "model_tier": 0})
    storage.log_ema_response({"response_id": "e1", "session_id": "s1", "timestamp": 120.0, "participant_code": "VAL01", "group": "validation", "step": "rest", "q1_emotional_tension": 1, "q2_perceived_demand": 1, "q3_somatic_symptoms": 1})

    storage.log_observation_window({"session_id": "s1", "timestamp": 150.0, "participant_code": "VAL01", "group": "validation", "step": "speech", "model_tier": -1, "insufficient_signal": True})
    storage.log_ema_response({"response_id": "e2", "session_id": "s1", "timestamp": 180.0, "participant_code": "VAL01", "group": "validation", "step": "speech", "q1_emotional_tension": 1, "q2_perceived_demand": 1, "q3_somatic_symptoms": 1})

    storage.log_observation_window({"session_id": "s1", "timestamp": 220.0, "participant_code": "VAL01", "group": "validation", "step": "stressor", "model_tier": -2, "assessment_unavailable": True})
    storage.log_ema_response({"response_id": "e3", "session_id": "s1", "timestamp": 240.0, "participant_code": "VAL01", "group": "validation", "step": "stressor", "q1_emotional_tension": 3, "q2_perceived_demand": 3, "q3_somatic_symptoms": 3})

    # No window for recovery
    storage.log_ema_response({"response_id": "e4", "session_id": "s1", "timestamp": 320.0, "participant_code": "VAL01", "group": "validation", "step": "recovery", "q1_emotional_tension": 1, "q2_perceived_demand": 1, "q3_somatic_symptoms": 1})

    res = evaluate_ema.evaluate(study_dir)
    out = capsys.readouterr().out
    assert res["status"] == "ok"
    assert res["eligible_ema_count"] == 4
    assert res["paired_count"] == 1
    assert res["coverage_pct"] == pytest.approx(25.0)
    assert res["excluded_insufficient"] == 1
    assert res["excluded_unavailable"] == 1
    assert res["excluded_missing_assessment"] == 1
    assert res["exact_acc"] == pytest.approx(100.0)
    assert "1 / 4 eligible surveys (25.0%) [Abstentions (-2)=1, Insufficient (-1)=1, Missing=1]" in out
    assert "CI not estimable (distinct participants=1" in out


def test_case_e4_participant_cluster_bootstrap_ci_preserves_clusters():
    # 4a. Single participant contributing 8 surveys -> participant CI must NOT be estimable
    single_p = [
        _make_record("SOLO", f"s_{i}", i % 2, 0 if i < 6 else 1, ts=100.0 + i)
        for i in range(8)
    ]
    res_solo = evaluate_ema.compute_evaluation_metrics(single_p)
    assert res_solo["participant_count"] == 1
    assert res_solo["paired_count"] == 8
    assert res_solo["exact_ci"] == (None, None)
    assert res_solo["tol_ci"] == (None, None)

    # 4b. 3 participants: P01 (10/10 exact), P02 (10/10 exact), P03 (0/10 exact, off by 1)
    clustered = (
        [_make_record("P01", f"p1_{i}", 0, 0, ts=100.0 + i) for i in range(10)]
        + [_make_record("P02", f"p2_{i}", 1, 1, ts=100.0 + i) for i in range(10)]
        + [_make_record("P03", f"p3_{i}", 1, 0, ts=100.0 + i) for i in range(10)]
    )
    res_cl = evaluate_ema.compute_evaluation_metrics(clustered)
    assert res_cl["participant_count"] == 3
    assert res_cl["paired_count"] == 30
    assert res_cl["exact_acc"] == pytest.approx(20 / 30 * 100.0, abs=1e-6)
    lo, hi = res_cl["exact_ci"]
    assert lo is not None and hi is not None
    # Cluster resamples over 3 equal participants must land on {0, 33.333..., 66.666..., 100.0}
    assert round(lo * 3 / 100.0, 5).is_integer()
    assert round(hi * 3 / 100.0, 5).is_integer()
    assert lo <= 33.4 and hi >= 99.9

    # 4c. Directly inspect every resampled vector to prove whole-participant blocks never split
    # Encode unique marker pairs per participant across unequal-size clusters (3, 2, 4 rows)
    pids = ["PA", "PA", "PA", "PB", "PB", "PC", "PC", "PC", "PC"]
    yt = [0, 1, 2, 0, 0, 1, 1, 2, 2]
    yp = [0, 0, 0, 1, 2, 2, 1, 1, 2]
    block_signatures = {
        "PA": ((0, 0), (1, 0), (2, 0)),
        "PB": ((0, 1), (0, 2)),
        "PC": ((1, 2), (1, 1), (2, 1), (2, 2)),
    }
    observed_resamples = []

    def _verify_whole_clusters(y_t, y_p):
        pairs = list(zip(y_t, y_p))
        observed_resamples.append(pairs)
        # Reconstruct pairs strictly from whole participant blocks (multiples of 3 cluster picks)
        remaining = list(pairs)
        blocks_found = 0
        for sig in block_signatures.values():
            while all(sig.count(item) <= remaining.count(item) for item in sig):
                for item in sig:
                    remaining.remove(item)
                blocks_found += 1
        assert remaining == [], f"Partial participant block detected: {remaining}"
        assert blocks_found == 3
        return 100.0

    stats = evaluate_ema.bootstrap_participant_stats(yt, yp, _verify_whole_clusters, pids, n_bootstraps=120, seed=42)
    assert stats["usable_resamples"] == 120
    assert stats["distinct_participants"] == 3
    assert len(observed_resamples) == 120


def test_section_3c4_isolation_consent_and_missing_conflicting_role_gating(tmp_path: Path, capsys):
    """Section 3.C.4: Repeated step across 2 sessions, future & cross-session injection, exclusions & role gating."""
    study_dir = tmp_path / "study_3c4"
    storage = StudyStorage(data_dir=study_dir)

    storage.register_participant("VAL01", "validation", role="external", is_adult=True, consent_given=True)
    storage.register_participant("VAL_CONFLICT", "validation", role="team", is_adult=True, consent_given=True)
    storage.register_participant("PIL01", "pilot", role="external", is_adult=True, consent_given=True)
    storage.register_participant("CAL01", "calibration", role="external", is_adult=True, consent_given=True)

    # Confirm StudyStorage blocks missing consent at write time; write raw registry entries to exercise evaluate_ema audit
    with pytest.raises(Exception):
        storage.register_participant("NOCONSENT", "validation", role="external", is_adult=True, consent_given=False)
    reg = storage.load_participants()
    reg["VAL_NOROLE"] = {"participant_code": "VAL_NOROLE", "group": "validation", "is_adult": True, "consent_given": True}
    reg["NOCONSENT"] = {"participant_code": "NOCONSENT", "group": "validation", "role": "external", "is_adult": True, "consent_given": False}
    storage._save_participants(reg)

    # VAL01 sess_A rest: true window ts=100 (tier=0) before EMA ts=120.
    # Inject future window ts=130 (tier=2) AND other session sess_OTHER ts=110 (tier=2) -> must NOT contaminate sess_A!
    storage.log_observation_window({"session_id": "sess_A", "timestamp": 100.0, "participant_code": "VAL01", "group": "validation", "step": "rest", "model_tier": 0})
    storage.log_observation_window({"session_id": "sess_A", "timestamp": 130.0, "participant_code": "VAL01", "group": "validation", "step": "rest", "model_tier": 2})
    storage.log_observation_window({"session_id": "sess_OTHER", "timestamp": 110.0, "participant_code": "VAL01", "group": "validation", "step": "rest", "model_tier": 2})
    storage.log_ema_response({"response_id": "ema_sA", "session_id": "sess_A", "timestamp": 120.0, "participant_code": "VAL01", "group": "validation", "step": "rest", "q1_emotional_tension": 1, "q2_perceived_demand": 1, "q3_somatic_symptoms": 1})

    # VAL01 sess_B repeats 'rest': [0, 1] -> symmetric half-up rounds to Tier 1; future ts=530 ignored
    storage.log_observation_window({"session_id": "sess_B", "timestamp": 500.0, "participant_code": "VAL01", "group": "validation", "step": "rest", "model_tier": 0})
    storage.log_observation_window({"session_id": "sess_B", "timestamp": 510.0, "participant_code": "VAL01", "group": "validation", "step": "rest", "model_tier": 1})
    storage.log_observation_window({"session_id": "sess_B", "timestamp": 530.0, "participant_code": "VAL01", "group": "validation", "step": "rest", "model_tier": 2})
    storage.log_ema_response({"response_id": "ema_sB", "session_id": "sess_B", "timestamp": 520.0, "participant_code": "VAL01", "group": "validation", "step": "rest", "q1_emotional_tension": 3, "q2_perceived_demand": 3, "q3_somatic_symptoms": 2})

    # VAL_NOROLE & VAL_CONFLICT: must be admitted to ALL cohort as Unknown/Conflict, and NEVER qualify as External-only!
    storage.log_observation_window({"session_id": "sess_NR", "timestamp": 600.0, "participant_code": "VAL_NOROLE", "group": "validation", "step": "stressor", "model_tier": 2})
    storage.log_ema_response({"response_id": "ema_nr", "session_id": "sess_NR", "timestamp": 620.0, "participant_code": "VAL_NOROLE", "group": "validation", "step": "stressor", "q1_emotional_tension": 5, "q2_perceived_demand": 4, "q3_somatic_symptoms": 4})

    storage.log_observation_window({"session_id": "sess_CF", "timestamp": 700.0, "participant_code": "VAL_CONFLICT", "group": "validation", "step": "stressor", "model_tier": 2})
    storage.log_ema_response({"response_id": "ema_cf", "session_id": "sess_CF", "timestamp": 720.0, "participant_code": "VAL_CONFLICT", "group": "validation", "step": "stressor", "role": "external", "q1_emotional_tension": 5, "q2_perceived_demand": 4, "q3_somatic_symptoms": 4})

    # Excluded cohorts/consent
    storage.log_ema_response({"response_id": "ema_nc", "session_id": "sess_NC", "timestamp": 800.0, "participant_code": "NOCONSENT", "group": "validation", "step": "rest", "q1_emotional_tension": 1, "q2_perceived_demand": 1, "q3_somatic_symptoms": 1})
    storage.log_ema_response({"response_id": "ema_pil", "session_id": "sess_P", "timestamp": 810.0, "participant_code": "PIL01", "group": "pilot", "step": "rest", "q1_emotional_tension": 1, "q2_perceived_demand": 1, "q3_somatic_symptoms": 1})
    storage.log_ema_response({"response_id": "ema_cal", "session_id": "sess_C", "timestamp": 820.0, "participant_code": "CAL01", "group": "calibration", "step": "rest", "q1_emotional_tension": 1, "q2_perceived_demand": 1, "q3_somatic_symptoms": 1})

    res = evaluate_ema.evaluate(study_dir)
    out = capsys.readouterr().out
    assert res["status"] == "ok"
    assert res["audit"]["excluded_missing_consent"] == 1
    assert res["audit"]["excluded_pilot"] == 1
    assert res["audit"]["excluded_calibration"] == 1
    assert res["participant_count"] == 3
    assert res["session_count"] == 4
    assert res["paired_count"] == 4
    # sess_A -> pred 0 == gt 0; sess_B -> [0,1] rounds half-up to 1 == gt 1; NR & CF -> pred 2 == gt 2
    assert res["exact_acc"] == pytest.approx(100.0)
    assert res["role_excluded_from_external_count"] == 2
    assert res["external_summary"]["participants"] == 1
    assert res["external_summary"]["sessions"] == 2
    assert res["external_summary"]["n"] == 2
    assert res["safety_external"]["n"] == 2
    assert "Unknown/Conflict" in out
    assert "2 record(s) with missing or conflicting role excluded from External-only subset." in out


def test_section_3c5_empty_and_ineligible_paths(tmp_path: Path, capsys):
    """Section 3.C.5: Empty dir AND directory containing only ineligible records return clean human-pending result."""
    missing_dir = tmp_path / "does_not_exist"
    res1 = evaluate_ema.evaluate(missing_dir)
    out1 = capsys.readouterr().out
    assert res1["status"] == "empty"
    assert "REQUIRES HUMAN — PROTOCOL AND COLLECTION HARNESS READY" in out1

    strict_dir = tmp_path / "strict_only_ineligible"
    storage = StudyStorage(data_dir=strict_dir)
    with pytest.raises(Exception):
        storage.register_participant("MINOR01", "validation", role="external", is_adult=False, consent_given=True)
    reg2 = storage.load_participants()
    reg2["MINOR01"] = {"participant_code": "MINOR01", "group": "validation", "role": "external", "is_adult": False, "consent_given": True}
    reg2["UNK01"] = {"participant_code": "UNK01", "group": "unknown", "role": "external", "is_adult": True, "consent_given": True}
    storage._save_participants(reg2)
    storage.log_ema_response({"response_id": "e_min", "session_id": "s1", "timestamp": 100.0, "participant_code": "MINOR01", "group": "validation", "step": "rest", "q1_emotional_tension": 1, "q2_perceived_demand": 1, "q3_somatic_symptoms": 1})
    storage.log_ema_response({"response_id": "e_unk", "session_id": "s2", "timestamp": 110.0, "participant_code": "UNK01", "group": "unknown", "step": "rest", "q1_emotional_tension": 1, "q2_perceived_demand": 1, "q3_somatic_symptoms": 1})
    res2 = evaluate_ema.evaluate(strict_dir)
    out2 = capsys.readouterr().out
    assert res2["status"] == "empty"
    assert res2["audit"]["excluded_minor"] == 1
    assert res2["audit"]["excluded_unknown_group"] == 1
    assert "REQUIRES HUMAN — PROTOCOL AND COLLECTION HARNESS READY" in out2


def test_case_e5_coverage_abstentions_pairing_and_developer_split(tmp_path: Path, capsys):
    study_dir = tmp_path / "study_data"
    storage = StudyStorage(data_dir=study_dir)

    storage.register_participant("VAL01", "validation", role="external", is_adult=True, consent_given=True)
    storage.register_participant("VAL02", "validation", role="external", is_adult=True, consent_given=True)
    storage.register_participant("DEV01", "validation", role="team", is_adult=True, consent_given=True)
    storage.register_participant("CAL01", "calibration", role="external", is_adult=True, consent_given=True)
    storage.register_participant("PIL01", "pilot", role="team", is_adult=True, consent_given=True)

    storage.log_session_summary({"session_id": "sess_w", "participant_code": "VAL01", "group": "validation", "withdrawn": True})

    storage.log_observation_window({"session_id": "sess_1", "timestamp": 100.0, "participant_code": "VAL01", "group": "validation", "step": "rest", "model_tier": 0})
    storage.log_ema_response({"response_id": "ema_v1_s1_rest", "session_id": "sess_1", "timestamp": 120.0, "participant_code": "VAL01", "group": "validation", "step": "rest", "q1_emotional_tension": 1, "q2_perceived_demand": 1, "q3_somatic_symptoms": 1})

    storage.log_observation_window({"session_id": "sess_1", "timestamp": 115.0, "participant_code": "VAL01", "group": "validation", "step": "speech", "model_tier": -1, "insufficient_signal": True})
    storage.log_ema_response({"response_id": "ema_v1_s1_speech", "session_id": "sess_1", "timestamp": 120.0, "participant_code": "VAL01", "group": "validation", "step": "speech", "q1_emotional_tension": 1, "q2_perceived_demand": 1, "q3_somatic_symptoms": 1})

    storage.log_observation_window({"session_id": "sess_1", "timestamp": 200.0, "participant_code": "VAL01", "group": "validation", "step": "stressor", "model_tier": -2, "assessment_unavailable": True})
    storage.log_ema_response({"response_id": "ema_v1_s1_stressor", "session_id": "sess_1", "timestamp": 220.0, "participant_code": "VAL01", "group": "validation", "step": "stressor", "q1_emotional_tension": 3, "q2_perceived_demand": 3, "q3_somatic_symptoms": 3})

    storage.log_ema_response({"response_id": "ema_v1_s1_recov", "session_id": "sess_1", "timestamp": 320.0, "participant_code": "VAL01", "group": "validation", "step": "recovery", "q1_emotional_tension": 1, "q2_perceived_demand": 1, "q3_somatic_symptoms": 1})

    # VAL01 Session 2 repeated 'rest' with half-tie [1, 2] -> mean 1.5 -> Tier 2 (GT=2)
    storage.log_observation_window({"session_id": "sess_2", "timestamp": 500.0, "participant_code": "VAL01", "group": "validation", "step": "rest", "model_tier": 1})
    storage.log_observation_window({"session_id": "sess_2", "timestamp": 510.0, "participant_code": "VAL01", "group": "validation", "step": "rest", "model_tier": 2})
    storage.log_ema_response({"response_id": "ema_v1_s2_rest", "session_id": "sess_2", "timestamp": 520.0, "participant_code": "VAL01", "group": "validation", "step": "rest", "q1_emotional_tension": 5, "q2_perceived_demand": 4, "q3_somatic_symptoms": 4})

    # VAL02: Tier 2 GT misclassified as Tier 1 (FN=1)
    storage.log_observation_window({"session_id": "sess_3", "timestamp": 600.0, "participant_code": "VAL02", "group": "validation", "step": "stressor", "model_tier": 1})
    storage.log_ema_response({"response_id": "ema_v2_stress", "session_id": "sess_3", "timestamp": 620.0, "participant_code": "VAL02", "group": "validation", "step": "stressor", "q1_emotional_tension": 4, "q2_perceived_demand": 4, "q3_somatic_symptoms": 4})

    # DEV01: Team participant, Tier 0 GT misclassified as Tier 2 (FP=1; 0 dev Tier 2 GT cases)
    storage.log_observation_window({"session_id": "sess_4", "timestamp": 700.0, "participant_code": "DEV01", "group": "validation", "step": "rest", "model_tier": 2})
    storage.log_ema_response({"response_id": "ema_dev_rest", "session_id": "sess_4", "timestamp": 720.0, "participant_code": "DEV01", "group": "validation", "step": "rest", "q1_emotional_tension": 1, "q2_perceived_demand": 1, "q3_somatic_symptoms": 1})

    # Contaminants: withdrawn session, calibration, pilot, duplicate response_id, simulated
    storage.log_ema_response({"response_id": "ema_withdrawn_s", "session_id": "sess_w", "timestamp": 50.0, "participant_code": "VAL01", "group": "validation", "step": "rest", "q1_emotional_tension": 1, "q2_perceived_demand": 1, "q3_somatic_symptoms": 1})
    storage.log_ema_response({"response_id": "ema_cal", "session_id": "sess_c", "timestamp": 60.0, "participant_code": "CAL01", "group": "calibration", "step": "rest", "q1_emotional_tension": 1, "q2_perceived_demand": 1, "q3_somatic_symptoms": 1})
    storage.log_ema_response({"response_id": "ema_pil", "session_id": "sess_p", "timestamp": 70.0, "participant_code": "PIL01", "group": "pilot", "step": "rest", "q1_emotional_tension": 1, "q2_perceived_demand": 1, "q3_somatic_symptoms": 1})
    storage.log_ema_response({"response_id": "ema_v2_stress", "session_id": "sess_3", "timestamp": 625.0, "participant_code": "VAL02", "group": "validation", "step": "stressor", "q1_emotional_tension": 4, "q2_perceived_demand": 4, "q3_somatic_symptoms": 4})
    storage.log_ema_response({"response_id": "ema_sim", "session_id": "sess_sim", "timestamp": 800.0, "participant_code": "VAL01", "group": "validation", "is_simulated": True, "step": "rest", "q1_emotional_tension": 1, "q2_perceived_demand": 1, "q3_somatic_symptoms": 1})

    res = evaluate_ema.evaluate(study_dir)
    out = capsys.readouterr().out
    assert res["status"] == "ok"
    assert res["eligible_ema_count"] == 7
    assert res["paired_count"] == 4
    assert res["participant_count"] == 3
    assert res["session_count"] == 4
    assert res["coverage_pct"] == pytest.approx(4 / 7 * 100.0, abs=1e-6)
    assert res["excluded_insufficient"] == 1
    assert res["excluded_unavailable"] == 1
    assert res["excluded_missing_assessment"] == 1
    assert res["audit"]["excluded_withdrawn"] == 1
    assert res["audit"]["excluded_calibration"] == 1
    assert res["audit"]["excluded_pilot"] == 1
    assert res["audit"]["excluded_overlap"] == 1
    assert res["audit"]["excluded_test_synthetic"] == 1
    assert res["exact_acc"] == pytest.approx(50.0)
    assert res["tol_acc"] == pytest.approx(75.0)
    assert res["safety_all"]["fpr"] == pytest.approx(50.0)
    assert res["safety_all"]["fnr"] == pytest.approx(50.0)
    assert res["safety_external"]["fpr"] == pytest.approx(0.0)
    assert res["safety_external"]["fnr"] == pytest.approx(50.0)
    assert res["safety_developer"]["fpr"] == pytest.approx(100.0)
    assert res["safety_developer"]["fnr"] is None
    assert "57.1%" in out
    assert "(3 Participants, 4 Distinct Sessions, 7 Eligible Surveys, 4 Paired Assessments)" in out
    assert "1/2 non-Tier 2 trials" in out
    assert "not estimable (0/0 Tier 2 reference cases)" in out


def test_phase_d_worksheet_and_production_policy_untouched():
    ws_path = ROOT / "docs" / "PHASE_D_DECISION_WORKSHEET.md"
    assert ws_path.exists()
    ws_text = ws_path.read_text(encoding="utf-8")
    for required in (
        "PENDING HUMAN",
        "Alert Events / Monitored Hr",
        "Alerts During Rest",
        "Alerts Paired to Calm Self-Report",
        "Elevated Self-Report Blocks with No Alert",
        "Assessment Coverage",
        "Between-Participant Variation",
    ):
        assert required in ws_text

    # Genuine human study artifacts must remain absent/empty offline
    assert not (ROOT / "docs" / "CALIBRATION_REPORT.md").exists()
    study_files = [p for p in (ROOT / "study_data").rglob("*") if p.is_file()] if (ROOT / "study_data").exists() else []
    assert study_files == []

    # Production TriggerManager policy remains unchanged
    mgr = TriggerManager()
    assert mgr.sensitivity_mode == "balanced"
    assert mgr.consecutive_required == 3
    assert mgr.cooldown_sec == 300.0
    assert mgr.burnout_cycles_threshold == 15
