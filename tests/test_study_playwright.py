"""Playwright UI layout & workflow tests for Parlor Study Mode runner (SIMULATED).

Notice: All tests in this file use SIMULATED browser media streams and injected UI
events to verify DOM layout, wizard transitions, strict QA gate blocking, and Step 2
spoken-reply suppression. Unmocked end-to-end backend/SLM proof lives in
tests/test_study_live_integration.py.
"""

import http.server
import json
import threading
from pathlib import Path
import pytest
from playwright.sync_api import Browser, expect

from parlor.study import StudyStorage

ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT / "src" / "parlor" / "web"


class _WebHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(WEB_DIR), **kwargs)

    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def web_server():
    server = http.server.HTTPServer(("127.0.0.1", 0), _WebHandler)
    port = server.server_port
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{port}"
    server.shutdown()


def _install_study_routes(page, storage: StudyStorage, next_code: str = "P99"):
    def handle_study_routes(route):
        req = route.request
        url = req.url
        if "/api/study/participants" in url:
            registry = storage.load_participants()
            route.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps({"participants": registry, "next_code": next_code})
            )
        elif "/api/study/register" in url:
            data = req.post_data_json
            try:
                storage.register_participant(
                    participant_code=data.get("participant_code", next_code),
                    group=data.get("group", "validation"),
                    role=data.get("role", "external"),
                    is_adult=bool(data.get("is_adult", False)),
                    consent_given=bool(data.get("consent_given", False)),
                )
                route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps({"success": True, "participant_code": next_code, "warning": ""})
                )
            except Exception as e:
                route.fulfill(status=400, content_type="application/json", body=json.dumps({"detail": str(e)}))
        elif "/api/study/window" in url:
            win_id = storage.log_observation_window(req.post_data_json)
            route.fulfill(status=200, content_type="application/json", body=json.dumps({"success": True, "window_id": win_id}))
        elif "/api/study/ema" in url:
            resp_id = storage.log_ema_response(req.post_data_json)
            route.fulfill(status=200, content_type="application/json", body=json.dumps({"success": True, "response_id": resp_id}))
        elif "/api/study/finish" in url:
            sess_id = storage.log_session_summary(req.post_data_json)
            route.fulfill(status=200, content_type="application/json", body=json.dumps({"success": True, "session_id": sess_id}))
        elif "/api/study/export/csv" in url:
            csv_data = storage.export_anonymized_csv()
            route.fulfill(status=200, content_type="text/csv", body=csv_data)
        else:
            route.continue_()

    page.route("**/api/study/**", handle_study_routes)


def _mock_textured_media_script(inject_au_delta: bool = True, inject_speech: bool = True) -> str:
    return f"""
        window.__STUDY_SPEEDUP__ = true;
        window.navigator.mediaDevices.getUserMedia = async (constraints) => {{
            const canvas = document.createElement('canvas');
            canvas.width = 640;
            canvas.height = 480;
            const ctx = canvas.getContext('2d');
            // Draw textured bright gradient pattern so isFrameSane() sees realistic luminance & contrast
            const grad = ctx.createLinearGradient(0, 0, 640, 480);
            grad.addColorStop(0, '#4FD1C5');
            grad.addColorStop(1, '#1E293B');
            ctx.fillStyle = grad;
            ctx.fillRect(0, 0, 640, 480);
            ctx.fillStyle = '#F8FAFC';
            ctx.fillRect(220, 140, 200, 200);
            const stream = canvas.captureStream(30);
            const audioCtx = new (window.AudioContext || window.webkitAudioContext)();
            const dest = audioCtx.createMediaStreamDestination();
            return new MediaStream([...stream.getVideoTracks(), ...dest.stream.getAudioTracks()]);
        }};
        let simTick = 0;
        setInterval(() => {{
            simTick++;
            if (typeof updateFaceMetrics === 'function') {{
                const auVal = {str(inject_au_delta).lower()} ? ((simTick % 2 === 0) ? 0.10 : 0.44) : 0.15;
                updateFaceMetrics({{
                    face_detected: true,
                    au04_brow_furrow: auVal,
                    au07_lid_tightener: 0.22,
                    au15_lip_depressor: 0.15,
                    au20_lip_stretcher: 0.18,
                    head_yaw: -2.1,
                    head_pitch: 3.5,
                    head_roll: 0.8
                }});
            }}
            if (typeof updateVocalMetrics === 'function') {{
                updateVocalMetrics({{
                    speech_detected: {str(inject_speech).lower()},
                    f0_mean_hz: 152.0,
                    f0_delta_hz: 7.0,
                    jitter_local_pct: 1.1,
                    shimmer_local_pct: 1.9,
                    steadiness: 0.89,
                    speech_pace_relative: 3.6
                }});
            }}
        }}, 280);
    """


def test_study_qa_gate_strict_blocking_no_timeout_autopass_simulated(browser: Browser, web_server: str, tmp_path: Path):
    """SIMULATED UI check: QA checks MUST remain blocked indefinitely if AUs stay static and speech is silent."""
    storage = StudyStorage(data_dir=tmp_path / "study_qa_block")
    context = browser.new_context(permissions=["camera", "microphone"], viewport={"width": 1280, "height": 800})
    page = context.new_page()
    _install_study_routes(page, storage, next_code="P97")
    page.add_init_script(_mock_textured_media_script(inject_au_delta=False, inject_speech=False))

    page.goto(f"{web_server}/")
    page.click("#diagBtn")
    page.evaluate("() => { const el = document.getElementById('studyModeToggle'); el.checked = true; el.dispatchEvent(new Event('change')); }")
    page.evaluate("() => { document.getElementById('btnLaunchStudy').click(); }")
    page.evaluate("() => { document.getElementById('studyAdultCheck').click(); document.getElementById('studyConsentCheck').click(); }")
    page.fill("#studyParticipantCode", "P97")
    page.click("#btnProceedToQuality")

    expect(page.locator("#studyStageQuality")).to_be_visible()
    # Wait 7.5s (longer than old 15/20/25-frame auto-pass timeouts)
    page.wait_for_timeout(7500)

    expect(page.locator("#btnStartProtocol")).to_be_disabled()
    expect(page.locator("#qaCheckAUs")).to_have_class("qa-check-item fail")
    expect(page.locator("#qaCheckSpeech")).to_have_class("qa-check-item fail")
    context.close()


def test_study_step2_suppresses_spoken_replies_and_streams_telemetry_simulated(browser: Browser, web_server: str, tmp_path: Path):
    """SIMULATED UI check: Step 2 suppresses conversational replies and camera telemetry streams at 1.5s."""
    storage = StudyStorage(data_dir=tmp_path / "study_step2_suppress")
    context = browser.new_context(permissions=["camera", "microphone"], viewport={"width": 1280, "height": 800})
    page = context.new_page()
    _install_study_routes(page, storage, next_code="P96")

    # Capture wsSend messages on page
    page.add_init_script(_mock_textured_media_script(inject_au_delta=True, inject_speech=True))
    page.add_init_script("""
        window.__CAPTURED_WS_SENDS__ = [];
        const origWebSocket = window.WebSocket;
        window.WebSocket = function(url) {
            return {
                readyState: 1,
                send: (raw) => {
                    try { window.__CAPTURED_WS_SENDS__.push(JSON.parse(raw)); } catch (_) {}
                },
                close: () => {},
                addEventListener: () => {}
            };
        };
        window.WebSocket.OPEN = 1;
    """)

    page.goto(f"{web_server}/")
    page.click("#diagBtn")
    page.evaluate("() => { document.getElementById('btnLaunchStudy').click(); }")
    page.evaluate("() => { document.getElementById('studyAdultCheck').click(); document.getElementById('studyConsentCheck').click(); }")
    page.fill("#studyParticipantCode", "P96")
    page.click("#btnProceedToQuality")

    expect(page.locator("#studyStageQuality")).to_be_visible()
    page.wait_for_timeout(1600)
    expect(page.locator("#btnStartProtocol")).to_be_enabled()
    page.click("#btnStartProtocol")
    expect(page.locator("#studyStageProtocol")).to_be_visible()

    # Advance from Step 1 to Step 2 (Neutral Speech)
    page.click("#btnSkipStep")
    expect(page.locator("#studyEmaOverlay")).to_be_visible()
    page.click("#btnSubmitEmaSurvey")

    # Now in Step 2 (Neutral Speech): invoke VAD handleSpeechStart / handleSpeechEnd
    # and wait 3.5s so 1.5s camera telemetry ticks fire at least twice.
    page.evaluate("""() => {
        window.__CAPTURED_WS_SENDS__ = [];
        if (typeof handleSpeechStart === 'function') handleSpeechStart();
        if (typeof handleSpeechEnd === 'function') handleSpeechEnd(new Float32Array(16000));
    }""")
    page.wait_for_timeout(3600)

    sent_msgs = page.evaluate("() => window.__CAPTURED_WS_SENDS__")
    # Assert zero conversational audio turns or speech_chunk priming requests were sent during Step 2
    conversational_turns = [
        m for m in sent_msgs
        if m.get("type") in (None, "audio_turn", "speech_chunk", "frame") and ("audio" in m or "chunked" in m)
    ]
    assert len(conversational_turns) == 0, f"Conversational replies should be suppressed in Step 2, saw: {conversational_turns}"

    # Assert camera frames streamed via wellness_telemetry at 1.5s cadence (>= 2 in 3.6s)
    telemetry_frames = [m for m in sent_msgs if m.get("type") == "wellness_telemetry" and "image" in m]
    assert len(telemetry_frames) >= 2, f"Expected 1.5s camera telemetry in Study Mode, saw {len(telemetry_frames)}"
    context.close()


def test_study_mode_end_to_end_ui_layout_simulated(browser: Browser, web_server: str, tmp_path: Path):
    """SIMULATED UI check: End-to-end wizard layout, strict QA pass, blinding, EMA submission, and CSV export."""
    storage_dir = tmp_path / "study_data_playwright"
    storage = StudyStorage(data_dir=storage_dir)

    context = browser.new_context(
        permissions=["camera", "microphone"],
        viewport={"width": 1440, "height": 900}
    )
    page = context.new_page()
    _install_study_routes(page, storage, next_code="P99")
    page.add_init_script(_mock_textured_media_script(inject_au_delta=True, inject_speech=True))

    page.goto(f"{web_server}/")

    # 1. Open settings panel & toggle Study Mode
    page.click("#diagBtn")
    expect(page.locator("#diagPanel")).to_be_visible()
    page.evaluate("() => { const el = document.getElementById('studyModeToggle'); el.checked = true; el.dispatchEvent(new Event('change')); }")
    expect(page.locator("#studyModeBadge")).to_be_visible()
    expect(page.locator("#studyModeBadge")).to_contain_text("Study mode: recording numeric features locally")

    # 2. Launch Study Runner & enforce consent gates
    page.evaluate("() => { document.getElementById('btnLaunchStudy').click(); }")
    expect(page.locator("#studyModal")).to_be_visible()
    expect(page.locator("#studyStageConsent")).to_be_visible()

    proceed_btn = page.locator("#btnProceedToQuality")
    expect(proceed_btn).to_be_disabled()
    page.evaluate("() => { document.getElementById('studyAdultCheck').click(); document.getElementById('studyConsentCheck').click(); }")
    expect(proceed_btn).to_be_enabled()

    page.fill("#studyParticipantCode", "P99")
    page.select_option("#studyParticipantGroup", "validation")
    page.click("#btnProceedToQuality")

    # 3. Strict Sensor Quality Check Stage (passes genuinely via varied AU deltas + speech)
    expect(page.locator("#studyStageQuality")).to_be_visible()
    page.wait_for_timeout(1600)

    start_btn = page.locator("#btnStartProtocol")
    expect(start_btn).to_be_enabled()
    start_btn.click()

    # 4. Protocol Stage & Blinding active
    expect(page.locator("#studyStageProtocol")).to_be_visible()
    assert page.evaluate("() => Boolean(window.studySessionActive)") is True

    # Complete all 4 Steps and EMA Surveys
    for _ in range(4):
        page.wait_for_timeout(600)
        page.click("#btnSkipStep")
        expect(page.locator("#studyEmaOverlay")).to_be_visible()
        page.click("#btnSubmitEmaSurvey")
        page.wait_for_timeout(300)

    # 5. Summary Stage shows genuine logged counts (not static placeholder)
    expect(page.locator("#studyStageSummary")).to_be_visible()
    expect(page.locator("#sumParticipantCode")).to_contain_text("P99")
    expect(page.locator("#sumGroup")).to_contain_text("validation")
    expect(page.locator("#sumSignalQuality")).to_contain_text("windows")

    # 6. Verify Logged Data Files
    assert storage.windows_file.exists()
    assert storage.ema_file.exists()
    assert storage.sessions_file.exists()

    with open(storage.windows_file, "r", encoding="utf-8") as wf:
        wins = [json.loads(line) for line in wf if line.strip()]
    assert len(wins) > 0
    assert wins[0]["pitch_hz"] == 152.0
    assert wins[0]["jitter_pct"] == 1.1

    with open(storage.ema_file, "r", encoding="utf-8") as ef:
        emas = [json.loads(line) for line in ef if line.strip()]
    assert len(emas) == 4

    for w in wins:
        for forbidden_key in ("image", "frame", "audio", "landmarks"):
            assert forbidden_key not in w

    csv_str = storage.export_anonymized_csv()
    assert "P99" in csv_str
    assert "validation" in csv_str
    assert "paired_ema_tier" in csv_str

    page.click("#btnSummaryDone")
    expect(page.locator("#studyModal")).not_to_be_visible()
    context.close()
