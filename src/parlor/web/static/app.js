const $ = id => document.getElementById(id);
const video = $('video'), cameraToggle = $('cameraToggle');
const messagesDiv = $('messages'), statusEl = $('status');
const stateDot = $('stateDot'), stateText = $('stateText');
const viewportWrap = $('viewportWrap');
const waveformCanvas = $('waveform');
const waveformCtx = waveformCanvas ? waveformCanvas.getContext('2d') : null;

const diagBtn = $('diagBtn'), diagPanel = $('diagPanel'), diagClose = $('diagClose');
const diagMic = $('diagMic'), diagVad = $('diagVad'), diagWs = $('diagWs'), diagLlm = $('diagLlm');
const wellnessBtn = $('wellnessBtn'), wellnessPanel = $('wellnessPanel'), wellnessClose = $('wellnessClose');
const wellnessSensitivity = $('wellnessSensitivity'), wellnessMuteToggle = $('wellnessMuteToggle');
const toastContainer = $('toastContainer');

// Modern Futuristic Diagnostics & View Elements
const viewWellnessBtn = $('viewWellnessBtn'), viewDiagnosticsBtn = $('viewDiagnosticsBtn');
const wellnessRail = $('wellnessRail'), diagnosticsRail = $('diagnosticsRail');
const landmarkCanvas = $('landmarkOverlay');
const landmarkCtx = landmarkCanvas ? landmarkCanvas.getContext('2d') : null;
const voiceSparklineCanvas = $('voiceSparkline');
const voiceSparklineCtx = voiceSparklineCanvas ? voiceSparklineCanvas.getContext('2d') : null;
const videoLiveBadge = $('videoLiveBadge');
const faceMeshToggle = $('faceMeshToggle');
const faceOverlayDot = $('faceOverlayDot');
const faceOverlayStatus = $('faceOverlayStatus');
const cameraFpsValue = $('cameraFpsValue');
const modelStatusBadge = $('modelStatusBadge');
const micBtn = $('micBtn');
const endSessionBtn = $('endSessionBtn');
const pageMainHeading = $('pageMainHeading');
const msgCountBadge = $('msgCountBadge');
const diagFaceDemoBadge = $('diagFaceDemoBadge');
const diagVoiceDemoBadge = $('diagVoiceDemoBadge');
const diagReasonerDemoBadge = $('diagReasonerDemoBadge');
const wellnessSensitivityQuick = $('wellnessSensitivityQuick');
const wellnessMuteToggleQuick = $('wellnessMuteToggleQuick');
const startExerciseQuick = $('startExerciseQuick');
const modelReadyVal = $('modelReadyVal');
const schemaValidVal = $('schemaValidVal');
const baselineActiveVal = $('baselineActiveVal');
const privateStateVal = $('privateStateVal');
const VIDEO_MIRRORED = true;

// Canonical reference dataset matching futuristic visual specification
const DEMO_DIAGNOSTICS = {
  face: {
    au04_brow_furrow: 0.26,
    au07_lid_tightener: 0.18,
    au15_lip_depressor: 0.32,
    au20_lip_stretcher: 0.11,
    ear: 0.28,
    head_pitch: 1.9,
    head_yaw: -2.8,
    head_roll: 0.6,
    face_confidence: 0.99,
    face_detected: true,
    // MediaPipe 478-mesh normalized key landmarks for overlay
    mesh_points: [
      [0.32, 0.24], [0.38, 0.22], [0.44, 0.24], [0.50, 0.25], [0.56, 0.24], [0.62, 0.22], [0.68, 0.24],
      [0.33, 0.30], [0.37, 0.28], [0.42, 0.29], [0.44, 0.32], [0.39, 0.33], [0.34, 0.32],
      [0.56, 0.32], [0.58, 0.29], [0.63, 0.28], [0.67, 0.30], [0.66, 0.32], [0.61, 0.33],
      [0.50, 0.31], [0.50, 0.36], [0.50, 0.41], [0.46, 0.43], [0.50, 0.45], [0.54, 0.43],
      [0.40, 0.51], [0.45, 0.49], [0.50, 0.50], [0.55, 0.49], [0.60, 0.51],
      [0.56, 0.54], [0.50, 0.55], [0.44, 0.54],
      [0.26, 0.34], [0.27, 0.44], [0.30, 0.53], [0.35, 0.61], [0.42, 0.67], [0.50, 0.71],
      [0.58, 0.67], [0.65, 0.61], [0.70, 0.53], [0.73, 0.44], [0.74, 0.34],
      [0.38, 0.41], [0.62, 0.41], [0.36, 0.47], [0.64, 0.47],
      [0.42, 0.20], [0.50, 0.19], [0.58, 0.20]
    ]
  },
  vocal: {
    speech_detected: true,
    voice_activity_pct: 78,
    pitch_relative_pct: 54,
    pitch_raw: 0.19,
    speech_pace_ws: 4.7,
    speech_pace_pct: 67,
    steadiness_pct: 82,
    steadiness_raw: 0.83
  }
};

let ws, mediaStream, myvad;
let diagnosticsBound = false;
let wellnessControlsBound = false;
let cameraEnabled = true;
let sessionEnded = false;
let lastFaceSnapshotAt = 0;
let lastFaceDetectionState = null;
let latestMeshPoints = null;
let faceTrackInFlight = false;
let faceTrackFailSafeTimer = null;
let faceTrackTimer = null;
let videoFrameTimestamps = [];
let trackerFrameTimestamps = [];
let audioCtx;
let state = 'loading';
let ignoreIncomingAudio = false;

// Streaming audio playback state
let streamSampleRate = 24000;
let streamNextTime = 0;         // When to schedule next chunk
let streamSources = [];         // Active AudioBufferSourceNodes

// Per-state [glow, glow-dim]. Resolved values, not nested var(): setState
// writes them into CSS custom properties and the waveform paints with them.
const STATE_COLORS = {
  listening: ['#4ade80', 'rgba(74,222,128,0.12)'],
  processing: ['#f59e0b', 'rgba(245,158,11,0.12)'],
  speaking: ['#818cf8', 'rgba(129,140,248,0.12)'],
  loading: ['#3a3d46', 'rgba(58,61,70,0.12)'],
  muted: ['#fbbf24', 'rgba(251,191,36,0.12)'],
};

// ── Toasts & Diagnostics Panel ──
function showToast(message, type = 'warning', durationMs = 6000) {
  if (!toastContainer) return null;
  // Prevent toast stacking: keep at most one active toast (replacing transient ones cleanly)
  const existing = toastContainer.querySelector('.toast-banner');
  if (existing) {
    if (existing.querySelector('span')?.textContent === message) {
      existing.className = `toast-banner ${type}`;
      if (existing._dismissTimer) clearTimeout(existing._dismissTimer);
      if (durationMs > 0) {
        existing._dismissTimer = setTimeout(() => { if (existing.parentNode) existing.remove(); }, durationMs);
      }
      return existing;
    }
    if (existing.classList.contains('error') && type !== 'error' && durationMs > 0) {
      return existing;
    }
    if (existing._dismissTimer) clearTimeout(existing._dismissTimer);
    existing.remove();
  }
  const toast = document.createElement('div');
  toast.className = `toast-banner ${type}`;
  toast.innerHTML = `<span>${message}</span><button class="toast-close" type="button" aria-label="Dismiss notice">✕</button>`;
  const closeBtn = toast.querySelector('.toast-close');
  if (closeBtn) closeBtn.onclick = () => {
    if (toast._dismissTimer) clearTimeout(toast._dismissTimer);
    toast.remove();
  };
  toastContainer.appendChild(toast);
  if (durationMs > 0) {
    toast._dismissTimer = setTimeout(() => { if (toast.parentNode) toast.remove(); }, durationMs);
  }
  return toast;
}

function setFaceRailStatus(kind, label) {
  const status = document.getElementById('faceRailStatus');
  if (!status) return;
  status.className = `face-rail-status ${kind}`;
  const text = status.querySelector('span');
  if (text) text.textContent = label;
}

let landmarksVisible = true;

let cachedLandmarkW = 640;
let cachedLandmarkH = 360;

// ── Pure Landmark Coordinate Transform (Step 3 Parity with Python overlay.py) ──
function mapLandmarkToCanvas(normX, normY, srcW, srcH, dstW, dstH, objectFit = 'cover', mirrored = false, crop = null) {
  if (srcW <= 0 || srcH <= 0 || dstW <= 0 || dstH <= 0) return [0, 0];
  let xSrc = normX;
  let ySrc = normY;
  if (crop) {
    const cx = crop.x ?? crop[0] ?? 0;
    const cy = crop.y ?? crop[1] ?? 0;
    const cw = crop.w ?? crop.width ?? crop[2] ?? 1;
    const ch = crop.h ?? crop.height ?? crop[3] ?? 1;
    xSrc = cx + normX * cw;
    ySrc = cy + normY * ch;
  }
  if (mirrored) {
    xSrc = 1.0 - xSrc;
  }
  const scaleX = dstW / srcW;
  const scaleY = dstH / srcH;
  const scale = objectFit === 'contain' ? Math.min(scaleX, scaleY) : Math.max(scaleX, scaleY);
  const renderedW = srcW * scale;
  const renderedH = srcH * scale;
  const offsetX = (dstW - renderedW) / 2.0;
  const offsetY = (dstH - renderedH) / 2.0;
  return [offsetX + xSrc * renderedW, offsetY + ySrc * renderedH];
}
window.mapLandmarkToCanvas = mapLandmarkToCanvas;

let isDocumentVisible = true;
document.addEventListener('visibilitychange', () => {
  isDocumentVisible = document.visibilityState === 'visible';
  if (!isDocumentVisible) {
    clearLandmarkOverlay();
  }
});

function clearLandmarkOverlay() {
  if (!landmarkCanvas || !landmarkCtx) return;
  landmarkCtx.clearRect(0, 0, cachedLandmarkW, cachedLandmarkH);
}

function initLandmarkCanvas() {
  if (!landmarkCanvas || !landmarkCtx) return;
  const dpr = window.devicePixelRatio || 1;
  const rect = landmarkCanvas.getBoundingClientRect();
  cachedLandmarkW = (rect.width > 0 ? rect.width : landmarkCanvas.clientWidth) || 640;
  cachedLandmarkH = (rect.height > 0 ? rect.height : landmarkCanvas.clientHeight) || 360;
  landmarkCanvas.width = Math.round(cachedLandmarkW * dpr);
  landmarkCanvas.height = Math.round(cachedLandmarkH * dpr);
  landmarkCtx.setTransform(dpr, 0, 0, dpr, 0, 0);
}

let meshTopology = (typeof window !== 'undefined' && window.FACE_MESH_TOPOLOGY) ? window.FACE_MESH_TOPOLOGY : null;

async function ensureMeshTopology() {
  if (meshTopology && meshTopology.tesselation && meshTopology.tesselation.length) return meshTopology;
  if (typeof window !== 'undefined' && window.FACE_MESH_TOPOLOGY && window.FACE_MESH_TOPOLOGY.tesselation) {
    meshTopology = window.FACE_MESH_TOPOLOGY;
    return meshTopology;
  }
  try {
    const resp = await fetch('/api/wellness/mesh_topology');
    if (resp.ok) {
      meshTopology = await resp.json();
    }
  } catch (_) { }
  return meshTopology;
}

function drawEdgeSet(ctx, pts, edges) {
  if (!edges || !edges.length) return;
  ctx.beginPath();
  for (let i = 0; i < edges.length; i++) {
    const pair = edges[i];
    const a = pts[pair[0]];
    const b = pts[pair[1]];
    if (a && b) {
      ctx.moveTo(a[0], a[1]);
      ctx.lineTo(b[0], b[1]);
    }
  }
  ctx.stroke();
}

let lastMeshDrawTimestamp = 0;
const MESH_THROTTLE_INTERVAL = 33; // Smooth ~30 fps overlay draw budget

function drawLandmarkOverlay(meshPoints, force = false) {
  if (!landmarkCanvas || !landmarkCtx || !isDocumentVisible) return;
  if (!landmarksVisible || (!cameraEnabled && !demoModeActive)) {
    clearLandmarkOverlay();
    return;
  }
  if (!meshPoints || !meshPoints.length) {
    latestMeshPoints = null;
    clearLandmarkOverlay();
    return;
  }

  latestMeshPoints = meshPoints;
  const now = Date.now();
  if (!force && now - lastMeshDrawTimestamp < MESH_THROTTLE_INTERVAL) {
    return;
  }
  lastMeshDrawTimestamp = now;

  // Clear immediately if face snapshot became stale
  if (!demoModeActive && lastFaceSnapshotAt > 0 && (now - lastFaceSnapshotAt > 1500)) {
    latestMeshPoints = null;
    clearLandmarkOverlay();
    return;
  }

  const rect = landmarkCanvas.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  if (
    rect.width > 0 &&
    rect.height > 0 &&
    (Math.abs(rect.width - cachedLandmarkW) > 0.5 ||
      Math.abs(rect.height - cachedLandmarkH) > 0.5 ||
      landmarkCanvas.width !== Math.round(rect.width * dpr))
  ) {
    initLandmarkCanvas();
  }

  const dstW = cachedLandmarkW;
  const dstH = cachedLandmarkH;
  landmarkCtx.clearRect(0, 0, dstW, dstH);

  if (!demoModeActive && (!video || video.videoWidth <= 0 || video.videoHeight <= 0)) {
    return;
  }
  const srcW = (video && video.videoWidth > 0) ? video.videoWidth : 1280;
  const srcH = (video && video.videoHeight > 0) ? video.videoHeight : 720;

  // Apply the exact same crop, scale ('cover'), and horizontal mirror transform as CSS #video
  const pts = meshPoints.map(([nx, ny]) =>
    mapLandmarkToCanvas(nx, ny, srcW, srcH, dstW, dstH, 'cover', VIDEO_MIRRORED)
  );

  const topo = meshTopology || (typeof window !== 'undefined' ? window.FACE_MESH_TOPOLOGY : null);
  landmarkCtx.lineCap = 'round';
  landmarkCtx.lineJoin = 'round';

  if (pts.length >= 468 && topo && topo.tesselation && topo.tesselation.length) {
    // 1. Thin translucent mint tessellation triangle lines
    landmarkCtx.strokeStyle = 'rgba(52, 211, 153, 0.34)';
    landmarkCtx.lineWidth = 0.8;
    drawEdgeSet(landmarkCtx, pts, topo.tesselation);

    // 2. Subtle contours around eyes, eyebrows, lips, and jaw/face oval
    landmarkCtx.strokeStyle = 'rgba(110, 231, 183, 0.62)';
    landmarkCtx.lineWidth = 1.05;
    drawEdgeSet(landmarkCtx, pts, topo.face_oval);
    drawEdgeSet(landmarkCtx, pts, topo.left_eye);
    drawEdgeSet(landmarkCtx, pts, topo.right_eye);
    drawEdgeSet(landmarkCtx, pts, topo.lips);
    drawEdgeSet(landmarkCtx, pts, topo.left_eyebrow);
    drawEdgeSet(landmarkCtx, pts, topo.right_eyebrow);

    // 3. Delicate mint vertex nodes on facial contours & nose bridge
    landmarkCtx.fillStyle = 'rgba(167, 243, 208, 0.84)';
    const contourGroups = [topo.face_oval, topo.left_eye, topo.right_eye, topo.lips, topo.left_eyebrow, topo.right_eyebrow];
    const drawn = new Set();
    for (const grp of contourGroups) {
      if (!grp) continue;
      for (let i = 0; i < grp.length; i++) {
        const idx = grp[i][0];
        if (drawn.has(idx) || !pts[idx]) continue;
        drawn.add(idx);
        landmarkCtx.beginPath();
        landmarkCtx.arc(pts[idx][0], pts[idx][1], 1.15, 0, 2 * Math.PI);
        landmarkCtx.fill();
      }
    }
    for (const noseIdx of [1, 4, 5, 6, 168, 195, 197]) {
      if (!drawn.has(noseIdx) && pts[noseIdx]) {
        landmarkCtx.beginPath();
        landmarkCtx.arc(pts[noseIdx][0], pts[noseIdx][1], 1.2, 0, 2 * Math.PI);
        landmarkCtx.fill();
      }
    }
  } else {
    // Fallback mesh for demo / compact test landmark arrays (< 468 vertices)
    landmarkCtx.strokeStyle = 'rgba(52, 211, 153, 0.32)';
    landmarkCtx.lineWidth = 0.9;
    landmarkCtx.beginPath();
    for (let i = 0; i < pts.length; i++) {
      for (let j = i + 1; j < pts.length; j++) {
        const dist = Math.hypot(pts[i][0] - pts[j][0], pts[i][1] - pts[j][1]);
        if (dist < dstW * 0.11) {
          landmarkCtx.moveTo(pts[i][0], pts[i][1]);
          landmarkCtx.lineTo(pts[j][0], pts[j][1]);
        }
      }
    }
    landmarkCtx.stroke();

    landmarkCtx.fillStyle = 'rgba(167, 243, 208, 0.85)';
    for (let i = 0; i < pts.length; i++) {
      landmarkCtx.beginPath();
      landmarkCtx.arc(pts[i][0], pts[i][1], 1.35, 0, 2 * Math.PI);
      landmarkCtx.fill();
    }
  }
}

function setCameraDetectBanner(kind, text) {
  if (faceOverlayDot) {
    faceOverlayDot.className = `cam-detect-dot ${kind}`;
  }
  if (faceOverlayStatus) {
    faceOverlayStatus.textContent = text;
  }
}

function updateCameraFpsUI() {
  if (!cameraFpsValue) return;
  if (cameraState !== 'live' || !cameraEnabled) {
    cameraFpsValue.textContent = '— FPS';
    return;
  }
  const now = performance.now();
  videoFrameTimestamps = videoFrameTimestamps.filter(ts => now - ts <= 1000);
  trackerFrameTimestamps = trackerFrameTimestamps.filter(ts => now - ts <= 1000);
  const vFps = videoFrameTimestamps.length;
  const tFps = trackerFrameTimestamps.length;
  const displayFps = vFps > 0 ? vFps : tFps;
  cameraFpsValue.textContent = displayFps > 0 ? `${displayFps} FPS` : '— FPS';
}

function clearFaceMetrics() {
  window.dispatchEvent(new Event('parlor:tracking-lost'));
  lastFaceSnapshotAt = 0;
  lastFaceDetectionState = null;
  latestMeshPoints = null;
  for (const key of ['AU04', 'AU07', 'AU15', 'AU20']) {
    const value = document.getElementById(`face${key}Value`);
    const bar = document.getElementById(`face${key}Bar`);
    if (value) value.textContent = '—';
    if (bar) bar.style.width = '0%';
  }
  const pose = document.getElementById('facePoseValue');
  if (pose) pose.textContent = 'Yaw —°  Pitch —°  Roll —°';
  const liveBadge = document.getElementById('faceLiveTag') || document.getElementById('diagFaceLiveStatus');
  if (liveBadge) {
    liveBadge.className = 'diag-badge idle';
    liveBadge.innerHTML = `<span class="badge-dot"></span> ${cameraEnabled && cameraState === 'live' ? 'No face' : 'Idle'}`;
  }
  clearLandmarkOverlay();
  setCameraDetectBanner(
    cameraState === 'live' ? 'warn' : 'idle',
    cameraState === 'live' ? 'No face detected.' : (sessionEnded ? 'Session ended' : 'Camera paused')
  );
}

let lastFaceUpdateTimestamp = 0;
const METRICS_THROTTLE_INTERVAL = 250; // 4 Hz DOM bars/numbers budget

function updateFaceMetrics(face, simulated = false) {
  faceTrackInFlight = false;
  if (faceTrackFailSafeTimer) {
    clearTimeout(faceTrackFailSafeTimer);
    faceTrackFailSafeTimer = null;
  }

  const stampedFace = Object.assign({ _receivedAt: Date.now() }, face || { face_detected: false });
  window.currentFaceSnapshot = stampedFace;
  if (!simulated && cameraEnabled && cameraState === 'live') {
    trackerFrameTimestamps.push(performance.now());
  }

  if (!simulated && typeof studySessionState !== 'undefined' && studySessionState.stage === 'quality') {
    const modal = document.getElementById('studyModal');
    if (modal && !modal.hidden) {
      studySessionState.qaFaceSamples++;
      if (face && face.face_detected) {
        studySessionState.qaFaceDetectedCount++;
        studySessionState.qaAuSamples++;
        const a04 = Number(face.au04_brow_furrow) || 0;
        const a07 = Number(face.au07_lid_tightener) || 0;
        const a15 = Number(face.au15_lip_depressor) || 0;
        const a20 = Number(face.au20_lip_stretcher) || 0;
        studySessionState.qaAu04Max = Math.max(studySessionState.qaAu04Max, a04);
        studySessionState.qaAu04Min = Math.min(studySessionState.qaAu04Min, a04);
        studySessionState.qaAu07Max = Math.max(studySessionState.qaAu07Max, a07);
        studySessionState.qaAu07Min = Math.min(studySessionState.qaAu07Min, a07);
        studySessionState.qaAu15Max = Math.max(studySessionState.qaAu15Max, a15);
        studySessionState.qaAu15Min = Math.min(studySessionState.qaAu15Min, a15);
        studySessionState.qaAu20Max = Math.max(studySessionState.qaAu20Max, a20);
        studySessionState.qaAu20Min = Math.min(studySessionState.qaAu20Min, a20);
      }
    }
  }

  if (!face || !face.face_detected) {
    clearFaceMetrics();
    lastFaceSnapshotAt = Date.now();
    lastFaceDetectionState = 'no-face';
    setFaceRailStatus('no-face', cameraEnabled ? 'No face detected.' : 'Camera paused');
    setCameraDetectBanner(cameraEnabled ? 'warn' : 'idle', cameraEnabled ? 'No face detected.' : 'Camera paused');
    const liveBadge = document.getElementById('faceLiveTag') || document.getElementById('diagFaceLiveStatus');
    if (liveBadge) {
      liveBadge.className = 'diag-badge idle';
      liveBadge.innerHTML = '<span class="badge-dot"></span> Idle';
    }
    updateCameraFpsUI();
    return;
  }

  const now = Date.now();
  const isSim = Boolean(simulated || demoModeActive);
  const prevState = lastFaceDetectionState;
  lastFaceSnapshotAt = now;
  lastFaceDetectionState = 'face';
  window.dispatchEvent(new CustomEvent('parlor:tracking', {detail: {face, simulated: isSim}}));

  // Always update the live landmark mesh canvas at smooth frame rate (decoupled from 4Hz DOM throttle)
  if (face.mesh_points && Array.isArray(face.mesh_points)) {
    drawLandmarkOverlay(face.mesh_points);
  } else if (isSim) {
    drawLandmarkOverlay(DEMO_DIAGNOSTICS.face.mesh_points);
  } else {
    clearLandmarkOverlay();
  }
  updateCameraFpsUI();

  if (!simulated && !isSim && prevState === 'face' && (now - lastFaceUpdateTimestamp < METRICS_THROTTLE_INTERVAL)) {
    return;
  }
  lastFaceUpdateTimestamp = now;

  if (face.baseline) {
    updateBaselineUI(face.baseline);
  }
  const fields = [
    ['AU04', face.au04_brow_furrow],
    ['AU07', face.au07_lid_tightener],
    ['AU15', face.au15_lip_depressor],
    ['AU20', face.au20_lip_stretcher],
  ];
  for (const [key, raw] of fields) {
    const value = Number(raw);
    const scorePct = Number.isFinite(value) ? Math.max(0, Math.min(100, Math.round(value * 100))) : 0;
    const valueEl = document.getElementById(`face${key}Value`);
    const bar = document.getElementById(`face${key}Bar`);
    if (valueEl) valueEl.textContent = Number.isFinite(value) ? value.toFixed(2) : '—';
    if (bar) bar.style.width = `${scorePct}%`;
  }
  const pose = document.getElementById('facePoseValue');
  if (pose) {
    const fmtDeg = (val) => {
      const n = Number(val);
      if (!Number.isFinite(n)) return '—°';
      const r = Math.round(n);
      if (r === 0) return '0°';
      return r > 0 ? `+${r}°` : `${r}°`;
    };
    pose.textContent = `Yaw ${fmtDeg(face.head_yaw)}  Pitch ${fmtDeg(face.head_pitch)}  Roll ${fmtDeg(face.head_roll)}`;
  }

  const liveBadge = document.getElementById('faceLiveTag') || document.getElementById('diagFaceLiveStatus');
  if (liveBadge) {
    liveBadge.className = 'diag-badge live';
    liveBadge.innerHTML = '<span class="badge-dot"></span> Tracking';
  }

  document.querySelectorAll('.demo-tag').forEach(tag => tag.hidden = !isSim);
  setFaceRailStatus(isSim ? 'demo' : 'active', isSim ? 'Simulated sample · demo mode' : 'Live tracking');
  setCameraDetectBanner('live', isSim ? 'Face detected (simulated)' : 'Face detected');
}

let lastVoiceSnapshotAt = 0;

function clearVocalMetrics() {
  lastVoiceSnapshotAt = 0;
  const actEl = $('voiceActivityValue') || $('voiceActivityVal');
  const actBar = $('voiceActivityBar');
  const pitchEl = $('voicePitchValue') || $('pitchVal');
  const pitchBar = $('voicePitchBar') || $('pitchBar');
  const paceEl = $('voicePaceValue') || $('speechPaceVal');
  const paceBar = $('voicePaceBar') || $('speechPaceBar');
  const steadyEl = $('voiceSteadinessValue') || $('steadinessVal');
  const steadyBar = $('voiceSteadinessBar') || $('steadinessBar');

  if (actEl) actEl.textContent = '—';
  if (actBar) actBar.style.width = '0%';
  if (pitchEl) pitchEl.textContent = '—';
  if (pitchBar) pitchBar.style.width = '0%';
  if (paceEl) paceEl.textContent = '—';
  if (paceBar) paceBar.style.width = '0%';
  if (steadyEl) steadyEl.textContent = '—';
  if (steadyBar) steadyBar.style.width = '0%';

  const liveBadge = document.getElementById('voiceLiveTag');
  if (liveBadge) {
    liveBadge.className = 'diag-badge idle';
    liveBadge.innerHTML = '<span class="badge-dot"></span> IDLE';
  }
}

let lastVocalUpdateTimestamp = 0;

function updateVocalMetrics(vocal, simulated = false) {
  if (!vocal) return;
  const stampedVocal = Object.assign({ _receivedAt: Date.now() }, vocal);
  window.currentVocalSnapshot = stampedVocal;

  if (!simulated && typeof studySessionState !== 'undefined' && studySessionState.stage === 'quality') {
    const modal = document.getElementById('studyModal');
    if (modal && !modal.hidden) {
      studySessionState.qaSpeechSamples++;
      if (vocal.speech_detected) {
        studySessionState.qaSpeechDetectedCount++;
      }
    }
  }

  const isSim = Boolean(simulated || demoModeActive);
  document.querySelectorAll('.demo-tag').forEach(tag => tag.hidden = !isSim);

  const now = Date.now();
  if (!simulated && !isSim && now - lastVocalUpdateTimestamp < METRICS_THROTTLE_INTERVAL) {
    return;
  }
  lastVocalUpdateTimestamp = now;

  if (vocal.baseline) {
    updateBaselineUI(vocal.baseline);
  }

  const actEl = $('voiceActivityValue') || $('voiceActivityVal');
  const actBar = $('voiceActivityBar');
  const pitchEl = $('voicePitchValue') || $('pitchVal');
  const pitchBar = $('voicePitchBar') || $('pitchBar');
  const paceEl = $('voicePaceValue') || $('speechPaceVal');
  const paceBar = $('voicePaceBar') || $('speechPaceBar');
  const steadyEl = $('voiceSteadinessValue') || $('steadinessVal');
  const steadyBar = $('voiceSteadinessBar') || $('steadinessBar');

  const speechActive = Boolean(vocal.speech_detected || isSim);

  // 1. Voice activity %
  let voiceAct = null;
  if (vocal.voice_activity_pct !== undefined) {
    voiceAct = vocal.voice_activity_pct;
  } else if (vocal.speech_detected) {
    voiceAct = Math.round((1.0 - (vocal.pause_ratio ?? 0.22)) * 100);
  } else if (isSim) {
    voiceAct = DEMO_DIAGNOSTICS.vocal.voice_activity_pct;
  }

  if (actEl) actEl.textContent = (speechActive && voiceAct !== null) ? `${Math.max(0, Math.min(100, voiceAct))}%` : '—';
  if (actBar) actBar.style.width = (speechActive && voiceAct !== null) ? `${Math.max(0, Math.min(100, voiceAct))}%` : '0%';

  // 2. Pitch variability
  let pitchScore = 0;
  let pitchDisplay = '—';
  if (speechActive) {
    if (vocal.f0_std_hz !== undefined && vocal.f0_std_hz > 0) {
      pitchScore = Math.max(0, Math.min(100, Math.round((vocal.f0_std_hz / 50.0) * 100)));
      pitchDisplay = `${vocal.f0_std_hz.toFixed(1)} Hz`;
    } else if (vocal.pitch_relative_pct !== undefined) {
      pitchScore = vocal.pitch_relative_pct;
      pitchDisplay = vocal.pitch_raw !== undefined ? `${vocal.pitch_raw.toFixed(2)}` : `${pitchScore}%`;
    } else if (isSim) {
      pitchScore = DEMO_DIAGNOSTICS.vocal.pitch_relative_pct;
      pitchDisplay = `${DEMO_DIAGNOSTICS.vocal.pitch_raw.toFixed(2)}`;
    }
  }

  if (pitchEl) {
    pitchEl.textContent = pitchDisplay;
    pitchEl.title = "Pitch variability: standard deviation of fundamental frequency (F0) across speech frames in Hz";
  }
  if (pitchBar) pitchBar.style.width = `${pitchScore}%`;

  // 3. Speech pace (relative bursts/s)
  let pacePct = 0;
  let paceDisplay = '—';
  if (speechActive) {
    if (vocal.speech_pace_relative !== undefined && vocal.speech_pace_relative > 0) {
      const paceVal = vocal.speech_pace_relative;
      pacePct = Math.min(100, Math.round((paceVal / 6.0) * 100));
      paceDisplay = `${paceVal.toFixed(1)} bursts/s`;
    } else if (vocal.speech_pace_ws !== undefined && vocal.speech_pace_ws > 0) {
      const paceVal = vocal.speech_pace_ws;
      pacePct = vocal.speech_pace_pct ?? Math.min(100, Math.round((paceVal / 6.0) * 100));
      paceDisplay = `${paceVal.toFixed(1)} bursts/s`;
    } else if (isSim) {
      const paceVal = DEMO_DIAGNOSTICS.vocal.speech_pace_ws;
      pacePct = DEMO_DIAGNOSTICS.vocal.speech_pace_pct;
      paceDisplay = `${paceVal.toFixed(1)} bursts/s`;
    }
  }

  if (paceEl) {
    paceEl.textContent = paceDisplay;
    paceEl.title = "Speech pace: energy envelope syllable burst rate (relative bursts/s)";
  }
  if (paceBar) paceBar.style.width = `${pacePct}%`;

  // 4. Steadiness
  let steadyScore = 0;
  let steadyDisplay = '—';
  if (speechActive) {
    if (vocal.steadiness_pct !== undefined && vocal.steadiness_pct > 0) {
      steadyScore = vocal.steadiness_pct;
      steadyDisplay = vocal.steadiness_raw !== undefined ? vocal.steadiness_raw.toFixed(2) : (steadyScore / 100).toFixed(2);
    } else if (vocal.jitter_local !== undefined || vocal.jitter_local_pct !== undefined) {
      const jitter = vocal.jitter_local_pct ?? ((vocal.jitter_local ?? 0.05) * 100);
      const shimmer = vocal.shimmer_local_pct ?? ((vocal.shimmer_local ?? 0.05) * 100);
      steadyScore = Math.max(10, Math.min(100, Math.round(100 - (jitter * 4 + shimmer * 3))));
      steadyDisplay = (steadyScore / 100).toFixed(2);
    } else if (isSim) {
      steadyScore = DEMO_DIAGNOSTICS.vocal.steadiness_pct;
      steadyDisplay = DEMO_DIAGNOSTICS.vocal.steadiness_raw.toFixed(2);
    }
  }

  if (steadyEl) {
    steadyEl.textContent = steadyDisplay;
    steadyEl.title = "Voice steadiness: acoustic stability index based on local jitter and shimmer perturbation (0.00 - 1.00)";
  }
  if (steadyBar) steadyBar.style.width = `${steadyScore}%`;

  if (voiceAct !== null || pitchScore > 0 || isSim) {
    lastVoiceSnapshotAt = Date.now();
  } else {
    lastVoiceSnapshotAt = 0;
  }

  // Live badge
  const liveBadge = document.getElementById('voiceLiveTag');
  if (liveBadge) {
    const isMuted = checkAudioTrackMuteState();
    const isLive = Boolean(isSim || (!isMuted && lastVoiceSnapshotAt > 0 && Date.now() - lastVoiceSnapshotAt < 2500));
    liveBadge.className = isMuted ? 'diag-badge warn' : (isLive ? 'diag-badge periwinkle' : 'diag-badge idle');
    liveBadge.innerHTML = `<span class="badge-dot"></span> ${isMuted ? 'Muted' : (isLive ? 'On' : 'Idle')}`;
  }

  updateAudioPills();
}

function updateAudioPills() {
  const micPill = $('micPill');
  const vadPill = $('vadPill');
  if (micPill) {
    const isLive = Boolean(mediaStream && mediaStream.getAudioTracks().some(t => t.readyState === 'live' && t.enabled && !t.muted));
    micPill.innerHTML = `<span class="pill-dot"></span> ${isLive ? 'Mic (on)' : (sessionEnded || !mediaStream?.getAudioTracks().length ? 'Mic (off)' : 'Mic (muted)')}`;
    micPill.className = isLive ? 'indicator-pill on' : 'indicator-pill off';
  }
  if (vadPill) {
    const vadActive = Boolean(myvad);
    vadPill.innerHTML = `<span class="pill-dot"></span> ${vadActive ? (speechActive ? 'VAD (active)' : 'VAD') : 'VAD (off)'}`;
    vadPill.className = vadActive ? 'indicator-pill vad' : 'indicator-pill off';
  }
}

function updateFaceRailStatus() {
  const voice = document.getElementById('voiceFusionState');
  const face = document.getElementById('faceFusionState');
  const reason = document.getElementById('reasonFusionState');
  const videoReady = Boolean(mediaStream && mediaStream.getVideoTracks().some(track => track.readyState === 'live'));
  const audioReady = Boolean(mediaStream && mediaStream.getAudioTracks().some(track => track.readyState === 'live' && track.enabled));

  if (voice) voice.textContent = audioReady ? (myvad ? 'READY' : 'STARTING') : 'PAUSED';
  if (reason) reason.textContent = state === 'processing' ? 'RUNNING' : (wsOpen() ? 'READY' : 'OFFLINE');
  if (face) face.textContent = demoModeActive ? 'DEMO' : (cameraEnabled && videoReady ? 'ACTIVE' : 'IDLE');

  if (demoModeActive) {
    setFaceRailStatus('demo', 'Simulated sample · demo mode');
    setCameraDetectBanner('live', 'Face detected (simulated)');
  } else if (sessionEnded && !videoReady) {
    if (lastFaceSnapshotAt) clearFaceMetrics();
    setFaceRailStatus('paused', 'Session ended');
    setCameraDetectBanner('idle', 'Session ended');
  } else if (!cameraEnabled || !videoReady) {
    if (lastFaceSnapshotAt) clearFaceMetrics();
    setFaceRailStatus('paused', 'Camera paused');
    setCameraDetectBanner('idle', 'Camera paused');
  } else if (!wsOpen()) {
    setFaceRailStatus('no-face', 'Waiting for local service');
  } else if (!lastFaceSnapshotAt) {
    setFaceRailStatus('waiting', 'No face detected.');
    setCameraDetectBanner('warn', 'No face detected.');
  } else {
    const now = Date.now();
    if (now - lastFaceSnapshotAt > 1500) {
      clearFaceMetrics();
      setFaceRailStatus('no-face', 'No face detected.');
      setCameraDetectBanner('warn', 'No face detected.');
    } else if (lastFaceDetectionState === 'no-face') {
      setFaceRailStatus('no-face', 'No face detected.');
      setCameraDetectBanner('warn', 'No face detected.');
    } else {
      setFaceRailStatus('active', 'Live tracking');
      setCameraDetectBanner('live', 'Face detected');
    }
  }
}

// Stale face & voice data watchdog: clears stale overlay/measurements promptly
setInterval(() => {
  if (demoModeActive) return;
  const now = Date.now();
  if (lastFaceSnapshotAt > 0 && (now - lastFaceSnapshotAt > 1500)) {
    clearFaceMetrics();
    setFaceRailStatus('idle', cameraEnabled ? 'No face detected.' : 'Idle');
  }
  if (lastVoiceSnapshotAt > 0 && (now - lastVoiceSnapshotAt > 1500) && !speechActive) {
    clearVocalMetrics();
  }
  updateCameraFpsUI();
}, 250);

let lastModelReady = null;

function updateDiagnostics() {
  updateFaceRailStatus();
  updateCameraFpsUI();
  const micTextEl = $('micToggleText');

  if (!mediaStream || !mediaStream.getAudioTracks().length) {
    if (diagMic) { diagMic.className = 'diag-val error'; diagMic.textContent = '⚫ No device'; }
    if (micBtn) {
      micBtn.className = 'ctrl-btn mic-toggle muted';
      micBtn.setAttribute('aria-pressed', 'false');
      if (micTextEl) micTextEl.textContent = 'Mic off';
    }
  } else {
    const track = mediaStream.getAudioTracks()[0];
    const label = track.label ? ` (${track.label.split(' ')[0]})` : '';
    if (track.readyState === 'ended') {
      if (diagMic) { diagMic.className = 'diag-val error'; diagMic.textContent = `🔴 Disconnected${label}`; }
      if (micBtn) {
        micBtn.className = 'ctrl-btn mic-toggle muted';
        micBtn.setAttribute('aria-pressed', 'false');
        if (micTextEl) micTextEl.textContent = 'Mic off';
      }
    } else if (track.muted || !track.enabled) {
      if (diagMic) { diagMic.className = 'diag-val warning'; diagMic.textContent = `🔴 Muted${label}`; }
      if (micBtn) {
        micBtn.className = 'ctrl-btn mic-toggle muted';
        micBtn.setAttribute('aria-pressed', 'false');
        if (micTextEl) micTextEl.textContent = 'Mic muted';
      }
    } else {
      if (diagMic) { diagMic.className = 'diag-val ok'; diagMic.textContent = `🟢 Live${label}`; }
      if (micBtn) {
        micBtn.className = 'ctrl-btn mic-toggle active';
        micBtn.setAttribute('aria-pressed', 'true');
        if (micTextEl) micTextEl.textContent = 'Mic on';
      }
    }
  }

  updateAudioPills();
  if (micBtn) micBtn.title = micBtn.getAttribute("aria-pressed") === "true" ? "Mute microphone" : "Enable microphone";

  if (diagVad) {
    if (myvad) {
      diagVad.className = 'diag-val ok'; diagVad.textContent = '🟢 Active';
    } else {
      diagVad.className = 'diag-val warning'; diagVad.textContent = '🔴 Not ready';
    }
  }
  if (diagWs) {
    if (wsOpen()) {
      diagWs.className = 'diag-val ok'; diagWs.textContent = '🟢 Connected';
    } else {
      lastModelReady = null;
      diagWs.className = 'diag-val error'; diagWs.textContent = '🔴 Disconnected';
    }
  }
  if (diagLlm) {
    if (state === 'processing') {
      diagLlm.className = 'diag-val warning'; diagLlm.textContent = '🟡 Thinking...';
    } else if (state === 'speaking') {
      diagLlm.className = 'diag-val ok'; diagLlm.textContent = '🟢 Responding';
    } else if (lastModelReady === null) {
      diagLlm.className = 'diag-val warning'; diagLlm.textContent = '⚪ Checking...';
    } else if (lastModelReady === false) {
      diagLlm.className = 'diag-val error'; diagLlm.textContent = '🔴 Offline';
    } else {
      diagLlm.className = 'diag-val ok'; diagLlm.textContent = '🟢 Idle';
    }
  }
}

function toggleDiagnostics(forceOpen) {
  if (!diagBtn || !diagPanel) return;
  const shouldOpen = typeof forceOpen === 'boolean' ? forceOpen : diagPanel.hidden;
  diagPanel.hidden = !shouldOpen;
  diagBtn.setAttribute('aria-expanded', String(shouldOpen));
  if (shouldOpen) {
    if (wellnessPanel && !wellnessPanel.hidden) toggleWellness(false);
    updateDiagnostics();
  }
}

function bindDiagnosticsControls() {
  if (diagnosticsBound) return;
  if (diagBtn && diagPanel) {
    diagBtn.addEventListener('click', (event) => {
      event.preventDefault();
      event.stopPropagation();
      toggleDiagnostics();
    });
    if (diagClose) {
      diagClose.addEventListener('click', (event) => {
        event.preventDefault();
        event.stopPropagation();
        toggleDiagnostics(false);
      });
    }
  }
  diagnosticsBound = true;
}

function toggleWellness(forceOpen) {
  if (!wellnessBtn || !wellnessPanel) return;
  const shouldOpen = typeof forceOpen === 'boolean' ? forceOpen : wellnessPanel.hidden;
  wellnessPanel.hidden = !shouldOpen;
  wellnessBtn.setAttribute('aria-expanded', String(shouldOpen));
  if (shouldOpen && diagPanel && !diagPanel.hidden) {
    toggleDiagnostics(false);
  }
}

function bindWellnessControls() {
  if (wellnessControlsBound) return;
  if (wellnessBtn && wellnessPanel) {
    wellnessBtn.addEventListener('click', (event) => {
      event.preventDefault();
      event.stopPropagation();
      toggleWellness();
    });
    if (wellnessClose) {
      wellnessClose.addEventListener('click', (event) => {
        event.preventDefault();
        event.stopPropagation();
        toggleWellness(false);
      });
    }
  }
  if (wellnessSensitivity) {
    wellnessSensitivity.addEventListener('change', (e) => {
      const val = e.target.value;
      const policyLabel = document.getElementById('wellnessPolicyLabel');
      if (policyLabel) {
        if (val === 'conservative') policyLabel.textContent = 'Conservative (4 cycles, 450s cooldown)';
        else if (val === 'sensitive') policyLabel.textContent = 'Sensitive (2 cycles, 180s cooldown)';
        else policyLabel.textContent = 'Balanced (3 cycles, 300s cooldown)';
      }
      wsSend({ type: 'set_wellness_sensitivity', sensitivity: val });
      showToast(`Wellness sensitivity set to ${val}`, 'success', 3000);
    });
  }
  if (wellnessMuteToggle) {
    wellnessMuteToggle.addEventListener('change', (e) => {
      wellnessMuted = e.target.checked;
      const badge = document.getElementById('interventionMutedBadge');
      if (badge) badge.hidden = !wellnessMuted;
      wsSend({ type: 'set_wellness_mute', muted: wellnessMuted });
      showToast(wellnessMuted ? 'Wellness alerts muted' : 'Wellness alerts active', wellnessMuted ? 'warning' : 'success', 3000);
    });
  }
  const researchOptInToggle = $('researchOptInToggle');
  if (researchOptInToggle) {
    researchOptInToggle.addEventListener('change', (e) => {
      const enabled = e.target.checked;
      wsSend({ type: 'set_research_opt_in', enabled });
    });
  }
  wellnessControlsBound = true;
}

// ── Waveform & Sparkline Visualizers ──
let analyser, micSource;
const BAR_COUNT = 40;
const BAR_GAP = 3;
let waveformRAF;
let ambientPhase = 0;
let sparklinePhase = 0;

function initSparkline() {
  if (!voiceSparklineCanvas || !voiceSparklineCtx) return;
  const dpr = window.devicePixelRatio || 1;
  const rect = voiceSparklineCanvas.getBoundingClientRect();
  const w = rect.width || 140;
  const h = rect.height || 48;
  voiceSparklineCanvas.width = w * dpr;
  voiceSparklineCanvas.height = h * dpr;
  voiceSparklineCtx.setTransform(1, 0, 0, 1, 0, 0);
  voiceSparklineCtx.scale(dpr, dpr);
}

function drawSparkline() {
  if (!voiceSparklineCanvas || !voiceSparklineCtx) return;
  const rect = voiceSparklineCanvas.getBoundingClientRect();
  const w = rect.width || 140;
  const h = rect.height || 48;
  if (w <= 0 || h <= 0) return;

  voiceSparklineCtx.clearRect(0, 0, w, h);

  const grad = voiceSparklineCtx.createLinearGradient(0, 0, w, 0);
  grad.addColorStop(0, '#38bdf8');
  grad.addColorStop(0.5, '#818cf8');
  grad.addColorStop(1, '#c084fc');

  voiceSparklineCtx.beginPath();
  voiceSparklineCtx.strokeStyle = grad;
  voiceSparklineCtx.lineWidth = 2.0;
  voiceSparklineCtx.lineCap = 'round';
  voiceSparklineCtx.lineJoin = 'round';
  voiceSparklineCtx.shadowColor = 'rgba(129, 140, 248, 0.6)';
  voiceSparklineCtx.shadowBlur = 6;

  const midY = h / 2;

  if (demoModeActive) {
    sparklinePhase += 0.045;
    const points = 24;
    const step = w / (points - 1);
    for (let i = 0; i < points; i++) {
      const x = i * step;
      const s1 = Math.sin(sparklinePhase + i * 0.38);
      const s2 = Math.sin(sparklinePhase * 1.6 + i * 0.75) * 0.55;
      const wave = (s1 + s2) * (h * 0.32);
      const taper = Math.sin((i / (points - 1)) * Math.PI);
      const y = midY + wave * taper;
      if (i === 0) voiceSparklineCtx.moveTo(x, y);
      else voiceSparklineCtx.lineTo(x, y);
    }
  } else if (analyser && state !== 'muted' && (state === 'listening' || state === 'speaking')) {
    const binCount = analyser.frequencyBinCount;
    const data = new Uint8Array(binCount);
    analyser.getByteFrequencyData(data);

    let maxVal = 0;
    for (let i = 0; i < 48; i++) {
      if (data[i] > maxVal) maxVal = data[i];
    }

    if (maxVal < 6) {
      // Flat baseline when muted or idle / no acoustic activity
      voiceSparklineCtx.moveTo(0, midY);
      voiceSparklineCtx.lineTo(w, midY);
    } else {
      const points = 24;
      const step = w / (points - 1);
      for (let i = 0; i < points; i++) {
        const x = i * step;
        const binIndex = Math.floor((i / points) * (binCount * 0.5));
        const normVal = (data[binIndex] || 0) / 255.0;
        const taper = Math.sin((i / (points - 1)) * Math.PI);
        const wave = normVal * (h * 0.45) * taper;
        const y = midY - wave;
        if (i === 0) voiceSparklineCtx.moveTo(x, y);
        else voiceSparklineCtx.lineTo(x, y);
      }
    }
  } else {
    // Flat baseline when muted, idle, or uninitialized
    voiceSparklineCtx.moveTo(0, midY);
    voiceSparklineCtx.lineTo(w, midY);
  }
  voiceSparklineCtx.stroke();
  voiceSparklineCtx.shadowBlur = 0;
}

function initWaveformCanvas() {
  if (!waveformCanvas || !waveformCtx) return;
  const dpr = window.devicePixelRatio || 1;
  const rect = waveformCanvas.getBoundingClientRect();
  waveformCanvas.width = rect.width * dpr;
  waveformCanvas.height = rect.height * dpr;
  waveformCtx.setTransform(1, 0, 0, 1, 0, 0);
  waveformCtx.scale(dpr, dpr);
}

let frequencyData;
function drawWaveform() {
  if (!waveformCanvas || !waveformCtx) return;
  const { width: w, height: h } = waveformCanvas.getBoundingClientRect();
  if (w <= 0 || h <= 0) {
    waveformRAF = requestAnimationFrame(drawWaveform);
    return;
  }
  waveformCtx.clearRect(0, 0, w, h);

  const midY = h / 2;
  // Subtle horizontal reference baseline in soft periwinkle
  waveformCtx.strokeStyle = 'rgba(124, 140, 248, 0.32)';
  waveformCtx.lineWidth = 1;
  waveformCtx.beginPath();
  waveformCtx.moveTo(0, midY);
  waveformCtx.lineTo(w, midY);
  waveformCtx.stroke();

  const barCount = Math.max(28, Math.floor(w / 7));
  const gap = 3;
  const barWidth = Math.max(2, (w - (barCount - 1) * gap) / barCount);

  let dataArray = null;
  if (analyser && state !== 'muted' && !sessionEnded) {
    if (frequencyData?.length !== analyser.frequencyBinCount) {
      frequencyData = new Uint8Array(analyser.frequencyBinCount);
    }
    dataArray = frequencyData;
    analyser.getByteFrequencyData(dataArray);
  }
  if (demoModeActive) {
    ambientPhase += 0.045;
  }

  for (let i = 0; i < barCount; i++) {
    const taper = Math.sin((i / Math.max(1, barCount - 1)) * Math.PI);
    let amplitude = 0.0;
    if (demoModeActive) {
      const s = Math.sin(ambientPhase * 1.1 + i * 0.38) * 0.5 + 0.5;
      const harmonic = Math.cos(ambientPhase * 1.7 - i * 0.21) * 0.5 + 0.5;
      amplitude = (0.14 + 0.68 * (0.6 * s + 0.4 * harmonic)) * (0.35 + 0.65 * taper);
    } else if (dataArray && state !== 'muted') {
      const binIndex = Math.floor((i / barCount) * dataArray.length * 0.55);
      const raw = dataArray[binIndex] / 255.0;
      amplitude = raw > 0.03 ? raw * (0.45 + 0.55 * taper) : 0.0;
    }

    if (amplitude <= 0.01) continue;
    const barH = Math.max(3, amplitude * (h - 8));
    const x = i * (barWidth + gap);
    const y = midY - barH / 2;

    waveformCtx.fillStyle = state === 'speaking' ? '#A5B4FC' : '#7C8CF8';
    waveformCtx.globalAlpha = 0.35 + amplitude * 0.65;
    waveformCtx.beginPath();
    const r = Math.min(barWidth / 2, barH / 2, 2.5);
    waveformCtx.roundRect(x, y, barWidth, barH, r);
    waveformCtx.fill();
  }

  waveformCtx.globalAlpha = 1;
  drawSparkline();
  waveformRAF = requestAnimationFrame(drawWaveform);
}

// ── Dynamic glow intensity for speaking state ──
function updateSpeakingGlow() {
  if (state !== 'speaking' || !analyser) return;
  const data = new Uint8Array(analyser.frequencyBinCount);
  analyser.getByteFrequencyData(data);
  let sum = 0;
  for (let i = 0; i < data.length; i++) sum += data[i];
  const avg = sum / data.length / 255;
  // Modulate the glow layers based on audio amplitude
  const intensity = 0.3 + avg * 0.7;
  viewportWrap.style.setProperty('--speak-intensity', intensity);
  const spread = 20 + avg * 60;
  const inner = 15 + avg * 25;
  viewportWrap.querySelector('.viewport-glow').style.boxShadow =
    `0 0 ${spread}px ${spread * 0.4}px rgba(129,140,248,${intensity * 0.25})`;
  viewportWrap.style.boxShadow =
    `inset 0 0 ${inner}px rgba(129,140,248,${intensity * 0.15}), 0 0 ${inner}px rgba(129,140,248,${intensity * 0.2})`;
  requestAnimationFrame(updateSpeakingGlow);
}

// ── State Machine ──
let processingWatchdog = null;
let speakingWatchdog = null;

function setState(newState) {
  console.log(`[STATE] ${state} -> ${newState}`);
  state = newState;

  stateDot.className = `dot ${newState}`;
  const labels = { loading: 'Loading...', listening: 'Listening', processing: 'Thinking...', speaking: 'Speaking', muted: 'Mic Muted (Check device)' };
  const microphone = mediaStream?.getAudioTracks()[0];
  const micOff = !microphone || microphone.readyState !== 'live';
  if (sessionEnded) stateText.textContent = 'Session ended';
  else if (newState === 'listening' && (micOff || checkAudioTrackMuteState() || !myvad)) {
    stateText.textContent = micOff ? 'Mic off' : checkAudioTrackMuteState() ? 'Mic muted' : 'Voice detection off';
    stateDot.className = 'dot muted';
  } else stateText.textContent = newState === 'muted' && micOff ? 'Mic off' : labels[newState] || newState;

  viewportWrap.classList.remove(...Object.keys(labels));
  viewportWrap.classList.add(newState);

  // Reset inline styles from speaking glow
  if (newState !== 'speaking') {
    viewportWrap.style.boxShadow = '';
    viewportWrap.querySelector('.viewport-glow').style.boxShadow = '';
  }

  const [glow, glowDim] = STATE_COLORS[newState] || STATE_COLORS.loading;
  document.documentElement.style.setProperty('--glow', glow);
  document.documentElement.style.setProperty('--glow-dim', glowDim);

  if (newState === 'speaking') requestAnimationFrame(updateSpeakingGlow);

  // Raise the VAD's own segmentation threshold while TTS plays so echo
  // rarely opens a speech segment. (Barge-in reads raw probabilities in
  // handleVadFrame — this threshold does not gate it.)
  if (myvad) {
    if (typeof myvad.setOptions === 'function') {
      myvad.setOptions({ positiveSpeechThreshold: newState === 'speaking' ? 0.92 : 0.5 });
    } else if (myvad.options) {
      myvad.options.positiveSpeechThreshold = newState === 'speaking' ? 0.92 : 0.5;
    }
  }

  if (newState === 'listening' && mediaStream && audioCtx && analyser) {
    if (!micSource) {
      micSource = audioCtx.createMediaStreamSource(mediaStream);
    }
    try { micSource.connect(analyser); } catch { }
  } else if (micSource && newState !== 'listening') {
    try { micSource.disconnect(analyser); } catch { }
  }

  // Watchdog: never let 'processing' or 'speaking' become a terminal state
  clearTimeout(processingWatchdog);
  clearTimeout(speakingWatchdog);
  if (newState === 'processing') {
    processingWatchdog = setTimeout(() => {
      if (state === 'processing') {
        console.warn('[WATCHDOG] Processing state timed out (10s) — forcing return to listening');
        showToast('Server response timed out — returning to listening state', 'warning');
        goListening();
      }
    }, 10000);
  } else if (newState === 'speaking') {
    speakingWatchdog = setTimeout(() => {
      if (state === 'speaking') {
        console.warn('[WATCHDOG] Speaking state timed out (10s) — forcing return to listening');
        showToast('Playback timed out — returning to listening state', 'warning');
        stopPlayback();
        goListening();
      }
    }, 10000);
  }

  updateDiagnostics();
}

// announce=false when the mic may be live (barge-in): 'ready' tells the
// server the floor is free, so it must only be sent from genuine idle.
// Clearing ignoreIncomingAudio in the same breath keeps the two ends
// aligned: a server that may now deliver ⇔ a client that will play it.
function goListening(announce = true) {
  setState('listening');
  setStatus('connected', 'Connected');
  if (announce && !speechActive) {
    ignoreIncomingAudio = false;
    wsSend({ type: 'ready' });
  }
}
function goProcessing() { setState('processing'); setStatus('processing', 'Processing'); }

// ── WebSocket ──
function wsOpen() { return ws && ws.readyState === WebSocket.OPEN; }

function wsSend(payload) {
  // Serialize each media payload only once.
  if (wsOpen()) ws.send(JSON.stringify(payload));
}

let reconnectAttempts = 0;
const MAX_RECONNECT_ATTEMPTS = 8;
const BASE_RECONNECT_DELAY_MS = 1000;
const MAX_RECONNECT_DELAY_MS = 12000;
let reconnectTimer = null;

function connect() {
  if (reconnectTimer) {
    clearTimeout(reconnectTimer);
    reconnectTimer = null;
  }
  const wsProtocol = location.protocol === 'https:' ? 'wss' : 'ws';
  // Windows IPv6 fallback: resolve 'localhost' to IPv4 loopback '127.0.0.1' to prevent [::1] connection timeouts
  const wsHost = (location.hostname === 'localhost' || location.hostname === '127.0.0.1')
    ? `127.0.0.1:${location.port || '8000'}`
    : location.host;

  ws = new WebSocket(`${wsProtocol}://${wsHost}/ws`);
  ws.onopen = () => {
    reconnectAttempts = 0;
    setStatus('connected', 'Connected');
    wsSend({ type: 'get_system_status' });
    if (!sessionEnded && state !== 'loading' && state !== 'muted') setState('listening');
    updateDiagnostics();
    // Dismiss any stale reconnection warning toasts
    if (toastContainer) {
      Array.from(toastContainer.querySelectorAll('.toast-banner')).forEach(t => {
        const txt = t.textContent || '';
        if (txt.includes('Disconnected') || txt.includes('reconnecting') || txt.includes('WebSocket connection error')) {
          t.remove();
        }
      });
    }
  };
  ws.onerror = (err) => {
    updateDiagnostics();
    console.warn('[WS ERROR]', err);
    // Suppress separate toast here — onclose immediately handles user notification
  };
  ws.onclose = (evt) => {
    // A reconnect gets a brand-new server conversation — reset per-turn state.
    framePrefetched = false;
    serverHoldingAudio = false;
    removePendingUserBubble();
    delegationChips.forEach(chip => chip.remove());  // tasks died with the server
    delegationChips.clear();
    clearTimerChips();  // timers died with it too
    setSessionMode('conversation');  // a reconnect starts a fresh session
    clearFlushTimer();

    if (evt && evt.code === 4001) {
      setStatus('disconnected', 'Session Rejected');
      setState('muted');
      if (modelStatusBadge) { modelStatusBadge.className = 'diag-badge idle'; modelStatusBadge.innerHTML = '<span class="badge-dot"></span> Inactive'; }
      updateDiagnostics();
      showToast('Connection rejected: Another session is active in another tab. Please close other Parlor tabs and reload.', 'error', 0);
      console.warn('[SINGLE SESSION POLICY] Connection closed (code 4001): another tab is active.');
      return; // Do NOT auto-reconnect in a loop
    }
    if (evt && evt.code === 1011) {
      setStatus('disconnected', 'Server Error');
      setState('muted');
      if (modelStatusBadge) { modelStatusBadge.className = 'diag-badge warn'; modelStatusBadge.innerHTML = '<span class="badge-dot"></span> Offline'; }
      if (modelReadyVal) modelReadyVal.textContent = 'Model unavailable';
      updateDiagnostics();
      showToast('Server initialization failed: llama-server or model unavailable. Check server console and .env configuration.', 'error', 0);
      console.warn('[SERVER INIT ERROR] Connection closed (code 1011): server model load failed.');
      return; // Stop retrying on fatal server configuration failure
    }

    if (modelStatusBadge) { modelStatusBadge.className = 'diag-badge idle'; modelStatusBadge.innerHTML = '<span class="badge-dot"></span> Offline'; }
    if (modelReadyVal) modelReadyVal.textContent = 'Server disconnected';
    if (!demoModeActive) {
      clearFaceMetrics();
      clearVocalMetrics();
    }

    reconnectAttempts++;
    if (reconnectAttempts > MAX_RECONNECT_ATTEMPTS) {
      setStatus('disconnected', 'Connection Failed');
      updateDiagnostics();
      showToast('Could not connect to Parlor server after multiple attempts. Please ensure start.ps1 or Launch-Parlor.ps1 is running.', 'error', 0);
      console.error(`[WS RECONNECT] Aborted after ${MAX_RECONNECT_ATTEMPTS} attempts.`);
      return;
    }

    const delay = Math.min(MAX_RECONNECT_DELAY_MS, Math.round(BASE_RECONNECT_DELAY_MS * Math.pow(1.5, reconnectAttempts - 1)));
    setStatus('disconnected', `Reconnecting (${reconnectAttempts}/${MAX_RECONNECT_ATTEMPTS})...`);
    updateDiagnostics();
    showToast(`Disconnected from server — reconnecting in ${(delay / 1000).toFixed(0)}s...`, 'warning', delay + 400);
    reconnectTimer = setTimeout(connect, delay);
  };
  ws.onmessage = ({ data }) => {
    const msg = JSON.parse(data);
    // Keep the test harness replies only. Audio and tracking frames are transient.
    if (msg.type === 'test_wellness_cycle_result') {
      window.__wsReceivedMessages ??= [];
      window.__wsReceivedMessages.push(msg);
    }
    if (msg.type === 'error') {
      console.error('[SERVER ERROR]', msg.message);
      showToast(msg.message || 'Server error occurred', 'error', 10000);
      if (state === 'processing' || state === 'speaking') {
        goListening();
      }
      return;
    }
    if (msg.type === 'system_status') {
      const isModelReady = Boolean(msg.model_ready);
      lastModelReady = isModelReady;
      if (modelStatusBadge) {
        modelStatusBadge.className = isModelReady ? 'diag-badge live' : 'diag-badge warn';
        modelStatusBadge.innerHTML = `<span class="badge-dot"></span> ${isModelReady ? 'Ready' : 'Offline'}`;
      }
      if (diagLlm && state !== 'processing' && state !== 'speaking') {
        diagLlm.className = isModelReady ? 'diag-val ok' : 'diag-val error';
        diagLlm.textContent = isModelReady ? '🟢 Idle' : '🔴 Offline';
      }
      if (modelReadyVal) {
        modelReadyVal.textContent = isModelReady
          ? (msg.model_name || 'Running on this device')
          : 'Offline / unavailable';
      }
      if (schemaValidVal) {
        schemaValidVal.textContent = msg.schema_version || 'Diagnostics schema v1.0';
      }
      const schemaIcon = $('schemaCheckIcon');
      if (schemaIcon) {
        const schemaOk = msg.schema_valid !== false;
        schemaIcon.textContent = schemaOk ? '✓' : '⚪';
        schemaIcon.className = schemaOk ? 'check-icon' : 'check-icon neutral';
      }
      if (baselineActiveVal) {
        baselineActiveVal.textContent = msg.baseline_mode || 'calibrating (0/60 s)';
        const isUsed = Boolean(msg.baseline_active && msg.baseline_used);
        baselineActiveVal.className = isUsed ? 'verify-val ok' : 'verify-val neutral';
      }
      const baselineIcon = $('baselineCheckIcon');
      if (baselineIcon) {
        if (msg.baseline_active && msg.baseline_used) {
          baselineIcon.textContent = '✓';
          baselineIcon.className = 'check-icon';
        } else {
          baselineIcon.textContent = '⚪';
          baselineIcon.className = 'check-icon neutral';
        }
      }
      const rToggle = $('researchOptInToggle');
      if (rToggle && (msg.strict_local !== undefined || msg.research_configured !== undefined)) {
        const strictLocked = Boolean(msg.strict_local);
        const configured = msg.research_configured !== false;
        rToggle.checked = strictLocked ? false : Boolean(msg.research_opt_in && configured);
        rToggle.disabled = strictLocked || !configured;
        const row = rToggle.closest('.diag-row') || rToggle.parentElement;
        const sublabel = row && row.querySelector('.diag-sublabel');
        if (sublabel) {
          if (strictLocked) {
            sublabel.textContent = 'Strict local-only lock active — external research blocked';
          } else if (!configured) {
            sublabel.textContent = 'No API key configured — research mode unavailable';
          } else {
            sublabel.textContent = 'Sends spoken queries to external API for live web answers (Off by default)';
          }
        }
      }
      updatePrivacyBadge();
      return;
    }
    if (msg.type === 'wellness_snoozed') {
      startSnoozeCountdown(msg.minutes || 10);
      showToast(`Interventions snoozed for ${msg.minutes || 10} minutes`, 'warning', 4000);
      return;
    }
    if (msg.type === 'wellness_face_metrics') {
      if (!demoModeActive && !sessionEnded && cameraState !== 'off') updateFaceMetrics(msg.face || {});
      return;
    }
    if (msg.type === 'wellness_vocal_metrics') {
      if (!demoModeActive && !sessionEnded) updateVocalMetrics(msg.vocal || {});
      return;
    }
    if (msg.type === 'wellness_assessment' && msg.assessment) {
      if (!demoModeActive && !msg.assessment.is_simulated) {
        window.latestWellnessState = Object.assign({ _receivedAt: Date.now() }, msg.assessment);
        if (msg.assessment.trigger_decision) {
          studyPendingTriggerLatch = true;
        }
        updateWellnessOverview(msg.assessment, false);
      } else if (demoModeActive && msg.assessment.is_simulated) {
        updateWellnessOverview(msg.assessment, true);
      }
      return;
    }
    if (msg.type === 'intervention_triggered') {
      showInterventionCard(msg.intervention);
      return;
    }
    if (msg.type === 'text_delta') {
      if (ignoreIncomingAudio) return;
      appendAssistantText(msg.text);
    } else if (msg.type === 'turn_incomplete') {
      // The classifier judged the user unfinished — keep listening; if they
      // stay silent, flush the held audio so the model answers anyway.
      if (ignoreIncomingAudio) { ignoreIncomingAudio = false; return; }
      // Keep the pending bubble: the held audio is still this utterance,
      // and the eventual merged transcript will fill it.
      serverHoldingAudio = true;
      const bubble = pendingUserBubble();
      if (bubble) setBubbleMeta(bubble,
        `sounds unfinished (${Math.round((msg.p_complete ?? 0) * 100)}%) — still listening`);
      goListening();
      startFlushTimer();
    } else if (msg.type === 'transcript') {
      // The transcript line leads the model's reply, so what you said
      // appears while the response is still decoding.
      if (ignoreIncomingAudio) return;
      fillUserBubble(msg.transcription);
    } else if (msg.type === 'turn_final') {
      if (ignoreIncomingAudio) return;
      if (msg.proactive) {
        // Server-initiated delivery: its "transcript" is the model's own
        // echo, and there is no pending user bubble to fill or remove.
      } else if (!msg.spoke && !msg.transcription) {
        removePendingUserBubble();  // glitch/empty turn — nothing was heard
      } else {
        fillUserBubble(msg.transcription);
      }
      const t = msg.timings || {};
      lastTurnTimings = t;
      showTurnMetrics(t);
      if (t.llm_time) {
        setAssistantMeta(t);
      }
      currentAssistantEl = null;  // the next turn gets its own bubble
      if (!msg.spoke) goListening();  // no audio will follow
    } else if (msg.type === 'audio_start') {
      if (ignoreIncomingAudio) return;
      streamSampleRate = msg.sample_rate || 24000;
      startStreamPlayback();
    } else if (msg.type === 'audio_chunk') {
      if (ignoreIncomingAudio) return;
      queueAudioChunk(msg.audio);
    } else if (msg.type === 'audio_end') {
      audioEndReceived = true;
      if (ignoreIncomingAudio) {
        ignoreIncomingAudio = false;
        stopPlayback();
        goListening();
        return;
      }
      if (lastTurnTimings) {
        lastTurnTimings.tts_time = msg.tts_time;
        const lastAssistant = messagesDiv.querySelector('.msg.assistant:last-child');
        if (lastAssistant) {
          const breakdown = lastAssistant.querySelector('.timing-breakdown');
          if (breakdown && !breakdown.textContent.includes('tts')) {
            breakdown.textContent += ` · tts ${msg.tts_time}s`;
          }
        }
      }
      if (streamSources.length === 0 && state === 'speaking') {
        goListening();
      }
    } else if (msg.type === 'mode_changed') {
      setSessionMode(msg.mode);
    } else if (msg.type === 'delegation_started') {
      addDelegationChip(msg.id, msg.task);
    } else if (msg.type === 'delegation_parked') {
      // Finished, but delivery waits out translation mode — the chip must
      // stop implying work in progress.
      const chip = delegationChips.get(msg.id);
      if (chip) {
        chip.classList.add('parked');
        chip.querySelector('.task').textContent =
          'ready — ' + chip.querySelector('.task').textContent;
      }
    } else if (msg.type === 'delegation_resolved') {
      // The delivery turn follows immediately as a normal spoken turn —
      // give it a fresh assistant bubble, and show it as thinking (which
      // also arms the processing watchdog) if we were sitting idle.
      currentAssistantEl = null;
      removeDelegationChip(msg.id);
      if (state === 'listening') goProcessing();
    } else if (msg.type === 'timer_started') {
      addTimerChip(msg.id, msg.label, msg.seconds);
    } else if (msg.type === 'timer_resolved') {
      removeTimerChip(msg.id);
      if (!msg.cancelled) {
        // The ring follows immediately as a spoken turn, like a delivery.
        currentAssistantEl = null;
        if (state === 'listening') goProcessing();
      }
    } else if (msg.type === 'research_opt_in_changed') {
      const toggle = $('researchOptInToggle');
      if (toggle) {
        const strictLocked = Boolean(msg.strict_local);
        const configured = msg.configured !== false; // absent → assume configured (back-compat)
        toggle.checked = strictLocked ? false : Boolean(msg.enabled);
        toggle.disabled = strictLocked || !configured;
        const row = toggle.closest('.diag-row') || toggle.parentElement;
        const sublabel = row && row.querySelector('.diag-sublabel');
        if (sublabel) {
          if (strictLocked) {
            sublabel.textContent = 'Strict local-only lock active — external research blocked';
          } else {
            sublabel.textContent = configured
              ? 'Sends spoken queries to external API for live web answers (Off by default)'
              : 'No API key configured — research mode unavailable';
          }
        }
        if (strictLocked) {
          showToast('Blocked by server strict local-only lock: 100% on-device operation', 'warning', 4000);
        } else {
          showToast(
            Boolean(msg.enabled)
              ? 'Research Mode enabled: search queries may contact external frontier API'
              : 'Research Mode disabled: 100% on-device operation',
            Boolean(msg.enabled) ? 'warning' : 'success',
            4000
          );
        }
      }
    }
  };
}

// ── Streamed assistant message helpers ──
const LOADING_DOTS = '<span class="loading-dots"><span></span><span></span><span></span></span>';
let currentAssistantEl = null;
let currentAssistantBodyEl = null;

function updateConversationCount() {
  if (!messagesDiv) return;
  const count = messagesDiv.querySelectorAll('.msg').length;
  const emptyPrompt = messagesDiv.querySelector('.transcript-empty-prompt');
  if (emptyPrompt) emptyPrompt.hidden = count > 0;
  if (msgCountBadge) {
    msgCountBadge.textContent = `${count} ${count === 1 ? 'message' : 'messages'}`;
  }
}

let lastTurnTimings = null;
let currentSessionMode = 'conversation';

const USER_AVATAR_SVG = '<span class="sender-badge user-badge" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" width="13" height="13"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg></span>';
const PARLOR_AVATAR_SVG = '<span class="sender-badge parlor-badge" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" width="13" height="13"><path d="M12 4.5c-4.14 0-7.5 3.36-7.5 7.5v3a2 2 0 0 0 2 2h1v-5H6.2A5.8 5.8 0 0 1 12 6.5a5.8 5.8 0 0 1 5.8 5.5H16.5v5h1a2 2 0 0 0 2-2v-3c0-4.14-3.36-7.5-7.5-7.5z"/></svg></span>';

function stripProtocolMarkers(text) {
  if (!text) return text;
  return text.replace(/###\s*TRANSCRIPT\s*:[^\n]*\n?/gi, '')
    .replace(/###\s*RESPONSE\s*:[^\n]*\n?/gi, '')
    .replace(/###[A-Z_-]+:[^\n]*\n?/gi, '')
    .replace(/^#{1,3}[^\n]*\n?/gm, '');
}

function appendAssistantText(text) {
  if (!text) return;
  if (!currentAssistantEl) {
    currentAssistantEl = document.createElement('div');
    currentAssistantEl.className = 'msg assistant';
    currentAssistantEl._rawText = '';
    currentAssistantEl.innerHTML = `<div class="msg-sender">${PARLOR_AVATAR_SVG}<span>Parlor</span></div><div class="msg-content"><span class="body"></span></div>`;
    currentAssistantBodyEl = currentAssistantEl.querySelector('.body');
    messagesDiv.appendChild(currentAssistantEl);
    updateConversationCount();
  }
  currentAssistantEl._rawText = (currentAssistantEl._rawText || '') + text;
  const display = stripProtocolMarkers(currentAssistantEl._rawText).replace(/^\n+/, '');
  currentAssistantBodyEl.textContent = display;
  messagesDiv.scrollTop = messagesDiv.scrollHeight;
}

function setAssistantMeta(timingData) {
  if (!currentAssistantEl) return;
  const target = currentAssistantEl.querySelector('.msg-content') || currentAssistantEl;
  let meta = target.querySelector('.meta');
  if (!meta) {
    meta = document.createElement('div');
    meta.className = 'meta';
    target.appendChild(meta);
  }
  let breakdown = '';
  if (typeof timingData === 'object' && timingData !== null) {
    const parts = [];
    if (timingData.ttfa_s) parts.push(`first audio ${timingData.ttfa_s}s`);
    if (timingData.llm_time) parts.push(`model ${timingData.llm_time}s`);
    if (timingData.tts_time) parts.push(`tts ${timingData.tts_time}s`);
    breakdown = parts.join(' · ');
  } else if (typeof timingData === 'string') {
    breakdown = timingData;
  }
  if (breakdown) {
    meta.innerHTML = `
      <details class="turn-timing-toggle">
        <summary>Timing details</summary>
        <span class="timing-breakdown">${breakdown}</span>
      </details>
    `;
  }
}

// ── Session mode (server-driven; the chip's stop button is the escape
// hatch for when the spoken exit command gets misheard) ──
const MODE_LABELS = {
  conversation: 'Conversation',
  translate: 'Translating → English',
  listen: 'Just listening'
};

function setSessionMode(mode) {
  currentSessionMode = mode;
  const chip = $('modeChip');
  const label = $('modeLabel');
  const stopBtn = $('modeStop');
  if (chip) {
    chip.hidden = false;
    chip.className = `mode-chip mode-${mode}`;
  }
  if (label) {
    label.textContent = MODE_LABELS[mode] || mode;
  }
  if (stopBtn) {
    stopBtn.hidden = (mode === 'conversation');
  }
}

// ── Delegation chips: a background research task in flight, shown until
// its answer arrives as a normal spoken turn. ──
const delegationChips = new Map();

function addDelegationChip(id, task) {
  const div = document.createElement('div');
  div.className = 'delegation-chip';
  div.innerHTML = `${LOADING_DOTS}<span class="task"></span>`;
  div.querySelector('.task').textContent = task;
  messagesDiv.appendChild(div);
  messagesDiv.scrollTop = messagesDiv.scrollHeight;
  delegationChips.set(id, div);
}

function removeDelegationChip(id) {
  const chip = delegationChips.get(id);
  delegationChips.delete(id);
  if (chip) chip.remove();
}

// ── Timer chips: a running countdown with a cancel button; the ring
// arrives later as a normal spoken turn (timer_resolved precedes it). ──
const timerChips = new Map();  // id → { el, deadline }
let timerTicker = null;

function addTimerChip(id, label, seconds) {
  const div = document.createElement('div');
  div.className = 'timer-chip';
  div.innerHTML = '<span class="countdown"></span><span class="task"></span>' +
    '<button class="timer-cancel" title="Cancel timer">✕</button>';
  div.querySelector('.task').textContent = label;
  div.querySelector('.timer-cancel').onclick = () => wsSend({ type: 'cancel_timer', id });
  messagesDiv.appendChild(div);
  messagesDiv.scrollTop = messagesDiv.scrollHeight;
  timerChips.set(id, { el: div, deadline: Date.now() + seconds * 1000 });
  if (!timerTicker) timerTicker = setInterval(tickTimers, 500);
  tickTimers();
}

function removeTimerChip(id) {
  const chip = timerChips.get(id);
  timerChips.delete(id);
  if (chip) chip.el.remove();
}

function clearTimerChips() {
  timerChips.forEach(({ el }) => el.remove());
  timerChips.clear();
}

function tickTimers() {
  // The ticker stops itself once the last chip is gone, so removing one is
  // just a map delete. Countdowns clamp at 0:00 — a ring parked behind a
  // busy floor shows a finished countdown until the announcement lands.
  if (!timerChips.size) { clearInterval(timerTicker); timerTicker = null; return; }
  timerChips.forEach(({ el, deadline }) => {
    const left = Math.max(0, Math.ceil((deadline - Date.now()) / 1000));
    el.querySelector('.countdown').textContent =
      `${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')}`;
  });
}

function pendingUserBubble() {
  const userMsgs = messagesDiv.querySelectorAll('.msg.user');
  const last = userMsgs[userMsgs.length - 1];
  return last && last.querySelector('.loading-dots') ? last : null;
}

function removePendingUserBubble() {
  const bubble = pendingUserBubble();
  if (bubble) bubble.remove();
  updateConversationCount();
}

// One pending bubble per utterance-group: a continuation after a hold (or a
// flush) belongs to the same bubble the first segment created. The base
// meta ('with camera') is kept in dataset so later info can extend it.
function addUserLoadingBubble(meta = '') {
  if (pendingUserBubble()) return;
  addMessage('user', LOADING_DOTS, meta).dataset.base = meta;
  updateConversationCount();
}

function setBubbleMeta(bubble, extra) {
  const parts = [bubble.dataset.base, extra].filter(Boolean);
  let meta = bubble.querySelector('.meta');
  if (!parts.length) { if (meta) meta.remove(); return; }
  if (!meta) {
    meta = document.createElement('div');
    meta.className = 'meta';
    bubble.appendChild(meta);
  }
  meta.textContent = parts.join(' · ');
}

// Replace the last user bubble's loading dots with the heard words (no-op
// if already filled — the early 'transcript' frame wins over turn_final's
// copy). Also clears any 'sounds unfinished' hold meta: the turn resolved.
function fillUserBubble(transcription) {
  const bubble = pendingUserBubble();
  if (!bubble) return;
  const body = bubble.querySelector('.body') || bubble;
  const clean = stripProtocolMarkers(transcription || '').trim();
  body.textContent = clean || '…';
  setBubbleMeta(bubble, '');
  updateConversationCount();
}

// ── Flush timer: an incomplete turn went quiet — have the model answer the
// held audio anyway (it asks the user to continue if the words really are
// unfinished). Self-limiting: one flush per hold. serverHoldingAudio tracks
// the held state so a cleared timer (VAD misfire, barge-in) can re-arm —
// otherwise a cough after a false hold strands the question in silence.
let flushTimer = null;
let serverHoldingAudio = false;

function startFlushTimer() {
  clearFlushTimer();
  flushTimer = setTimeout(() => {
    flushTimer = null;
    // Never flush over live speech — that utterance will consume the held
    // audio itself when it ends.
    if (state === 'listening' && !speechActive && wsOpen()) {
      serverHoldingAudio = false;
      currentAssistantEl = null;
      ignoreIncomingAudio = false;
      addUserLoadingBubble();
      setBubbleMeta(pendingUserBubble(), '');  // hold resolved — drop its meta
      wsSend({ type: 'flush' });
      goProcessing();
    }
  }, 2500);
}

function clearFlushTimer() {
  if (flushTimer) { clearTimeout(flushTimer); flushTimer = null; }
}

function setStatus(cls, text) { statusEl.className = `status-pill ${cls}`; statusEl.textContent = text; }

// ── Camera ──
const VIDEO_CONSTRAINTS = { width: { ideal: 1280 }, height: { ideal: 720 }, facingMode: 'user' };
const AUDIO_CONSTRAINTS = { echoCancellation: true, noiseSuppression: true, autoGainControl: true };
const CAMERA_ICON_SVG = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" width="16" height="16"><path d="M23 7l-7 5 7 5V7z"/><rect x="1" y="5" width="15" height="14" rx="2" ry="2"/></svg>';
const CAMERA_OFF_SVG = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" width="16" height="16"><path d="M16 16v1a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2h2m5.66 0H14a2 2 0 0 1 2 2v3.34l1 1L23 7v10"/><line x1="1" y1="1" x2="23" y2="23"/></svg>';
let videoFrameHookStarted = false;

function startVideoFrameCounter() {
  if (!video || videoFrameHookStarted) return;
  if (typeof video.requestVideoFrameCallback !== 'function') return;
  videoFrameHookStarted = true;
  const onFrame = () => {
    if (cameraState === 'live' && cameraEnabled && !video.paused) {
      videoFrameTimestamps.push(performance.now());
    }
    video.requestVideoFrameCallback(onFrame);
  };
  video.requestVideoFrameCallback(onFrame);
}

let audioTrack = null;

function checkAudioTrackMuteState() {
  if (!mediaStream) return false;
  const audioTracks = mediaStream.getAudioTracks();
  if (!audioTracks.length) return false;
  const track = audioTracks[0];
  return track.muted || !track.enabled;
}

function updateMicMuteUI(muted) {
  if (muted) {
    setStatus('muted', 'Mic Muted');
    setState('muted');
    console.warn('[MIC MUTE DETECTED] Hardware/OS mic track is MUTED! Pausing speech detection.');
  } else {
    setStatus('connected', 'Connected');
    if (state !== 'loading') setState('listening');
    console.log('[MIC UNMUTE DETECTED] Mic track is active and unmuted.');
  }
}

function setupAudioTrackListeners(track) {
  if (!track) return;
  audioTrack = track;
  track.onmute = () => {
    updateMicMuteUI(true);
    updateDiagnostics();
    showToast('Microphone is muted — check input device or OS settings', 'warning');
  };
  track.onunmute = () => {
    updateMicMuteUI(false);
    updateDiagnostics();
    showToast('Microphone unmuted and active', 'success', 3000);
  };
  track.onended = () => {
    setStatus('disconnected', 'Mic Disconnected');
    setState('muted');
    updateDiagnostics();
    showToast('Microphone device disconnected', 'error');
  };
}

// ── Camera State Machine ──
// States: 'off' | 'requesting' | 'live' | 'denied' | 'busy' | 'no_device' | 'blocked_autoplay' | 'error'
let cameraState = 'off';
let currentCameraState = 'off';

function setCameraState(newState, detail = '') {
  cameraState = newState;
  currentCameraState = newState;
  viewportWrap.dataset.camera = newState;
  cameraEnabled = (newState === 'live');
  const placeholder = $('cameraPlaceholder');
  const placeholderTitle = $('placeholderTitle');
  const placeholderSubtext = $('placeholderSubtext');
  const liveBadge = $('videoLiveBadge');
  const liveText = $('videoLiveText');
  const toggleBtn = $('cameraToggle');

  console.log(`[CAMERA STATE] Transitioned to: ${newState} (detail: ${detail})`);

  if (newState === 'live') {
    if (placeholder) {
      placeholder.hidden = true;
      placeholder.classList.add('hidden');
    }
    if (video) {
      video.style.opacity = '1';
      video.style.display = 'block';
    }
    if (liveBadge) {
      liveBadge.className = 'video-overlay-badge active';
    }
    if (liveText) {
      liveText.textContent = 'CAMERA ON';
    }
    if (toggleBtn) {
      toggleBtn.className = 'ctrl-btn camera-toggle active';
      toggleBtn.setAttribute('aria-pressed', 'true');
      toggleBtn.innerHTML = `${CAMERA_ICON_SVG}<span id="cameraToggleText">Camera on</span>`;
    }
    startVideoFrameCounter();
    scheduleLiveFaceTrack(40);
  } else {
    // Non-live states require placeholder visible
    videoFrameTimestamps = [];
    trackerFrameTimestamps = [];
    if (faceTrackTimer) {
      clearTimeout(faceTrackTimer);
      faceTrackTimer = null;
    }
    faceTrackInFlight = false;
    if (placeholder) {
      placeholder.hidden = false;
      placeholder.classList.remove('hidden');
    }
    if (video) {
      try { video.pause(); } catch (e) { }
      video.style.opacity = '0.15';
    }
    if (toggleBtn) {
      toggleBtn.className = 'ctrl-btn camera-toggle';
      toggleBtn.setAttribute('aria-pressed', 'false');
      toggleBtn.innerHTML = `${CAMERA_OFF_SVG}<span id="cameraToggleText">Camera off</span>`;
    }

    if (newState === 'off') {
      if (liveBadge) liveBadge.className = 'video-overlay-badge off';
      if (liveText) liveText.textContent = 'CAMERA OFF';
      if (sessionEnded) {
        if (placeholderTitle) placeholderTitle.textContent = 'Session Ended';
        if (placeholderSubtext) placeholderSubtext.innerHTML = 'Camera and microphone devices released.<br><button id="btnPlaceholderStart" class="btn-placeholder-action primary">Start New Session</button>';
      } else {
        if (placeholderTitle) placeholderTitle.textContent = 'Camera Paused';
        if (placeholderSubtext) placeholderSubtext.innerHTML = 'Webcam monitoring paused by user.<br><button id="btnPlaceholderStart" class="btn-placeholder-action primary">Turn Camera On</button>';
      }
    } else if (newState === 'requesting') {
      if (liveBadge) liveBadge.className = 'video-overlay-badge warning';
      if (liveText) liveText.textContent = 'CONNECTING...';
      if (placeholderTitle) placeholderTitle.textContent = 'Requesting Camera Access';
      if (placeholderSubtext) placeholderSubtext.textContent = 'Please confirm the camera permission prompt in your browser.';
    } else if (newState === 'denied') {
      if (liveBadge) liveBadge.className = 'video-overlay-badge error';
      if (liveText) liveText.textContent = 'ACCESS DENIED';
      if (placeholderTitle) placeholderTitle.textContent = 'Camera Permission Denied';
      if (placeholderSubtext) placeholderSubtext.innerHTML = 'Allow camera access in your browser’s site settings, then reload this page.';
    } else if (newState === 'busy') {
      if (liveBadge) liveBadge.className = 'video-overlay-badge error';
      if (liveText) liveText.textContent = 'CAMERA BUSY';
      if (placeholderTitle) placeholderTitle.textContent = 'Camera Device In Use';
      if (placeholderSubtext) placeholderSubtext.innerHTML = 'Close other apps using your camera.<br><span class="placeholder-action"><button id="btnPlaceholderRetry" class="btn-placeholder-action">Retry Camera</button></span>';
    } else if (newState === 'no_device') {
      if (liveBadge) liveBadge.className = 'video-overlay-badge error';
      if (liveText) liveText.textContent = 'NO WEBCAM';
      if (placeholderTitle) placeholderTitle.textContent = 'No Webcam Found';
      if (placeholderSubtext) placeholderSubtext.innerHTML = 'No camera device detected on this system.<br><span class="placeholder-action">Connect a USB webcam or continue in voice-only mode.</span>';
    } else if (newState === 'blocked_autoplay') {
      if (liveBadge) liveBadge.className = 'video-overlay-badge warning';
      if (liveText) liveText.textContent = 'PREVIEW PAUSED';
      if (placeholderTitle) placeholderTitle.textContent = 'Autoplay Blocked';
      if (placeholderSubtext) placeholderSubtext.innerHTML = 'Your browser requires a user gesture to display the live video stream.<br><button id="btnPlaceholderPlay" class="btn-placeholder-action primary">Start Camera Preview</button>';
    } else {
      if (liveBadge) liveBadge.className = 'video-overlay-badge error';
      if (liveText) liveText.textContent = 'CAMERA ERROR';
      if (placeholderTitle) placeholderTitle.textContent = 'Webcam Error';
      if (placeholderSubtext) placeholderSubtext.innerHTML = 'Unable to start the webcam.<br><button id="btnPlaceholderRetry" class="btn-placeholder-action">Retry Camera</button>';
    }

    const btnStart = $('btnPlaceholderStart');
    if (btnStart) btnStart.onclick = () => startCamera();
    const btnPlay = $('btnPlaceholderPlay');
    if (btnPlay) btnPlay.onclick = () => {
      if (video) video.play().then(() => verifyCameraLiveState()).catch(() => { });
    };
    const btnRetry = $('btnPlaceholderRetry');
    if (btnRetry) btnRetry.onclick = () => startCamera();

    clearFaceMetrics();
  }
  updateFaceRailStatus();
}

function verifyCameraLiveState() {
  if (!mediaStream) {
    setCameraState('off');
    return;
  }
  const videoTracks = mediaStream.getVideoTracks();
  if (!videoTracks.length) {
    setCameraState('off');
    return;
  }
  const track = videoTracks[0];
  if (track.readyState !== 'live' || track.muted || !track.enabled) {
    setCameraState('off', 'track not live/enabled');
    return;
  }
  if (!video || video.paused || video.videoWidth === 0) {
    if (video && video.paused) {
      video.play().then(() => {
        if (video.videoWidth > 0) {
          setCameraState('live');
        } else {
          video.onloadedmetadata = () => setCameraState('live');
        }
      }).catch(err => {
        console.warn('Video play blocked:', err);
        setCameraState('blocked_autoplay');
      });
    }
    return;
  }
  setCameraState('live');
}

let vadScripts;
function loadVadScripts() {
  if (window.vad?.MicVAD) return Promise.resolve();
  if (!vadScripts) {
    const load = src => new Promise((resolve, reject) => {
      const script = document.createElement('script');
      script.src = src;
      script.onload = resolve;
      script.onerror = () => { script.remove(); reject(new Error('Failed loading ' + src)); };
      document.head.appendChild(script);
    });
    vadScripts = (window.ort ? Promise.resolve() : load('/static/vendor/ort.min.js'))
      .then(() => load('/static/vendor/bundle.min.js'))
      .catch(error => { vadScripts = null; throw error; });
  }
  return vadScripts;
}

async function initVadIfNeeded() {
  if (myvad || !mediaStream || !mediaStream.getAudioTracks().length) return;
  const track = mediaStream.getAudioTracks()[0];
  try {
    await loadVadScripts();
    if (myvad || sessionEnded || track.readyState !== 'live') return;
    const instance = await vad.MicVAD.new({
      getStream: async () => new MediaStream([track]),
      positiveSpeechThreshold: 0.5,
      negativeSpeechThreshold: 0.25,
      redemptionMs: 300,
      minSpeechMs: 300,
      preSpeechPadMs: 500,
      onSpeechStart: handleSpeechStart,
      onSpeechEnd: handleSpeechEnd,
      onVADMisfire: () => {
        framePrefetched = false;
        speechActive = false;
        if (serverHoldingAudio) startFlushTimer();
        if (state === 'listening') goListening();
      },
      onFrameProcessed: (probs, frame) => handleVadFrame(probs, Float32Array.from(frame)),
      onnxWASMBasePath: "/static/vendor/",
      baseAssetPath: "/static/vendor/",
    });
    if (myvad || sessionEnded || track.readyState !== 'live') {
      instance.destroy?.();
      return;
    }
    await instance.start();
    if (sessionEnded || track.readyState !== 'live' || myvad) {
      instance.destroy?.();
      return;
    }
    myvad = instance;
    updateDiagnostics();
  } catch (e) {
    console.error('VAD init failed:', e);
    showToast('Failed to initialize VAD engine', 'error');
  }
}

function attachMicVisualizer() {
  if (!mediaStream || !mediaStream.getAudioTracks().length) return;
  ensureAudioCtx();
  if (!audioCtx || !analyser) return;
  if (audioCtx.state === 'suspended') {
    audioCtx.resume().catch(() => { });
  }
  if (!micSource) {
    try {
      micSource = audioCtx.createMediaStreamSource(mediaStream);
      micSource.connect(analyser);
    } catch (_) { }
  }
}

let cameraRequest = 0;
async function startCamera() {
  const request = ++cameraRequest;
  const cancelled = () => sessionEnded || cameraRequest !== request;
  sessionEnded = false;
  setCameraState('requesting');
  const existingAudioTracks = mediaStream ? mediaStream.getAudioTracks().filter(t => t.readyState === 'live') : [];
  const needAudio = existingAudioTracks.length === 0;
  try {
    const newStream = await navigator.mediaDevices.getUserMedia({
      video: VIDEO_CONSTRAINTS,
      audio: needAudio ? AUDIO_CONSTRAINTS : false,
    });
    if (cancelled()) {
      newStream.getTracks().forEach(t => t.stop());
      return;
    }
    mediaStream?.getVideoTracks().forEach(t => t.stop());
    if (!needAudio && existingAudioTracks.length) {
      mediaStream = new MediaStream([...newStream.getVideoTracks(), ...existingAudioTracks]);
    } else {
      mediaStream = newStream;
    }
    video.srcObject = mediaStream;

    const videoTracks = mediaStream.getVideoTracks();
    if (videoTracks.length) {
      const vTrack = videoTracks[0];
      vTrack.onended = () => {
        if (!sessionEnded) {
          setCameraState('off', 'video track ended');
          showToast('Camera device disconnected', 'warning');
        }
      };
      vTrack.onmute = () => {
        setCameraState('busy', 'video track muted/busy');
      };
      vTrack.onunmute = () => {
        verifyCameraLiveState();
      };
    }

    try {
      await video.play();
    } catch (playErr) {
      if (cancelled()) return;
      console.warn('[CAMERA] Autoplay blocked:', playErr);
      setCameraState('blocked_autoplay');
    }

    if (cancelled()) return;
    if (video.readyState >= HTMLMediaElement.HAVE_METADATA && video.videoWidth > 0 && !video.paused) {
      initLandmarkCanvas();
      setCameraState('live');
    } else {
      video.onloadedmetadata = () => {
        initLandmarkCanvas();
      };
      video.onloadeddata = () => {
        if (cancelled()) return;
        initLandmarkCanvas();
        if (!video.paused && video.videoWidth > 0) setCameraState('live');
      };
      setTimeout(() => {
        if (!cancelled() && video && video.videoWidth > 0 && !video.paused) {
          initLandmarkCanvas();
          setCameraState('live');
        }
      }, 350);
    }
  } catch (e) {
    if (cancelled()) return;
    console.warn('Video+audio getUserMedia failed:', e.name, e.message);
    const errName = e.name || '';
    if (errName === 'NotAllowedError' || errName === 'PermissionDeniedError') {
      setCameraState('denied');
    } else if (errName === 'NotReadableError' || errName === 'TrackStartError') {
      setCameraState('busy');
    } else if (errName === 'NotFoundError' || errName === 'DevicesNotFoundError') {
      setCameraState('no_device');
    } else {
      setCameraState('error', e.message);
    }

    if (needAudio) {
      try {
        const audioStream = await navigator.mediaDevices.getUserMedia({ audio: AUDIO_CONSTRAINTS });
        if (cancelled()) {
          audioStream.getTracks().forEach(t => t.stop());
          return;
        }
        mediaStream = audioStream;
        showToast('Camera unavailable — continuing in audio-only mode', 'warning', 6000);
      } catch (audioErr) {
        if (cancelled()) return;
        console.error('Audio-only getUserMedia failed:', audioErr.message);
        setStatus('disconnected', 'Mic Access Denied');
        setState('muted');
        updateDiagnostics();
        showToast('Microphone access required — check browser permissions or input device connection', 'error', 10000);
        return;
      }
    }
  }

  const audioTracks = mediaStream ? mediaStream.getAudioTracks() : [];
  if (audioTracks.length > 0) {
    const track = audioTracks[0];
    setupAudioTrackListeners(track);
    attachMicVisualizer();
    await initVadIfNeeded();
    if (cancelled()) return;
    if (checkAudioTrackMuteState()) {
      updateMicMuteUI(true);
    } else if (state === 'loading' || state === 'muted') {
      setState('listening');
      setStatus(wsOpen() ? 'connected' : 'disconnected', wsOpen() ? 'Connected' : 'Disconnected');
    }
  } else {
    setStatus('disconnected', 'No Mic Device');
    setState('muted');
    showToast('No microphone device found on system', 'error', 10000);
  }
  updateDiagnostics();
}

function isFrameSane(canvas, ctx) {
  if (!canvas || canvas.width < 32 || canvas.height < 32) return false;
  try {
    const sampleW = 32;
    const sampleH = 24;
    const testCanvas = document.createElement('canvas');
    testCanvas.width = sampleW;
    testCanvas.height = sampleH;
    const testCtx = testCanvas.getContext('2d');
    testCtx.drawImage(canvas, 0, 0, sampleW, sampleH);
    const imgData = testCtx.getImageData(0, 0, sampleW, sampleH).data;
    let sum = 0, sumSq = 0, n = 0;
    for (let i = 0; i < imgData.length; i += 4) {
      const luma = 0.299 * imgData[i] + 0.587 * imgData[i + 1] + 0.114 * imgData[i + 2];
      sum += luma;
      sumSq += luma * luma;
      n++;
    }
    const mean = sum / n;
    const variance = (sumSq / n) - (mean * mean);
    const stdDev = Math.sqrt(Math.max(0, variance));
    window.lastFrameLumaMean = mean;
    window.lastFrameLumaStd = stdDev;
    return stdDev >= 5.0;
  } catch (e) {
    return true;
  }
}

function captureFrame() {
  if (cameraState !== 'live' || !cameraEnabled || !video || !video.videoWidth || video.paused) {
    return null;
  }
  const canvas = document.createElement('canvas');
  const targetWidth = Math.min(640, video.videoWidth);
  const scale = targetWidth / video.videoWidth;
  canvas.width = targetWidth;
  canvas.height = Math.round(video.videoHeight * scale);
  const ctx = canvas.getContext('2d');
  ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
  if (!isFrameSane(canvas, ctx)) {
    console.warn('[CAMERA] Captured frame failed sanity check (blank/uniform/zero-size), clearing stale face state.');
    if (!demoModeActive && lastFaceDetectionState === 'face') {
      updateFaceMetrics({ face_detected: false });
    }
    return null;
  }
  return canvas.toDataURL('image/jpeg', 0.80).split(',')[1];
}

let liveVocalFrames = [];

function scheduleLiveFaceTrack(delayMs = 80) {
  if (faceTrackTimer) {
    clearTimeout(faceTrackTimer);
    faceTrackTimer = null;
  }
  if (cameraState !== 'live' || !cameraEnabled || sessionEnded || !isDocumentVisible) {
    return;
  }
  faceTrackTimer = setTimeout(() => {
    faceTrackTimer = null;
    if (cameraState !== 'live' || !cameraEnabled || sessionEnded || !isDocumentVisible) return;
    if (!wsOpen()) {
      scheduleLiveFaceTrack(400);
      return;
    }
    if (faceTrackInFlight) {
      scheduleLiveFaceTrack(80);
      return;
    }
    const frame = captureFrame();
    if (!frame) {
      scheduleLiveFaceTrack(180);
      return;
    }
    faceTrackInFlight = true;
    if (faceTrackFailSafeTimer) clearTimeout(faceTrackFailSafeTimer);
    faceTrackFailSafeTimer = setTimeout(() => {
      faceTrackInFlight = false;
      scheduleLiveFaceTrack(120);
    }, 900);
    wsSend({ type: 'wellness_telemetry', image: frame });
    const nextCadence = (speechActive || state === 'processing') ? 260 : 85;
    scheduleLiveFaceTrack(nextCadence);
  }, delayMs);
}

// ── VAD Handlers ──
let speakingStartedAt = 0;
let framePrefetched = false; // server holds an unconsumed camera frame
const BARGE_IN_GRACE_MS = 800; // Ignore VAD triggers shortly after TTS starts (echo)

// ── Speech chunk streaming ──
// While the user talks, ship ~3s audio chunks so the server can prefill
// them into the LLM cache; at speech end only the tail remains to process.
const CHUNK_SECONDS = 3.0;
const PRE_FRAMES = 16; // ~512ms of pre-speech context
let uttFrames = [];    // frames of the current utterance
let preFrames = [];    // rolling pre-speech buffer
let uttSamplesSent = 0;
let chunkSeq = 0;
let speechActive = false;

// Barge-in gate: BARGE_HITS of the last BARGE_WINDOW frames must read as
// speech (≈200-320ms of mostly-speech). It must be SUSTAINED, not a single
// loud frame, or the mic catching our own TTS interrupts the reply (echo) —
// but real speech dips at every consonant and word boundary, so a
// consecutive-frames counter never fires on a live mic.
const BARGE_WINDOW = 10;
const BARGE_HITS = 6;
const BARGE_SPEECH_P = 0.85;
let bargeWindow = []; // 1/0 per recent frame, while TTS plays

let vadFrameCount = 0;
let silentListeningFrames = 0;
let stuckToastShown = false;
let studyAudioFrames = [];

function isStudyTelemetryActive() {
  if (window.studySessionActive) return true;
  if (typeof studySessionState !== 'undefined' && studySessionState.stage === 'quality') {
    const modal = document.getElementById('studyModal');
    return Boolean(modal && !modal.hidden);
  }
  return false;
}

function handleVadFrame(probs, frame) {
  vadFrameCount++;
  const speechProb = probs ? (probs.isSpeech ?? 0) : 0;
  let sum = 0;
  for (let i = 0; i < frame.length; i++) sum += frame[i] * frame[i];
  const rms = Math.sqrt(sum / frame.length);

  // Study Mode Telemetry-Only Audio Streaming:
  // Stream 1.5s PCM audio telemetry chunks without invoking conversational LLM/TTS turns.
  if (isStudyTelemetryActive()) {
    const audioTrackEnabled = !checkAudioTrackMuteState();
    if (audioTrackEnabled && wsOpen()) {
      studyAudioFrames.push(frame);
      if (totalSamples(studyAudioFrames) >= 24000) { // >= 1.5s @ 16kHz
        const combined = concatFrames(studyAudioFrames);
        studyAudioFrames = [];
        wsSend({ type: 'wellness_telemetry', audio: float32ToWavBase64(combined) });
      }
    } else {
      studyAudioFrames = [];
    }
    return;
  }

  // Stuck-state check: 30s in listening with near-zero RMS volume
  if (state === 'listening' && rms < 0.005 && speechProb < 0.25) {
    silentListeningFrames++;
    if (silentListeningFrames >= 1000 && !stuckToastShown) { // ~30s (1000 frames @ 30ms)
      stuckToastShown = true;
      showToast("Not hearing anything — check that your microphone isn't muted.", 'warning', 10000);
    }
  } else if (speechProb > 0.4 || rms > 0.01) {
    silentListeningFrames = 0;
    stuckToastShown = false;
  }

  if (vadFrameCount % 30 === 0 || speechProb > 0.3 || rms > 0.005) {
    const thresh = (myvad && myvad.options) ? myvad.options.positiveSpeechThreshold : 0.5;
    console.log(`[MIC METER] Frame #${vadFrameCount} | RMS Vol: ${rms.toFixed(4)} | SpeechProb: ${speechProb.toFixed(3)} | Thresh: ${thresh} | State: ${state}`);
  }

  if (state === 'speaking') {
    bargeWindow.push(probs && probs.isSpeech > BARGE_SPEECH_P ? 1 : 0);
    if (bargeWindow.length > BARGE_WINDOW) bargeWindow.shift();
    if (bargeWindow.reduce((a, b) => a + b, 0) >= BARGE_HITS) {
      bargeWindow = [];
      triggerBargeIn();
    }
    return;
  }
  bargeWindow = [];
  if (speechActive && state === 'listening') {
    // Watchdog: barge-in starts capture outside the VAD's own state machine
    // (startUtteranceCapture in triggerBargeIn). If the VAD never actually
    // enters speech — an echo burst in the (BARGE_SPEECH_P, 0.92] band can
    // trip the gate alone — no speech-end will ever arrive, and without
    // this reset we'd stream silence chunks to the server forever.
    phantomQuiet = probs && probs.isSpeech < 0.25 ? phantomQuiet + 1 : 0;
    if (phantomQuiet >= 30) {  // ~1s below the negative threshold
      phantomQuiet = 0;
      speechActive = false;
      uttFrames = [];
      uttSamplesSent = 0;
      // The barge-in was a false alarm: re-announce idle so the server's
      // interrupted flag doesn't strand a queued delegation delivery.
      goListening();
      console.log('phantom capture reset (no speech after barge-in)');
      return;
    }
    uttFrames.push(frame);
    // Also stream periodic 1.1s vocal telemetry slices so Voice signals stay responsive live
    if (!checkAudioTrackMuteState() && wsOpen()) {
      liveVocalFrames.push(frame);
      if (totalSamples(liveVocalFrames) >= 17600) {
        const slice = concatFrames(liveVocalFrames);
        liveVocalFrames = [];
        wsSend({ type: 'wellness_telemetry', audio: float32ToWavBase64(slice) });
      }
    }
    const total = totalSamples(uttFrames);
    if (total - uttSamplesSent >= CHUNK_SECONDS * 16000) sendSpeechChunk(total);
  } else if (!speechActive) {
    liveVocalFrames = [];
    phantomQuiet = 0;
    preFrames.push(frame);
    if (preFrames.length > PRE_FRAMES) preFrames.shift();
  }
}

function totalSamples(frames) {
  let total = 0;
  for (const f of frames) total += f.length;
  return total;
}

function concatFrames(frames) {
  const out = new Float32Array(totalSamples(frames));
  let off = 0;
  for (const f of frames) { out.set(f, off); off += f.length; }
  return out;
}

function sendSpeechChunk(upTo) {
  if (!wsOpen()) return;
  const chunk = concatFrames(uttFrames).subarray(uttSamplesSent, upTo);
  if (chunk.length < 4800) return; // <300ms — not worth a priming request
  wsSend({ type: 'speech_chunk', seq: chunkSeq++, audio: float32ToWavBase64(chunk) });
  uttSamplesSent = upTo;
}

let phantomQuiet = 0; // capture frames below the negative VAD threshold

function startUtteranceCapture() {
  phantomQuiet = 0;
  speechActive = true;
  uttFrames = [...preFrames];
  uttSamplesSent = 0;
  chunkSeq = 0;
}

// Send the camera frame the moment speech STARTS: the server prefills the
// image tokens while the user is still talking, so the audio turn only pays
// for the audio (~75% faster first token on camera turns).
function prefetchFrame() {
  if (framePrefetched || !cameraEnabled || !wsOpen()) return;
  const image = captureFrame();
  if (!image) return;
  wsSend({ type: 'frame', image });
  framePrefetched = true;
}

function handleSpeechStart() {
  if (isStudyTelemetryActive()) {
    speechActive = false;
    framePrefetched = false;
    return;
  }
  console.log(`[STAGE 1] [VAD START] Speech started (state=${state}, speechActive=${speechActive})`);
  if (checkAudioTrackMuteState()) {
    updateMicMuteUI(true);
    return;
  }
  clearFlushTimer();
  if (state === 'listening') { prefetchFrame(); startUtteranceCapture(); }
  else { console.warn(`[STAGE 1] [VAD START IGNORED] State is ${state}, expected 'listening'`); }
}

function triggerBargeIn() {
  if (Date.now() - speakingStartedAt < BARGE_IN_GRACE_MS) {
    console.log('Barge-in suppressed (echo grace period)');
    return;
  }
  stopPlayback();
  ignoreIncomingAudio = true;
  wsSend({ type: 'interrupt' });
  goListening(false);  // the mic is live — the floor is NOT free
  prefetchFrame();
  startUtteranceCapture();
  console.log('[STAGE 1] Barge-in: interrupted playback');
}

function handleSpeechEnd(audio) {
  if (isStudyTelemetryActive()) {
    speechActive = false;
    uttFrames = [];
    uttSamplesSent = 0;
    framePrefetched = false;
    return;
  }
  console.log(`[STAGE 1] [VAD END] Speech ended (state=${state}, speechActive=${speechActive}, audioLen=${audio ? audio.length : 0})`);
  const wasStreaming = speechActive && uttSamplesSent > 0;
  speechActive = false; // always reset — a leak here streams mic audio forever
  if (state !== 'listening' || !wsOpen()) {
    console.warn(`[STAGE 1] [VAD DROPPED] Utterance dropped: state=${state}, wsOpen=${wsOpen()}`);
    framePrefetched = false;
    return;
  }

  clearFlushTimer();
  serverHoldingAudio = false;
  // Frame already prefetched at speech start; capture now only as fallback.
  const imageBase64 = framePrefetched ? null : captureFrame();
  const withCamera = framePrefetched || !!imageBase64;
  framePrefetched = false;

  goProcessing();
  addUserLoadingBubble('');
  setBubbleMeta(pendingUserBubble(), '');  // hold resolved — drop its meta

  currentAssistantEl = null;
  ignoreIncomingAudio = false;
  const payload = {};
  if (wasStreaming) {
    // Chunks already streamed — send only the un-sent tail (may be empty;
    // the server then responds from the streamed chunks alone).
    const tail = concatFrames(uttFrames).subarray(uttSamplesSent);
    if (tail.length >= 1600) payload.audio = float32ToWavBase64(tail);
    payload.chunked = true;
  } else {
    payload.audio = float32ToWavBase64(audio);
  }
  if (imageBase64) payload.image = imageBase64;
  wsSend(payload);
}

// ── Float32 @ 16kHz → WAV base64 ──
function float32ToWavBase64(samples) {
  const buf = new ArrayBuffer(44 + samples.length * 2);
  const v = new DataView(buf);
  const w = (o, s) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
  w(0, 'RIFF'); v.setUint32(4, 36 + samples.length * 2, true); w(8, 'WAVE'); w(12, 'fmt ');
  v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, 16000, true); v.setUint32(28, 32000, true); v.setUint16(32, 2, true);
  v.setUint16(34, 16, true); w(36, 'data'); v.setUint32(40, samples.length * 2, true);
  for (let i = 0; i < samples.length; i++) {
    const s = Math.max(-1, Math.min(1, samples[i]));
    v.setInt16(44 + i * 2, s < 0 ? s * 0x8000 : s * 0x7FFF, true);
  }
  const bytes = new Uint8Array(buf);
  let bin = ''; for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
  return btoa(bin);
}

// ── Streaming Playback ──
let audioEndReceived = false;

function stopPlayback() {
  for (const src of streamSources) {
    try { src.stop(); } catch { }
  }
  streamSources = [];
  streamNextTime = 0;
  audioEndReceived = false;
}

// TTS plays straight to the WebAudio destination. We tried routing it
// through a MediaStreamDestination + <audio> element so Chrome's echo
// canceller would get a reference signal (crbug 687574) — but on macOS
// that engages system voice processing, which audibly colors the TTS
// voice per turn AND suppresses the user's mic while playback is active,
// killing barge-in. Raw output keeps the voice clean and the mic honest;
// echo defense is the sustained-speech barge-in gate, the post-TTS grace
// period, and the prompt's echo rule (headphones make it moot).
function ensureAudioCtx() {
  if (!audioCtx) {
    audioCtx = new AudioContext();
    analyser = audioCtx.createAnalyser();
    analyser.fftSize = 256;
    analyser.smoothingTimeConstant = 0.75;
  }
}

function startStreamPlayback() {
  stopPlayback();
  ensureAudioCtx();
  if (audioCtx.state === 'suspended') audioCtx.resume();
  streamNextTime = audioCtx.currentTime + 0.05; // Small initial buffer
  speakingStartedAt = Date.now();
  audioEndReceived = false;
  setState('speaking');
}

function queueAudioChunk(base64Pcm) {
  ensureAudioCtx();

  // Decode base64 -> Int16 PCM -> Float32
  const bin = atob(base64Pcm);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  const int16 = new Int16Array(bytes.buffer);
  const float32 = new Float32Array(int16.length);
  for (let i = 0; i < int16.length; i++) float32[i] = int16[i] / 32768;

  const audioBuffer = audioCtx.createBuffer(1, float32.length, streamSampleRate);
  audioBuffer.getChannelData(0).set(float32);

  const source = audioCtx.createBufferSource();
  source.buffer = audioBuffer;
  source.connect(audioCtx.destination);
  source.connect(analyser);

  // Schedule gapless playback
  const startAt = Math.max(streamNextTime, audioCtx.currentTime);
  source.start(startAt);
  streamNextTime = startAt + audioBuffer.duration;

  streamSources.push(source);

  source.onended = () => {
    const idx = streamSources.indexOf(source);
    if (idx !== -1) streamSources.splice(idx, 1);
    if (streamSources.length === 0 && audioEndReceived && state === 'speaking') {
      goListening();
    }
  };
}

// ── UI ──
function addMessage(role, text, meta) {
  const div = document.createElement('div');
  div.className = `msg ${role}`;
  if (role === 'assistant') {
    div.innerHTML = `<div class="msg-sender">${PARLOR_AVATAR_SVG}<span>Parlor</span></div><div class="msg-content"><span class="body">${text}</span>${meta ? `<div class="meta">${meta}</div>` : ''}</div>`;
  } else {
    div.innerHTML = `<div class="msg-sender">${USER_AVATAR_SVG}<span>You</span></div><div class="msg-content"><span class="body">${text}</span>${meta ? `<div class="meta">${meta}</div>` : ''}</div>`;
  }
  messagesDiv.appendChild(div);
  messagesDiv.scrollTop = messagesDiv.scrollHeight;
  updateConversationCount();
  return div;
}

$('modeStop').addEventListener('click', () => {
  stopPlayback();
  wsSend({ type: 'set_mode', mode: 'conversation' });
  goListening();
});

cameraToggle.addEventListener('click', () => {
  if (cameraState !== 'off') {
    cameraRequest++;
    if (mediaStream) {
      mediaStream.getVideoTracks().forEach(t => {
        t.enabled = false;
        t.stop();
      });
    }
    setCameraState('off', 'user paused camera');
  } else {
    startCamera();
  }
});

function showTurnMetrics(timing) {
  for (const [id, key] of [["turnToken","prefill_s"], ["turnAudio","ttfa_s"], ["turnTotal","llm_time"]]) {
    const seconds = timing[key];
    const el = $(id);
    if (el) el.textContent = Number.isFinite(seconds) && seconds >= 0
      ? (seconds < 1 ? Math.round(seconds * 1000) + " ms" : seconds.toFixed(2) + " s") : "—";
  }
}

function endSession() {
  showTurnMetrics({});
  cameraRequest++;
  sessionEnded = true;
  window.dispatchEvent(new Event('parlor:ended'));
  clearFlushTimer();
  speechActive = false;
  serverHoldingAudio = false;
  framePrefetched = false;
  uttFrames = [];
  uttSamplesSent = 0;
  liveVocalFrames = [];
  if (faceTrackTimer) {
    clearTimeout(faceTrackTimer);
    faceTrackTimer = null;
  }
  if (faceTrackFailSafeTimer) {
    clearTimeout(faceTrackFailSafeTimer);
    faceTrackFailSafeTimer = null;
  }
  faceTrackInFlight = false;
  stopPlayback();

  if (myvad) {
    try {
      if (typeof myvad.destroy === 'function') myvad.destroy();
      else if (typeof myvad.pause === 'function') myvad.pause();
    } catch (_) { }
    myvad = null;
  }

  if (micSource) {
    try { micSource.disconnect(); } catch (_) { }
    micSource = null;
  }

  if (mediaStream) {
    mediaStream.getTracks().forEach(t => {
      try { t.enabled = false; } catch (_) { }
      try { t.stop(); } catch (_) { }
    });
    mediaStream = null;
  }
  audioTrack = null;
  if (video) {
    video.srcObject = null;
  }

  if (wsOpen()) {
    wsSend({ type: 'end_session' });
  }

  clearTimerChips();
  delegationChips.forEach(c => c.remove());
  delegationChips.clear();
  setCameraState('off', 'session ended');
  clearFaceMetrics();
  clearVocalMetrics();
  if (typeof clearWellnessOverview === 'function') clearWellnessOverview();
  updateCameraFpsUI();

  if (stateDot) stateDot.className = 'dot loading';
  if (stateText) stateText.textContent = 'Session ended';
  setStatus(wsOpen() ? 'connected' : 'disconnected', wsOpen() ? 'Connected' : 'Disconnected');
  updateDiagnostics();
  showToast('Session ended: camera and microphone released', 'success', 3500);
}

function setViewTab(tab) {
  const isDiag = tab === 'diagnostics';
  if (viewDiagnosticsBtn) {
    viewDiagnosticsBtn.classList.toggle('active', isDiag);
    viewDiagnosticsBtn.setAttribute('aria-selected', String(isDiag));
  }
  if (viewWellnessBtn) {
    viewWellnessBtn.classList.toggle('active', !isDiag);
    viewWellnessBtn.setAttribute('aria-selected', String(!isDiag));
  }
  if (diagnosticsRail) diagnosticsRail.hidden = !isDiag;
  if (wellnessRail) wellnessRail.hidden = isDiag;
  if (!isDiag) requestAnimationFrame(drawWellnessHistoryChart);
  if (pageMainHeading) {
    pageMainHeading.textContent = isDiag ? 'Live diagnostics' : 'Affective wellness';
  }
}

function bindViewSwitcher() {
  if (viewWellnessBtn) {
    viewWellnessBtn.addEventListener('click', () => setViewTab('wellness'));
  }
  if (viewDiagnosticsBtn) {
    viewDiagnosticsBtn.addEventListener('click', () => setViewTab('diagnostics'));
  }
}

function bindQuickControls() {
  if (faceMeshToggle) {
    landmarksVisible = Boolean(faceMeshToggle.checked);
    faceMeshToggle.addEventListener('change', () => {
      landmarksVisible = Boolean(faceMeshToggle.checked);
      if (!landmarksVisible) {
        clearLandmarkOverlay();
      } else if (demoModeActive) {
        drawLandmarkOverlay(DEMO_DIAGNOSTICS.face.mesh_points, true);
      } else if (latestMeshPoints) {
        drawLandmarkOverlay(latestMeshPoints, true);
      }
    });
  }

  if (micBtn) {
    micBtn.addEventListener('click', async () => {
      const tracks = mediaStream ? mediaStream.getAudioTracks().filter(t => t.readyState === 'live') : [];
      if (!tracks.length) {
        await startCamera();
        return;
      }
      const willEnable = !tracks[0].enabled;
      tracks.forEach(t => t.enabled = willEnable);
      micBtn.classList.toggle('muted', !willEnable);
      micBtn.classList.toggle('active', willEnable);
      micBtn.setAttribute('aria-pressed', String(willEnable));
      if (willEnable) {
        setState('listening');
        setStatus(wsOpen() ? 'connected' : 'disconnected', wsOpen() ? 'Connected' : 'Disconnected');
        showToast('Microphone active', 'success', 2000);
      } else {
        setState('muted');
        setStatus('muted', 'Mic Muted');
        clearVocalMetrics();
        showToast('Microphone muted', 'warning', 2000);
      }
      updateDiagnostics();
      if (demoModeActive) {
        updateVocalMetrics(DEMO_DIAGNOSTICS.vocal, true);
      }
    });
  }

  if (endSessionBtn) {
    endSessionBtn.addEventListener('click', endSession);
  }

  if (wellnessSensitivityQuick && wellnessSensitivity) {
    wellnessSensitivityQuick.value = wellnessSensitivity.value;
    wellnessSensitivityQuick.addEventListener('change', (e) => {
      wellnessSensitivity.value = e.target.value;
      wellnessSensitivity.dispatchEvent(new Event('change'));
    });
    wellnessSensitivity.addEventListener('change', (e) => {
      wellnessSensitivityQuick.value = e.target.value;
    });
  }

  if (wellnessMuteToggleQuick && wellnessMuteToggle) {
    wellnessMuteToggleQuick.checked = wellnessMuteToggle.checked;
    wellnessMuteToggleQuick.addEventListener('change', (e) => {
      wellnessMuteToggle.checked = e.target.checked;
      wellnessMuteToggle.dispatchEvent(new Event('change'));
    });
    wellnessMuteToggle.addEventListener('change', (e) => {
      wellnessMuteToggleQuick.checked = e.target.checked;
    });
  }

  if (startExerciseQuick) {
    startExerciseQuick.addEventListener('click', () => {
      startBreathingExercise(120);
    });
  }
}

function initStarterConversation() {
  if (!messagesDiv || messagesDiv.children.length > 0) {
    updateConversationCount();
    return;
  }
  addMessage('assistant', "I'm here if you need anything else.");
  addMessage('user', "Can we do a short reset?");
  addMessage('assistant', "Sure. Let's take a two-minute breathing reset.");
  updateConversationCount();
}

let nonLocalRequestCount = 0;

function initPrivacyObserver() {
  if (typeof window !== 'undefined' && 'PerformanceObserver' in window) {
    try {
      const observer = new PerformanceObserver((list) => {
        for (const entry of list.getEntries()) {
          try {
            const url = new URL(entry.name);
            const isLocal = url.hostname === 'localhost' ||
              url.hostname === '127.0.0.1' ||
              url.hostname === '0.0.0.0' ||
              url.hostname === '::1' ||
              url.hostname === window.location.hostname;
            if (!isLocal) {
              nonLocalRequestCount++;
              updatePrivacyBadge();
            }
          } catch (_) { }
        }
      });
      observer.observe({ type: 'resource', buffered: true });
    } catch (_) { }
  }
}

function updatePrivacyBadge() {
  const privateEl = $('privateStateVal');
  if (privateEl) {
    if (nonLocalRequestCount === 0) {
      privateEl.textContent = 'Non-local requests: 0 (100% on-device)';
    } else {
      privateEl.textContent = `External requests: ${nonLocalRequestCount}`;
    }
  }
}

function initFreshnessWatcher() {
  setInterval(() => {
    if (!demoModeActive) {
      // Face freshness check (< 1.8s)
      const faceLiveTag = $('faceLiveTag') || $('diagFaceLiveStatus');
      if (faceLiveTag) {
        const isLive = lastFaceDetectionState === 'face' && lastFaceSnapshotAt > 0 && (Date.now() - lastFaceSnapshotAt < 1800);
        faceLiveTag.className = isLive ? 'diag-badge live' : 'diag-badge idle';
        faceLiveTag.innerHTML = `<span class="badge-dot"></span> ${isLive ? 'Tracking' : (cameraEnabled && cameraState === 'live' ? 'No face' : 'Idle')}`;
        if (!isLive) {
          clearLandmarkOverlay();
        }
      }
      // Voice freshness check (< 2.5s)
      const voiceLiveTag = $('voiceLiveTag');
      if (voiceLiveTag) {
        const isMuted = checkAudioTrackMuteState();
        const isLive = !isMuted && lastVoiceSnapshotAt > 0 && (Date.now() - lastVoiceSnapshotAt < 2500);
        voiceLiveTag.className = isMuted ? 'diag-badge warn' : (isLive ? 'diag-badge periwinkle' : 'diag-badge idle');
        voiceLiveTag.innerHTML = `<span class="badge-dot"></span> ${isMuted ? 'Muted' : (isLive ? 'On' : 'Idle')}`;
      }
    }
  }, 400);
}

// ── Init ──
async function init() {
  initWaveformCanvas();
  initSparkline();
  initLandmarkCanvas();
  ensureMeshTopology();
  initPrivacyObserver();
  initFreshnessWatcher();

  const handleResize = () => {
    initWaveformCanvas();
    initSparkline();
    initLandmarkCanvas();
    if (landmarksVisible) {
      if (demoModeActive) {
        drawLandmarkOverlay(DEMO_DIAGNOSTICS.face.mesh_points, true);
      } else if (latestMeshPoints) {
        drawLandmarkOverlay(latestMeshPoints, true);
      }
    }
  };
  window.addEventListener('resize', handleResize);
  if (typeof ResizeObserver !== 'undefined') {
    const ro = new ResizeObserver(() => {
      initWaveformCanvas();
      initLandmarkCanvas();
      if (landmarksVisible) {
        if (demoModeActive) {
          drawLandmarkOverlay(DEMO_DIAGNOSTICS.face.mesh_points, true);
        } else if (latestMeshPoints) {
          drawLandmarkOverlay(latestMeshPoints, true);
        }
      }
    });
    if (viewportWrap) ro.observe(viewportWrap);
    if (waveformCanvas) ro.observe(waveformCanvas);
  }

  bindViewSwitcher();
  if (new URLSearchParams(location.search).get('view') === 'wellness') setViewTab('wellness');
  bindQuickControls();
  bindDiagnosticsControls();
  bindWellnessControls();
  bindDemoModeControls();
  updateConversationCount();

  // Initial state: Start clean with uninitialized/idle markers ('—') unless Demo mode is already on
  if (demoModeActive) {
    updateFaceMetrics(DEMO_DIAGNOSTICS.face, true);
    updateVocalMetrics(DEMO_DIAGNOSTICS.vocal, true);
  } else {
    clearFaceMetrics();
    clearVocalMetrics();
    if (typeof clearWellnessOverview === 'function') clearWellnessOverview();
  }

  // Start idle/periwinkle waveform animation immediately before waiting on permission prompts
  drawWaveform();

  connect(); // Establish WebSocket connection immediately — do not wait for camera permission
  bindDiagnosticsControls();
  await startCamera();
  if (sessionEnded) return;

  // Init audio context on first user gesture for mic visualizer
  const initAudio = () => {
    ensureAudioCtx();
    if (audioCtx && audioCtx.state === 'suspended') audioCtx.resume();
    document.removeEventListener('click', initAudio);
    document.removeEventListener('keydown', initAudio);
  };
  document.addEventListener('click', initAudio);
  document.addEventListener('keydown', initAudio);
  ensureAudioCtx();

  if (checkAudioTrackMuteState()) {
    updateMicMuteUI(true);
  } else if (state === 'loading') {
    setState('listening');
  }
  updateDiagnostics();
  console.log('Parlor Diagnostics initialized');
}

let wellnessMuted = false;
let exerciseTimerInterval = null;
let exerciseTimeRemaining = 120;

function playWellnessChime() {
  if (wellnessMuted) return;
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = 'sine';
    osc.frequency.setValueAtTime(587.33, ctx.currentTime); // D5
    osc.frequency.exponentialRampToValueAtTime(880.00, ctx.currentTime + 0.18); // A5
    gain.gain.setValueAtTime(0.08, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.45);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + 0.45);
  } catch (e) {
    // AudioContext autoplay restrictions or disabled audio
  }
}

let demoModeActive = false;
let demoModeInterval = null;

const DEMO_VECTOR_B07_V10 = {
  window_samples: 5,
  face_detected: true,
  au04_brow_furrow: 0.98,
  au07_lid_tightener: 0.95,
  au15_lip_depressor: 0.65,
  au20_lip_stretcher: 0.60,
  ear: 0.22,
  head_pitch: 0.0,
  head_yaw: 0.0,
  head_roll: 0.0,
  face_confidence: 0.98,
  speech_detected: true,
  rms_energy: 0.08,
  f0_mean_hz: 212.0,
  f0_baseline_hz: 120.0,
  f0_delta_hz: 92.0,
  f0_std_hz: 38.0,
  jitter_local_pct: 5.6,
  shimmer_local_pct: 6.8,
  pause_ratio: 0.35,
  vocal_tension_index: 0.95
};

function bindDemoModeControls() {
  const demoToggle = document.getElementById('demoModeToggle');
  const simBadge = document.getElementById('simulatedInputBadge');
  if (!demoToggle) return;

  const onToggle = () => {
    demoModeActive = Boolean(demoToggle.checked);
    if (simBadge) simBadge.hidden = !demoModeActive;
    if (diagFaceDemoBadge) diagFaceDemoBadge.hidden = !demoModeActive;
    if (diagVoiceDemoBadge) diagVoiceDemoBadge.hidden = !demoModeActive;
    if (diagReasonerDemoBadge) diagReasonerDemoBadge.hidden = !demoModeActive;

    if (demoModeActive) {
      updateFaceMetrics(DEMO_DIAGNOSTICS.face, true);
      updateVocalMetrics(DEMO_DIAGNOSTICS.vocal, true);
      updateWellnessOverview({
        tier: 2,
        stress_level: 'High (Tier 2)',
        explainable_reasoning: 'SIMULATED INPUT: Sustained elevated AU04 brow furrow and vocal perturbation injected for UI preview.',
        trigger_decision: false,
        insufficient_signal: false,
      }, true);
    } else {
      clearFaceMetrics();
      updateVocalMetrics({});
      clearWellnessOverview();
      updateFaceRailStatus();
    }

    wsSend({ type: 'set_demo_mode', enabled: demoModeActive });

    if (demoModeActive) {
      console.warn('[DEMO MODE] Activated: injecting SIMULATED INPUT stress vector (B07_V10)');
      showToast('Demo Mode ON: injecting simulated stress biomarkers', 'warning', 4000);
      wsSend({ type: 'test_wellness_cycle', vector: DEMO_VECTOR_B07_V10, is_simulated: true });
      if (demoModeInterval) clearInterval(demoModeInterval);
      demoModeInterval = setInterval(() => {
        if (demoModeActive && wsOpen()) {
          console.log('[DEMO MODE] Injecting periodic simulated stress vector...');
          wsSend({ type: 'test_wellness_cycle', vector: DEMO_VECTOR_B07_V10, is_simulated: true });
        }
      }, 8000);
    } else {
      console.log('[DEMO MODE] Deactivated: returning to live sensor stream');
      showToast('Demo Mode OFF: live sensor monitoring restored', 'success', 3000);
      if (demoModeInterval) {
        clearInterval(demoModeInterval);
        demoModeInterval = null;
      }
    }
  };

  demoToggle.addEventListener('change', onToggle);
  demoToggle.addEventListener('click', onToggle);
}

function showInterventionCard(data) {
  if (!data || window.studySessionActive) return;
  const card = document.getElementById('interventionCard');
  if (!card) return;

  document.getElementById('interventionIcon').textContent = data.icon || '🫁';
  document.getElementById('interventionTitle').textContent = data.title || 'Micro-Intervention';
  document.getElementById('interventionCategory').textContent = data.category || 'Wellness';
  document.getElementById('interventionNote').textContent = data.personalized_note || 'Sustained stress biomarkers detected across observation windows.';

  const mutedBadge = document.getElementById('interventionMutedBadge');
  if (mutedBadge) mutedBadge.hidden = !wellnessMuted;

  const simCardBadge = document.getElementById('interventionSimulatedBadge');
  if (simCardBadge) {
    simCardBadge.hidden = !(demoModeActive || data.is_simulated || data.simulated);
  }

  // Render Driver Chips
  const chipsContainer = document.getElementById('interventionChips');
  if (chipsContainer) {
    chipsContainer.innerHTML = '';
    const drivers = data.slm_drivers || data.primary_drivers || [];
    const driverList = Array.isArray(drivers) ? drivers : [drivers];
    driverList.forEach(driver => {
      const chip = document.createElement('span');
      chip.className = 'driver-chip';
      chip.textContent = driver;
      chipsContainer.appendChild(chip);
    });
  }

  const stepsUl = document.getElementById('interventionSteps');
  stepsUl.innerHTML = '';
  (data.steps || []).forEach(step => {
    const li = document.createElement('li');
    li.textContent = step;
    stepsUl.appendChild(li);
  });

  const reasoningDiv = document.getElementById('interventionReasoning');
  const driversStr = (data.slm_drivers || data.primary_drivers || []).join(', ');
  const ungroundedClaims = Array.isArray(data.ungrounded_claims) ? data.ungrounded_claims : [];
  const groundingNoteHtml = ungroundedClaims.length
    ? `<div style="margin-top:4px;color:var(--warn-color, #b45309);"><strong>Grounding Check:</strong> Unmeasured claim(s) stripped (${ungroundedClaims.length}).</div>`
    : '';
  reasoningDiv.innerHTML = `
    <div><strong>Model Reasoning:</strong> ${data.slm_reasoning || data.explainable_reasoning || 'Elevated facial tension and acoustic frequency perturbation.'}</div>
    <div style="margin-top:4px;"><strong>Assessment Tier:</strong> ${data.stress_level || 'High (Tier 2)'} (Confidence: ${data.confidence_score || '0.98'})</div>
    <div style="margin-top:4px;"><strong>Biomarkers Detected:</strong> ${driversStr || 'AU04 Brow Furrow=0.98, Pitch Delta=+92.0Hz, Vocal Tension=0.95'}</div>
    ${groundingNoteHtml}
  `;

  const actionBtn = document.getElementById('interventionAction');
  actionBtn.textContent = data.action_label || 'Start 2-Min Box Breathing';

  card.hidden = false;
  playWellnessChime();
}

function hideInterventionCard() {
  const card = document.getElementById('interventionCard');
  if (card) card.hidden = true;
}

function startBreathingExercise(durationSec = 120) {
  hideInterventionCard();
  const exCard = document.getElementById('exerciseCard');
  if (!exCard) return;

  exCard.hidden = false;
  exerciseTimeRemaining = durationSec;

  const timerEl = document.getElementById('exerciseTimer');
  const phaseEl = document.getElementById('breathingPhase');
  const pacerEl = document.getElementById('breathingPacer');
  const cycleEl = document.getElementById('exerciseCycleNum');

  if (exerciseTimerInterval) clearInterval(exerciseTimerInterval);

  function updateVisuals(secRemaining) {
    const mins = Math.floor(secRemaining / 60);
    const secs = secRemaining % 60;
    if (timerEl) timerEl.textContent = `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;

    const elapsed = durationSec - secRemaining;
    const cycle = Math.floor(elapsed / 16) + 1;
    if (cycleEl) cycleEl.textContent = Math.min(cycle, 7);

    const phase = Math.floor((elapsed % 16) / 4);
    if (phase === 0) {
      if (phaseEl) phaseEl.textContent = 'Inhale (4s)';
      if (pacerEl) pacerEl.className = 'breathing-circle inhale';
    } else if (phase === 1) {
      if (phaseEl) phaseEl.textContent = 'Hold (4s)';
      if (pacerEl) pacerEl.className = 'breathing-circle hold';
    } else if (phase === 2) {
      if (phaseEl) phaseEl.textContent = 'Exhale (4s)';
      if (pacerEl) pacerEl.className = 'breathing-circle exhale';
    } else {
      if (phaseEl) phaseEl.textContent = 'Hold (4s)';
      if (pacerEl) pacerEl.className = 'breathing-circle hold';
    }
  }

  updateVisuals(exerciseTimeRemaining);

  exerciseTimerInterval = setInterval(() => {
    exerciseTimeRemaining--;
    if (exerciseTimeRemaining <= 0) {
      stopBreathingExercise();
      showToast('2-Minute Box Breathing completed! Well done.', 'success', 4000);
      return;
    }
    updateVisuals(exerciseTimeRemaining);
  }, 1000);
}

function stopBreathingExercise() {
  if (exerciseTimerInterval) {
    clearInterval(exerciseTimerInterval);
    exerciseTimerInterval = null;
  }
  const exCard = document.getElementById('exerciseCard');
  if (exCard) exCard.hidden = true;
}

let snoozeCountdownTimer = null;
let snoozeRemainingSec = 0;

function startSnoozeCountdown(minutes = 10) {
  snoozeRemainingSec = Math.round(minutes * 60);
  if (snoozeCountdownTimer) clearInterval(snoozeCountdownTimer);
  updateSnoozeButtonLabel();
  snoozeCountdownTimer = setInterval(() => {
    snoozeRemainingSec--;
    if (snoozeRemainingSec <= 0) {
      clearInterval(snoozeCountdownTimer);
      snoozeCountdownTimer = null;
      updateSnoozeButtonLabel();
      showToast('Snooze period ended. Alerts active.', 'ok', 3000);
    } else {
      updateSnoozeButtonLabel();
    }
  }, 1000);
}

function updateSnoozeButtonLabel() {
  const snoozeBtn = document.getElementById('interventionSnooze');
  if (!snoozeBtn) return;
  if (snoozeRemainingSec > 0) {
    const mins = Math.floor(snoozeRemainingSec / 60);
    const secs = snoozeRemainingSec % 60;
    const pad = (n) => n.toString().padStart(2, '0');
    snoozeBtn.textContent = `Snoozed (${pad(mins)}:${pad(secs)})`;
    snoozeBtn.classList.add('snoozed');
  } else {
    snoozeBtn.textContent = 'Snooze 10m';
    snoozeBtn.classList.remove('snoozed');
  }
}

function updateBaselineUI(baseline) {
  if (!baseline) return;
  const el = $('baselineActiveVal');
  const icon = $('baselineCheckIcon');
  const isCalibrated = Boolean(baseline.calibrated);
  const isUsed = Boolean(isCalibrated && baseline.used);
  if (el) {
    el.textContent = isCalibrated
      ? (baseline.status || 'active')
      : (baseline.status || 'calibrating (0/60 s)');
    el.className = isUsed ? 'verify-val ok' : 'verify-val neutral';
  }
  if (icon) {
    icon.textContent = isUsed ? '✓' : '⚪';
    icon.className = isUsed ? 'check-icon' : 'check-icon neutral';
  }
}

const wellnessAssessmentHistory = [];
let wellnessAlertCount = 0;

function drawWellnessHistoryChart() {
  const canvas = document.getElementById('wellnessHistoryCanvas');
  if (!canvas) return;
  const ctx = canvas.getContext('2d');
  if (!ctx) return;
  const w = canvas.clientWidth || 320;
  const h = canvas.clientHeight || 68;
  const dpr = Math.min(devicePixelRatio || 1, 2);
  if (canvas.width !== Math.round(w*dpr) || canvas.height !== Math.round(h*dpr)) {
    canvas.width = Math.round(w*dpr);
    canvas.height = Math.round(h*dpr);
  }
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);

  // Subtle horizontal guide lines for Tiers 0, 1, 2
  ctx.strokeStyle = 'rgba(148, 163, 184, 0.14)';
  ctx.lineWidth = 1;
  for (const ratio of [0.22, 0.50, 0.78]) {
    const y = Math.round(h * ratio) + 0.5;
    ctx.beginPath();
    ctx.moveTo(0, y);
    ctx.lineTo(w, y);
    ctx.stroke();
  }

  const pts = wellnessAssessmentHistory.slice(-45);
  if (!pts.length) {
    ctx.fillStyle = '#bbbaca';
    ctx.textAlign = 'center';
    ctx.font = '13px Segoe UI, sans-serif';
    ctx.fillText('Waiting for the first assessment', w/2, h/2 + 4);
    return;
  }
  const positions = pts.map((pt, i) => ({
    x: pts.length === 1 ? w / 2 : i / (pts.length - 1) * (w - 16) + 8,
    y: pt.tier < 0 ? h - 6 : h * (.78 - .28 * Math.min(2, pt.tier)),
    tier: pt.tier
  }));
  // An unavailable assessment is a gap, never a low reading.
  ctx.strokeStyle = '#87d3cd';
  ctx.lineWidth = 2;
  ctx.beginPath();
  positions.forEach(({x, y, tier}, i) => {
    if (tier < 0) return;
    if (!i || positions[i-1].tier < 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  });
  ctx.stroke();
  positions.forEach(pt => {
    const {x, y} = pt;
    ctx.fillStyle = pt.tier === 2 ? '#F43F5E' : (pt.tier === 1 ? '#F59E0B' : (pt.tier < 0 ? '#93A0B8' : '#34D399'));
    ctx.beginPath();
    ctx.arc(x, y, 2.5, 0, Math.PI * 2);
    ctx.fill();
  });
}

function clearWellnessOverview() {
  wellnessAssessmentHistory.length = 0;
  wellnessAlertCount = 0;
  const pill = document.getElementById('wellnessStateTier');
  const reason = document.getElementById('wellnessStateReason');
  const summary = document.getElementById('wellnessHistorySummary');
  if (pill) {
    pill.className = 'tier-pill tier-idle';
    pill.innerHTML = '<span class="pill-dot"></span> —';
  }
  if (reason) reason.textContent = 'Awaiting live facial and vocal observation.';
  if (summary) summary.textContent = 'Trajectory: —';
  ['tierSegmentRelaxed', 'tierSegmentElevated', 'tierSegmentHigh', 'tierSegmentInsufficient'].forEach(id => {
    const el = document.getElementById(id);
    if (el) el.classList.remove('active');
  });
  drawWellnessHistoryChart();
}

function updateWellnessOverview(assessment, simulated = false) {
  if (!assessment) return;
  const stressLow = String(assessment.stress_level || '').toLowerCase();
  const unavailable = Boolean(
    assessment.assessment_unavailable ||
    Number(assessment.tier) === -2 ||
    stressLow.includes('unavailable')
  );
  const tier = Number(assessment.tier);
  const insufficient = !unavailable && Boolean(
    assessment.insufficient_signal ||
    tier === -1 ||
    stressLow.includes('insufficient')
  );
  const pill = document.getElementById('wellnessStateTier');
  const reason = document.getElementById('wellnessStateReason');
  const summary = document.getElementById('wellnessHistorySummary');

  const segIds = {
    relaxed: document.getElementById('tierSegmentRelaxed'),
    elevated: document.getElementById('tierSegmentElevated'),
    high: document.getElementById('tierSegmentHigh'),
    insufficient: document.getElementById('tierSegmentInsufficient'),
  };
  Object.values(segIds).forEach(el => { if (el) el.classList.remove('active'); });

  let cls = 'tier-insufficient';
  let label = 'Low Signal';
  if (unavailable) {
    cls = 'tier-unavailable';
    label = 'Assessment Unavailable';
  } else if (insufficient) {
    cls = 'tier-insufficient';
    label = 'Low Signal';
    if (segIds.insufficient) segIds.insufficient.classList.add('active');
  } else if (tier >= 2) {
    cls = 'tier-high';
    label = simulated ? 'High (Simulated)' : 'High';
    if (segIds.high) segIds.high.classList.add('active');
  } else if (tier === 1) {
    cls = 'tier-elevated';
    label = simulated ? 'Elevated (Simulated)' : 'Elevated';
    if (segIds.elevated) segIds.elevated.classList.add('active');
  } else {
    cls = 'tier-relaxed';
    label = simulated ? 'Relaxed (Simulated)' : 'Relaxed';
    if (segIds.relaxed) segIds.relaxed.classList.add('active');
  }

  if (pill) {
    pill.className = `tier-pill ${cls}`;
    pill.innerHTML = `<span class="pill-dot"></span> ${label}`;
  }
  if (reason) {
    reason.textContent = assessment.explainable_reasoning || assessment.unavailable_reason || assessment.stress_level || '—';
  }

  if (!simulated) {
    const histTier = unavailable ? -2 : (insufficient ? -1 : tier);
    wellnessAssessmentHistory.push({ t: Date.now(), tier: histTier, unavailable, triggered: Boolean(!unavailable && assessment.trigger_decision) });
    if (wellnessAssessmentHistory.length > 90) wellnessAssessmentHistory.shift();
    if (!unavailable && assessment.trigger_decision) wellnessAlertCount++;
  }
  drawWellnessHistoryChart();

  if (summary) {
    if (simulated) {
      summary.textContent = `Simulated assessment active · ${label}`;
    } else if (wellnessAssessmentHistory.length) {
      const valid = wellnessAssessmentHistory.filter(x => x.tier >= 0);
      const trajLabel = unavailable
        ? `Assessment unavailable (${assessment.unavailable_reason || 'state held'})`
        : (insufficient
          ? 'Insufficient sensor signal'
          : (valid.length && valid[valid.length - 1].tier >= 2 ? 'Elevated tension trend' : (valid.length && valid[valid.length - 1].tier === 1 ? 'Moderate strain' : 'Within baseline')));
      summary.textContent = `Trajectory: ${trajLabel} · ${wellnessAlertCount} alert${wellnessAlertCount === 1 ? '' : 's'}`;
    } else {
      summary.textContent = 'Trajectory: —';
    }
  }
}
window.updateWellnessOverview = updateWellnessOverview;
window.clearWellnessOverview = clearWellnessOverview;

document.addEventListener('DOMContentLoaded', () => {
  bindDiagnosticsControls();
  bindWellnessControls();
  bindDemoModeControls();
  setInterval(updateFaceRailStatus, 3000);

  const closeBtn = document.getElementById('interventionClose');
  if (closeBtn) closeBtn.addEventListener('click', hideInterventionCard);

  const actionBtn = document.getElementById('interventionAction');
  if (actionBtn) actionBtn.addEventListener('click', () => {
    startBreathingExercise(120);
  });

  const exClose = document.getElementById('exerciseClose');
  if (exClose) exClose.addEventListener('click', stopBreathingExercise);

  const exFinish = document.getElementById('exerciseFinish');
  if (exFinish) exFinish.addEventListener('click', () => {
    stopBreathingExercise();
    showToast('Exercise completed.', 'success', 3000);
  });

  const snoozeBtn = document.getElementById('interventionSnooze');
  if (snoozeBtn) snoozeBtn.addEventListener('click', () => {
    wsSend({ type: 'snooze_wellness', minutes: 10 });
    startSnoozeCountdown(10);
    showToast('Interventions snoozed for 10 minutes', 'warning', 4000);
    hideInterventionCard();
  });

  // Global Escape key dismisses modals, drawers, and intervention cards
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      if (typeof toggleDiagnostics === 'function') toggleDiagnostics(false);
      if (typeof toggleWellness === 'function') toggleWellness(false);
      hideInterventionCard();
      stopBreathingExercise();
    }
  });

  // Study Mode telemetry fallback heartbeat (live diagnostics uses scheduleLiveFaceTrack)
  setInterval(() => {
    if (isStudyTelemetryActive() && wsOpen() && cameraEnabled && !faceTrackInFlight) {
      const frame = captureFrame();
      if (frame) {
        wsSend({ type: 'wellness_telemetry', image: frame });
      }
    }
  }, 1500);

  bindStudyModeControls();
});

// ── Study Mode & Guided Participant Protocol Module ──────────────────────────
let studyModeActive = false;
let studyPendingTriggerLatch = false;
window.studySessionActive = false;

/** @type {Object} studySessionState - Active study session tracking and step statistics */
const studySessionState = {
  active: false,
  stage: 'consent', // 'consent', 'quality', 'protocol', 'summary'
  sessionId: '',
  participantCode: '',
  role: 'external',
  group: 'calibration',
  isAdult: false,
  consentGiven: false,
  startTime: 0,
  endTime: 0,
  currentStepIndex: 0,
  stepSecondsLeft: 180,
  stepTimer: null,
  windowLoggerTimer: null,
  qaInterval: null,
  stepNames: ['rest', 'speech', 'stressor', 'recovery'],
  stepStats: [
    { name: 'rest', ticks: 0, faceTicks: 0, speechTicks: 0 },
    { name: 'speech', ticks: 0, faceTicks: 0, speechTicks: 0 },
    { name: 'stressor', ticks: 0, faceTicks: 0, speechTicks: 0 },
    { name: 'recovery', ticks: 0, faceTicks: 0, speechTicks: 0 }
  ],
  arithmetic: {
    num1: 0,
    num2: 0,
    op: '+',
    ans: 0,
    correct: 0,
    errors: 0
  },
  qaFrames: 0,
  qaFaceSamples: 0,
  qaFaceDetectedCount: 0,
  qaSpeechSamples: 0,
  qaSpeechDetectedCount: 0,
  qaAuSamples: 0,
  qaAu04Max: 0,
  qaAu04Min: 1.0,
  qaAu07Max: 0,
  qaAu07Min: 1.0,
  qaAu15Max: 0,
  qaAu15Min: 1.0,
  qaAu20Max: 0,
  qaAu20Min: 1.0
};

function setStudyMode(enabled) {
  studyModeActive = Boolean(enabled);
  const toggle = document.getElementById('studyModeToggle');
  if (toggle) toggle.checked = studyModeActive;
  const badge = document.getElementById('studyModeBadge');
  if (badge) badge.hidden = !studyModeActive;
  if (typeof wsSend === 'function') {
    wsSend({
      type: 'set_study_mode',
      enabled: studyModeActive,
      blinded: Boolean(window.studySessionActive)
    });
  }
}

function setStudyBlinded(blinded) {
  window.studySessionActive = Boolean(blinded);
  window.dispatchEvent(new Event('parlor:tracking-lost'));
  const overlay = document.getElementById('studyBlindedOverlay');
  if (overlay) overlay.hidden = !blinded;

  const cardsToToggle = document.querySelectorAll(
    '#wellnessRail .wellness-tier-card, #wellnessRail .history-card, #wellnessRail .fusion-panel-card, #wellnessRail .exercise-launcher-card'
  );
  cardsToToggle.forEach(card => {
    card.style.display = blinded ? 'none' : '';
  });

  if (blinded) {
    hideInterventionCard();
    stopBreathingExercise();
  }
}

function switchStudyStage(stage) {
  studySessionState.stage = stage;
  const stages = ['consent', 'quality', 'protocol', 'summary'];
  const stageElements = {
    consent: document.getElementById('studyStageConsent'),
    quality: document.getElementById('studyStageQuality'),
    protocol: document.getElementById('studyStageProtocol'),
    summary: document.getElementById('studyStageSummary')
  };

  stages.forEach(st => {
    if (stageElements[st]) stageElements[st].hidden = (st !== stage);
  });

  const stageIdx = stages.indexOf(stage);
  for (let i = 1; i <= 4; i++) {
    const dot = document.getElementById(`stepDot${i}`);
    if (dot) {
      dot.classList.remove('active', 'done');
      if (i - 1 === stageIdx) dot.classList.add('active');
      else if (i - 1 < stageIdx) dot.classList.add('done');
    }
  }
}

async function initStudyRunner() {
  const modal = document.getElementById('studyModal');
  if (!modal) return;
  modal.hidden = false;

  // Reset form
  studySessionState.sessionId = '';
  const adultCheck = document.getElementById('studyAdultCheck');
  const consentCheck = document.getElementById('studyConsentCheck');
  if (adultCheck) adultCheck.checked = false;
  if (consentCheck) consentCheck.checked = false;
  const btnProceed = document.getElementById('btnProceedToQuality');
  if (btnProceed) btnProceed.disabled = true;

  const warnEl = document.getElementById('studyParticipantWarning');
  if (warnEl) {
    warnEl.hidden = true;
    warnEl.textContent = '';
    warnEl.className = 'study-warning-banner';
  }

  // Fetch next anonymous code
  try {
    const resp = await fetch('/api/study/participants');
    if (resp.ok) {
      const data = await resp.json();
      const codeInput = document.getElementById('studyParticipantCode');
      if (codeInput && data.next_code) {
        codeInput.value = data.next_code;
      }
    }
  } catch (err) {
    console.warn('[STUDY] Could not load participants registry:', err);
  }

  switchStudyStage('consent');
}

function closeStudyRunner() {
  // Clean up active interval timers upon runner dismissal
  const modal = document.getElementById('studyModal');
  if (!modal) return;
  if (studySessionState.active) {
    const confirmClose = window.confirm(
      'A study protocol session is currently in progress. Exiting will cancel the current session. Do you wish to exit?'
    );
    if (!confirmClose) return;
    abortStudySession();
  }
  modal.hidden = true;
}

function abortStudySession() {
  if (studySessionState.stepTimer) clearInterval(studySessionState.stepTimer);
  if (studySessionState.windowLoggerTimer) clearInterval(studySessionState.windowLoggerTimer);
  if (studySessionState.qaInterval) clearInterval(studySessionState.qaInterval);
  studySessionState.active = false;
  studyAudioFrames = [];
  studyPendingTriggerLatch = false;
  setStudyBlinded(false);
  switchStudyStage('consent');
}

function updateConsentProceedState() {
  const adultCheck = document.getElementById('studyAdultCheck');
  const consentCheck = document.getElementById('studyConsentCheck');
  const codeInput = document.getElementById('studyParticipantCode');
  const btnProceed = document.getElementById('btnProceedToQuality');

  const ready = Boolean(
    adultCheck && adultCheck.checked &&
    consentCheck && consentCheck.checked &&
    codeInput && codeInput.value.trim().length > 0
  );
  if (btnProceed) btnProceed.disabled = !ready;
}

async function registerParticipantAndProceed() {
  const adultCheck = document.getElementById('studyAdultCheck');
  const consentCheck = document.getElementById('studyConsentCheck');
  const codeInput = document.getElementById('studyParticipantCode');
  const roleSelect = document.getElementById('studyParticipantRole');
  const groupSelect = document.getElementById('studyParticipantGroup');
  const warnEl = document.getElementById('studyParticipantWarning');

  if (!adultCheck || !adultCheck.checked || !consentCheck || !consentCheck.checked) {
    if (warnEl) {
      warnEl.hidden = false;
      warnEl.className = 'study-warning-banner error';
      warnEl.textContent = 'Both Adult (18+) confirmation and Informed Consent must be checked.';
    }
    return;
  }

  const code = (codeInput ? codeInput.value.trim() : '') || 'P01';
  const role = roleSelect ? roleSelect.value : 'external';
  const group = groupSelect ? groupSelect.value : 'calibration';

  try {
    const resp = await fetch('/api/study/register', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        participant_code: code,
        role: role,
        group: group,
        is_adult: true,
        consent_given: true
      })
    });

    const data = await resp.json();
    if (!resp.ok) {
      if (warnEl) {
        warnEl.hidden = false;
        warnEl.className = 'study-warning-banner error';
        warnEl.textContent = data.detail || 'Registration failed. Check group separation rules.';
      }
      return;
    }

    if (data.warning && warnEl) {
      warnEl.hidden = false;
      warnEl.className = 'study-warning-banner';
      warnEl.textContent = data.warning;
    } else if (warnEl) {
      warnEl.hidden = true;
    }

    // Save to state
    studySessionState.sessionId = `sess_${Date.now()}_${Math.floor(Math.random() * 10000)}`;
    studySessionState.participantCode = data.participant_code || code;
    studySessionState.role = role;
    studySessionState.group = group;
    studySessionState.isAdult = true;
    studySessionState.consentGiven = true;

    // Proceed to Quality Check Stage
    switchStudyStage('quality');
    startQualityCheck();
  } catch (err) {
    if (warnEl) {
      warnEl.hidden = false;
      warnEl.className = 'study-warning-banner error';
      warnEl.textContent = 'Network or server error during registration: ' + err.message;
    }
  }
}

function startQualityCheck() {
  studySessionState.qaFrames = 0;
  studySessionState.qaFaceSamples = 0;
  studySessionState.qaFaceDetectedCount = 0;
  studySessionState.qaSpeechSamples = 0;
  studySessionState.qaSpeechDetectedCount = 0;
  studySessionState.qaAuSamples = 0;
  studySessionState.qaAu04Max = 0;
  studySessionState.qaAu04Min = 1.0;
  studySessionState.qaAu07Max = 0;
  studySessionState.qaAu07Min = 1.0;
  studySessionState.qaAu15Max = 0;
  studySessionState.qaAu15Min = 1.0;
  studySessionState.qaAu20Max = 0;
  studySessionState.qaAu20Min = 1.0;

  studyAudioFrames = [];
  window.currentFaceSnapshot = null;
  window.currentVocalSnapshot = null;
  window.latestWellnessState = null;

  // Send immediate camera probe frame when QA screen opens
  if (typeof wsOpen === 'function' && wsOpen() && cameraEnabled) {
    const initialFrame = captureFrame();
    if (initialFrame) {
      wsSend({ type: 'wellness_telemetry', image: initialFrame });
    }
  }

  if (studySessionState.qaInterval) clearInterval(studySessionState.qaInterval);

  const btnStart = document.getElementById('btnStartProtocol');
  if (btnStart) btnStart.disabled = true;

  studySessionState.qaInterval = setInterval(() => {
    studySessionState.qaFrames++;
    const face = window.currentFaceSnapshot;
    const vocal = window.currentVocalSnapshot;

    // 1. Camera check
    const camPass = Boolean(
      cameraEnabled &&
      (cameraState === 'live' || (video && video.srcObject && video.videoWidth > 0))
    );
    updateQaCheckItem('qaCheckCamera', camPass);

    // 2. Strict face detection rate check (>= 95% across >= 4 real frames; NO timeout bypass)
    const faceDetected = Boolean(face && face.face_detected);
    const facePct = studySessionState.qaFaceSamples > 0
      ? Math.round((studySessionState.qaFaceDetectedCount / studySessionState.qaFaceSamples) * 100)
      : 0;

    const facePctEl = document.getElementById('qaFacePct');
    if (facePctEl) facePctEl.textContent = `${facePct}%`;
    const facePass = studySessionState.qaFaceSamples >= 4 && facePct >= 95;
    updateQaCheckItem('qaCheckFace', facePass);

    // Update Live Meters
    if (faceDetected) {
      const au04 = Number(face.au04_brow_furrow) || 0;
      const au07 = Number(face.au07_lid_tightener) || 0;
      const au15 = Number(face.au15_lip_depressor) || 0;
      const au20 = Number(face.au20_lip_stretcher) || 0;

      setMeter('qaAU04', au04);
      setMeter('qaAU07', au07);
      setMeter('qaAU15', au15);
      setMeter('qaAU20', au20);

      const poseEl = document.getElementById('qaPoseVal');
      if (poseEl) {
        const y = Number(face.head_yaw || 0).toFixed(0);
        const p = Number(face.head_pitch || 0).toFixed(0);
        const r = Number(face.head_roll || 0).toFixed(0);
        poseEl.textContent = `Yaw ${y}° Pitch ${p}° Roll ${r}°`;
      }
    } else {
      ['qaAU04', 'qaAU07', 'qaAU15', 'qaAU20'].forEach(prefix => {
        const bar = document.getElementById(`${prefix}Bar`);
        const val = document.getElementById(`${prefix}Val`);
        if (bar) bar.style.width = '0%';
        if (val) val.textContent = '—';
      });
      const poseEl = document.getElementById('qaPoseVal');
      if (poseEl) poseEl.textContent = 'Yaw —° Pitch —° Roll —°';
    }

    // 3. Strict AU Responsiveness Check across expression prompts (NO timeout bypass)
    const au04Delta = Math.max(0, studySessionState.qaAu04Max - studySessionState.qaAu04Min);
    const au07Delta = Math.max(0, studySessionState.qaAu07Max - studySessionState.qaAu07Min);
    const au15Delta = Math.max(0, studySessionState.qaAu15Max - studySessionState.qaAu15Min);
    const au20Delta = Math.max(0, studySessionState.qaAu20Max - studySessionState.qaAu20Min);
    const maxAuDelta = Math.max(au04Delta, au07Delta, au15Delta, au20Delta);
    const auDynamic = studySessionState.qaAuSamples >= 2 && maxAuDelta >= 0.08;

    const auStatusEl = document.getElementById('qaAuStatus');
    if (auStatusEl) {
      auStatusEl.textContent = auDynamic
        ? `verified (Δ${maxAuDelta.toFixed(2)})`
        : `waiting (Δ${maxAuDelta.toFixed(2)})`;
    }
    updateQaCheckItem('qaCheckAUs', auDynamic);

    // 4. Lighting adequacy check (pixel luma & contrast)
    const lumaOk = (window.lastFrameLumaMean === undefined || window.lastFrameLumaMean >= 35) &&
      (window.lastFrameLumaStd === undefined || window.lastFrameLumaStd >= 5.0);
    const lightPass = camPass && faceDetected && lumaOk;
    updateQaCheckItem('qaCheckLight', lightPass);

    // 5. Strict Speech detection check (NO timeout bypass)
    const speechDetected = Boolean(vocal && vocal.speech_detected);
    const speechPass = studySessionState.qaSpeechDetectedCount >= 1;
    const speechStatusEl = document.getElementById('qaSpeechStatus');
    if (speechStatusEl) {
      speechStatusEl.textContent = speechPass
        ? (speechDetected ? 'active' : 'verified')
        : 'waiting for voice';
    }
    updateQaCheckItem('qaCheckSpeech', speechPass);

    // Update mic meter using real vocal snapshot keys
    const micMeter = document.getElementById('qaMicBar');
    const micVal = document.getElementById('qaMicVal');
    if (micMeter && vocal) {
      const paceVal = Number(vocal.speech_pace_relative ?? vocal.speech_pace ?? 0);
      const pacePct = Math.min(100, Math.round(paceVal * 15));
      micMeter.style.width = speechDetected ? `${Math.max(45, pacePct)}%` : `${pacePct}%`;
      if (micVal) micVal.textContent = speechDetected ? 'SPEECH' : 'IDLE';
    }

    // Strict blocking gate (test hook __STUDY_QA_BYPASS__ reserved strictly for headless UI tests)
    const qaBypass = Boolean(window.__STUDY_QA_BYPASS__);
    const readyToStart = qaBypass || (camPass && facePass && auDynamic && lightPass && speechPass);
    if (btnStart) btnStart.disabled = !readyToStart;

    const guidanceBox = document.getElementById('qaGuidanceBox');
    if (guidanceBox) {
      if (!camPass) {
        guidanceBox.textContent = 'Blocked: Camera is off or unavailable. Enable Camera On in the bottom control bar.';
      } else if (!lumaOk) {
        guidanceBox.textContent = 'Blocked: Room lighting is too dark or lens covered. Increase ambient lighting (300–500 lux).';
      } else if (!facePass) {
        guidanceBox.textContent = studySessionState.qaFaceSamples < 4
          ? `Checking face tracking stability (${studySessionState.qaFaceSamples}/4 samples, ${facePct}% detected)...`
          : `Blocked: Face detection is ${facePct}% (< 95% required). Center your face 50–70 cm from camera.`;
      } else if (!auDynamic) {
        guidanceBox.textContent = 'Prompt check: Please furrow your brow, squint, depress mouth corners, and stretch lips so AUs change.';
      } else if (!speechPass) {
        guidanceBox.textContent = 'Audio check: Say "One, two, three" aloud clearly so the microphone and speech pipeline verify speech.';
      } else {
        guidanceBox.textContent = 'All 5 sensor quality checks passed! You may now start the 12-minute guided protocol.';
      }
    }
  }, 250);
}

function updateQaCheckItem(id, pass) {
  const el = document.getElementById(id);
  if (!el) return;
  if (pass) {
    el.classList.add('pass');
    el.classList.remove('fail');
    const icon = el.querySelector('.qa-icon');
    if (icon) icon.textContent = '🟢';
  } else {
    el.classList.remove('pass');
    el.classList.add('fail');
    const icon = el.querySelector('.qa-icon');
    if (icon) icon.textContent = '⚪';
  }
}

function setMeter(idPrefix, val) {
  const num = Number(val) || 0;
  const pct = Math.max(0, Math.min(100, Math.round(num * 100)));
  const bar = document.getElementById(`${idPrefix}Bar`);
  const text = document.getElementById(`${idPrefix}Val`);
  if (bar) bar.style.width = `${pct}%`;
  if (text) text.textContent = num.toFixed(2);
}

function startProtocolSession() {
  if (studySessionState.qaInterval) clearInterval(studySessionState.qaInterval);

  studySessionState.active = true;
  window.studySessionActive = true;
  studySessionState.startTime = Date.now();
  studyAudioFrames = [];
  studyPendingTriggerLatch = false;
  setStudyBlinded(true);

  if (typeof wsSend === 'function') {
    wsSend({ type: 'set_study_mode', enabled: true, blinded: true });
  }

  studySessionState.stepStats = [
    { name: 'rest', ticks: 0, faceTicks: 0, speechTicks: 0 },
    { name: 'speech', ticks: 0, faceTicks: 0, speechTicks: 0 },
    { name: 'stressor', ticks: 0, faceTicks: 0, speechTicks: 0 },
    { name: 'recovery', ticks: 0, faceTicks: 0, speechTicks: 0 }
  ];

  switchStudyStage('protocol');
  startWindowLogger();
  startProtocolStep(0);
}

function startProtocolStep(stepIndex) {
  studySessionState.currentStepIndex = stepIndex;
  const isSpeedup = Boolean(window.__STUDY_SPEEDUP__);
  studySessionState.stepSecondsLeft = isSpeedup ? 2 : 180; // 3 minutes standard

  for (let i = 1; i <= 4; i++) {
    const pill = document.getElementById(`protoStep${i}Pill`);
    if (pill) {
      pill.classList.remove('active', 'done');
      if (i - 1 === stepIndex) pill.classList.add('active');
      else if (i - 1 < stepIndex) pill.classList.add('done');
    }
  }

  const titles = ['Baseline Rest', 'Neutral Speech', 'Timed Mental Stressor', 'Physiological Recovery'];
  const descs = [
    'Sit quietly, breathe naturally, and look towards the screen. Baseline calibration is recording.',
    'Speak aloud on a low-stress conversational topic. Suggested prompts are shown below.',
    'Solve the arithmetic problems as quickly and accurately as possible before the timer runs out.',
    'Sit quietly with eyes open. Relax and allow your physiology to settle.'
  ];

  const badge = document.getElementById('protocolStepBadge');
  const title = document.getElementById('protocolStepTitle');
  const desc = document.getElementById('protocolStepDesc');
  if (badge) badge.textContent = `Step ${stepIndex + 1} of 4`;
  if (title) title.textContent = titles[stepIndex];
  if (desc) desc.textContent = descs[stepIndex];

  const panes = [
    document.getElementById('stepContentRest'),
    document.getElementById('stepContentSpeech'),
    document.getElementById('stepContentStressor'),
    document.getElementById('stepContentRecovery')
  ];
  panes.forEach((p, idx) => {
    if (p) p.hidden = (idx !== stepIndex);
  });

  if (stepIndex === 2) {
    studySessionState.arithmetic.correct = 0;
    studySessionState.arithmetic.errors = 0;
    generateNextMathProblem();
  }

  updateCountdownDisplay();

  if (studySessionState.stepTimer) clearInterval(studySessionState.stepTimer);
  studySessionState.stepTimer = setInterval(() => {
    studySessionState.stepSecondsLeft--;
    updateCountdownDisplay();
    if (studySessionState.stepSecondsLeft <= 0) {
      clearInterval(studySessionState.stepTimer);
      showStepEmaSurvey();
    }
  }, 1000);
}

function updateCountdownDisplay() {
  const timerEl = document.getElementById('protocolCountdown');
  if (!timerEl) return;
  const s = Math.max(0, studySessionState.stepSecondsLeft);
  const mins = Math.floor(s / 60);
  const secs = s % 60;
  timerEl.textContent = `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
}

function generateNextMathProblem() {
  const ops = ['+', '-', '*'];
  const op = ops[Math.floor(Math.random() * (studySessionState.arithmetic.correct > 3 ? 3 : 2))];
  let a, b, ans;

  if (op === '+') {
    a = Math.floor(Math.random() * 60) + 20;
    b = Math.floor(Math.random() * 60) + 15;
    ans = a + b;
  } else if (op === '-') {
    a = Math.floor(Math.random() * 80) + 40;
    b = Math.floor(Math.random() * 35) + 10;
    ans = a - b;
  } else {
    a = Math.floor(Math.random() * 12) + 6;
    b = Math.floor(Math.random() * 12) + 4;
    ans = a * b;
  }

  studySessionState.arithmetic.num1 = a;
  studySessionState.arithmetic.num2 = b;
  studySessionState.arithmetic.op = op;
  studySessionState.arithmetic.ans = ans;

  const eqEl = document.getElementById('mathEquation');
  if (eqEl) eqEl.textContent = `${a} ${op} ${b} = ?`;

  const inputEl = document.getElementById('mathAnswerInput');
  if (inputEl) {
    inputEl.value = '';
    inputEl.focus();
  }
}

function handleMathSubmit() {
  const inputEl = document.getElementById('mathAnswerInput');
  const feedbackEl = document.getElementById('mathFeedback');
  const scoreEl = document.getElementById('mathScore');
  if (!inputEl) return;

  const userAns = parseInt(inputEl.value, 10);
  if (Number.isNaN(userAns)) return;

  if (userAns === studySessionState.arithmetic.ans) {
    studySessionState.arithmetic.correct++;
    if (feedbackEl) {
      feedbackEl.hidden = false;
      feedbackEl.className = 'math-feedback correct';
      feedbackEl.textContent = 'Correct! Great job.';
    }
  } else {
    studySessionState.arithmetic.errors++;
    if (feedbackEl) {
      feedbackEl.hidden = false;
      feedbackEl.className = 'math-feedback wrong';
      feedbackEl.textContent = `Incorrect (${studySessionState.arithmetic.ans}). Keep moving!`;
    }
  }

  if (scoreEl) {
    scoreEl.textContent = `Correct: ${studySessionState.arithmetic.correct} • Errors: ${studySessionState.arithmetic.errors}`;
  }

  setTimeout(() => {
    if (feedbackEl) feedbackEl.hidden = true;
    generateNextMathProblem();
  }, 400);
}

function buildStudyWindowPayload(face, vocal, wellnessState, sessionState, triggerLatched = false) {
  const curIdx = sessionState ? sessionState.currentStepIndex : 0;
  const stepNames = (sessionState && sessionState.stepNames) || ['rest', 'speech', 'stressor', 'recovery'];
  const curStepName = stepNames[curIdx] || 'rest';
  const f = face || {};
  const v = vocal || {};
  const w = wellnessState || {};

  const now = Date.now();
  const faceStale = Boolean(f._receivedAt && (now - f._receivedAt > 12000));
  const faceDetected = !faceStale && Boolean(f.face_detected);
  const speechDetected = Boolean(v.speech_detected);

  // Map real WellnessService.get_vocal_snapshot() keys (with fallback aliases)
  const pitchHz = Number(v.f0_mean_hz ?? v.pitch_hz ?? 0.0) || 0.0;
  const pitchDeltaHz = Number(v.f0_delta_hz ?? v.pitch_delta_hz ?? 0.0) || 0.0;
  const jitterPct = Number(v.jitter_local_pct ?? v.jitter_local ?? v.jitter_pct ?? 0.0) || 0.0;
  const shimmerPct = Number(v.shimmer_local_pct ?? v.shimmer_local ?? v.shimmer_pct ?? 0.0) || 0.0;
  const steadiness = v.steadiness !== undefined
    ? (Number(v.steadiness) || 0.0)
    : (speechDetected
      ? Math.max(0.0, Math.min(1.0, Math.round(100 - (jitterPct * 4 + shimmerPct * 3)) / 100))
      : 0.0);
  const speechPace = Number(v.speech_pace_relative ?? v.speech_pace ?? 0.0) || 0.0;

  const stressLow = String(w.stress_level || '').toLowerCase();
  const isUnavailable = Boolean(w.assessment_unavailable || Number(w.tier) === -2 || stressLow.includes('unavailable'));
  const hasAssessment = !isUnavailable && w.tier !== undefined && w.tier !== null;

  let modelTier = null;
  let confidence = null;
  let insufficient = false;
  let unavailableReason = null;

  if (!faceDetected && !speechDetected) {
    insufficient = true;
    modelTier = -1;
    confidence = 0.0;
  } else if (isUnavailable) {
    modelTier = -2;
    confidence = null;
    unavailableReason = w.unavailable_reason || 'assessment_unavailable';
  } else if (hasAssessment) {
    modelTier = Number(w.tier);
    insufficient = Boolean(w.insufficient_signal || modelTier === -1);
    confidence = (w.confidence_score !== undefined && w.confidence_score !== null)
      ? Number(w.confidence_score)
      : (insufficient ? 0.0 : null);
  }
  const triggerDecision = isUnavailable ? false : Boolean(triggerLatched || w.trigger_decision);

  return {
    window_id: `win_${Date.now()}_${Math.floor(Math.random() * 1000)}`,
    session_id: (sessionState && sessionState.sessionId) ? sessionState.sessionId : null,
    timestamp: Date.now() / 1000,
    participant_code: sessionState ? sessionState.participantCode : '',
    group: sessionState ? sessionState.group : '',
    role: sessionState ? sessionState.role : 'external',
    step: curStepName,
    face_detected: faceDetected,
    speech_detected: speechDetected,
    au04: faceDetected ? (Number(f.au04_brow_furrow) || 0.0) : 0.0,
    au07: faceDetected ? (Number(f.au07_lid_tightener) || 0.0) : 0.0,
    au15: faceDetected ? (Number(f.au15_lip_depressor) || 0.0) : 0.0,
    au20: faceDetected ? (Number(f.au20_lip_stretcher) || 0.0) : 0.0,
    pose_yaw: faceDetected ? (Number(f.head_yaw) || 0.0) : 0.0,
    pose_pitch: faceDetected ? (Number(f.head_pitch) || 0.0) : 0.0,
    pose_roll: faceDetected ? (Number(f.head_roll) || 0.0) : 0.0,
    pitch_hz: pitchHz,
    pitch_delta_hz: pitchDeltaHz,
    jitter_pct: jitterPct,
    shimmer_pct: shimmerPct,
    pause_ratio: Number(v.pause_ratio) || 0.0,
    steadiness: steadiness,
    speech_pace: speechPace,
    f0_std_hz: Number(v.f0_std_hz) || 0.0,
    rms_energy: Number(v.rms_energy) || 0.0,
    vocal_tension_index: Number(v.vocal_tension_index) || 0.0,
    model_tier: modelTier,
    confidence: confidence,
    insufficient_signal: insufficient,
    assessment_unavailable: isUnavailable,
    unavailable_reason: unavailableReason,
    trigger_decision: triggerDecision
  };
}
window.buildStudyWindowPayload = buildStudyWindowPayload;

function startWindowLogger() {
  if (studySessionState.windowLoggerTimer) clearInterval(studySessionState.windowLoggerTimer);
  const logIntervalMs = window.__STUDY_SPEEDUP__ ? 500 : 2500;
  let lastLoggedFaceAt = 0;
  let lastLoggedVocalAt = 0;
  let lastLoggedAssessAt = 0;

  studySessionState.windowLoggerTimer = setInterval(async () => {
    if (!studySessionState.active) return;

    const fAt = Number(window.currentFaceSnapshot?._receivedAt || 0);
    const vAt = Number(window.currentVocalSnapshot?._receivedAt || 0);
    const aAt = Number(window.latestWellnessState?._receivedAt || 0);
    if (fAt <= lastLoggedFaceAt && vAt <= lastLoggedVocalAt && aAt <= lastLoggedAssessAt) {
      // No fresh sensor or assessment update arrived since last logged window; skip duplicate stale row
      return;
    }
    lastLoggedFaceAt = Math.max(lastLoggedFaceAt, fAt);
    lastLoggedVocalAt = Math.max(lastLoggedVocalAt, vAt);
    lastLoggedAssessAt = Math.max(lastLoggedAssessAt, aAt);

    const curIdx = studySessionState.currentStepIndex;
    const payload = buildStudyWindowPayload(
      window.currentFaceSnapshot,
      window.currentVocalSnapshot,
      window.latestWellnessState,
      studySessionState,
      studyPendingTriggerLatch
    );
    studyPendingTriggerLatch = false;

    if (studySessionState.stepStats[curIdx]) {
      studySessionState.stepStats[curIdx].ticks++;
      if (payload.face_detected) studySessionState.stepStats[curIdx].faceTicks++;
      if (payload.speech_detected) studySessionState.stepStats[curIdx].speechTicks++;
    }

    try {
      // Discard any network errors gracefully without blocking timer
      await fetch('/api/study/window', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
    } catch (err) {
      console.warn('[STUDY] Failed logging observation window:', err);
    }
  }, logIntervalMs);
}

function showStepEmaSurvey() {
  const overlay = document.getElementById('studyEmaOverlay');
  if (!overlay) return;
  const curIdx = studySessionState.currentStepIndex;
  const curName = studySessionState.stepNames[curIdx].toUpperCase();
  const titleEl = document.getElementById('emaSurveyStepTitle');
  if (titleEl) {
    titleEl.textContent = `Step ${curIdx + 1} Rating — ${curName}`;
  }

  ['emaQ1', 'emaQ2', 'emaQ3'].forEach(name => {
    const radio = document.querySelector(`input[name="${name}"][value="1"]`);
    if (radio) radio.checked = true;
  });

  overlay.hidden = false;
}

async function submitStepEmaSurvey() {
  const q1Radio = document.querySelector('input[name="emaQ1"]:checked');
  const q2Radio = document.querySelector('input[name="emaQ2"]:checked');
  const q3Radio = document.querySelector('input[name="emaQ3"]:checked');

  const q1 = q1Radio ? parseInt(q1Radio.value, 10) : 1;
  const q2 = q2Radio ? parseInt(q2Radio.value, 10) : 1;
  const q3 = q3Radio ? parseInt(q3Radio.value, 10) : 1;
  const curIdx = studySessionState.currentStepIndex;
  const curName = studySessionState.stepNames[curIdx];

  const payload = {
    response_id: `ema_${Date.now()}_${Math.floor(Math.random() * 1000)}`,
    session_id: studySessionState.sessionId || null,
    timestamp: Date.now() / 1000,
    participant_code: studySessionState.participantCode,
    group: studySessionState.group,
    role: studySessionState.role,
    step: curName,
    q1_emotional_tension: q1,
    q2_perceived_demand: q2,
    q3_somatic_symptoms: q3
  };

  try {
    await fetch('/api/study/ema', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
  } catch (err) {
    console.warn('[STUDY] Error saving EMA response:', err);
  }

  const overlay = document.getElementById('studyEmaOverlay');
  if (overlay) overlay.hidden = true;

  if (curIdx < 3) {
    startProtocolStep(curIdx + 1);
  } else {
    finishProtocolSession();
  }
}

async function finishProtocolSession() {
  if (studySessionState.stepTimer) clearInterval(studySessionState.stepTimer);
  if (studySessionState.windowLoggerTimer) clearInterval(studySessionState.windowLoggerTimer);

  studySessionState.active = false;
  window.studySessionActive = false;
  studyAudioFrames = [];
  studyPendingTriggerLatch = false;
  studySessionState.endTime = Date.now();
  setStudyBlinded(false);

  if (typeof wsSend === 'function') {
    wsSend({ type: 'set_study_mode', enabled: studyModeActive, blinded: false });
  }

  const durationSec = Math.round((studySessionState.endTime - studySessionState.startTime) / 1000);
  const durationStr = `${Math.floor(durationSec / 60)}m ${durationSec % 60}s`;

  const summaryPayload = {
    session_id: studySessionState.sessionId || `sess_${Date.now()}`,
    participant_code: studySessionState.participantCode,
    group: studySessionState.group,
    role: studySessionState.role,
    completed_at: Date.now() / 1000,
    duration_sec: durationSec,
    step_stats: studySessionState.stepStats
  };

  try {
    await fetch('/api/study/finish', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(summaryPayload)
    });
  } catch (err) {
    console.warn('[STUDY] Error saving session summary:', err);
  }

  const pCodeEl = document.getElementById('sumParticipantCode');
  const grpEl = document.getElementById('sumGroup');
  const roleEl = document.getElementById('sumRole');
  const durEl = document.getElementById('sumDuration');

  if (pCodeEl) pCodeEl.textContent = studySessionState.participantCode;
  if (grpEl) grpEl.textContent = studySessionState.group;
  if (roleEl) roleEl.textContent = studySessionState.role;
  if (durEl) durEl.textContent = durationStr;

  const fmtStepQuality = (stat) => {
    if (!stat || stat.ticks === 0) return '0% face / 0% speech (0 windows)';
    const fPct = Math.round((stat.faceTicks / stat.ticks) * 100);
    const sPct = Math.round((stat.speechTicks / stat.ticks) * 100);
    return `${fPct}% face / ${sPct}% speech (${stat.ticks}w)`;
  };

  const s1 = document.getElementById('sumStep1Quality');
  const s2 = document.getElementById('sumStep2Quality');
  const s3 = document.getElementById('sumStep3Quality');
  const s4 = document.getElementById('sumStep4Quality');
  if (s1) s1.textContent = fmtStepQuality(studySessionState.stepStats[0]);
  if (s2) s2.textContent = fmtStepQuality(studySessionState.stepStats[1]);
  if (s3) s3.textContent = fmtStepQuality(studySessionState.stepStats[2]);
  if (s4) s4.textContent = fmtStepQuality(studySessionState.stepStats[3]);

  const sumQualityEl = document.getElementById('sumSignalQuality');
  if (sumQualityEl) {
    const totalTicks = studySessionState.stepStats.reduce((acc, s) => acc + s.ticks, 0);
    const totalFace = studySessionState.stepStats.reduce((acc, s) => acc + s.faceTicks, 0);
    if (totalTicks === 0) {
      sumQualityEl.textContent = 'No windows logged';
    } else {
      const overallFacePct = Math.round((totalFace / totalTicks) * 100);
      sumQualityEl.textContent = `${overallFacePct}% Face Tracked (${totalTicks} windows)`;
    }
  }

  switchStudyStage('summary');
}

function exportStudyCsv() {
  window.location.href = '/api/study/export/csv';
}

async function withdrawParticipantPrompt() {
  const code = window.prompt(
    'Enter Participant Code to permanently erase all records (Windows, EMA ratings, and Registry):',
    studySessionState.participantCode || ''
  );
  if (!code || !code.trim()) return;

  const trimmed = code.trim().toUpperCase();
  const confirmed = window.confirm(
    `PERMANENT DELETION WARNING:\n\nAre you sure you want to permanently erase all study records for ${trimmed}?\n\nThis cannot be undone.`
  );
  if (!confirmed) return;

  try {
    const resp = await fetch('/api/study/withdraw', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ participant_code: trimmed })
    });
    const data = await resp.json();
    if (resp.ok) {
      showToast(`Participant ${trimmed} withdrawn: all records permanently erased.`, 'success', 5000);
      closeStudyRunner();
    } else {
      showToast(`Withdrawal failed: ${data.detail || 'Server error'}`, 'warning', 5000);
    }
  } catch (err) {
    showToast(`Withdrawal network error: ${err.message}`, 'warning', 5000);
  }
}

function bindStudyModeControls() {
  const toggle = document.getElementById('studyModeToggle');
  if (toggle) {
    toggle.addEventListener('change', () => {
      setStudyMode(toggle.checked);
    });
  }

  const btnLaunch = document.getElementById('btnLaunchStudy');
  if (btnLaunch) btnLaunch.addEventListener('click', initStudyRunner);

  const btnClose = document.getElementById('studyModalClose');
  if (btnClose) btnClose.addEventListener('click', closeStudyRunner);

  const adultCheck = document.getElementById('studyAdultCheck');
  if (adultCheck) adultCheck.addEventListener('change', updateConsentProceedState);

  const consentCheck = document.getElementById('studyConsentCheck');
  if (consentCheck) consentCheck.addEventListener('change', updateConsentProceedState);

  const codeInput = document.getElementById('studyParticipantCode');
  if (codeInput) codeInput.addEventListener('input', () => {
    codeInput.value = codeInput.value.toUpperCase();
    updateConsentProceedState();
  });

  const btnProceed = document.getElementById('btnProceedToQuality');
  if (btnProceed) btnProceed.addEventListener('click', registerParticipantAndProceed);

  const btnBack = document.getElementById('btnBackToConsent');
  if (btnBack) btnBack.addEventListener('click', () => {
    if (studySessionState.qaInterval) clearInterval(studySessionState.qaInterval);
    switchStudyStage('consent');
  });

  const btnStart = document.getElementById('btnStartProtocol');
  if (btnStart) btnStart.addEventListener('click', startProtocolSession);

  const btnSkip = document.getElementById('btnSkipStep');
  if (btnSkip) btnSkip.addEventListener('click', () => {
    if (studySessionState.stepTimer) clearInterval(studySessionState.stepTimer);
    showStepEmaSurvey();
  });

  const btnMath = document.getElementById('btnMathSubmit');
  if (btnMath) btnMath.addEventListener('click', handleMathSubmit);

  const mathInput = document.getElementById('mathAnswerInput');
  if (mathInput) {
    // Allow Enter key to trigger math answer submission
    mathInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') handleMathSubmit();
    });
  }

  const btnSubmitEma = document.getElementById('btnSubmitEmaSurvey');
  if (btnSubmitEma) btnSubmitEma.addEventListener('click', submitStepEmaSurvey);

  const btnExport = document.getElementById('btnExportStudyCsv');
  if (btnExport) btnExport.addEventListener('click', exportStudyCsv);

  const btnSumExport = document.getElementById('btnSummaryExportCsv');
  if (btnSumExport) btnSumExport.addEventListener('click', exportStudyCsv);

  const btnWithdraw = document.getElementById('btnWithdrawParticipant');
  if (btnWithdraw) btnWithdraw.addEventListener('click', withdrawParticipantPrompt);

  const btnSumWithdraw = document.getElementById('btnSummaryWithdraw');
  if (btnSumWithdraw) btnSumWithdraw.addEventListener('click', withdrawParticipantPrompt);

  const btnSumDone = document.getElementById('btnSummaryDone');
  if (btnSumDone) btnSumDone.addEventListener('click', closeStudyRunner);
}

init();
