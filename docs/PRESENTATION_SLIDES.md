# PROJECT PRESENTATION: EMO ASSISTANT ("PARLOR")
## On-Device Multimodal Affective Wellness Monitoring & Conversational AI

**Batch:** 14 | **Section:** A | **Branch:** Computer Science and Engineering  
**Academic Year:** 2026–2027  
**Project Guide:** Mrs. V. Aruna, Project Guide, Dept. of CSE  
**Team Members:**
- M. Rama Venkata Charan (Roll No: 23KN1A0543)
- B. Murali Gopi (Roll No: 23KN1A0515)
- M. Kumar Siva Sai (Roll No: 23KN1A0542)
- Y. Yashwanth Prakash (Roll No: 23KN1A0571)

---

### Slide 1: Title & Overview
- **Project Title:** EMO Assistant ("Parlor")
- **Subtitle:** On-Device Multimodal Affective Wellness Monitoring and Real-Time Voice Assistant
- **Domain:** Affective Computing, Edge AI, Multimodal Signal Processing, Human-Computer Interaction
- **Academic Context:** Major Project — Department of Computer Science & Engineering (Batch 14, Section A, Academic Year 2026–2027)
- **Project Guide:** Mrs. V. Aruna, Project Guide, Dept. of CSE

---

### Slide 2: The Problem: Silent Workplace Burnout & Wearable Friction
- **The Burnout Crisis:** Knowledge workers suffer from insidious "stress blindness" — accumulating cognitive fatigue and autonomic tension without conscious awareness.
- **Wearable Friction:** Smartwatches and chest bands require charging, cause skin irritation, cost \$200–\$500, and suffer from high abandonment rates.
- **Manual Logging Failure:** Subjective journaling apps experience substantial user attrition within the initial weeks due to workflow disruption (Baumel et al., 2019; Eysenbach, 2005).
- **Cloud Privacy Dilemma:** Transmitting raw webcam video and microphone audio to remote servers introduces catastrophic privacy and compliance risks (GDPR/HIPAA).
- **Brittle Thresholds:** Static statistical cutoffs misclassify animated speaking as stress, triggering irritating false alarms.

---

### Slide 3: The Proposed Solution: Parlor
- **Passive & Sensorless:** Operates entirely through existing, commodity laptop webcams and built-in microphones.
- **Multimodal Perception:** Simultaneously tracks facial Action Units (MediaPipe FaceMesh) and vocal acoustic biomarkers (DSP feature extraction).
- **Cognitive SLM Reasoning:** Replaces brittle thresholds with an on-device Small Language Model (Gemma 4 E2B IT at Q4_0) performing qualitative pattern reasoning.
- **Explainable Provenance:** Every intervention discloses the physiological signals that triggered it via a *"Why did this fire?"* interface.
- **Strict Local Isolation:** Default `PARLOR_STRICT_LOCAL=1` enforces a server-side lock blocking external delegation and locking the Research toggle (`0` outbound runtime traffic proved in `evidence/strict_local_privacy_audit.json`); weights are downloaded once at setup, and optional research mode is gated behind `PARLOR_STRICT_LOCAL=0` + `GEMINI_API_KEY`.

---

### Slide 4: High-Level System Architecture
- **Single-Process Coexistence:** Conversational voice turns and passive affective monitoring run concurrently in a single Python 3.12 `asyncio` process.
- **WebSocket Gateway:** Browser client streams 720p canvas frames (2 fps) and 16 kHz 16-bit PCM audio chunks over `/ws`.
- **Decoupled Heavy Compute:** MediaPipe landmarking, vocal FFT extraction, and SLM completions are offloaded to a thread pool executor, maintaining UI responsiveness.
- **Local Model Backends:**
  - `smart-turn-v3.2.onnx` (Acoustic turn boundary classifier, 68 ms)
  - `llama-server` (Gemma 4 E2B IT Q4_0, CUDA 12.4 GPU accelerated)
  - `kokoro-v1.0.onnx` (Neural speech synthesis, streaming audio chunks)
  - SQLite (`wellness_history.db` with deterministic indexing)

---

### Slide 5: Perception Layer: Facial Micro-Expression Extraction
- **Landmarking Core:** Google MediaPipe FaceMesh tracking 478 3D landmarks in real time (**3.97 ms mean, 4.81 ms p95** on CPU with real face; **1.92 ms** on blank frame early exit).
- **Condition Robustness:** Dim light 15% lux (**4.39 ms mean**, simulated); Head turned ~30° (**4.69 ms mean**, simulated).
- **Target Action Units (FACS):**
  - **AU04 (Brow Lowerer):** Medial brow contraction normalized to nasal bridge (corrugator supercilii — cognitive strain).
  - **AU07 (Lid Tightener):** Palpebral fissure narrowing (orbicularis oculi — visual strain/fatigue).
  - **AU20 (Lip Stretcher):** Transverse oral commissure displacement (somatic tension).
- **Eye Aspect Ratio (EAR):** Tracks spontaneous blink suppression and fatigue flutter.
- **Perspective Filtering:** Perspective-n-Point (PnP) solver extracts head pitch, yaw, and roll.

---

### Slide 6: Perception Layer: Vocal Acoustic Biomarkers
- **DSP Core:** Real-time NumPy and SciPy signal processing (**2.85 ms mean, 3.73 ms p95** execution latency).
- **Target Acoustic Indicators:**
  - **Pitch Delta ($\Delta F0$):** Parabolic interpolation over autocorrelation peaks; measures fundamental frequency rise against baseline.
  - **Jitter (%):** Cycle-to-cycle frequency perturbation reflecting vocal fold micro-tremors under autonomic arousal.
  - **Shimmer (%):** Cycle-to-cycle amplitude perturbation reflecting laryngeal instability.
  - **Spectral Tension:** High-to-low frequency spectral energy distribution ($>1\text{ kHz} / <1\text{ kHz}$) measuring laryngeal constriction.
  - **Pause Ratio:** Ratio of active phonation to silent pauses during speech turns.

---

### Slide 7: Cognitive Layer: Qualitative SLM Pattern Reasoning
- **Small Language Model:** Google Gemma 4 E2B IT quantized at `Q4_0` (3.35 GB GGUF) running locally via `llama-server`.
- **Structured Schema Interface:** JSON requested via schema; parser tolerates extra text, producing validated `tier` (0, 1, 2), `confidence` (0.0–1.0), `reasoning`, and `contributing_factors`.
- **Inference Latency:** Standard prompts (`N=30`): **2.14 s mean / 2.44 s p95 / 2.45 s max** on NVIDIA RTX 4050 GPU. Conflict CoT (`N=5`): **2.79 s mean / 3.95 s p95 / 4.32 s max**. Pooled (`N=35`): **2.23 s mean / 2.46 s linear p95 (`2.49 s` upper) / 4.32 s max**, within the 5.0 s budget (+0.68 s margin worst-case).
- **Temporal Fusion:** 8-second observation window buffer computes running statistics and acoustic delta ($F_0 = 145.0\text{ Hz}$); dynamic per-user baseline calibration identified as future work.

---

### Slide 8: Why an SLM Over Brittle Thresholds? (Cross-Modal Disambiguation)
- **The Threshold Failure Case:** A user laughing or speaking passionately raises vocal pitch ($\Delta F0 > 30\text{ Hz}$). A static threshold immediately misfires a high-stress alarm.
- **Parlor's SLM Disambiguation:**
  - Input: Elevated vocal pitch ($\Delta F0 = +32\text{ Hz}$) + completely relaxed face (AU04 = 0.05).
  - SLM Output: **Tier 1** (Confidence 0.72).
  - SLM Reasoning: *"Assessed as Moderate Stress due to conflicting signals between modalities... Vocal biomarkers indicate acoustic tension while facial expressions remain neutral."*
- **Signal Honesty:** When camera is covered and user is silent $\rightarrow$ stored and displayed as **"insufficient signal"** (numeric score -1.0, confidence 0.0), suppressing all interventions and strictly excluded from EMA ground-truth analysis.

---

### Slide 9: Intervention Policy & Anti-False-Positive Gating
- **Multi-Cycle Hysteresis:** Interventions require sustained elevated tension across multiple observation windows before an alert can trigger. Single momentary spikes are logged but suppressed.
- **Sensitivity Profiles (Harmonized):**
  - *Conservative:* 4 consecutive cycles, 7.5-min (450 s) cooldown.
  - *Balanced (Default):* 3 consecutive cycles, 5.0-min (300 s) cooldown.
  - *Sensitive:* 2 consecutive cycles, 3.0-min (180 s) cooldown.
- **Insufficient Signal Window HOLD Policy:** Sensor occlusion / missing face (-1.0) holds the consecutive stress count to prevent transient occlusion wiping real distress, while strictly prohibiting interventions from firing.
- **User Control Agency:** One-click Snooze (10–60 mins) and Audio Mute directly from the UI.
- **Provenance Card:** Interactive UI card with expandable *"Why did this fire?"* panel displaying contributing biological signals.

---

### Slide 10: Conversational Engine & Concurrency Engineering
- **Real-Time Voice Assistant:** Built-in multimodal conversational agent sharing the same single-process `asyncio` event loop.
- **Conversational TTFA (30-Turn Alternating Benchmark with GPU Telemetry):**
  - Loop OFF: **1.920 s mean** (p50: 1.622 s, p95: 3.545 s, 95% CI: [1.663 s, 2.213 s]).
  - Loop ON Unmitigated: **1.739 s mean** (p50: 1.514 s, p95: 3.612 s, 95% CI: [1.467 s, 2.066 s]).
  - Loop ON Mitigated: **1.774 s mean** (p50: 1.483 s, p95: 3.419 s, 95% CI: [1.505 s, 2.077 s]).
  - Evaluated on NVIDIA RTX 4050 6GB Laptop GPU (plugged into AC power, 2700 MHz core clocks, 54°C–71°C GPU temp).
- **Smart-Turn Classifier:** `smart-turn-v3.2` ONNX model classifies audio completeness in **68.2 ms**, holding turn during mid-sentence hesitation.
- **Non-SLM Pipeline Overhead:** Total mean latency **10.89 ms** (Facial AU: 3.97 ms, Vocal DSP: 2.85 ms, DB write: 4.07 ms).
- **Resource Footprint:** Host working set RAM **2.42 GB** (`llama-server` 1.84 GB + `python` 0.61 GB; 5.24 GB private commit), Peak GPU VRAM **3.90 GB**, SQLite storage rate **132 KB / active hour**.

---

### Slide 11: Experimental Setup & Verification Protocol
- **Evaluation Workstation:**
  - OS: Windows 11 Home (64-bit)
  - CPU: Intel Core i5-13450HX (10 cores, 16 threads)
  - GPU: NVIDIA GeForce RTX 4050 Laptop GPU (6GB VRAM, CUDA 12.4)
  - RAM: 16 GB DDR5
- **Automated Test Suite:**
  - Full regression test suite covering end-to-end conversation, turn gating, delegation, facial/vocal extraction, fusion, and crash resilience.
  - **Results (3 Consecutive Full Runs of 182 Items / 30 Modules):** **`542 / 543` runnable executions passed (`99.82%`)** across `181` runnable + `1` intentional skip (`evidence/pytest_run1.log` `180/181` failing `test_mode_switch_state_transitions_and_subsequent_utterances`, `pytest_run2.log` `181/181`, `pytest_full.log` `181/181`); `test_mode_switch_state_transitions_and_subsequent_utterances` passed **`2/3` (`66.7%`)**; prior `178`-item baseline saw `2/3` flakes on `test_transcription_stability.py` (`capital_france: heard=None`) & `test_translation.py` (`3/3` here, voice-path ASR miss noted as a limitation); all `21/21` `tests/test_prepilot_contracts.py`, Study Mode, extraction, fusion, overlay, and UI contract suites passed `3/3` (prior `6b4efa8` baseline: `476/480 = 99.17%` across `161` items / `29` modules).
  - *Test Note:* All E2E tests execute live against Gemma 4 E2B; single remaining skip is `test_thinking_pause_is_held` in `tests/test_conversation.py:68` (*"the TTS fixture has finished-sounding falling prosody, which the acoustic classifier correctly reads as complete — real hesitation must be judged live"*).

---

### Slide 12: Empirical Performance & Latency Benchmarks
*All figures measured live on this machine and logged in `evidence/`:*

| Benchmark Component | Empirical Measured | Engineering Budget | Status | Evidence File |
|:---|:---:|:---:|:---:|:---|
| Facial AU Extraction (Real Face, p95) | **4.81 ms** (mean: 3.97 ms) | — | **PASS** | `evidence/facial_extraction_real.csv` |
| Facial AU Extraction (Blank / No Face) | **2.45 ms** (mean: 1.92 ms) | — | **PASS** | `evidence/facial_extraction_blank.csv` |
| Vocal DSP Extraction (CPU, p95) | **3.73 ms** (mean: 2.85 ms) | — | **PASS** | `evidence/vocal_extraction.csv` |
| SQLite Logging Latency (p95) | **5.29 ms** (mean: 4.07 ms) | — | **PASS** | `evidence/db_write_latency.csv` |
| Wellness SLM Latency (GPU, Standard p95) | **2.45 s** (mean: 2.14 s, p50: 2.23 s) | $\le 5.0\text{ s}$ (window) | **PASS (+2.55s)** | `evidence/wellness_slm_latency.csv` |
| Wellness SLM Latency (GPU, Conflict CoT, N=5) | **2.79 s mean / 3.95 s p95 / 4.32 s max** (Pooled N=35: 2.23 s mean / 2.46 s linear p95) | $\le 5.0\text{ s}$ (window) | **PASS (+0.68s worst-case)** | `evidence/live_pattern_reasoning.json` |
| Conversational Turn TTFA (Loop OFF, 30 turns) | **1.920 s mean** (p50: 1.622 s, p95: 3.545 s, CI: [1.66s, 2.21s]) | Baseline isolated voice mode | **MEASURED** | `evidence/voice_ttfa_summary.json` |
| Conversational Turn TTFA (Loop Mitigated, 30 turns) | **1.774 s mean** (p50: 1.483 s, p95: 3.419 s, CI: [1.51s, 2.08s]) | Interactive threshold $\le 2.00\text{ s}$ | **PASS (No distinguishable cost; CIs overlap)** | `evidence/voice_ttfa_summary.json` |
| Test Suite Integration (182 Items, 3 Runs) | **`542 / 543` runnable (`99.82%`)** | Run 1 `180/181` (`test_mode_switch` `2/3`), Run 2 `181/181`, Run 3 `181/181` (`1` skipped) | **VERIFIED (99.82%)** | `evidence/pytest_full.log` |
| Outbound Network Sockets | **0 (0.00 KB)** | $0.0\text{ KB}$ | **PASS** | `evidence/netstat_outbound.txt` |
| Peak VRAM (Session) | **3.90 GB** (3991 MB peak) | 6.0 GB capacity | **PASS** | `evidence/vram_cpu_usage.log` |
| Host Working Set RAM | **2.42 GB** (`llama-server` 1.84 GB + `python` 0.61 GB; 5.24 GB commit) | 16.0 GB capacity | **PASS** | `evidence/ram_working_set.txt` |
| Longitudinal Storage Growth | **132.00 KB/hour** (300.37 bytes/cycle) | Local SQLite | **PASS** | `evidence/storage_growth_rate.txt` |

*Examiner Reproducibility:* `powershell -ExecutionPolicy Bypass -File scripts/reproduce_numbers.ps1`

---

### Slide 13: Affective Validation & EMA Ground-Truth Study
*Distinguishing Quantization Agreement (Compression Fidelity) from Human Ground-Truth Agreement:*

- **Model Quantization Agreement:** Measures prediction similarity between 4-bit and FP16 models. Unquantized FP16 weights were not stored locally for Gemma 4 E2B $\rightarrow$ **NOT MEASURED**.
- **Human Ground-Truth Agreement:** Evaluates inferred stress against human self-reports. Preliminary reports used synthetic distributions for analysis smoke testing. Empirical human data is formally marked: **`NOT COLLECTED / REQUIRES HUMAN STUDY`**.
- **Integrated Study Mode & Mandatory Pilot Gate:** Built consent-first UI runner (`Settings` -> `Study Mode`, `pilot`/`calibration`/`validation` cohort isolation, strict `session_id` pairing, strict non-timeout 5-expression QA incl. `AU15`, Step 2 telemetry-only `1.5 s` streaming, `scripts/pilot_check.py` / `scripts/check_pilot_gate.py` enforcing $\ge 95\%$ face / $\ge 90\%$ vocal in speech / $< 5\%$ dups, `scripts/analyze_calibration.py`, `scripts/evaluate_ema.py`) ready for real-hardware pilot and human cohorts (`docs/STUDY_RUNBOOK.md`, `docs/ABSTRACT_TRACEABILITY.md`).
- **Empirical Live Reasoning Proofs:** Verified 10 feature vectors $\times$ 3 repeats (N=30 runs) covering Tier 0, Tier 1, and Tier 2 (`evidence/tier_sweep.csv`); cross-modal conflict reasoning verified live; zero-signal windows reported as `"insufficient signal"` (`evidence/live_zero_signal.json`).

---

### Slide 14: Privacy Architecture & Browser DevTools Audit (B1–B12)
- **Zero Outbound Data Transmission:** Socket inspection confirmed **0.00 KB** outbound network traffic during live operation.
- **Strict Local Loopback:** Binds strictly to `127.0.0.1:8000` (FastAPI) and `127.0.0.1:8081` (`llama-server`).
- **Vendored Offline VAD & Strict-Local Lock:** Vendored Silero VAD and removed Google Fonts CDN leak; default `PARLOR_STRICT_LOCAL=1` enforces a server-side lock blocking outbound research delegation and locking the UI toggle (`evidence/strict_local_privacy_audit.json`: `0` trap HTTP requests, `0` non-local browser requests; initial weights downloaded once at setup; external research codepath gated behind `PARLOR_STRICT_LOCAL=0` + `GEMINI_API_KEY`).
- **Browser Performance & Reliability (B1–B12):**
  - Clean page load in **0.887 s** with 0 console errors.
  - Single-session WebSocket policy (Code 4001 rejects concurrent tab without reconnect loops).
  - Watchdog respawn latency: **6.21 s mean** across 3 mid-session kill trials.
  - Extended 10-min (`600 s`) DevTools CDP trace: **16.42% main-thread busy**, `1` steady long task (`56.0 ms`), **+0.00 MB JS heap delta** (`9.54 MB -> 9.54 MB`), mean **30.0 FPS**, **0 console errors**, **0 external requests**, **100/100 Lighthouse Accessibility**, and **0 text `< 12px` / 0 contrast `< 4.5:1`** (`docs/FRONTEND_BINDING_AUDIT.md`, `evidence/ui/state_matrix/` retaining `11` face-free PNGs).
  - Client storage audit: **0.00 KB** biometric data retained in localStorage or IndexedDB.
  - Live model card proof: 3 cycles of Vector B07_V10 $\rightarrow$ Tier 2 card, driver chips, 2-min box breathing UI countdown timer, snooze 10m, mute toggle, sensitivity switching, and cooldown blocking.
- **Data Ephemerality:** Raw video frames and audio buffers are processed in volatile memory and immediately discarded. Only anonymized scalar feature vectors and clinical reasoning strings are stored in local SQLite.

---

### Slide 15: Limitations, Future Work & Conclusion
- **Clinical Role Boundary:** Parlor estimates behavioral stress signals and suggests micro-breaks; it is an occupational wellness tool, **NOT a medical diagnostic device**.
- **Limitations:** Student/developer participant cohorts, subjectivity of EMA self-report, camera performance in insufficient ambient lighting, and live demo recording (`REQUIRES HUMAN: record the demo`).
- **Future Directions:**
  - Dedicated NPU offload (Intel NPU, Snapdragon X Elite, Apple Neural Engine) to operate at $<5\text{ Watts}$.
  - Multi-day circadian baseline adaptation in local SQLite.
  - On-device parameter-efficient fine-tuning (LoRA) for user voice personalization.
- **Conclusion:** Parlor proves that explainable, non-invasive, and zero-cloud multimodal affective computing can run entirely on commodity consumer laptops.
