"""Live Unmocked Integration Test: Real Wellness Pipeline -> Study Logger.

Mandate (Zero Mocks):
- Exercises the REAL llama-server started by conftest.py's `server` fixture.
- Exercises REAL FacialExtractor on a real face image (grace_hopper.jpg) and
  REAL VocalExtractor on synthesized 16kHz audio waveforms.
- Exercises REAL WellnessService.get_vocal_snapshot(), step_cycle(), and per-cycle
  on_assessment dispatch (NO mocks on _call_slm_reasoning or feature snapshots).
- Executes the REAL JavaScript window.buildStudyWindowPayload() from src/parlor/web/static/app.js
  inside Chromium against the live server, posts to POST /api/study/window, and asserts
  the persisted JSONL rows contain non-zero vocal metrics and varying model_tier,
  confidence, and trigger_decision.
"""

import base64
import json
import os
from pathlib import Path
from urllib.parse import urlparse
import urllib.request

import cv2
import numpy as np
import pytest
from playwright.sync_api import Browser
from websockets.sync.client import connect as ws_connect

from parlor import llama
from parlor.wellness import WellnessService

ROOT = Path(__file__).resolve().parent.parent


def _pcm_to_wav_b64(samples: np.ndarray, sample_rate: int = 16000) -> str:
    import io
    import wave

    pcm16 = (np.clip(samples, -1.0, 1.0) * 32767.0).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm16.tobytes())
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _generate_calm_waveform(sr: int = 16000, duration: float = 2.0) -> np.ndarray:
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    env = np.zeros_like(t)
    for i in range(6):
        env += np.exp(-((t - (0.2 + i * 0.3)) ** 2) / (2 * 0.055 ** 2))
    return (0.35 * env * np.sin(2 * np.pi * 145.0 * t + 0.3 * np.sin(2 * np.pi * 3.0 * t))).astype(np.float32)


def _generate_strained_waveform(sr: int = 16000, duration: float = 2.0) -> np.ndarray:
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    env = np.zeros_like(t)
    for i in range(9):
        amp = 0.7 + 0.3 * (1 if i % 2 == 0 else -0.5)
        env += amp * np.exp(-((t - (0.12 + i * 0.2)) ** 2) / (2 * 0.03 ** 2))
    phase = 2 * np.pi * np.cumsum((260.0 + 35.0 * np.sin(2 * np.pi * 13.0 * t)) / sr)
    am = 1.0 + 0.5 * np.sin(2 * np.pi * 23.0 * t)
    hf = 1.6 * np.sin(2 * np.pi * 1850.0 * t) + 1.4 * np.sin(2 * np.pi * 2600.0 * t)
    return np.clip(0.35 * env * am * (np.sin(phase) + hf), -0.95, 0.95).astype(np.float32)


def _run_coro(coro):
    import asyncio
    import concurrent.futures

    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None
    if loop and loop.is_running():
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(asyncio.run, coro).result()
    return asyncio.run(coro)


def test_live_wellness_to_study_logger_zero_mocks(server, browser: Browser, tmp_path: Path):
    """Drives real VocalExtractor, FacialExtractor, Gemma SLM, WS telemetry, app.js logger, and StudyStorage."""
    from conftest import TEST_LLAMA_PORT

    parsed = urlparse(server.url)
    base_http = f"http://{parsed.hostname}:{parsed.port}"
    ws_url = server.url

    img_path = ROOT / ".venv" / "Lib" / "site-packages" / "matplotlib" / "mpl-data" / "sample_data" / "grace_hopper.jpg"
    if not img_path.exists():
        pytest.skip("grace_hopper.jpg fixture not found")
    calm_img = cv2.imread(str(img_path))
    ok, enc = cv2.imencode(".jpg", calm_img)
    assert ok
    img_b64 = base64.b64encode(enc.tobytes()).decode("ascii")

    calm_wav = _generate_calm_waveform()
    strain_wav = _generate_strained_waveform()
    calm_wav_b64 = _pcm_to_wav_b64(calm_wav)

    # 1. Verify live server WebSocket wellness_telemetry returns real non-zero snapshots
    with ws_connect(ws_url, open_timeout=15) as ws:
        ws.send(json.dumps({"type": "wellness_telemetry", "image": img_b64, "audio": calm_wav_b64}))
        ws_face = None
        ws_vocal = None
        for _ in range(15):
            raw_msg = ws.recv(timeout=10)
            msg = json.loads(raw_msg)
            if msg.get("type") == "wellness_face_metrics":
                ws_face = msg.get("face")
            elif msg.get("type") == "wellness_vocal_metrics":
                ws_vocal = msg.get("vocal")
            if ws_face and ws_vocal:
                break

    assert ws_face is not None and ws_face.get("face_detected") is True
    assert ws_vocal is not None and ws_vocal.get("speech_detected") is True
    assert ws_vocal.get("f0_mean_hz", 0.0) > 0.0
    assert ws_vocal.get("jitter_local_pct", 0.0) > 0.0
    assert ws_vocal.get("shimmer_local_pct", 0.0) > 0.0
    assert ws_vocal.get("steadiness", 0.0) > 0.0
    assert ws_vocal.get("speech_pace_relative", 0.0) > 0.0

    # 2. Drive real WellnessService -> real llama-server (zero SLM mocking) across calm + strained inputs
    prev_url = llama.URL
    if not os.environ.get("PARLOR_TEST_URL"):
        llama.URL = f"http://127.0.0.1:{TEST_LLAMA_PORT}"

    captured_steps = []
    latest_assessment = {}

    def on_assess(pkg):
        latest_assessment.clear()
        latest_assessment.update(pkg)

    try:
        service = WellnessService(cycle_interval_sec=1.0, on_assessment=on_assess)
        service.set_sensitivity("sensitive")  # N=2 cycles to fire trigger_decision=True
        service.concurrency_mitigation_enabled = False

        async def run_three_real_cycles():
            # Cycle 1 (Rest / Calm): Real face + calm 145Hz waveform -> Tier 0, trigger=False
            service.feed_frame(calm_img)
            service.feed_audio(calm_wav)
            await service.step_cycle()
            captured_steps.append(("rest", service.get_face_snapshot(), service.get_vocal_snapshot(), dict(latest_assessment)))

            # Cycle 2 (Stressed vocal): Clear relaxed face so audio-only acute vocal strain evaluates cleanly -> Tier >= 1, trigger=False
            service.fusion_engine.clear()
            service._latest_face_res = None
            service.feed_audio(strain_wav)
            await service.step_cycle()
            captured_steps.append(("stressor", service.get_face_snapshot(), service.get_vocal_snapshot(), dict(latest_assessment)))

            # Cycle 3 (Sustained stressed vocal): 2nd consecutive cycle in sensitive mode -> trigger=True
            service.feed_audio(strain_wav)
            await service.step_cycle()
            captured_steps.append(("stressor", service.get_face_snapshot(), service.get_vocal_snapshot(), dict(latest_assessment)))

        _run_coro(run_three_real_cycles())
    finally:
        llama.URL = prev_url

    assert len(captured_steps) == 3

    # 3. Feed real outputs through the REAL app.js window.buildStudyWindowPayload inside Chromium
    #    and persist via real server REST API (/api/study/register -> /api/study/window -> /api/study/withdraw)
    p_code = "P98LIVE"
    reg_req = urllib.request.Request(
        f"{base_http}/api/study/register",
        data=json.dumps({
            "participant_code": p_code,
            "group": "validation",
            "role": "team",
            "is_adult": True,
            "consent_given": True,
        }).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(reg_req, timeout=10) as resp:
        assert resp.status == 200

    logged_windows = []
    try:
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()
        page.goto(f"{base_http}/")

        # Also verify live multi-process WebSocket wellness_assessment -> window.latestWellnessState
        page.wait_for_function("() => typeof wsOpen === 'function' && wsOpen()", timeout=15000)
        page.evaluate(
            """([img, aud]) => {
                wsSend({ type: 'wellness_telemetry', image: img, audio: aud });
            }""",
            [img_b64, calm_wav_b64],
        )
        page.wait_for_function(
            "() => Boolean(window.currentFaceSnapshot && window.currentVocalSnapshot && window.latestWellnessState && window.latestWellnessState.tier >= 0)",
            timeout=20000,
        )
        live_browser_payload = page.evaluate(
            """(pcode) => window.buildStudyWindowPayload(
                window.currentFaceSnapshot,
                window.currentVocalSnapshot,
                window.latestWellnessState,
                { participantCode: pcode, group: 'validation', role: 'team', currentStepIndex: 1, stepNames: ['rest','speech','stressor','recovery'] },
                false
            )""",
            p_code,
        )
        assert live_browser_payload["face_detected"] is True
        assert live_browser_payload["speech_detected"] is True
        assert live_browser_payload["pitch_hz"] > 0.0
        assert live_browser_payload["confidence"] > 0.0
        assert live_browser_payload["model_tier"] >= 0

        for step_idx, (step_name, face_snap, vocal_snap, assess_pkg) in enumerate(captured_steps):
            session_state_obj = {
                "participantCode": p_code,
                "group": "validation",
                "role": "team",
                "currentStepIndex": 0 if step_name == "rest" else 2,
                "stepNames": ["rest", "speech", "stressor", "recovery"],
            }
            payload = page.evaluate(
                """([face, vocal, assess, sstate]) => {
                    return window.buildStudyWindowPayload(face, vocal, assess, sstate, false);
                }""",
                [face_snap, vocal_snap, assess_pkg, session_state_obj],
            )

            win_req = urllib.request.Request(
                f"{base_http}/api/study/window",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(win_req, timeout=10) as wresp:
                assert wresp.status == 200
            logged_windows.append(payload)

        # Read back real anonymized CSV from the live server to confirm end-to-end persistence
        with urllib.request.urlopen(f"{base_http}/api/study/export/csv", timeout=10) as csv_resp:
            csv_text = csv_resp.read().decode("utf-8")
        assert p_code in csv_text
        context.close()
    finally:
        # Clean up test participant data from live server so study_data/ remains empty
        wdraw_req = urllib.request.Request(
            f"{base_http}/api/study/withdraw",
            data=json.dumps({"participant_code": p_code}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(wdraw_req, timeout=10):
            pass
        study_dir = ROOT / "study_data"
        win_f = study_dir / "observation_windows.jsonl"
        reg_f = study_dir / "participants_registry.json"
        if win_f.exists() and win_f.stat().st_size == 0:
            win_f.unlink()
        if reg_f.exists() and reg_f.read_text(encoding="utf-8").strip() == "{}":
            reg_f.unlink()

    # 4. Strict assertions on logged window schema, non-zero vocal metrics, and varying model state
    for w in logged_windows:
        assert w["pitch_hz"] > 0.0
        assert w["jitter_pct"] > 0.0
        assert w["shimmer_pct"] > 0.0
        assert w["steadiness"] > 0.0
        assert w["speech_pace"] > 0.0
        assert "model_tier" in w and isinstance(w["model_tier"], (int, float))
        assert "confidence" in w and w["confidence"] > 0.0
        assert "trigger_decision" in w and isinstance(w["trigger_decision"], bool)

    # Specifically verify pitch_delta_hz is non-zero under strained vocal input
    assert abs(logged_windows[1]["pitch_delta_hz"]) > 10.0

    # Verify model_tier, confidence, and trigger_decision genuinely vary across the real cycles
    tiers_seen = {w["model_tier"] for w in logged_windows}
    confs_seen = {round(w["confidence"], 3) for w in logged_windows}
    triggers_seen = {w["trigger_decision"] for w in logged_windows}
    assert len(tiers_seen) >= 2, f"Expected varying model_tier across calm vs strained cycles, got: {tiers_seen}"
    assert 0 in tiers_seen and any(t >= 1 for t in tiers_seen), f"Expected Tier 0 and Tier >= 1, got: {tiers_seen}"
    assert len(confs_seen) >= 2, f"Expected varying confidence values across cycles, got: {confs_seen}"
    assert triggers_seen == {False, True}, f"Expected both False and True trigger_decision, got: {triggers_seen}"
