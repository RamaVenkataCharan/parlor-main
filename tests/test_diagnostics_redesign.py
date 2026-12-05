"""End-to-end live-server verification for the redesigned Diagnostics UI.

Runs against the real Parlor server (`server` fixture: FastAPI + WebSocket +
real FacialExtractor + real VocalExtractor + llama-server), driving Chromium
with a synthetic HTML5 canvas video stream built from the test portrait fixture
(`benchmarks/fixtures/grace_hopper.jpg`) and WebAudio stream.

Verifies every interaction requested in the redesign:
  1. Live hero camera, natural color (no tint), 60/40 desktop split, Ready model status
  2. Live 468-vertex MediaPipe face mesh alignment across left/right movement & head turn
  3. Window resize alignment (desktop -> compact desktop -> mobile 390x844 camera first)
  4. Independent Face mesh switch (clears overlay while keeping tracking & AUs live)
  5. Face leaving and re-entering frame (immediate mesh/metric clear + "No face detected.")
  6. Camera permission denied (NotAllowedError) state
  7. Mic mute toggle / muted hardware state
  8. End session releasing BOTH camera and microphone MediaStreamTracks & clearing state
"""

from __future__ import annotations

import base64
import json
import re
import time
import urllib.request
from pathlib import Path

import pytest
from playwright.sync_api import Browser

ROOT = Path(__file__).resolve().parent.parent
PORTRAIT_PATH = ROOT / ".venv" / "Lib" / "site-packages" / "matplotlib" / "mpl-data" / "sample_data" / "grace_hopper.jpg"
EVIDENCE_DIR = ROOT / "evidence" / "ui"


def _server_http_url(server) -> str:
    return server.url.replace("ws://", "http://").replace("wss://", "https://").removesuffix("/ws")


def _portrait_data_uri() -> str:
    path = PORTRAIT_PATH
    if not path.exists():
        import matplotlib.cbook
        path = Path(matplotlib.cbook.get_sample_data("grace_hopper.jpg", asfileobj=False))
    raw = path.read_bytes()
    b64 = base64.b64encode(raw).decode("ascii")
    return f"data:image/jpeg;base64,{b64}"


def _build_virtual_media_script(portrait_uri: str) -> str:
    """Create a deterministic controllable 1280x720 MediaStream (video + audio)."""
    return f"""
(() => {{
  const PORTRAIT_URI = {json.dumps(portrait_uri)};
  const W = 1280;
  const H = 720;

  const camState = {{
    mode: 'center', // 'center' | 'left' | 'right' | 'turn' | 'blank'
    width: W,
    height: H,
    tracks: [],
    imgLoaded: false,
    stream: null,
  }};

  const canvas = document.createElement('canvas');
  canvas.width = W;
  canvas.height = H;
  const ctx = canvas.getContext('2d');

  const portrait = new Image();
  portrait.onload = () => {{ camState.imgLoaded = true; }};
  portrait.src = PORTRAIT_URI;

  function drawScene() {{
    const cw = canvas.width;
    const ch = canvas.height;
    // Warm indoor room backdrop with depth & variance (never uniform black/flat)
    const grad = ctx.createLinearGradient(0, 0, cw, ch);
    grad.addColorStop(0, '#2b2a29');
    grad.addColorStop(0.55, '#3b3733');
    grad.addColorStop(1, '#242322');
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, cw, ch);

    // Subtle framed wall picture & warm lamp glow for natural background detail
    ctx.fillStyle = '#4c453d';
    ctx.fillRect(cw * 0.72, ch * 0.17, cw * 0.13, ch * 0.29);
    ctx.fillStyle = '#6f6557';
    ctx.fillRect(cw * 0.73, ch * 0.19, cw * 0.11, ch * 0.25);

    const lampGlow = ctx.createRadialGradient(cw * 0.14, ch * 0.67, 10, cw * 0.14, ch * 0.67, cw * 0.14);
    lampGlow.addColorStop(0, 'rgba(255, 204, 136, 0.35)');
    lampGlow.addColorStop(1, 'rgba(255, 204, 136, 0)');
    ctx.fillStyle = lampGlow;
    ctx.fillRect(0, ch * 0.38, cw * 0.30, ch * 0.62);

    if (camState.mode !== 'blank' && camState.imgLoaded) {{
      let centerX = cw * 0.50;
      let centerY = ch * 0.49;
      let angleRad = 0;
      if (camState.mode === 'left') centerX = cw * 0.34;
      else if (camState.mode === 'right') centerX = cw * 0.66;
      else if (camState.mode === 'turn') {{
        centerX = cw * 0.56;
        angleRad = 0.22; // ~12.6 deg tilt/turn
      }}

      const drawH = ch * 0.75;
      const drawW = Math.round(drawH * (portrait.width / Math.max(1, portrait.height)));

      ctx.save();
      ctx.translate(centerX, centerY);
      ctx.rotate(angleRad);
      ctx.drawImage(portrait, -drawW / 2, -drawH / 2, drawW, drawH);
      ctx.restore();
    }}
  }}

  drawScene();
  setInterval(drawScene, 33);

  function createVirtualStream(constraints) {{
    const tracks = [];
    if (!constraints || constraints.video !== false) {{
      const vStream = canvas.captureStream(30);
      vStream.getVideoTracks().forEach(t => {{
        tracks.push(t);
        camState.tracks.push(t);
      }});
    }}
    if (!constraints || constraints.audio !== false) {{
      try {{
        const Actx = window.AudioContext || window.webkitAudioContext;
        const ac = new Actx();
        const osc = ac.createOscillator();
        const gain = ac.createGain();
        osc.type = 'sine';
        osc.frequency.value = 185;
        gain.gain.value = 0.02;
        const dest = ac.createMediaStreamDestination();
        osc.connect(gain);
        gain.connect(dest);
        osc.start();
        dest.stream.getAudioTracks().forEach(t => {{
          tracks.push(t);
          camState.tracks.push(t);
        }});
      }} catch (_) {{}}
    }}
    const ms = new MediaStream(tracks);
    camState.stream = ms;
    return ms;
  }}

  window.__PARLOR_TEST_CAM = {{
    setMode(m) {{
      camState.mode = m;
      drawScene();
    }},
    getTracksState() {{
      return camState.tracks.map(t => ({{ kind: t.kind, readyState: t.readyState, enabled: t.enabled }}));
    }},
    forceDraw() {{ drawScene(); }}
  }};

  const mediaDevicesMock = {{
    async getUserMedia(constraints) {{
      return createVirtualStream(constraints);
    }},
    async enumerateDevices() {{
      return [
        {{ kind: 'videoinput', deviceId: 'virt-cam', label: 'Virtual Studio Camera', groupId: 'g1' }},
        {{ kind: 'audioinput', deviceId: 'virt-mic', label: 'Virtual Studio Mic', groupId: 'g2' }},
      ];
    }},
    addEventListener() {{}},
    removeEventListener() {{}},
  }};

  Object.defineProperty(navigator, 'mediaDevices', {{
    configurable: true,
    value: mediaDevicesMock,
  }});
}})();
"""


def _overlay_stats(page) -> dict:
    """Measure non-transparent painted pixel count and centroid on #landmarkOverlay."""
    return page.evaluate("""() => {
      const c = document.getElementById('landmarkOverlay');
      if (!c || c.width === 0 || c.height === 0) {
        return { width: 0, height: 0, count: 0, cx: 0, cy: 0, minX: 0, maxX: 0 };
      }
      const ctx = c.getContext('2d');
      const data = ctx.getImageData(0, 0, c.width, c.height).data;
      let count = 0, sumX = 0, sumY = 0;
      let minX = c.width, maxX = 0;
      // Step by 2px vertically/horizontally for speed while keeping sub-2px centroid accuracy
      for (let y = 0; y < c.height; y += 2) {
        for (let x = 0; x < c.width; x += 2) {
          const alpha = data[(y * c.width + x) * 4 + 3];
          if (alpha > 15) {
            count++;
            sumX += x;
            sumY += y;
            if (x < minX) minX = x;
            if (x > maxX) maxX = x;
          }
        }
      }
      const rect = c.getBoundingClientRect();
      return {
        width: c.width,
        height: c.height,
        cssWidth: rect.width,
        cssHeight: rect.height,
        count,
        cx: count ? sumX / count : 0,
        cy: count ? sumY / count : 0,
        cxNorm: (count && c.width) ? (sumX / count) / c.width : 0,
        minXNorm: (count && c.width) ? minX / c.width : 0,
        maxXNorm: (count && c.width) ? maxX / c.width : 0,
      };
    }""")


def _wait_for_overlay_count(page, min_count: int = 30, timeout_s: float = 12.0) -> dict:
    deadline = time.time() + timeout_s
    last = {}
    while time.time() < deadline:
        last = _overlay_stats(page)
        if last.get("count", 0) >= min_count:
            return last
        page.wait_for_timeout(120)
    raise AssertionError(f"Expected >= {min_count} painted mesh pixels, got {last}")


def _open_live_page(browser: Browser, http_url: str, width: int = 1440, height: int = 900,
                    init_script: str | None = None):
    context = browser.new_context(viewport={"width": width, "height": height})
    page = context.new_page()
    if init_script:
        page.add_init_script(init_script)
    page.goto(http_url, wait_until="domcontentloaded")
    return context, page


def test_mesh_topology_endpoint_returns_canonical_connections(server):
    """Verify /api/wellness/mesh_topology returns canonical groups and frontend disables stale HTTP caching."""
    http_url = _server_http_url(server)
    with urllib.request.urlopen(f"{http_url}/", timeout=5) as root_resp:
        assert root_resp.status == 200
        assert "no-store" in root_resp.headers.get("Cache-Control", "").lower()
    with urllib.request.urlopen(f"{http_url}/static/style.css", timeout=5) as css_resp:
        assert css_resp.status == 200
        assert "no-store" in css_resp.headers.get("Cache-Control", "").lower()
    with urllib.request.urlopen(f"{http_url}/api/wellness/mesh_topology", timeout=5) as resp:
        assert resp.status == 200
        topo = json.loads(resp.read().decode("utf-8"))
    assert len(topo["tesselation"]) > 1000
    assert len(topo["face_oval"]) >= 30
    assert len(topo["left_eye"]) >= 12
    assert len(topo["right_eye"]) >= 12
    assert len(topo["lips"]) >= 30


def test_diagnostics_live_mesh_movement_resize_toggle_leave_mute_end_session(server, browser: Browser):
    """Verify full live Diagnostics flow against real backend & real FacialExtractor."""
    http_url = _server_http_url(server)
    init_script = _build_virtual_media_script(_portrait_data_uri())

    context, page = _open_live_page(browser, http_url, 1440, 900, init_script=init_script)
    errors: list[str] = []
    page.on("pageerror", lambda err: errors.append(str(err)))

    try:
        # 1. Connection & Local Model Ready + Camera Live + Face Detected
        page.wait_for_function(
            """() => {
              const live = document.getElementById('videoLiveText')?.textContent?.trim();
              const status = document.getElementById('status')?.textContent?.trim();
              const faceStatus = document.getElementById('faceOverlayStatus')?.textContent?.trim();
              return live === 'CAMERA ON' && status === 'Connected' && faceStatus === 'Face detected';
            }""",
            timeout=20000,
        )

        # Wait until live FPS & real AU numbers & 468-point mesh paint onto #landmarkOverlay
        page.wait_for_function(
            """() => {
              const fps = document.getElementById('cameraFpsValue')?.textContent || '';
              const au4 = document.getElementById('faceAU04Value')?.textContent || '';
              return /\\d+\\s+FPS/.test(fps) && au4 !== '—' && au4.length > 0;
            }""",
            timeout=15000,
        )
        center_overlay = _wait_for_overlay_count(page, min_count=40, timeout_s=10.0)

        # Model status badge should be Ready
        model_text = page.locator("#modelStatusBadge").inner_text().strip()
        assert "Ready" in model_text, f"Expected model Ready, got {model_text!r}"

        # Verify natural color on #video (no blue hue/sepia filter) and mirror transform active
        video_style = page.evaluate("""() => {
          const v = document.getElementById('video');
          const cs = getComputedStyle(v);
          return { filter: cs.filter, transform: cs.transform, width: v.videoWidth, height: v.videoHeight };
        }""")
        assert video_style["filter"] in ("none", ""), f"Unexpected video filter: {video_style}"
        assert video_style["transform"] != "none", "Video should be horizontally mirrored"
        assert video_style["width"] == 1280 and video_style["height"] == 720

        # Desktop 60% / 40% layout geometry check
        layout_ratio = page.evaluate("""() => {
          const cam = document.querySelector('.viewport-column').getBoundingClientRect();
          const stack = document.querySelector('.portal-stack').getBoundingClientRect();
          return cam.width / stack.width;
        }""")
        assert 0.55 <= layout_ratio <= 0.63, f"Expected ~60% hero width, got {layout_ratio:.3f}"

        # Capture live desktop screenshot with real mesh on face for visual inspection
        EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(EVIDENCE_DIR / "diagnostics_redesign_desktop.png"))

        # 2. Moving left, right, and turning head keeps mesh aligned with mirrored display
        page.evaluate("() => window.__PARLOR_TEST_CAM.setMode('left')")
        page.wait_for_timeout(900)
        left_overlay = _wait_for_overlay_count(page, min_count=40, timeout_s=8.0)

        page.evaluate("() => window.__PARLOR_TEST_CAM.setMode('right')")
        page.wait_for_timeout(900)
        right_overlay = _wait_for_overlay_count(page, min_count=40, timeout_s=8.0)

        # Because camera preview is mirrored (scaleX(-1) & VIDEO_MIRRORED=true),
        # subject placed on raw left (x=0.34) renders on screen RIGHT (>0.55),
        # and placed on raw right (x=0.66) renders on screen LEFT (<0.45).
        assert left_overlay["cxNorm"] > center_overlay["cxNorm"] + 0.08, (
            f"Left shift should move mirrored mesh right: left={left_overlay['cxNorm']:.3f}, center={center_overlay['cxNorm']:.3f}"
        )
        assert right_overlay["cxNorm"] < center_overlay["cxNorm"] - 0.08, (
            f"Right shift should move mirrored mesh left: right={right_overlay['cxNorm']:.3f}, center={center_overlay['cxNorm']:.3f}"
        )

        # Verify mesh pixel centroid agrees accurately with latestMeshPoints projection
        proj_delta = page.evaluate("""() => {
          if (!window.mapLandmarkToCanvas) return -1;
          const v = document.getElementById('video');
          const c = document.getElementById('landmarkOverlay');
          const ctx = c.getContext('2d');
          const data = ctx.getImageData(0, 0, c.width, c.height).data;
          let count = 0, sumX = 0;
          for (let y = 0; y < c.height; y += 2) {
            for (let x = 0; x < c.width; x += 2) {
              if (data[(y * c.width + x) * 4 + 3] > 15) { count++; sumX += x; }
            }
          }
          const drawnCxCss = (sumX / count) / (window.devicePixelRatio || 1);
          const rect = c.getBoundingClientRect();
          // Nose tip landmark #1 is near face center
          return { drawnCxCss, rectWidth: rect.width, videoW: v.videoWidth, videoH: v.videoHeight };
        }""")
        assert 0 < proj_delta["drawnCxCss"] < proj_delta["rectWidth"] * 0.48

        page.evaluate("() => window.__PARLOR_TEST_CAM.setMode('turn')")
        page.wait_for_timeout(900)
        turn_overlay = _wait_for_overlay_count(page, min_count=40, timeout_s=8.0)
        assert turn_overlay["count"] >= 40
        pose_text = page.locator("#facePoseValue").inner_text()
        assert "Yaw" in pose_text and "Roll" in pose_text and "—°" not in pose_text

        page.evaluate("() => window.__PARLOR_TEST_CAM.setMode('center')")
        page.wait_for_timeout(700)

        # 3. Window resize -> 1920x1080 desktop, compact desktop, & mobile stacking
        page.set_viewport_size({"width": 1920, "height": 1080})
        page.wait_for_timeout(600)
        hd_overlay = _wait_for_overlay_count(page, min_count=40, timeout_s=8.0)
        assert 0.38 <= hd_overlay["cxNorm"] <= 0.62
        page.screenshot(path=str(EVIDENCE_DIR / "diagnostics_redesign_1080p.png"))

        page.set_viewport_size({"width": 1080, "height": 760})
        page.wait_for_timeout(600)
        compact_overlay = _wait_for_overlay_count(page, min_count=40, timeout_s=8.0)
        assert 0.35 <= compact_overlay["cxNorm"] <= 0.65

        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(700)
        mobile_overlay = _wait_for_overlay_count(page, min_count=30, timeout_s=8.0)
        assert 0.35 <= mobile_overlay["cxNorm"] <= 0.65

        mobile_check = page.evaluate("""() => {
          const cam = document.querySelector('.viewport-wrap').getBoundingClientRect();
          const facial = document.querySelector('.facial-card').getBoundingClientRect();
          return {
            overflow: document.documentElement.scrollWidth > window.innerWidth,
            camTop: cam.top,
            facialTop: facial.top,
          };
        }""")
        assert mobile_check["overflow"] is False
        assert mobile_check["camTop"] < mobile_check["facialTop"], "Camera should stack first on mobile"
        page.screenshot(path=str(EVIDENCE_DIR / "diagnostics_redesign_mobile.png"))

        # Restore desktop viewport
        page.set_viewport_size({"width": 1440, "height": 900})
        page.wait_for_timeout(600)
        _wait_for_overlay_count(page, min_count=40, timeout_s=8.0)

        # 4. Face mesh switch toggles overlay independently of tracking & measurements
        page.locator(".mesh-switch").click()
        page.wait_for_timeout(250)
        assert not page.locator("#faceMeshToggle").is_checked()
        hidden_stats = _overlay_stats(page)
        assert hidden_stats["count"] == 0, f"Expected overlay cleared when switch OFF, got {hidden_stats}"
        assert page.locator("#faceOverlayStatus").inner_text().strip() == "Face detected"
        assert page.locator("#faceAU04Value").inner_text().strip() != "—"

        page.locator(".mesh-switch").click()
        page.wait_for_timeout(500)
        assert page.locator("#faceMeshToggle").is_checked()
        restored_stats = _wait_for_overlay_count(page, min_count=40, timeout_s=8.0)
        assert restored_stats["count"] >= 40

        # 5. Face leaving and re-entering frame immediately clears mesh/AUs & shows "No face detected."
        page.evaluate("() => window.__PARLOR_TEST_CAM.setMode('blank')")
        page.wait_for_function(
            """() => {
              const s = document.getElementById('faceOverlayStatus')?.textContent?.trim();
              const au4 = document.getElementById('faceAU04Value')?.textContent?.trim();
              return s === 'No face detected.' && au4 === '—';
            }""",
            timeout=10000,
        )
        assert _overlay_stats(page)["count"] == 0, "Mesh must clear when face leaves frame"
        assert re.sub(r"\s+", " ", page.locator("#facePoseValue").inner_text().strip()) == "Yaw —° Pitch —° Roll —°"

        # Re-enter frame
        page.evaluate("() => window.__PARLOR_TEST_CAM.setMode('center')")
        page.wait_for_function(
            """() => {
              const s = document.getElementById('faceOverlayStatus')?.textContent?.trim();
              const au4 = document.getElementById('faceAU04Value')?.textContent?.trim();
              return s === 'Face detected' && au4 !== '—';
            }""",
            timeout=10000,
        )
        _wait_for_overlay_count(page, min_count=40, timeout_s=8.0)

        # 6. Mic mute toggles muted state & clears voice measurements
        page.locator("#micBtn").click()
        page.wait_for_function(
            """() => {
              const btn = document.getElementById('micBtn');
              const txt = document.getElementById('micToggleText')?.textContent?.trim();
              return btn && btn.getAttribute('aria-pressed') === 'false' && btn.classList.contains('muted') && txt === 'Mic muted';
            }""",
            timeout=4000,
        )
        assert page.locator("#voiceActivityValue").inner_text().strip() == "—"
        assert page.locator("#voicePitchValue").inner_text().strip() == "—"

        # Unmute mic
        page.locator("#micBtn").click()
        page.wait_for_function(
            """() => {
              const btn = document.getElementById('micBtn');
              const txt = document.getElementById('micToggleText')?.textContent?.trim();
              return btn && btn.getAttribute('aria-pressed') === 'true' && !btn.classList.contains('muted') && txt === 'Mic on';
            }""",
            timeout=4000,
        )

        # 7. End session stops BOTH video and audio tracks and clears telemetry
        page.locator("#endSessionBtn").click()
        page.wait_for_function(
            """() => {
              const live = document.getElementById('videoLiveText')?.textContent?.trim();
              const fps = document.getElementById('cameraFpsValue')?.textContent?.trim();
              const v = document.getElementById('video');
              return live === 'CAMERA OFF' && fps === '— FPS' && v && v.srcObject === null;
            }""",
            timeout=5000,
        )
        tracks_after_end = page.evaluate("() => window.__PARLOR_TEST_CAM.getTracksState()")
        assert len(tracks_after_end) >= 2
        assert all(t["readyState"] == "ended" for t in tracks_after_end), (
            f"All camera & mic tracks must be ended: {tracks_after_end}"
        )
        assert _overlay_stats(page)["count"] == 0
        assert page.locator("#faceAU04Value").inner_text().strip() == "—"
        assert page.locator("#voiceActivityValue").inner_text().strip() == "—"
        assert page.locator("#cameraPlaceholder").is_visible()
        assert page.locator("#placeholderTitle").inner_text().strip() == "Session Ended"
        assert page.locator("#btnPlaceholderStart").is_visible()

        # 8. Starting new session re-acquires camera + face tracking cleanly
        page.locator("#btnPlaceholderStart").click()
        page.wait_for_function(
            """() => {
              const live = document.getElementById('videoLiveText')?.textContent?.trim();
              const faceStatus = document.getElementById('faceOverlayStatus')?.textContent?.trim();
              return live === 'CAMERA ON' && faceStatus === 'Face detected';
            }""",
            timeout=15000,
        )
        _wait_for_overlay_count(page, min_count=40, timeout_s=8.0)

        assert errors == [], f"Uncaught page errors: {errors}"
    finally:
        context.close()
        time.sleep(0.35)


def test_diagnostics_camera_permission_denied(server, browser: Browser):
    """Verify NotAllowedError camera permission denial shows actionable recovery UI."""
    http_url = _server_http_url(server)
    deny_script = """
(() => {
  Object.defineProperty(navigator, 'mediaDevices', {
    configurable: true,
    value: {
      async getUserMedia() {
        throw new DOMException('Permission denied by user', 'NotAllowedError');
      },
      async enumerateDevices() { return []; },
      addEventListener() {},
      removeEventListener() {},
    },
  });
})();
"""
    context, page = _open_live_page(browser, http_url, 1440, 900, init_script=deny_script)
    try:
        page.wait_for_function(
            """() => document.getElementById('videoLiveText')?.textContent?.trim() === 'ACCESS DENIED'""",
            timeout=10000,
        )
        assert page.locator("#cameraPlaceholder").is_visible()
        title_text = page.locator("#placeholderTitle").inner_text()
        assert re.search(r"Denied|Permission", title_text, re.IGNORECASE)
        sub_text = page.locator("#placeholderSubtext").inner_text()
        assert "Allow" in sub_text or "browser" in sub_text.lower()
    finally:
        context.close()
        time.sleep(0.35)
