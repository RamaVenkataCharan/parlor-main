# Frontend Binding & Data-Truthfulness Audit (`B4`)

**Audit Date:** 2026-12-05  
**Scope:** [`src/parlor/web/index.html`](../src/parlor/web/index.html), [`src/parlor/web/static/app.js`](../src/parlor/web/static/app.js), [`src/parlor/server.py`](../src/parlor/server.py)  
**Rule:** Every displayed number and status indicator must originate from a real live sensor, browser device API, local WebSocket frame, or local REST response. Unavailable or stale measurements must display `—` or `Checking...` / `Idle` — never static placeholder metrics.

---

## 1. Global Header, Connection & Settings Panel

| UI Element | HTML ID | Default (Pre-Data) | Live Data Source & Event | Missing / Stale / Rejected Behavior |
| :--- | :--- | :--- | :--- | :--- |
| Server / WS Pill | `#status`, `#statusText` | `Connecting...` | Browser `WebSocket` lifecycle (`onopen` -> `Connected`, `onerror`/`onclose` -> `Reconnecting...` / `Connection Failed` / `4001` single-tab reject) | Red dot + disconnect / `4001` single-tab error toast |
| Top Mode Tab | `#viewWellnessBtn`, `#viewDiagnosticsBtn` | Diagnostics active | DOM tab click toggles `.diagnostics-view` / `.wellness-view` | Independent of WS/media capture |
| Persistent Study Badge | `#studyModeBadge` | Hidden | Enabled when Settings `#studyModeToggle` or Study modal active | Displays `Study mode: recording numeric features locally` |
| Simulated Banner | `#simulatedInputBadge` | Hidden | Visible **only** when `#demoModeToggle` (`SIMULATED`) is enabled | Displays `SIMULATED INPUT` warning pill |
| Microphone Telemetry | `#diagMic` | `⚫ No device` | Live `MediaStream.getAudioTracks()[0]` (`enabled`, `muted`, `readyState`, `label`) via `updateDiagnostics()` | `⚫ No device` / `🔴 Muted` / `🔴 Disconnected` |
| VAD Engine Telemetry | `#diagVad` | `🔴 Not ready` | `@ricky0123/vad-web` `MicVAD.new()` runtime initialization (`myvad !== null`) | `🔴 Not ready` until WASM/ONNX VAD initializes |
| WebSocket Telemetry | `#diagWs` | `🔴 Disconnected` | Live `ws.readyState === WebSocket.OPEN` (`wsOpen()`) | `🔴 Disconnected` on close/error |
| Local Server / LLM | `#diagLlm` | `⚪ Checking...` | `system_status.model_ready` + active turn state (`state === 'processing'` / `'speaking'`) via `lastModelReady` | `⚪ Checking...` until `system_status`; `🔴 Offline` if `model_ready === false`; reverts to `⚪ Checking...` on WS drop |
| Sensitivity Preset | `#wellnessSensitivity`, `#wellnessPolicyLabel` | `Balanced (3 cycles, 300s cooldown)` | Server WS ack (`set_wellness_sensitivity` -> policy feedback) | Updates only after selection change |
| Research Opt-In | `#researchOptInToggle` | Off (disabled if unconfigured) | `system_status.research_opt_in` & `research_configured` (`reasoner.enabled()` in `server.py`) | Disabled with `No API key configured` sublabel if absent |

---

## 2. Live Camera, Face Mesh & Facial Signals Card

| UI Element | HTML ID | Default (Pre-Data) | Live Data Source & Event | Missing / Stale / Rejected Behavior |
| :--- | :--- | :--- | :--- | :--- |
| Camera Stream Badge | `#videoLiveBadge`, `#videoLiveText` | `CAMERA ON` (active check) | Real `MediaStream.getVideoTracks()` + `cameraEnabled` (`CAMERA ON`, `CAMERA OFF`, `CAMERA PAUSED`, `ACCESS DENIED`, `CAMERA BUSY`) | Updates immediately on track error, mute, toggle, or `endSession()` |
| Face Mesh Switch | `#faceMeshToggle` | Checked (`true`) | Controls `#landmarkOverlay` rendering independently of backend extraction | Clears overlay canvas immediately when unchecked |
| Video FPS Readout | `#cameraFpsValue` | `— FPS` | `requestVideoFrameCallback` / frame loop delta over real frames (`updateCameraFpsUI()`) | `— FPS` when camera paused, off, ended, or stalled |
| Face Overlay Status | `#faceOverlayStatus`, `#faceOverlayDot` | `No face detected.` | WS `wellness_facial_metrics` (`face_detected`, 468 normalized `landmarks`) | Clears canvas & sets `No face detected.` immediately on `!face_detected` or after `> 1500 ms` silence |
| Camera Placeholder | `#cameraPlaceholder`, `#placeholderTitle`, `#placeholderSubtext` | Hidden once stream live | Real `getUserMedia` errors (`NotAllowedError`, `NotReadableError`, `NotFoundError`) or manual pause / `endSession()` | Displays exact recovery guidance (`Permission Denied`, `Device In Use`, `Camera Paused`, `Session Ended`) |
| Facial Signals Tag | `#faceLiveTag` | `Idle` | Freshness (`Date.now() - lastFaceSnapshotAt <= 1500`) + track live state | `Idle` / `Paused` |
| AU04 Brow lower | `#faceAU04Value`, `#faceAU04Bar` | `—`, `0%` | WS `wellness_facial_metrics.face.au04_brow_furrow` (MediaPipe FaceLandmarker blendshapes) | Cleared to `—`, `0%` immediately when `!face_detected`, `> 1500 ms` stale, or `endSession()` |
| AU07 Lid tighten | `#faceAU07Value`, `#faceAU07Bar` | `—`, `0%` | WS `wellness_facial_metrics.face.au07_lid_tightener` | Same (`—`, `0%`) |
| AU15 Lip corner depress | `#faceAU15Value`, `#faceAU15Bar` | `—`, `0%` | WS `wellness_facial_metrics.face.au15_lip_depressor` | Same (`—`, `0%`) |
| AU20 Lip stretch | `#faceAU20Value`, `#faceAU20Bar` | `—`, `0%` | WS `wellness_facial_metrics.face.au20_lip_stretcher` | Same (`—`, `0%`) |
| Head Pose (Yaw/Pitch/Roll) | `#facePoseValue` | `Yaw —° Pitch —° Roll —°` | `solvePnP` Euler angles (`face.head_yaw`, `head_pitch`, `head_roll`) | Reset to `Yaw —° Pitch —° Roll —°` immediately on face exit / stale / `endSession()` |
| Facial Pipeline Note | `#faceRailStatus` | `No face detected.` / `Camera paused` | `updateFaceRailStatus()` based on camera stream & tracking lock | `Idle` / `Camera off` / `Tracking active` |

---

## 3. Voice Signals, Waveform & Conversation Log

| UI Element | HTML ID | Default (Pre-Data) | Live Data Source & Event | Missing / Stale / Rejected Behavior |
| :--- | :--- | :--- | :--- | :--- |
| Voice Waveform Strip | `#waveform` | Flat baseline (`0` amplitude) | Live `AnalyserNode` time-domain FFT buffer from real mic `MediaStream` | Flatline when muted/ended (Demo Mode draws `SIMULATED` sine wave only while active) |
| Conversation Mode Chip | `#modeChip`, `#modeLabel` | Visible (`Conversation`) | WS `mode_changed.mode` (`conversation`, `translate`, `listen`) | Always visible; `Back to Conversation` shows in non-default modes |
| Message Log & Counter | `#messages`, `#msgCountBadge` | `0 messages` | WS `transcript`, `text_delta`, `turn_final`; `stripProtocolMarkers()` strips `###TRANSCRIPT:`/`###RESPONSE:` even across split token chunks | Never renders raw protocol markers |
| Voice Signals Tag | `#voiceLiveTag` | `Idle` | Audio track mute state + `lastVoiceSnapshotAt` (`<= 1500 ms` active) | `Muted` or `Idle` |
| Voice Activity (`rms_energy`) | `#voiceActivityValue`, `#voiceActivityBar` | `—`, `0%` | WS `wellness_vocal_metrics.vocal` (`speech_detected`, `rms_energy`) via `WellnessService.get_vocal_snapshot()` | Clears to `—` after `1500 ms` without speech, on mute, or `endSession()` |
| Pitch Variability (`f0_std_hz`) | `#voicePitchValue`, `#voicePitchBar` | `—`, `0%` | WS `wellness_vocal_metrics.vocal.f0_std_hz` (`Hz`) | Clears to `—` after `1500 ms` of silence |
| Speech Pace | `#voicePaceValue`, `#voicePaceBar` | `—`, `0%` | WS `wellness_vocal_metrics.vocal.speech_pace_relative` (onset-rate relative) | Clears to `—` after `1500 ms` of silence |
| Steadiness | `#voiceSteadinessValue`, `#voiceSteadinessBar` | `—`, `0%` | WS `wellness_vocal_metrics.vocal.pitch_steadiness` | Clears to `—` after `1500 ms` of silence |
| Mic & VAD Pills | `#micPill`, `#vadPill` | `Mic (muted)` / `VAD` | Real audio track enabled/muted/ended state + `speechActive` VAD state | Updates immediately on hardware mute/toggle/end |

---

## 4. Local Model & Privacy Card

| UI Element | HTML ID | Default (Pre-Data) | Live Data Source & Event | Missing / Stale / Rejected Behavior |
| :--- | :--- | :--- | :--- | :--- |
| Model Readiness Badge | `#modelStatusBadge`, `#modelReadyVal` | `Checking local model...` | WS `system_status` (`model_ready`, `model_name`) queried from `llama.is_healthy()` + `/props` | `Offline / unavailable` when `llama-server` unreachable |
| Baseline Status | `#baselineActiveVal`, `#baselineCheckIcon` | `calibrating (0/60 s)` (`⚪` neutral) | WS `system_status` & facial/vocal telemetry `baseline` (`BaselineCalibrator.get_status()`: `status`, `calibrated`, `used`) | Displays `"active"` in **muted grey** (`.verify-val.neutral`) when `used === false` (0 F0 samples collected) and **green** (`.verify-val.ok`) only when `used === true` |
| Schema Verification | `#schemaValidVal`, `#schemaCheckIcon` | `Checking schema...` | WS `system_status` (`schema_valid`, `schema_version`) | `⚪` neutral until validated |
| Network Audit Counter | `#privateStateVal` | `Non-local requests: 0 (100% on-device)` | `window.fetch` wrapper (`nonLocalRequestCount`) counting any non-`127.0.0.1`/non-`localhost` host requests | Increments dynamically if external host contacted |

---

## 5. Wellness Overview View & Intervention Overlay

| UI Element | HTML ID | Default (Pre-Data) | Live Data Source & Event | Missing / Stale / Rejected Behavior |
| :--- | :--- | :--- | :--- | :--- |
| Affective State Pill & Reason | `#wellnessStateTier`, `#wellnessStateReason` | `—` (`tier-idle`), `Awaiting live facial and vocal observation.` | WS `wellness_assessment` (`tier`, `stress_level`, `confidence`, `insufficient_signal`, `primary_drivers`, `explainable_reasoning`) | Resets cleanly to `—` (`tier-idle`) on `endSession()`, Demo Off, or study reset |
| Tier Distribution Bar | `#tierSegmentRelaxed`, `#tierSegmentElevated`, `#tierSegmentHigh`, `#tierSegmentInsufficient` | None active | Updated by `updateWellnessOverview()` on live `wellness_assessment` (`0`, `1`, `2`, `-1`/`insufficient_signal`) | All inactive until assessment arrives or after session end |
| 60-Min Trend Chart & Summary | `#wellnessHistoryCanvas`, `#wellnessHistorySummary` | Empty axis, `Trajectory: —` | Real per-cycle `wellnessHistoryLog` accumulated from live `wellness_assessment` messages | Cleared cleanly on `endSession()` |
| Signal Fusion Panel | `#faceFusionState`, `#voiceFusionState`, `#reasonFusionState` | `IDLE` | Live facial freshness, vocal snapshot, and SLM reasoning status | Returns to `IDLE` when sensors silent/idle |
| Intervention Card | `#interventionCard`, `#interventionTitle`, `#interventionCategory`, `#interventionNote` | Hidden (`—`) | WS `intervention_triggered` (`trigger_decision === true` + structured JSON explanation/cues) | Never pre-populated with static fake AU scores; tagged `SIMULATED INPUT` in Demo Mode; suppressed during blinded Study sessions (`STUDY_SESSION_ACTIVE`) |
| Toast Banner Container | `#toastContainer` | Empty | `showToast()` | Enforces single non-stacking `.toast-banner` (`<= 1` active toast; preserves active critical error notices) |

---

## 6. Study Mode Runner (`#studyModal`)

| UI Element | HTML ID | Default (Pre-Data) | Live Data Source & Event | Missing / Stale / Rejected Behavior |
| :--- | :--- | :--- | :--- | :--- |
| Participant Consent & Setup | `#studyAdultCheck`, `#studyConsentCheck`, `#studyParticipantCode`, `#studyParticipantRole`, `#studyParticipantGroup` | Auto-generated next code (`/api/study/participants`), boxes unchecked | `GET /api/study/participants`, `POST /api/study/register` (`StudyStorage` registry) | Disables `#btnProceedToQuality` until 18+ and consent checked; blocks mixed-group reuse |
| QA Check Meters | `#qaAU04Val`..`#qaAU20Val`, `#qaPoseVal`, `#qaMicVal`, `#qaFacePct` | `—`, `Yaw —° Pitch —° Roll —°`, `—`, `0%` | Real `window.currentFaceSnapshot`, `window.currentVocalSnapshot`, live mic RMS | Immediately resets AU/Pose meters to `—` on `!face_detected`; **no** timeout auto-pass (`>= 95%` face, AU delta >= `0.08`, RMS > `0.02`, lighting check all strict) |
| Protocol Step Logger | `#protocolCountdown`, `startWindowLogger()` | `03:00` countdown | `buildStudyWindowPayload()` merging fresh `_receivedAt`-checked `currentFaceSnapshot`, `currentVocalSnapshot`, `latestWellnessState` -> `POST /api/study/window` | Deduplicates unchanged `_receivedAt` timestamps; marks `-1` + `insufficient_signal: true` when no valid assessment exists; server suppresses spoken LLM replies |
| Summary & Export | `#sumParticipantCode`..`#sumSignalQuality` | `—` | Computed from real session telemetry & EMA submissions; exports CSV via `GET /api/study/export/csv` | `btnSummaryWithdraw` permanently deletes participant rows via `POST /api/study/withdraw` |

---

## 7. Deliberate Static / Mode Exceptions

- **UI Labels & Controls:** Preset descriptions in `#wellnessPolicyLabel`, protocol instructions, button text (`Camera on`, `Mic on`, `End session`), and step badges are UI chrome, not measurements.
- **Demo Mode (`#demoModeToggle`):** Explicitly simulates stress biomarkers and intervention cards for offline demonstrations and displays a persistent `#simulatedInputBadge` (`SIMULATED INPUT`). It never populates real study data (`StudyStorage`).
- **Session Footer & Privacy Disclaimer:** Bottom bar text (`Observable signals only. Not a medical diagnosis.`) is static compliance text.
