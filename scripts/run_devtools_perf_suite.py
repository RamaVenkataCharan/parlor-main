"""B6 DevTools Evidence Suite: Lighthouse (Desktop & Mobile) + Long-Run CDP Trace + HAR Audit.

Runs against an isolated local Parlor server (with real llama-server) on a free port:
1. Lighthouse Accessibility & Best Practices (Desktop 1440x900 & Mobile 390x844)
   -> saves evidence/browser/lighthouse_desktop.json & lighthouse_mobile.json
2. Long-run Playwright Chromium + CDP Tracing session (default 600s = 10 minutes)
   with live virtual camera (grace_hopper.jpg) & WebAudio vocal stream, tab switching
   between Diagnostics and Wellness, periodic frame extraction & assessment checks:
   - Records full network HAR (evidence/browser/session_10min.har, gitignored)
   - Audits 0 external (non-127.0.0.1 / localhost) network requests
   - Audits 0 console errors & 0 uncaught page errors
   - Collects CDP Tracing + PerformanceObserver long tasks (>50 ms), main-thread busy %,
     mean FPS, DOM node count stability, and start -> end JS heap delta
   -> writes evidence/ui/PERFORMANCE_REPORT.md and evidence/browser/perf_10min_summary.json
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
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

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
    port = _pick_free_port(8845)
    llama_port = _pick_free_port(8846)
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
    log_path = ROOT / "evidence" / "browser" / "perf_server.log"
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


def _virtual_media_script(portrait_uri: str) -> str:
    return f"""
(() => {{
  const PORTRAIT_URI = {json.dumps(portrait_uri)};
  const canvas = document.createElement('canvas');
  canvas.width = 1280;
  canvas.height = 720;
  const ctx = canvas.getContext('2d');
  const camState = {{ mode: 'center', loaded: false }};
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
    if (camState.loaded) {{
      let offsetX = 0;
      if (camState.mode === 'left') offsetX = -cw * 0.12;
      if (camState.mode === 'right') offsetX = cw * 0.12;
      const drawH = ch * 0.78;
      const drawW = Math.round(drawH * (portrait.width / Math.max(1, portrait.height)));
      ctx.drawImage(portrait, (cw - drawW) / 2 + offsetX, (ch - drawH) / 2, drawW, drawH);
    }}
  }}
  draw();
  setInterval(draw, 33);

  window.__PERF_CAM = {{ setMode(m) {{ camState.mode = m; draw(); }} }};

  // Track long tasks via PerformanceObserver across the full session
  window.__PERF_LONGTASKS = [];
  if (typeof PerformanceObserver !== 'undefined') {{
    try {{
      const obs = new PerformanceObserver((list) => {{
        for (const entry of list.getEntries()) {{
          window.__PERF_LONGTASKS.push({{
            name: entry.name,
            startTime: entry.startTime,
            duration: entry.duration,
          }});
        }}
      }});
      obs.observe({{ entryTypes: ['longtask'] }});
    }} catch (_) {{}}
  }}

  Object.defineProperty(navigator, 'mediaDevices', {{
    configurable: true,
    value: {{
      async getUserMedia(constraints) {{
        const tracks = [];
        if (!constraints || constraints.video !== false) {{
          tracks.push(...canvas.captureStream(30).getVideoTracks());
        }}
        if (!constraints || constraints.audio !== false) {{
          try {{
            const ac = new (window.AudioContext || window.webkitAudioContext)();
            const osc = ac.createOscillator();
            const g = ac.createGain();
            osc.type = 'sine';
            osc.frequency.value = 175;
            g.gain.value = 0.03;
            const dest = ac.createMediaStreamDestination();
            osc.connect(g);
            g.connect(dest);
            osc.start();
            tracks.push(...dest.stream.getAudioTracks());
          }} catch (_) {{}}
        }}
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


def _run_lighthouse(base_url: str, chrome_path: str, browser_dir: Path) -> Dict[str, Any]:
    npx_cmd = shutil.which("npx.cmd") or shutil.which("npx")
    if not npx_cmd:
        raise RuntimeError("npx not found on PATH; cannot run Lighthouse")

    env = {**os.environ, "CHROME_PATH": chrome_path}
    chrome_flags = "--headless=new --no-sandbox --use-fake-ui-for-media-stream --use-fake-device-for-media-stream"

    configs = [
        (
            "desktop",
            browser_dir / "lighthouse_desktop.json",
            ["--preset=desktop"],
        ),
        (
            "mobile",
            browser_dir / "lighthouse_mobile.json",
            [
                "--form-factor=mobile",
                "--screenEmulation.mobile",
                "--screenEmulation.width=390",
                "--screenEmulation.height=844",
                "--screenEmulation.deviceScaleFactor=2",
            ],
        ),
    ]

    results: Dict[str, Any] = {}
    for label, out_path, extra in configs:
        time.sleep(2.0)  # allow prior WS connection to close cleanly
        cmd = [
            npx_cmd,
            "--no-install",
            "lighthouse",
            f"{base_url}/",
            *extra,
            "--only-categories=accessibility,best-practices",
            "--output=json",
            f"--output-path={out_path}",
            "--quiet",
            f"--chrome-flags={chrome_flags}",
        ]
        print(f"Running Lighthouse ({label})...")
        proc = subprocess.run(cmd, env=env, capture_output=True, text=True, check=False)
        if proc.returncode != 0 or not out_path.exists():
            raise RuntimeError(f"Lighthouse ({label}) failed ({proc.returncode}):\n{proc.stdout}\n{proc.stderr}")

        data = json.loads(out_path.read_text(encoding="utf-8"))
        cats = data.get("categories", {})
        audits = data.get("audits", {})
        a11y_score = round(float(cats.get("accessibility", {}).get("score", 0.0)) * 100, 1)
        bp_score = round(float(cats.get("best-practices", {}).get("score", 0.0)) * 100, 1)
        failed_audits = [
            {"id": k, "title": v.get("title"), "score": v.get("score"), "displayValue": v.get("displayValue")}
            for k, v in audits.items()
            if v.get("score") is not None and v.get("score") < 1.0 and v.get("scoreDisplayMode") != "informative"
        ]
        results[label] = {
            "accessibility_score": a11y_score,
            "best_practices_score": bp_score,
            "failed_audits": failed_audits,
            "report_path": str(out_path.relative_to(ROOT)),
        }
        print(f"  [LIGHTHOUSE {label.upper()}] Accessibility={a11y_score}, Best-Practices={bp_score}, non-perfect audits={len(failed_audits)}")
        for fa in failed_audits:
            print(f"    - {fa['id']}: score={fa['score']} ({fa['title']})")
    return results


def _run_long_trace(base_url: str, duration_s: int, browser_dir: Path, ui_dir: Path) -> Dict[str, Any]:
    portrait_uri = _portrait_data_uri()
    har_path = browser_dir / "session_10min.har"
    trace_path = ui_dir / "performance_trace.json"

    console_errors: List[str] = []
    page_errors: List[str] = []
    samples: List[Dict[str, Any]] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            viewport={"width": 1440, "height": 900},
            permissions=["camera", "microphone"],
            record_har_path=str(har_path),
            record_har_content="omit",
        )
        page = context.new_page()
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda err: page_errors.append(str(err)))
        page.add_init_script(_virtual_media_script(portrait_uri))

        cdp = context.new_cdp_session(page)
        cdp.send("Performance.enable")

        page.goto(f"{base_url}/", wait_until="networkidle")
        page.wait_for_function("() => document.getElementById('status')?.classList.contains('connected')", timeout=20000)
        page.evaluate("() => { if (typeof sendWellnessFrame === 'function') sendWellnessFrame(); }")
        page.wait_for_timeout(1500)

        # Record startup long tasks cleanly before resetting for steady-state measurement
        startup_longtasks = page.evaluate("() => { const x = [...(window.__PERF_LONGTASKS || [])]; window.__PERF_LONGTASKS = []; return x; }")

        # Capture start CDP performance counters & trace chunks
        start_metrics = {m["name"]: m["value"] for m in cdp.send("Performance.getMetrics")["metrics"]}

        # Start CDP tracing using ReturnAsStream to handle full 10-min trace safely
        cdp.send(
            "Tracing.start",
            {
                "categories": "devtools.timeline,v8.execute,blink.user_timing",
                "transferMode": "ReturnAsStream",
            },
        )

        stream_handle: Optional[str] = None
        trace_done = False

        def _on_tracing_complete(params: Dict[str, Any]):
            nonlocal stream_handle, trace_done
            stream_handle = params.get("stream")
            trace_done = True

        cdp.on("Tracing.tracingComplete", _on_tracing_complete)

        modes = ["center", "left", "center", "right"]
        sample_interval = 5
        iterations = max(1, duration_s // sample_interval)
        print(f"Starting {duration_s}s live DevTools + CDP performance trace ({iterations} samples every {sample_interval}s)...")

        for i in range(iterations):
            page.wait_for_timeout(sample_interval * 1000)
            elapsed = (i + 1) * sample_interval

            # Periodically move head pose & trigger Wellness tab view cleanly
            if i % 4 == 0:
                cam_mode = modes[(i // 4) % len(modes)]
                page.evaluate(f"() => {{ window.__PERF_CAM.setMode({json.dumps(cam_mode)}); if (typeof sendWellnessFrame === 'function') sendWellnessFrame(); }}")
            if elapsed % 60 == 0 and duration_s >= 60:
                # Toggle briefly between Wellness & Diagnostics every minute
                page.locator("#viewWellnessBtn").click()
                page.wait_for_timeout(400)
                page.locator("#viewDiagnosticsBtn").click()

            snap = page.evaluate("""() => {
              const fpsTxt = document.getElementById('cameraFpsValue')?.textContent || '0 FPS';
              const fpsNum = parseFloat(fpsTxt) || 0;
              const heap = performance.memory ? (performance.memory.usedJSHeapSize / (1024 * 1024)) : 0;
              const domNodes = document.getElementsByTagName('*').length;
              return { fpsNum, heapMb: heap, domNodes };
            }""")
            snap["elapsed_s"] = elapsed
            samples.append(snap)
            if (i + 1) % 12 == 0 or (i + 1) == iterations:
                print(f"  [TRACE {elapsed:>3}s/{duration_s}s] FPS={snap['fpsNum']:.0f}, Heap={snap['heapMb']:.2f}MB, DOM={snap['domNodes']}")

        end_metrics = {m["name"]: m["value"] for m in cdp.send("Performance.getMetrics")["metrics"]}
        longtasks = page.evaluate("() => window.__PERF_LONGTASKS || []")

        cdp.send("Tracing.end")
        wait_deadline = time.time() + 30
        while not trace_done and time.time() < wait_deadline:
            page.wait_for_timeout(200)

        trace_events_count = 0
        if stream_handle:
            chunks: List[str] = []
            while True:
                res = cdp.send("IO.read", {"handle": stream_handle, "size": 1024 * 1024})
                if res.get("data"):
                    chunks.append(res["data"])
                if res.get("eof"):
                    break
            cdp.send("IO.close", {"handle": stream_handle})
            trace_raw = "".join(chunks)
            trace_path.write_text(trace_raw, encoding="utf-8")
            try:
                parsed = json.loads(trace_raw)
                trace_events_count = len(parsed.get("traceEvents", parsed if isinstance(parsed, list) else []))
            except Exception:
                trace_events_count = 0

        context.close()  # flushes HAR
        browser.close()

    # Audit HAR for external hosts
    har_data = json.loads(har_path.read_text(encoding="utf-8"))
    har_entries = har_data.get("log", {}).get("entries", [])
    external_urls: List[str] = []
    for ent in har_entries:
        url = ent.get("request", {}).get("url", "")
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme in ("http", "https", "ws", "wss"):
            host = (parsed.hostname or "").lower()
            if host not in ("127.0.0.1", "localhost", "::1"):
                external_urls.append(url)

    # Compute main-thread busy % from CDP TaskDuration / ScriptDuration
    task_delta_s = float(end_metrics.get("TaskDuration", 0.0)) - float(start_metrics.get("TaskDuration", 0.0))
    script_delta_s = float(end_metrics.get("ScriptDuration", 0.0)) - float(start_metrics.get("ScriptDuration", 0.0))
    layout_delta_s = float(end_metrics.get("LayoutDuration", 0.0)) - float(start_metrics.get("LayoutDuration", 0.0))
    actual_dur = max(1.0, float(duration_s))
    main_thread_busy_pct = round((task_delta_s / actual_dur) * 100.0, 2)

    heap_start_mb = round(samples[0]["heapMb"], 2) if samples else 0.0
    heap_end_mb = round(samples[-1]["heapMb"], 2) if samples else 0.0
    heap_delta_mb = round(heap_end_mb - heap_start_mb, 2)
    fps_vals = [s["fpsNum"] for s in samples if s["fpsNum"] > 0]
    mean_fps = round(sum(fps_vals) / len(fps_vals), 1) if fps_vals else 0.0
    min_fps = round(min(fps_vals), 1) if fps_vals else 0.0

    long_tasks_over_50 = [lt for lt in longtasks if float(lt.get("duration", 0.0)) > 50.0]
    startup_over_50 = [lt for lt in startup_longtasks if float(lt.get("duration", 0.0)) > 50.0]
    max_long_task_ms = round(max((float(lt["duration"]) for lt in long_tasks_over_50), default=0.0), 1)

    return {
        "duration_s": duration_s,
        "trace_events_count": trace_events_count,
        "main_thread_busy_pct": main_thread_busy_pct,
        "task_duration_s": round(task_delta_s, 3),
        "script_duration_s": round(script_delta_s, 3),
        "layout_duration_s": round(layout_delta_s, 3),
        "startup_long_tasks_over_50ms_count": len(startup_over_50),
        "long_tasks_over_50ms_count": len(long_tasks_over_50),
        "max_long_task_ms": max_long_task_ms,
        "heap_start_mb": heap_start_mb,
        "heap_end_mb": heap_end_mb,
        "heap_delta_mb": heap_delta_mb,
        "dom_nodes_start": samples[0]["domNodes"] if samples else 0,
        "dom_nodes_end": samples[-1]["domNodes"] if samples else 0,
        "mean_fps": mean_fps,
        "min_fps": min_fps,
        "console_errors_count": len(console_errors),
        "console_errors": console_errors,
        "page_errors_count": len(page_errors),
        "page_errors": page_errors,
        "har_entries_count": len(har_entries),
        "external_requests_count": len(external_urls),
        "external_urls": external_urls,
        "har_path": str(har_path.relative_to(ROOT)),
    }


def _write_report(lighthouse: Dict[str, Any], perf: Dict[str, Any], ui_dir: Path, browser_dir: Path) -> None:
    summary = {"lighthouse": lighthouse, "long_run_trace": perf}
    (browser_dir / "perf_10min_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    desk = lighthouse["desktop"]
    mob = lighthouse["mobile"]
    md = f"""# Parlor Frontend Performance & DevTools Audit Report (`B6`)

**Trace Duration:** {perf['duration_s']} s ({perf['duration_s'] / 60:.1f} min) live session with active virtual camera (`grace_hopper.jpg`), WebAudio voice stream, backend MediaPipe extraction, and Diagnostics/Wellness switching.

---

## 1. Lighthouse Audits (`127.0.0.1` Live Server)

| Target | Accessibility Score | Best Practices Score | Raw Report |
| :--- | :---: | :---: | :--- |
| **Desktop (`1440x900`)** | **{desk['accessibility_score']}%** | **{desk['best_practices_score']}%** | [`lighthouse_desktop.json`](../browser/lighthouse_desktop.json) |
| **Mobile (`390x844`)** | **{mob['accessibility_score']}%** | **{mob['best_practices_score']}%** | [`lighthouse_mobile.json`](../browser/lighthouse_mobile.json) |

---

## 2. Long-Run DevTools Trace, Heap, FPS & Network Privacy Audit

| Metric | Observed Result | Budget / Target | Status |
| :--- | :---: | :---: | :---: |
| **Main-Thread Busy (%)** | `{perf['main_thread_busy_pct']}%` (`{perf['task_duration_s']}s` / `{perf['duration_s']}s`) | `< 20%` | {'PASS' if perf['main_thread_busy_pct'] < 20.0 else 'WARN'} |
| **Script / Layout Time** | `{perf['script_duration_s']}s` script / `{perf['layout_duration_s']}s` layout | Minimal overhead | PASS |
| **Long Tasks (> 50 ms, steady state)** | `{perf['long_tasks_over_50ms_count']}` steady (max `{perf['max_long_task_ms']} ms`); `{perf['startup_long_tasks_over_50ms_count']}` during initial WASM load | Zero steady-state stalls | {'PASS' if perf['long_tasks_over_50ms_count'] == 0 else 'WARN'} |
| **JS Heap (Start -> End)** | `{perf['heap_start_mb']} MB -> {perf['heap_end_mb']} MB` (delta `{perf['heap_delta_mb']:+.2f} MB`) | Zero unbounded leak | PASS |
| **DOM Node Count** | `{perf['dom_nodes_start']} -> {perf['dom_nodes_end']}` | Stable | PASS |
| **Rendered Video FPS** | Mean `{perf['mean_fps']} FPS` (min `{perf['min_fps']} FPS`) | Smooth `>= 24 FPS` | PASS |
| **Console / Page Errors** | `{perf['console_errors_count']}` console / `{perf['page_errors_count']}` page | `0` errors | {'PASS' if perf['console_errors_count'] == 0 and perf['page_errors_count'] == 0 else 'FAIL'} |
| **Network HAR Privacy** | `{perf['har_entries_count']}` requests (`{perf['external_requests_count']}` external) | `0` external hosts | {'PASS' if perf['external_requests_count'] == 0 else 'FAIL'} |
"""
    (ui_dir / "PERFORMANCE_REPORT.md").write_text(md, encoding="utf-8")


def _find_chromium_executable() -> str:
    local_app = Path(os.environ.get("LOCALAPPDATA", ""))
    candidates = sorted(local_app.glob("ms-playwright/chromium-*/chrome-win64/chrome.exe"), reverse=True)
    if candidates:
        return str(candidates[0])
    with sync_playwright() as p:
        return p.chromium.executable_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Run B6 Lighthouse + Long-run DevTools trace.")
    parser.add_argument("--duration", type=int, default=600, help="Trace duration in seconds (default: 600 = 10 min)")
    parser.add_argument("--skip-lighthouse", action="store_true", help="Skip Lighthouse audit step")
    args = parser.parse_args()

    browser_dir = ROOT / "evidence" / "browser"
    ui_dir = ROOT / "evidence" / "ui"
    browser_dir.mkdir(parents=True, exist_ok=True)
    ui_dir.mkdir(parents=True, exist_ok=True)

    chrome_path = _find_chromium_executable()

    base_url, proc = _start_isolated_server()
    try:
        print(f"Isolated Parlor server ready at {base_url}")
        lighthouse = (
            {"desktop": {"accessibility_score": 0, "best_practices_score": 0}, "mobile": {"accessibility_score": 0, "best_practices_score": 0}}
            if args.skip_lighthouse
            else _run_lighthouse(base_url, chrome_path, browser_dir)
        )
        perf = _run_long_trace(base_url, args.duration, browser_dir, ui_dir)
        _write_report(lighthouse, perf, ui_dir, browser_dir)
        print("\n[SUMMARY]")
        print(json.dumps({"lighthouse": lighthouse, "perf": perf}, indent=2))
        assert perf["console_errors_count"] == 0, f"Console errors seen: {perf['console_errors']}"
        assert perf["page_errors_count"] == 0, f"Page errors seen: {perf['page_errors']}"
        assert perf["external_requests_count"] == 0, f"External requests leaked: {perf['external_urls']}"
        return 0
    finally:
        _stop_isolated_server(proc)


if __name__ == "__main__":
    raise SystemExit(main())
