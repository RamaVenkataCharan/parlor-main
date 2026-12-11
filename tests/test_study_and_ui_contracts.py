"""Contract tests for A1-A6 Study fixes and B1-B4 UI truthfulness & sanitization."""

from __future__ import annotations

import csv
import http.server
import io
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from playwright.sync_api import Browser, expect

ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT / "src" / "parlor" / "web"


class _StaticWebHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(WEB_DIR), **kwargs)

    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def static_web_url():
    srv = http.server.HTTPServer(("127.0.0.1", 0), _StaticWebHandler)
    port = srv.server_port
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{port}"
    srv.shutdown()


def test_evaluate_ema_excludes_insufficient_signal_windows_simulated(tmp_path: Path):
    """SIMULATED: Insufficient-signal / negative tier windows never dilute valid tiers or default to Tier 0."""
    sys.path.insert(0, str(ROOT / "scripts"))
    import evaluate_ema
    from parlor.study import StudyStorage

    study_dir = tmp_path / "study_data"
    storage = StudyStorage(data_dir=study_dir)
    storage.register_participant("P01", "validation", role="external", is_adult=True, consent_given=True)

    # Step 'rest': mix of 4 insufficient_signal (-1) rows and 1 valid Tier 1 row -> must round to Tier 1, NOT 0
    for i in range(4):
        storage.log_observation_window({
            "window_id": f"win_rest_bad_{i}",
            "timestamp": 1000.0 + i,
            "participant_code": "P01",
            "group": "validation",
            "role": "external",
            "step": "rest",
            "model_tier": -1,
            "insufficient_signal": True,
        })
    storage.log_observation_window({
        "window_id": "win_rest_ok",
        "timestamp": 1005.0,
        "participant_code": "P01",
        "group": "validation",
        "role": "external",
        "step": "rest",
        "model_tier": 1,
        "insufficient_signal": False,
    })
    storage.log_ema_response({
        "response_id": "ema_rest",
        "timestamp": 1006.0,
        "participant_code": "P01",
        "group": "validation",
        "step": "rest",
        "q1_emotional_tension": 2,
        "q2_perceived_demand": 2,
        "q3_somatic_symptoms": 2,
    })

    # Step 'speech': ONLY insufficient_signal (-1) rows -> pred must be -1 / "insufficient signal"
    for i in range(3):
        storage.log_observation_window({
            "window_id": f"win_sp_bad_{i}",
            "timestamp": 1010.0 + i,
            "participant_code": "P01",
            "group": "validation",
            "role": "external",
            "step": "speech",
            "model_tier": -1,
            "insufficient_signal": True,
        })
    storage.log_ema_response({
        "response_id": "ema_speech",
        "timestamp": 1015.0,
        "participant_code": "P01",
        "group": "validation",
        "step": "speech",
        "q1_emotional_tension": 1,
        "q2_perceived_demand": 1,
        "q3_somatic_symptoms": 1,
    })

    records, _ = evaluate_ema.load_dataset(study_dir)
    assert len(records) == 2
    by_id = {r["record_id"]: r for r in records}
    assert by_id["ema_rest"]["system_assessment"]["tier"] == 1
    assert by_id["ema_speech"]["system_assessment"]["tier"] == -1
    assert by_id["ema_speech"]["system_assessment"]["stress_level"] == "insufficient signal"


def test_pilot_check_cli_and_windows_per_step_simulated(tmp_path: Path):
    """SIMULATED: scripts/pilot_check.py reports windows_per_step and passes valid data while failing defective data."""
    sys.path.insert(0, str(ROOT / "scripts"))
    import check_pilot_gate
    from parlor.study import StudyStorage

    good_dir = tmp_path / "good_study"
    storage = StudyStorage(data_dir=good_dir)
    storage.register_participant("P01", "calibration", role="team", is_adult=True, consent_given=True)

    steps = ["rest", "speech", "stressor", "recovery"]
    idx = 0
    for st in steps:
        for j in range(30):  # 120 windows total across 4 steps
            speaking = st == "speech" or (st == "stressor" and j % 3 == 0)
            storage.log_observation_window({
                "window_id": f"win_{idx}",
                "session_id": "sess_p01",
                "timestamp": 2000.0 + idx * 2.5,
                "participant_code": "P01",
                "group": "calibration",
                "role": "team",
                "step": st,
                "face_detected": True,
                "speech_detected": speaking,
                "au04": 0.1 + (0.01 * j) + (0.4 if st == "stressor" else 0.0),
                "au07": 0.08 + 0.005 * j,
                "au15": 0.05 + 0.004 * j,
                "au20": 0.07 + 0.003 * j,
                "pitch_hz": 148.0 + j * 0.6 if speaking else 0.0,
                "pitch_delta_hz": 4.0 + j * 0.2 if speaking else 0.0,
                "f0_std_hz": 9.5 + j * 0.1 if speaking else 0.0,
                "jitter_pct": 0.4 + j * 0.02 if speaking else 0.0,
                "shimmer_pct": 1.1 + j * 0.03 if speaking else 0.0,
                "pause_ratio": 0.2 if speaking else 1.0,
                "steadiness": 0.85 if speaking else 0.0,
                "speech_pace": 1.1 if speaking else 0.0,
                "vocal_tension_index": 0.25 + j * 0.005 if speaking else 0.0,
                "model_tier": 1 if st == "stressor" else 0,
                "confidence": round(0.72 + (j % 10) * 0.02, 3),
                "insufficient_signal": False,
                "trigger_decision": bool(st == "stressor" and j == 15),
            })
            idx += 1
        storage.log_ema_response({
            "response_id": f"ema_{st}",
            "session_id": "sess_p01",
            "timestamp": 2000.0 + idx * 2.5,
            "participant_code": "P01",
            "group": "calibration",
            "step": st,
            "q1_emotional_tension": 3 if st == "stressor" else 1,
            "q2_perceived_demand": 3 if st == "stressor" else 1,
            "q3_somatic_symptoms": 2 if st == "stressor" else 1,
        })

    ok, summary, failures = check_pilot_gate.evaluate_pilot_gate(good_dir, participant_code="P01")
    assert ok, f"Unexpected pilot gate failures: {failures}"
    assert summary["windows_per_step"] == {"rest": 30, "speech": 30, "stressor": 30, "recovery": 30}

    cli_ok = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "pilot_check.py"), "--study-dir", str(good_dir), "--participant", "P01"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert cli_ok.returncode == 0, cli_ok.stdout + cli_ok.stderr
    assert "PASS" in cli_ok.stdout
    assert "windows_per_step" in cli_ok.stdout
    assert "sess_p01" in cli_ok.stdout

    # Failing case: missing steps + zero vocal metrics + single tier
    bad_dir = tmp_path / "bad_study"
    bad_storage = StudyStorage(data_dir=bad_dir)
    bad_storage.register_participant("P02", "calibration", role="team", is_adult=True, consent_given=True)
    for k in range(20):
        bad_storage.log_observation_window({
            "window_id": f"bad_{k}",
            "session_id": "sess_p02",
            "timestamp": 3000.0 + k,
            "participant_code": "P02",
            "group": "calibration",
            "step": "rest",
            "face_detected": False,
            "speech_detected": False,
            "model_tier": 0,
        })
    ok_bad, _, bad_failures = check_pilot_gate.evaluate_pilot_gate(bad_dir, participant_code="P02")
    assert not ok_bad
    assert len(bad_failures) >= 3

    cli_bad = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "pilot_check.py"), "--study-dir", str(bad_dir), "--participant", "P02"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert cli_bad.returncode != 0


def test_baseline_calibrator_used_flag_semantics():
    """BaselineCalibrator reports 'active' when calibrated, with used=False until F0 samples exist."""
    from parlor.wellness import BaselineCalibrator

    cal_unused = BaselineCalibrator(target_duration_sec=1.0)
    st0 = cal_unused.get_status()
    assert st0["status"].startswith("calibrating")
    assert st0["used"] is False

    cal_unused.accumulated_active_sec = 1.0
    cal_unused.calibrated = True
    st_active_unused = cal_unused.get_status()
    assert st_active_unused["status"] == "active"
    assert st_active_unused["calibrated"] is True
    assert st_active_unused["used"] is False

    cal_used = BaselineCalibrator(target_duration_sec=0.05)
    cal_used.update_vocal({"speech_detected": True, "f0_mean_hz": 152.0})
    time.sleep(0.06)
    cal_used.update_vocal({"speech_detected": True, "f0_mean_hz": 154.0})
    st_active_used = cal_used.get_status()
    assert st_active_used["status"] == "active"
    assert st_active_used["calibrated"] is True
    assert st_active_used["used"] is True


def test_study_csv_export_contains_all_vocal_columns_simulated(tmp_path: Path):
    """SIMULATED: Anonymized CSV export includes f0_std_hz, pause_ratio, and vocal_tension_index."""
    from parlor.study import StudyStorage

    storage = StudyStorage(data_dir=tmp_path / "study_data")
    storage.register_participant("P01", "calibration", role="team", is_adult=True, consent_given=True)
    storage.log_observation_window({
        "window_id": "w_csv_1",
        "timestamp": 1234.5,
        "participant_code": "P01",
        "group": "calibration",
        "role": "team",
        "step": "speech",
        "face_detected": True,
        "speech_detected": True,
        "pitch_hz": 165.4,
        "pitch_delta_hz": 12.1,
        "f0_std_hz": 14.2,
        "jitter_pct": 0.45,
        "shimmer_pct": 1.8,
        "pause_ratio": 0.28,
        "steadiness": 0.79,
        "speech_pace": 1.15,
        "vocal_tension_index": 0.41,
        "model_tier": 1,
        "confidence": 0.87,
        "insufficient_signal": False,
        "trigger_decision": False,
    })

    csv_text = storage.export_anonymized_csv()
    rows = list(csv.DictReader(io.StringIO(csv_text)))
    assert len(rows) == 1
    row = rows[0]
    for col in ("f0_std_hz", "pause_ratio", "vocal_tension_index", "pitch_hz", "steadiness", "pace"):
        assert col in row, f"Missing expected CSV column: {col}"
    assert float(row["f0_std_hz"]) == pytest.approx(14.2)
    assert float(row["pause_ratio"]) == pytest.approx(0.28)
    assert float(row["vocal_tension_index"]) == pytest.approx(0.41)


def test_study_mode_suppresses_server_spoken_replies_live(server):
    """Real WS server suppresses conversational spoken replies during active Study Mode while emitting vocal telemetry."""
    import fixtures
    from util import Session

    with Session(server.url) as s:
        s.send({"type": "set_study_mode", "enabled": True, "blinded": False})
        ack = s.wait_for("study_mode_changed", timeout=5.0)
        assert ack is not None and ack.get("enabled") is True

        wav_b64 = fixtures.load_wav_b64("capital_france")
        s.send({"type": "speech_chunk", "seq": 0, "audio": wav_b64})
        s.send({"type": "audio_turn", "audio": wav_b64})
        s.send({"type": "flush"})

        frames = []
        deadline = time.time() + 3.5
        while time.time() < deadline:
            msg = s.recv(timeout=0.35)
            if msg is not None:
                frames.append(msg)

        types = [m.get("type") for m in frames]
        assert "text_delta" not in types, f"Unexpected assistant text during study mode: {frames}"
        assert "audio_chunk" not in types, f"Unexpected assistant audio during study mode: {frames}"
        assert "wellness_vocal_metrics" in types, f"Expected real vocal metrics telemetry during study speech: {types}"

        # Reset study mode cleanly before closing
        s.send({"type": "set_study_mode", "enabled": False, "blinded": False})
        s.wait_for("study_mode_changed", timeout=5.0)


def test_ui_contracts_baseline_wellness_toast_transcript_staleness_simulated(browser: Browser, static_web_url: str):
    """SIMULATED: Verifies baseline grey/green state, Wellness default/update/reset, single toast, ###TRANSCRIPT strip, 1500ms vocal clear, and study logger dedup."""
    context = browser.new_context(viewport={"width": 1280, "height": 720})
    page = context.new_page()

    # Install deterministic mock WebSocket and capture /api/study/window posts
    page.add_init_script("""
        window.__MOCK_WS__ = null;
        window.__STUDY_WINDOW_POSTS__ = [];
        class MockWebSocket {
            constructor(url) {
                this.url = url;
                this.readyState = 1;
                window.__MOCK_WS__ = this;
                setTimeout(() => { if (this.onopen) this.onopen({}); }, 10);
            }
            send(data) {}
            close() { this.readyState = 3; }
        }
        MockWebSocket.OPEN = 1;
        MockWebSocket.CONNECTING = 0;
        MockWebSocket.CLOSING = 2;
        MockWebSocket.CLOSED = 3;
        window.WebSocket = MockWebSocket;

        const origFetch = window.fetch.bind(window);
        window.fetch = async (input, init) => {
            const url = typeof input === 'string' ? input : (input && input.url) || '';
            if (url.includes('/api/study/window')) {
                window.__STUDY_WINDOW_POSTS__.push(JSON.parse((init && init.body) || '{}'));
                return new Response(JSON.stringify({ status: 'ok', window_id: 'w_sim' }), {
                    status: 200,
                    headers: { 'Content-Type': 'application/json' },
                });
            }
            return origFetch(input, init);
        };
    """)

    page.goto(f"{static_web_url}/index.html", wait_until="networkidle")
    page.wait_for_timeout(300)

    # 0. Honest initial defaults (Checking... and em-dashes when unavailable)
    expect(page.locator('#diagLlm')).to_contain_text('Checking...')
    expect(page.locator('#qaAU04Val')).to_have_text('—')
    expect(page.locator('#qaPoseVal')).to_have_text('Yaw —° Pitch —° Roll —°')

    # 1. Wellness tab initial state must be honest dash ("—") & tier-idle, no fake Relaxed active segment
    page.locator('#viewWellnessBtn').click()
    page.wait_for_timeout(150)
    expect(page.locator('#wellnessStateTier')).to_have_text('—')
    assert 'tier-idle' in (page.locator('#wellnessStateTier').get_attribute('class') or '')
    assert page.locator('.tier-seg.active').count() == 0

    # Push live wellness_assessment through mock WS
    page.evaluate("""() => {
        window.__MOCK_WS__.onmessage({
            data: JSON.stringify({
                type: 'wellness_assessment',
                assessment: {
                    tier: 1,
                    stress_level: 'Moderate / Elevated (Tier 1)',
                    confidence: 0.88,
                    insufficient_signal: false,
                    primary_drivers: ['AU04 +0.42', 'Vocal tension'],
                    explainable_reasoning: 'Elevated brow tension detected.'
                }
            })
        });
    }""")
    page.wait_for_timeout(150)
    assert 'tier-elevated' in (page.locator('#wellnessStateTier').get_attribute('class') or '')
    assert page.locator('#tierSegmentElevated.active').count() == 1

    # End session resets Wellness back to "—"
    page.evaluate("() => { if (typeof clearWellnessOverview === 'function') clearWellnessOverview(); }")
    expect(page.locator('#wellnessStateTier')).to_have_text('—')

    # Switch back to Diagnostics for baseline & vocal & toast & chat checks
    page.locator('#viewDiagnosticsBtn').click()
    page.wait_for_timeout(150)

    # 2. Baseline pill reads 'active' in muted grey (neutral) when baseline_used=false, and green (ok) when true
    page.evaluate("""() => {
        window.__MOCK_WS__.onmessage({
            data: JSON.stringify({
                type: 'system_status',
                model_ready: true,
                schema_valid: true,
                baseline_active: true,
                baseline_mode: 'active',
                baseline_used: false
            })
        });
    }""")
    expect(page.locator('#baselineActiveVal')).to_have_text('active')
    assert page.locator('#baselineActiveVal').get_attribute('class') == 'verify-val neutral'

    page.evaluate("""() => {
        window.__MOCK_WS__.onmessage({
            data: JSON.stringify({
                type: 'system_status',
                model_ready: true,
                schema_valid: true,
                baseline_active: true,
                baseline_mode: 'active',
                baseline_used: true
            })
        });
    }""")
    expect(page.locator('#baselineActiveVal')).to_have_text('active')
    assert page.locator('#baselineActiveVal').get_attribute('class') == 'verify-val ok'

    # 3. Toasts must never stack (> 1), and critical error toasts stay visible until superseded by error or dismissed
    page.evaluate("""() => {
        showToast('Toast One', 'warning', 4000);
        showToast('Toast Two', 'warning', 4000);
    }""")
    assert page.locator('.toast-container .toast-banner').count() == 1
    page.evaluate("""() => {
        showToast('Critical Error Notice', 'error', 4000);
    }""")
    assert page.locator('.toast-container .toast-banner').count() == 1
    expect(page.locator('.toast-container .toast-banner')).to_contain_text('Critical Error Notice')

    # 4. Mode chip visible & ###TRANSCRIPT: stripped even across split token deltas & both modes
    expect(page.locator('#modeChip')).to_be_visible()
    page.evaluate("""() => {
        currentSessionMode = 'conversation';
        currentAssistantEl = null;
        appendAssistantText('###');
        appendAssistantText('TRANSCRIPT: ');
        appendAssistantText('raw secret words\\n');
        appendAssistantText('Clean visible reply.');

        currentSessionMode = 'translate';
        currentAssistantEl = null;
        appendAssistantText('###TRANSCRIPT: hola\\nHello there.');

        addUserLoadingBubble();
        fillUserBubble('###TRANSCRIPT: user raw marker');
    }""")
    msgs_text = page.locator('#messages').inner_text()
    assert '###' not in msgs_text
    assert 'TRANSCRIPT:' not in msgs_text
    assert 'Clean visible reply.' in msgs_text
    assert 'Hello there.' in msgs_text

    # 5. Vocal metrics clear to '—' within ~1500 ms of silence
    page.evaluate("""() => {
        updateVocalMetrics({
            speech_detected: true,
            f0_mean_hz: 185.0,
            f0_std_hz: 24.5,
            speech_pace_relative: 1.4,
            pitch_steadiness: 0.91
        });
    }""")
    expect(page.locator('#voicePitchValue')).to_have_text('24.5 Hz')
    page.wait_for_timeout(1850)
    expect(page.locator('#voicePitchValue')).to_have_text('—')
    expect(page.locator('#voicePaceValue')).to_have_text('—')
    expect(page.locator('#voiceSteadinessValue')).to_have_text('—')
    expect(page.locator('#voiceActivityValue')).to_have_text('—')

    # 6. Window logger skips duplicate stale rows when _receivedAt timestamps do not advance
    page.evaluate("""() => {
        window.__STUDY_SPEEDUP__ = true;
        studySessionState.active = true;
        studySessionState.currentStepIndex = 1;
        studySessionState.participantCode = 'P99';
        studySessionState.group = 'calibration';
        studySessionState.role = 'team';
        window.currentFaceSnapshot = { face_detected: true, au04_brow_furrow: 0.2, _receivedAt: Date.now() };
        window.currentVocalSnapshot = { speech_detected: true, f0_mean_hz: 155, _receivedAt: Date.now() };
        startWindowLogger();
    }""")
    page.wait_for_timeout(1350)  # >2 ticks at 500ms
    count_before = page.evaluate("() => window.__STUDY_WINDOW_POSTS__.length")
    assert count_before == 1, f"Expected 1 post without fresh telemetry, got {count_before}"

    # Advance timestamp and confirm one fresh row logs
    page.evaluate("""() => {
        window.currentFaceSnapshot = { face_detected: true, au04_brow_furrow: 0.3, _receivedAt: Date.now() + 10 };
    }""")
    page.wait_for_timeout(650)
    page.evaluate("""() => {
        studySessionState.active = false;
        if (studySessionState.windowLoggerTimer) clearInterval(studySessionState.windowLoggerTimer);
    }""")
    count_after = page.evaluate("() => window.__STUDY_WINDOW_POSTS__.length")
    assert count_after == 2, f"Expected exactly 2 posts after 1 fresh update, got {count_after}"

    context.close()
