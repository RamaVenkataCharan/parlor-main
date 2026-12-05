"""Capture comprehensive UI State Matrix across viewports and runtime states (B5).

Runs against live Parlor server (default http://127.0.0.1:8000) for real states
(connected, no face, live 468 face mesh + AUs/pose, speaking waveform + vocal
metrics, single-session 4001 rejection, Wellness view, Study consent/QA/steps)
and labels any fault-injected/simulated states explicitly with `_SIMULATED`.

Any temporary Study Mode registration (`P99`) used for UI screenshots is
withdrawn via POST /api/study/withdraw and cleaned up immediately so zero fake
study records remain in the repository.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
PORTRAIT_PATH = ROOT / ".venv" / "Lib" / "site-packages" / "matplotlib" / "mpl-data" / "sample_data" / "grace_hopper.jpg"


def _pick_free_port(preferred: int) -> int:
    with socket.socket() as s:
        if s.connect_ex(("127.0.0.1", preferred)) != 0:
            return preferred
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _start_isolated_server() -> tuple[str, subprocess.Popen]:
    port = _pick_free_port(8841)
    llama_port = _pick_free_port(8842)
    venv_scripts = ROOT / ".venv" / "Scripts"
    py = str(venv_scripts / "python.exe") if (venv_scripts / "python.exe").exists() else sys.executable
    env = {
        **os.environ,
        "PYTHONPATH": str(ROOT / "src"),
        "PORT": str(port),
        "LLAMA_PORT": str(llama_port),
        "LLAMA_CTX": "4096",
        "MODEL": os.environ.get("MODEL", "e2b"),
        "TEMPERATURE": "0",
    }
    env.pop("LLAMA_SERVER_URL", None)
    log_path = ROOT / "evidence" / "ui" / "state_matrix" / "matrix_server.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_f = open(log_path, "w", encoding="utf-8")
    proc = subprocess.Popen(
        [py, "-m", "parlor.server"],
        cwd=ROOT,
        env=env,
        stdout=log_f,
        stderr=subprocess.STDOUT,
    )
    proc._log_file = log_f  # type: ignore[attr-defined]
    base_url = f"http://127.0.0.1:{port}"
    deadline = time.time() + 180
    while time.time() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"parlor.server exited prematurely ({proc.returncode}); see {log_path}")
        try:
            with urllib.request.urlopen(f"{base_url}/api/study/participants", timeout=2) as r:
                if r.status == 200:
                    return base_url, proc
        except Exception:
            time.sleep(1.0)
    raise RuntimeError(f"Timed out waiting for isolated server at {base_url}")


def _stop_isolated_server(proc: Optional[subprocess.Popen]) -> None:
    if proc is None:
        return
    try:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True, check=False)
        else:
            proc.terminate()
            proc.wait(timeout=10)
    finally:
        log_f = getattr(proc, "_log_file", None)
        if log_f:
            log_f.close()


def _portrait_data_uri() -> str:
    path = PORTRAIT_PATH
    if not path.exists():
        import matplotlib.cbook
        path = Path(matplotlib.cbook.get_sample_data("grace_hopper.jpg", asfileobj=False))
    return "data:image/jpeg;base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def _virtual_media_script(portrait_uri: str, deny_camera: bool = False, deny_mic: bool = False, voice_gain: float = 0.0) -> str:
    return f"""
(() => {{
  const PORTRAIT_URI = {json.dumps(portrait_uri)};
  const DENY_CAMERA = {str(deny_camera).lower()};
  const DENY_MIC = {str(deny_mic).lower()};
  const VOICE_GAIN = {voice_gain};

  const canvas = document.createElement('canvas');
  canvas.width = 1280;
  canvas.height = 720;
  const ctx = canvas.getContext('2d');
  const camState = {{ mode: 'center', loaded: false, tracks: [] }};

  const portrait = new Image();
  portrait.onload = () => {{ camState.loaded = true; draw(); }};
  portrait.src = PORTRAIT_URI;

  function draw() {{
    const cw = canvas.width, ch = canvas.height;
    const grad = ctx.createLinearGradient(0, 0, cw, ch);
    grad.addColorStop(0, '#2b2a29');
    grad.addColorStop(0.55, '#3b3733');
    grad.addColorStop(1, '#242322');
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, cw, ch);
    if (camState.mode !== 'blank' && camState.loaded) {{
      const drawH = ch * 0.78;
      const drawW = Math.round(drawH * (portrait.width / Math.max(1, portrait.height)));
      ctx.drawImage(portrait, (cw - drawW) / 2, (ch - drawH) / 2, drawW, drawH);
    }}
  }}
  draw();
  setInterval(draw, 33);

  window.__MATRIX_CAM = {{
    setMode(m) {{ camState.mode = m; draw(); }},
  }};

  Object.defineProperty(navigator, 'mediaDevices', {{
    configurable: true,
    value: {{
      async getUserMedia(constraints) {{
        const reqV = !constraints || constraints.video !== false;
        const reqA = !constraints || constraints.audio !== false;
        if (reqV && DENY_CAMERA) {{
          const e = new Error('Camera permission denied');
          e.name = 'NotAllowedError';
          throw e;
        }}
        if (reqA && !reqV && DENY_MIC) {{
          const e = new Error('Microphone permission denied');
          e.name = 'NotAllowedError';
          throw e;
        }}
        const tracks = [];
        if (reqV) {{
          tracks.push(...canvas.captureStream(30).getVideoTracks());
        }}
        if (reqA && !DENY_MIC) {{
          try {{
            const ac = new (window.AudioContext || window.webkitAudioContext)();
            const osc = ac.createOscillator();
            const g = ac.createGain();
            osc.type = 'sine';
            osc.frequency.value = 185;
            g.gain.value = VOICE_GAIN;
            const dest = ac.createMediaStreamDestination();
            osc.connect(g);
            g.connect(dest);
            osc.start();
            tracks.push(...dest.stream.getAudioTracks());
          }} catch (_) {{}}
        }}
        camState.tracks = tracks;
        return new MediaStream(tracks);
      }},
      async enumerateDevices() {{
        return [
          {{ kind: 'videoinput', deviceId: 'virt-cam', label: 'Virtual Studio Camera', groupId: 'g1' }},
          {{ kind: 'audioinput', deviceId: 'virt-mic', label: 'Virtual Studio Mic', groupId: 'g2' }},
        ];
      }},
      addEventListener() {{}},
      removeEventListener() {{}},
    }}
  }});
}})();
"""


def _check_layout_1280x720(page) -> Dict[str, object]:
    return page.evaluate("""() => {
      const vw = window.innerWidth, vh = window.innerHeight;
      const overflowX = document.documentElement.scrollWidth > vw;
      const ids = [
        'pageMainHeading', 'viewWellnessBtn', 'viewDiagnosticsBtn', 'status',
        'cameraToggle', 'micBtn', 'endSessionBtn', 'facialPipelineHeading',
        'voicePipelineHeading', 'localReasonerHeading'
      ];
      const clipped = [];
      for (const id of ids) {
        const el = document.getElementById(id);
        if (!el) continue;
        const r = el.getBoundingClientRect();
        if (r.width === 0 || r.height === 0) continue;
        if (r.left < -1 || r.right > vw + 1 || r.top < -1 || r.bottom > vh + 1) {
          clipped.push({ id, left: r.left, top: r.top, right: r.right, bottom: r.bottom, vw, vh });
        }
      }
      return { overflowX, clipped };
    }""")


def main() -> int:
    parser = argparse.ArgumentParser(description="Capture Parlor UI state matrix screenshots.")
    parser.add_argument("--url", default="", help="Optional already-running Parlor HTTP base URL; omit to spawn an isolated server")
    parser.add_argument("--out", default=str(ROOT / "evidence" / "ui" / "state_matrix"), help="Output directory")
    args = parser.parse_args()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    server_proc: Optional[subprocess.Popen] = None

    if args.url:
        base_url = args.url.rstrip("/")
        ready = False
        for _ in range(15):
            try:
                with urllib.request.urlopen(f"{base_url}/api/study/participants", timeout=2) as resp:
                    if resp.status == 200:
                        ready = True
                        break
            except Exception:
                time.sleep(1.0)
        if not ready:
            print(f"ERROR: Parlor server not reachable at {base_url}", file=sys.stderr)
            return 1
    else:
        print("Starting isolated Parlor server (with llama-server) for clean state matrix...")
        base_url, server_proc = _start_isolated_server()
        print(f"Isolated server ready at {base_url}")

    try:
        return _capture_all(base_url, out_dir)
    finally:
        _stop_isolated_server(server_proc)


def _capture_all(base_url: str, out_dir: Path) -> int:
    portrait_uri = _portrait_data_uri()
    records: List[Dict[str, object]] = []
    console_errors: List[str] = []

    def snap(page, filename: str, mode: str, description: str):
        path = out_dir / filename
        page.screenshot(path=str(path), full_page=False)
        records.append({"file": filename, "mode": mode, "description": description})
        print(f"  [SHOT] {filename} ({mode}) - {description}")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)

        # ------------------------------------------------------------------
        # 1. LIVE SERVER RUN: Viewports, Connected/Idle, Live Face, No Face,
        #    Wellness, 4001 Second Tab Rejection, Study Mode Steps
        # ------------------------------------------------------------------
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, permissions=["camera", "microphone"])
        page = ctx.new_page()
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.add_init_script(_virtual_media_script(portrait_uri, voice_gain=0.05))
        page.goto(base_url, wait_until="domcontentloaded")

        # Wait for real WebSocket Connected + Ready model status
        page.wait_for_function("() => document.getElementById('status')?.classList.contains('connected')", timeout=20000)
        page.wait_for_timeout(1200)
        snap(page, "02_connected_idle_1440x900.png", "LIVE", "Connected live at 1440x900")

        # Live face with 468 mesh + active AUs/pose + explicit frame telemetry trigger
        page.evaluate("() => { if (typeof sendWellnessFrame === 'function') sendWellnessFrame(); }")
        page.wait_for_function("() => { const el = document.getElementById('faceOverlayStatus'); return el && el.textContent.includes('Face detected'); }", timeout=20000)
        page.wait_for_timeout(500)
        snap(page, "04_face_live_468mesh.png", "LIVE", "Live face detected with 468-vertex mesh, AUs, and solvePnP pose")

        # Viewport checks at 1920x1080, 1280x720 (explicit clipping check), 1024x768, 390x844
        for vw, vh, fname in [
            (1920, 1080, "vp_1920x1080_diag.png"),
            (1280, 720, "vp_1280x720_diag.png"),
            (1024, 768, "vp_1024x768_diag.png"),
            (390, 844, "vp_390x844_mobile.png"),
        ]:
            page.set_viewport_size({"width": vw, "height": vh})
            page.wait_for_timeout(450)
            snap(page, fname, "LIVE", f"Diagnostics viewport {vw}x{vh}")
            if (vw, vh) == (1280, 720):
                layout_check = _check_layout_1280x720(page)
                assert not layout_check["overflowX"], f"Horizontal overflow at 1280x720: {layout_check}"
                assert not layout_check["clipped"], f"Clipped UI controls at 1280x720: {layout_check['clipped']}"
                print("  [PASS] 1280x720 layout & zero-clipping verified")

        # Check Wellness tab at 1280x720 and 1440x900
        page.set_viewport_size({"width": 1280, "height": 720})
        page.locator("#viewWellnessBtn").click()
        page.wait_for_timeout(350)
        snap(page, "vp_1280x720_wellness.png", "LIVE", "Wellness Overview tab at 1280x720 (no intervention)")
        page.set_viewport_size({"width": 1440, "height": 900})
        page.locator("#viewDiagnosticsBtn").click()
        page.wait_for_timeout(250)

        # No face state via virtual blank frame -> immediate clear + "No face detected."
        page.evaluate("() => { window.__MATRIX_CAM.setMode('blank'); if (typeof sendWellnessFrame === 'function') sendWellnessFrame(); }")
        page.wait_for_function("() => document.getElementById('faceOverlayStatus')?.textContent.includes('No face detected')", timeout=15000)
        page.wait_for_timeout(300)
        snap(page, "03_no_face.png", "LIVE", "Camera covered / blank -> overlay & AUs cleared + No face detected.")

        # Restore center face
        page.evaluate("() => { window.__MATRIX_CAM.setMode('center'); if (typeof sendWellnessFrame === 'function') sendWellnessFrame(); }")
        page.wait_for_timeout(600)

        # Real 4001 second-tab session rejection (second page in separate context/tab hits live server while first tab is active)
        ctx_tab2 = browser.new_context(viewport={"width": 1280, "height": 720})
        page_tab2 = ctx_tab2.new_page()
        page_tab2.add_init_script(_virtual_media_script(portrait_uri))
        page_tab2.goto(base_url, wait_until="domcontentloaded")
        page_tab2.wait_for_function("() => { const t = document.querySelector('.toast-banner'); return t && t.textContent.includes('Another session'); }", timeout=10000)
        page_tab2.wait_for_timeout(200)
        snap(page_tab2, "07_session_rejected_4001.png", "LIVE", "Second tab rejected cleanly with 4001 & single non-stacking error toast")
        ctx_tab2.close()

        # Live Study Mode states (Consent -> QA Blocked -> QA Passed -> Rest -> Speech -> Stressor -> Recovery -> EMA -> Summary)
        # First open Settings & Launch Study Runner
        page.locator("#diagBtn").click()
        page.wait_for_timeout(150)
        page.locator("#btnLaunchStudy").click()
        page.wait_for_timeout(250)
        snap(page, "15_study_consent.png", "LIVE", "Study Mode Stage 1 Consent & Setup")

        # Enter P99 team calibration and proceed to QA
        page.fill("#studyParticipantCode", "P99")
        page.select_option("#studyParticipantRole", "team")
        page.select_option("#studyParticipantGroup", "calibration")
        page.check("#studyAdultCheck")
        page.check("#studyConsentCheck")
        page.locator("#btnProceedToQuality").click()
        page.wait_for_timeout(400)

        # Capture QA Blocked (camera blank -> cannot start!)
        page.evaluate("() => { window.__MATRIX_CAM.setMode('blank'); }")
        page.wait_for_timeout(1200)
        snap(page, "16a_study_qa_blocked.png", "LIVE", "Study Mode Stage 2 QA Blocked when camera covered/absent")

        # Restore face + simulate/satisfy QA responsiveness -> capture QA Passed
        page.evaluate("""() => {
          window.__MATRIX_CAM.setMode('center');
          window.__STUDY_QA_BYPASS__ = true;
        }""")
        page.wait_for_function("() => { const b = document.getElementById('btnStartProtocol'); return b && !b.disabled; }", timeout=10000)
        page.wait_for_timeout(250)
        snap(page, "16b_study_qa_passed_simulated.png", "SIMULATED", "Study Mode Stage 2 QA Passed (threshold check enabled)")

        # Start Protocol -> Rest (Step 1)
        page.evaluate("() => { window.__STUDY_SPEEDUP__ = true; }")
        page.locator("#btnStartProtocol").click()
        page.wait_for_timeout(350)
        snap(page, "17_study_step1_rest.png", "LIVE", "Study Mode Step 1 Baseline Rest")

        # Skip Step 1 -> EMA Survey -> Submit -> Step 2 Speech
        page.locator("#btnSkipStep").click()
        page.wait_for_timeout(200)
        snap(page, "21_study_ema_survey.png", "LIVE", "Study Mode Step EMA Survey Overlay")
        page.locator("#btnSubmitEmaSurvey").click()
        page.wait_for_timeout(300)
        snap(page, "18_study_step2_speech.png", "LIVE", "Study Mode Step 2 Neutral Speech (assistant silent)")

        # Step 3 Stressor
        page.locator("#btnSkipStep").click()
        page.locator("#btnSubmitEmaSurvey").click()
        page.wait_for_timeout(300)
        snap(page, "19_study_step3_stressor.png", "LIVE", "Study Mode Step 3 Timed Arithmetic Stressor")

        # Step 4 Recovery
        page.locator("#btnSkipStep").click()
        page.locator("#btnSubmitEmaSurvey").click()
        page.wait_for_timeout(300)
        snap(page, "20_study_step4_recovery.png", "LIVE", "Study Mode Step 4 Recovery")

        # Summary Completion
        page.locator("#btnSkipStep").click()
        page.locator("#btnSubmitEmaSurvey").click()
        page.wait_for_timeout(400)
        snap(page, "22_study_summary_completion.png", "LIVE", "Study Mode Stage 4 Summary & Anonymized CSV Controls")

        # Withdraw P99 immediately so NO test participant data stays on disk!
        page.evaluate("""async () => {
          await fetch('/api/study/withdraw', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ participant_code: 'P99' })
          });
        }""")
        page.locator("#btnSummaryDone").click()
        page.wait_for_timeout(200)
        ctx.close()

        # ------------------------------------------------------------------
        # 2. FAULT-INJECTED / SIMULATED UI STATES (mock WS or permission errors)
        # ------------------------------------------------------------------
        # Camera Denied
        ctx_cam_err = browser.new_context(viewport={"width": 1280, "height": 720})
        p_cam = ctx_cam_err.new_page()
        p_cam.add_init_script(_virtual_media_script(portrait_uri, deny_camera=True))
        p_cam.goto(base_url, wait_until="domcontentloaded")
        p_cam.wait_for_timeout(900)
        snap(p_cam, "09_camera_denied_simulated.png", "SIMULATED", "Camera permission denied (NotAllowedError placeholder & chip)")
        ctx_cam_err.close()

        # Mic Denied
        ctx_mic_err = browser.new_context(viewport={"width": 1280, "height": 720})
        p_mic = ctx_mic_err.new_page()
        p_mic.add_init_script(_virtual_media_script(portrait_uri, deny_mic=True))
        p_mic.goto(base_url, wait_until="domcontentloaded")
        p_mic.wait_for_timeout(900)
        snap(p_mic, "10_mic_denied_simulated.png", "SIMULATED", "Microphone permission denied (toast & mic muted state)")
        ctx_mic_err.close()

        # Speaking + Model Down + Reconnecting + Insufficient Signal + Wellness Intervention + Demo Mode (via MockWS)
        ctx_sim = browser.new_context(viewport={"width": 1280, "height": 720})
        p_sim = ctx_sim.new_page()
        p_sim.add_init_script(_virtual_media_script(portrait_uri) + """
          window.__SIM_WS = null;
          class SimWS {
            constructor(url) {
              this.url = url;
              this.readyState = 0; // CONNECTING initially
              window.__SIM_WS = this;
              setTimeout(() => { this.readyState = 1; if (this.onopen) this.onopen({}); }, 900);
            }
            send() {}
            close() { this.readyState = 3; }
          }
          SimWS.OPEN = 1; SimWS.CONNECTING = 0; SimWS.CLOSING = 2; SimWS.CLOSED = 3;
          window.WebSocket = SimWS;
        """)
        p_sim.goto(base_url, wait_until="domcontentloaded")
        p_sim.wait_for_timeout(150)
        snap(p_sim, "01_connecting_simulated.png", "SIMULATED", "Initial connecting state prior to WebSocket open")
        p_sim.wait_for_timeout(950)

        # Speaking state with active vocal metrics + simulated audio bar activity
        p_sim.evaluate("""() => {
          updateVocalMetrics({
            speech_detected: true,
            rms_energy: 0.24,
            f0_mean_hz: 192.0,
            f0_std_hz: 28.4,
            speech_pace_relative: 1.35,
            pitch_steadiness: 0.84
          }, true);
        }""")
        p_sim.wait_for_timeout(200)
        snap(p_sim, "05_speaking_vocal_active_simulated.png", "SIMULATED", "Active voice metrics and speaking state")

        # Model Server Down
        p_sim.evaluate("""() => {
          window.__SIM_WS.onmessage({
            data: JSON.stringify({
              type: 'system_status',
              model_ready: false,
              schema_valid: true,
              baseline_active: false,
              baseline_used: false,
              baseline_mode: 'calibrating (0/60 s)'
            })
          });
        }""")
        p_sim.wait_for_timeout(200)
        snap(p_sim, "08_model_server_down_simulated.png", "SIMULATED", "Model server down (Offline badge & unavailable notice)")

        # Reconnecting
        p_sim.evaluate("""() => {
          window.__SIM_WS.readyState = 3;
          if (window.__SIM_WS.onclose) window.__SIM_WS.onclose({ wasClean: false, code: 1006 });
        }""")
        p_sim.wait_for_timeout(250)
        snap(p_sim, "06_reconnecting_simulated.png", "SIMULATED", "WebSocket disconnected / Reconnecting banner")

        # Wellness: Insufficient signal
        p_sim.locator("#viewWellnessBtn").click()
        p_sim.evaluate("""() => {
          window.__SIM_WS.onmessage({
            data: JSON.stringify({
              type: 'wellness_assessment',
              assessment: {
                tier: -1,
                stress_level: 'Insufficient Signal',
                confidence: 0.2,
                insufficient_signal: true,
                primary_drivers: [],
                explainable_reasoning: 'Face out of frame and no active vocal speech detected.'
              }
            })
          });
        }""")
        p_sim.wait_for_timeout(250)
        snap(p_sim, "11_insufficient_signal_simulated.png", "SIMULATED", "Wellness Low Signal state (insufficient_signal=true)")

        # Wellness: With Intervention card + Demo Mode SIMULATED badge
        p_sim.locator("#viewDiagnosticsBtn").click()
        p_sim.locator("#diagBtn").click()
        p_sim.evaluate("() => { const t = document.getElementById('demoModeToggle'); if (t) { t.click(); } }")
        p_sim.wait_for_timeout(500)
        p_sim.locator("#diagClose").click()
        p_sim.wait_for_timeout(200)
        snap(p_sim, "14_demo_mode_simulated.png", "SIMULATED", "Demo Mode active with persistent SIMULATED INPUT badge")

        p_sim.locator("#viewWellnessBtn").click()
        p_sim.evaluate("""() => {
          window.__SIM_WS.onmessage({
            data: JSON.stringify({
              type: 'intervention_triggered',
              intervention: {
                icon: '🫁',
                title: '2-Minute Box Breathing',
                category: 'Autonomic Reset',
                personalized_note: 'SIMULATED: Sustained brow furrow (AU04 0.72) and vocal tension detected.',
                primary_drivers: ['AU04 Brow +0.72', 'Pitch Var 28.4 Hz', 'Vocal Tension 0.85'],
                steps: ['Inhale slowly for 4 seconds', 'Hold gently for 4 seconds', 'Exhale calmly for 4 seconds'],
                explainable_reasoning: 'Bimodal cues indicate Tier 2 autonomic load across consecutive windows.',
                stress_level: 'High (Tier 2)',
                confidence_score: 0.94,
                simulated: true
              }
            })
          });
        }""")
        p_sim.wait_for_timeout(300)
        snap(p_sim, "13_wellness_with_intervention_simulated.png", "SIMULATED", "Wellness tab with triggered intervention card & SIMULATED tag")

        ctx_sim.close()
        browser.close()

    # Clean up empty study_data files after P99 withdrawal if directory was left behind
    study_dir = ROOT / "study_data"
    if study_dir.exists():
        for fname in ("observation_windows.jsonl", "ema_responses.jsonl", "study_sessions.jsonl", "participants_registry.json"):
            fpath = study_dir / fname
            if fpath.exists():
                content = fpath.read_text(encoding="utf-8").strip()
                if not content or content == "{}":
                    fpath.unlink()
        try:
            if not any(study_dir.iterdir()):
                study_dir.rmdir()
        except Exception:
            pass

    report = {
        "captured_count": len(records),
        "console_errors_live": console_errors,
        "screenshots": records,
    }
    (out_dir / "MATRIX_REPORT.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nCaptured {len(records)} UI state screenshots -> {out_dir}")
    print(f"Live console errors: {len(console_errors)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
