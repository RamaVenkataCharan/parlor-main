# FINAL PROJECT REPORT
## B.Tech in Computer Science and Engineering

---

# EMO Assistant ("Parlor"): On-Device Multimodal Affective Wellness Monitoring and Real-Time Conversational AI

### A Major Project Report Submitted in Partial Fulfillment of the Requirements for the Degree of
### BACHELOR OF TECHNOLOGY
### in
### COMPUTER SCIENCE AND ENGINEERING

**Submitted by:**
- **Student 1:** M. Rama Venkata Charan (Roll No: 23KN1A0543)
- **Student 2:** B. Murali Gopi (Roll No: 23KN1A0515)
- **Student 3:** M. Kumar Siva Sai (Roll No: 23KN1A0542)
- **Student 4:** Y. Yashwanth Prakash (Roll No: 23KN1A0571)

**Under the Guidance of:**  
**Mrs. V. Aruna**  
Project Guide  
Department of Computer Science and Engineering  

**Batch:** 14 | **Section:** A | **Academic Year:** 2026–2027  
**Department of Computer Science and Engineering**  
**[University / College Name Placeholder]**  

---

## CERTIFICATE

This is to certify that the project entitled **"EMO Assistant ('Parlor'): On-Device Multimodal Affective Wellness Monitoring and Real-Time Conversational AI"** is a bona fide record of work carried out by **Batch 14, Section A**:
- **M. Rama Venkata Charan** (Roll No: 23KN1A0543)
- **B. Murali Gopi** (Roll No: 23KN1A0515)
- **M. Kumar Siva Sai** (Roll No: 23KN1A0542)
- **Y. Yashwanth Prakash** (Roll No: 23KN1A0571)

under my guidance and supervision in partial fulfillment of the requirements for the award of the degree of **Bachelor of Technology in Computer Science and Engineering**.

\
\
**Mrs. V. Aruna**  
Project Guide  
Department of Computer Science and Engineering  

\
\
**Head of the Department**  
Department of Computer Science and Engineering  

---

## DECLARATION

We hereby declare that the project work entitled **"EMO Assistant ('Parlor'): On-Device Multimodal Affective Wellness Monitoring and Real-Time Conversational AI"** submitted to the Department of Computer Science and Engineering is an authentic record of our own original work conducted under the guidance of **Mrs. V. Aruna**. We further declare that this work has not been submitted previously to any other university or institute for any degree or diploma.

- **M. Rama Venkata Charan** (Roll No: 23KN1A0543)
- **B. Murali Gopi** (Roll No: 23KN1A0515)
- **M. Kumar Siva Sai** (Roll No: 23KN1A0542)
- **Y. Yashwanth Prakash** (Roll No: 23KN1A0571)

Date: November 1, 2026  
Place: [City Placeholder]

---

## ACKNOWLEDGMENTS

We express our profound gratitude to our esteemed project guide, **Mrs. V. Aruna**, for her invaluable guidance, continuous encouragement, and constructive critique throughout the architecture, implementation, and empirical verification of this project. Her insightful feedback on affective computing, on-device model architectures, and rigorous testing methodologies was instrumental in completing this work.

We extend our sincere thanks to the Head of the Department and the faculty members of the Department of Computer Science and Engineering for providing the laboratory facilities, computing infrastructure, and supportive academic environment necessary to pursue this research.

---

## ABSTRACT

Digital burnout and workplace cognitive fatigue in knowledge workers often develop silently, culminating in chronic exhaustion and reduced productivity before clinical symptoms are recognized. Existing workplace wellness solutions rely heavily on active manual self-logging—which suffers from severe user attrition—or continuous biometric wearables, which introduce skin discomfort, cost barriers, and severe privacy concerns regarding cloud biometric streaming. 

This project presents **Parlor**, a fully on-device multimodal artificial intelligence assistant and passive affective wellness monitoring platform that operates entirely on commodity laptop hardware. Parlor passively analyzes facial micro-expressions via MediaPipe FaceMesh Action Units (AU04 Brow Lowerer, AU07 Lid Tightener, AU15 Lip-Corner Depressor, AU20 Horizontal Lip Stretcher) and vocal acoustic biomarkers via real-time `NumPy`/`SciPy` digital signal processing (fundamental frequency mean and within-window SD, jitter, shimmer, voice steadiness, relative syllable-burst speech pace, and high-frequency energy ratio `> 1 kHz` as `vocal_tension_index`; note that no masseter/mandibular jaw-clench feature is computed — chin landmark 152 serves head pose anchoring only, as detailed in `docs/ABSTRACT_WORDING_NOTES.md`). Rather than enforcing static, brittle numeric thresholds, an on-device Small Language Model (Google Gemma 4 E2B IT quantized at `Q4_0` running via `llama-server`) performs qualitative reasoning over the pattern of signals, distinguishes animated conversation from genuine stress, runs a deterministic explanation-grounding validator (`validate_explanation_grounding` stripping unmeasured clinical/physiological prose such as `"sympathetic nervous system activation"` while keeping `primary_drivers` intact), dispatches matching `2-Minute Box Breathing` micro-interventions (`Start 2-Min Box Breathing`), and refuses malformed/offline outputs honestly as `"assessment unavailable"` (`tier=-2`, holding hysteresis without falling back to calm Tier 0). 

To prevent user annoyance and alert fatigue, an anti-false-positive trigger manager enforces a multi-cycle hysteresis policy (requiring consecutive elevated cycles) coupled with customizable sensitivity tiers, snooze timers, and provenance disclosures. The entire pipeline runs within a single-process, asynchronous Python 3.12 architecture alongside a responsive voice assistant utilizing acoustic turn-taking classification (`smart-turn-v3.2`) and local neural speech synthesis (`Kokoro-ONNX`).

Comprehensive empirical testing across the regression test suite verified stability across **182 collected test items across 30 modules** (`542 / 543` runnable executions passed = `99.82%` across 3 consecutive post-cleanup full runs against live `llama-server`: Run 1 achieved **180 passed, 1 failed, 1 skipped** [failing `tests/test_mode_switch.py::test_mode_switch_state_transitions_and_subsequent_utterances`, `2/3` = `66.7%` across the 3 runs], Run 2 achieved **181 passed, 1 skipped**, Run 3 achieved **181 passed, 1 skipped**, with 1 intentionally skipped by design [*'the TTS fixture has finished-sounding falling prosody, which the acoustic classifier correctly reads as complete — real hesitation must be judged live'*]; Run 3 saved in `evidence/pytest_full.log`; prior 3-run `178`-item baseline saw `2/3` flakes on `test_transcription_stability.py::test_transcripts_stay_faithful_as_audio_accumulates` [`capital_france: heard=None`] and `test_translation.py::test_translation_does_not_hold_incomplete_speech`, both passing `3/3` in this latest series while voice-path ASR/intent misses remain a documented stochastic voice limitation; all `21/21` `tests/test_prepilot_contracts.py`, Study Mode, extraction, fusion, overlay, and UI contract suites passed `3/3`; compared to historical `6b4efa8` baseline `476 / 480` = `99.17%` across `161` items / `29` modules). In rigorous 30-turn alternating live measurements on an NVIDIA GeForce RTX 4050 Laptop GPU (plugged into AC power, 2700 MHz core clocks, 54°C–71°C GPU temperature), Parlor achieved a conversational Time to First Audio (**TTFA**) of **1.92 s mean / 1.62 s p50 / 3.55 s p95** with background monitoring inactive (Loop OFF, 95% CI: [1.66 s, 2.21 s]), **1.74 s mean / 1.51 s p50 / 3.61 s p95** unmitigated (95% CI: [1.47 s, 2.07 s]), and **1.77 s mean / 1.48 s p50 / 3.42 s p95** with concurrent background wellness monitoring (Loop ON Mitigated, 95% CI: [1.51 s, 2.08 s]), with confidence intervals completely overlapping across all three conditions and three historical benchmark runs demonstrating no distinguishable cost on conversational latency. The end-to-end background SLM qualitative reasoning latency averaged **2.14 s mean / 2.44 s p95 / 2.45 s max** across standard prompts (`N=30`), and **2.79 s mean (`2.795 s`) / 3.95 s p95 (`3.953 s`) / 4.32 s max (`4.319 s`)** on extended cross-modal conflict CoT deliberation (`N=5`, pooled envelope across both sets `N=35`: **2.23 s mean / 2.46 s linear p95 (`2.49 s` upper order-statistic) / 4.32 s max**, leaving a **0.68 s safety margin** below the 5.0 s budget on the worst observed case), supported by a lightweight non-SLM feature extraction overhead of **10.89 ms mean** (3.97 ms facial, 2.85 ms vocal DSP, 4.07 ms SQLite persistence). Hardware monitoring confirmed a peak footprint of **3.90 GB dedicated GPU VRAM** (3991 MB / 6141 MB), **2.42 GB host process working set RAM** (5.24 GB committed), and a longitudinal storage growth rate of **132 KB/hour** (~1.03 MB / 8-hour workday). A network socket audit and live strict-local trap test confirmed **0.00 KB** of outbound data transmission during runtime operation under default `PARLOR_STRICT_LOCAL=1` (`0` trap HTTP calls, `0` non-local browser requests in `evidence/strict_local_privacy_audit.json`; strictly local loopback on `127.0.0.1`, weights downloaded once at setup, optional research mode server-locked unless explicitly unlocked; all face-bearing PNGs, `.har` captures, `.db` files, and `study_data/` scrubbed from the release repository and ZIP). Abstract traceability across 10 core claims stands at **4 `MET` / 6 `PARTIALLY MET` / 0 `NOT MET`** under strict verbatim criteria (or **6 `MET` / 4 `PARTIALLY MET`** under controlled-runtime + `PARLOR_STRICT_LOCAL=1` scope, holding Claim 3 vocal biomarkers `PARTIALLY MET` until the human pilot passes the vocal check; historical `6b4efa8` `7/3` preserved in `docs/ABSTRACT_TRACEABILITY.md`), where live human facial expression deltas, real-person baseline calibration, and human Ecological Momentary Assessment (**EMA**) cohort accuracy remain `REQUIRES HUMAN` using the integrated Study Mode runner and tightened Pilot Gate (`scripts/check_pilot_gate.py`). Synthetic and controlled feature vector evaluations confirmed robust cross-modal pattern reasoning, honest separation of `"assessment unavailable"` (`-2`) from `"insufficient signal"` (`-1`), deterministic explanation grounding, fine-grained Tier 2 reachability boundaries (AU04 $\ge$ 0.97, Pitch Delta $\ge$ +90Hz), and reliable multi-cycle `2-Minute Box Breathing` intervention triggering in Balanced mode verified with live-model inference over WebSockets. Parlor establishes that explainable, non-invasive affective wellness computing can be achieved locally, privately, and affordably on everyday personal computing devices.

---

## TABLE OF CONTENTS

1. **Introduction and Problem Statement**
   - 1.1 The Silent Epidemic of Digital Workplace Burnout
   - 1.2 Limitations of Existing Approaches
   - 1.3 Project Objectives and Research Scope
   - 1.4 Outline of the Report
2. **Literature Review and Related Work**
   - 2.1 Occupational Stress and Affective Computing
   - 2.2 Facial Action Coding System (FACS) in Stress Detection
   - 2.3 Acoustic Biomarkers of Cognitive Load and Tension
   - 2.4 Evolution of Edge AI and Small Language Models (SLMs)
   - 2.5 Ecological Momentary Assessment (EMA) Methodologies
3. **System Design and Architecture**
   - 3.1 Architectural Principles and Requirements
   - 3.2 Single-Process Asynchronous Pipeline Architecture
   - 3.3 Multimodal Perception Engine
   - 3.4 Temporal Fusion and Rolling Window Buffer
   - 3.5 SLM Reasoning Engine and Prompt Specification
   - 3.6 Anti-False-Positive Trigger Management and Intervention Policy
   - 3.7 Database Schema and Longitudinal State Storage
   - 3.8 User Interface Design and Feedback Mechanisms
4. **Implementation Details**
   - 4.1 System Environment and Technology Stack
   - 4.2 Software Modules and Responsibility Matrix
   - 4.3 On-Device Model Integration and Quantization Strategy
   - 4.4 Acoustic Turn-Taking and Speech Synthesis Pipeline
   - 4.5 Vendoring Local VAD Assets for Zero-Cloud Resilience
5. **Experimental Verification and Empirical Results**
   - 5.1 Verification Test Suite Audit (182 Collected Items Across 30 Modules, 3 Full Runs)
   - 5.2 System Latency and Subsystem Benchmark Breakdown
   - 5.3 Hardware Resource Utilization Profiling
   - 5.4 Privacy and Local Isolation Network Audit
   - 5.5 Ground-Truth Accuracy Validation (EMA Protocol Analysis)
   - 5.6 Cross-Modal Conflict and Signal Honesty Verification
6. **Discussion, Limitations, and Ethical Considerations**
   - 6.1 Clinical Role Boundary: Stress Signal Estimation vs Medical Diagnosis
   - 6.2 System Limitations Under Adverse Environmental Conditions
   - 6.3 Ethical Safeguards: Alert Fatigue, Over-Reliance, and Demographics
7. **Future Work and Conclusion**
   - 7.1 Potential Hardware and Algorithmic Extensions
   - 7.2 Summary of Contributions and Final Conclusion
8. **References**

---

## 1. INTRODUCTION AND PROBLEM STATEMENT

### 1.1 The Silent Epidemic of Digital Workplace Burnout
Modern knowledge work is increasingly mediated through digital displays, virtual meetings, and continuous asynchronous communication channels. While these technologies afford unprecedented geographical flexibility, they have precipitated widespread digital burnout, cognitive overload, and chronic workplace stress. According to occupational health studies, sustained stress triggers autonomic nervous system hyperactivation, leading to elevated cortisol levels, reduced executive function, cardiovascular strain, and eventual clinical burnout.

Crucially, stress rarely manifests instantaneously; it accumulates insidiously across extended work sessions. Knowledge workers frequently experience "stress blindness," where intense cognitive immersion blinds individuals to escalating physiological tension—such as prolonged brow furrowing, shallow irregular breathing, and vocal strain—until severe fatigue or headaches occur.

### 1.2 Limitations of Existing Approaches
Current interventions for workplace stress suffer from significant structural limitations:
1. **Manual Ecological Momentary Logging:** Mobile wellness applications prompt users to rate their mood or stress levels periodically. These systems suffer from drastic attrition rates common in self-monitoring eHealth interventions (Baumel et al., 2019; Eysenbach, 2005) because manual self-reporting introduces disruptive cognitive friction during deep work.
2. **Wearable Physiological Sensors:** Smartwatches and chest bands track Heart Rate Variability (HRV) and Galvanic Skin Response (GSR). However, consumer wearables require daily charging, introduce skin irritation, cost hundreds of dollars, and cannot visually or acoustically explain *why* an individual is stressed.
3. **Cloud-Based Surveillance Platforms:** Emerging enterprise sentiment analytics tools record employee video and audio and transmit the streams to corporate cloud servers. This approach creates catastrophic privacy risks, employee surveillance resistance, and compliance violations under regulations such as GDPR and CCPA.
4. **Brittle Fixed-Threshold Heuristics:** Traditional computer-vision stress tools employ rigid statistical cutoffs (e.g., if brow contraction > 0.6, trigger stress). In practice, human affective expression is highly non-linear; an enthusiastic developer laughing or speaking passionately trips static thresholds, flooding the user with irritating false alarms.

### 1.3 Project Objectives and Research Scope
To overcome these limitations, this project designs, implements, and verifies **Parlor**, an open-source, fully on-device multimodal artificial intelligence platform. The primary objectives are:
- **Zero-Cloud Privacy:** Execute all vision, acoustic, language reasoning, and database operations entirely on local hardware (`127.0.0.1`), ensuring zero outbound biometric data transmission.
- **Sensorless Passive Monitoring:** Leverage existing laptop webcams and microphones to passively track facial micro-expressions and vocal acoustic biomarkers without requiring wearable sensors.
- **Qualitative SLM Pattern Reasoning:** Replace brittle numeric rules with an on-device Small Language Model (Google Gemma 4 E2B IT at `Q4_0`) that contextualizes cross-modal patterns and provides explainable reasoning.
- **Low-Latency Conversational Responsiveness:** Co-locate the wellness monitoring engine with an interactive voice assistant maintaining conversational Time to First Audio (**TTFA** empirically measured at 1.77 s – 1.92 s mean, with p95 at 3.42 s – 3.55 s) to ensure fluid dialogue without disrupting deep work.
- **Rigorous Ground-Truth Validation:** Empirically evaluate system accuracy against human psychological self-report using an Ecological Momentary Assessment (EMA) protocol across diverse participants and tasks.

---

## 2. LITERATURE REVIEW AND RELATED WORK

### 2.1 Occupational Stress and Affective Computing
Affective computing, pioneered by Rosalind Picard (1997), seeks to develop systems capable of recognizing, interpreting, and processing human emotional and affective states. In occupational settings, stress is conceptualized as an imbalance between environmental demands and an individual's perceived coping resources (Lazarus & Folkman, 1984). Chronic activation of the sympathetic-adrenomedullary (SAM) axis manifests in observable somatic, behavioral, and vocal perturbations, providing an objective substrate for passive computational detection.

### 2.2 Facial Action Coding System (FACS) in Stress Detection
Paul Ekman and Wallace Friesen developed the Facial Action Coding System (FACS) in 1978, decomposing facial expressions into individual Action Units (AUs) tied to specific facial muscle contractions. Empirical clinical research has identified specific AUs correlated with acute mental stress and cognitive load:
- **AU04 (Brow Lowerer / Corrugator supercilii):** Strongest indicator of cognitive struggle, frustration, and intense concentration.
- **AU07 (Lid Tightener / Orbicularis oculi):** Associated with squinting under mental fatigue and visual strain.
- **AU20 (Lip Stretcher / Risorius):** Indicates somatic tension and anxiety.
- **Eye Aspect Ratio (EAR) & Blink Metrics:** Spontaneous blink rate drops drastically during visual absorption and spikes erratically during acute fatigue.

Recent advancements in deep learning landmark detection, notably Google's **MediaPipe FaceMesh** (Kartynnik et al., 2019), allow real-time 3D tracking of 478 facial landmarks on consumer hardware at negligible CPU overhead, enabling robust AU estimation without heavy deep neural networks.

### 2.3 Acoustic Biomarkers of Cognitive Load and Tension
Speech production is intrinsically coupled to the autonomic nervous system. Under acute psychological stress, physiological arousal induces laryngeal muscle tension, vocal fold stiffening, and subglottal pressure changes (Scherer, 1986). These physiological changes generate measurable acoustic perturbations:
- **Fundamental Frequency ($F0$) Perturbation:** Stress increases average pitch and causes abrupt micro-tremors in fundamental frequency.
- **Jitter and Shimmer:** Vocal instability manifests as cycle-to-cycle frequency variation (jitter) and amplitude variation (shimmer).
- **Spectral Energy Distribution:** Laryngeal constriction redistributes vocal energy into higher frequency formants (spectral tilt / spectral tension).
- **Speech Cadence & Pause Ratios:** Under acute cognitive demand, speech rate accelerates while pause duration ratios become erratic.

### 2.4 Evolution of Edge AI and Small Language Models (SLMs)
Historically, qualitative clinical reasoning required large foundational models hosted in centralized datacenters. However, recent breakthroughs in model architecture, quantization techniques (such as `llama.cpp` GGML/GGUF quantization), and compact architectures—exemplified by Google's **Gemma** family (Gemma Team, 2024) and Meta's **Llama 3** (AI@Meta, 2024)—demonstrate that 2-billion to 4-billion parameter models can perform sophisticated structured reasoning locally on consumer GPUs. Requesting JSON output via schema, while the parser tolerates extra text before the JSON object, makes SLMs practical for safety-critical background control loops.

### 2.5 Ecological Momentary Assessment (EMA) Methodologies
Laboratory stress studies frequently utilize standardized stressors such as the Trier Social Stress Test (TSST) or the Stroop color-word interference task. However, laboratory affect often fails to generalize to naturalistic office environments. Ecological Momentary Assessment (EMA) addresses this ecological validity gap by collecting real-time, in-situ self-reports immediately following active task windows (Stone & Shiffman, 1994). Mapping continuous Likert ratings to discrete ordinal stress tiers establishes an objective ground truth for validating automated affect recognition systems.

---

## 3. SYSTEM DESIGN AND ARCHITECTURE

### 3.1 Architectural Principles and Requirements
The architecture of Parlor is governed by five foundational design requirements:
1. **Single-Process Coexistence:** Conversational voice turns and passive wellness monitoring must execute concurrently within a single unified process without thread locking or event loop starvation.
2. **Deterministic Processing Budgets:** The conversational assistant operates with interactive low latency; the background wellness monitoring loop enforces a strict $<5.0\text{ s}$ observation analysis budget within each 8.0-second cycle.
3. **Cross-Modal Pattern Reasoning:** High vocal energy without facial contraction must be recognized as animated conversation rather than stress; simultaneous facial brow furrowing and vocal pitch jitter must be recognized as acute tension.
4. **Anti-False-Positive Hysteresis:** Interventions must never trigger on momentary spikes; a user must exhibit sustained tension across consecutive observation cycles.
5. **Transparency & Provenance Disclosure:** Every intervention card must feature an expandable *"Why did this fire?"* panel detailing the specific physiological signals that triggered the alert.

### 3.2 Single-Process Asynchronous Pipeline Architecture
Parlor rejects complex multi-service container architectures in favor of an elegant, single-process asynchronous Python 3.12 architecture running on FastAPI and Uvicorn. 

```
                                  BROWSER CLIENT (Chrome / Web Frontend)
                     ┌─────────────────────────────────────────────────────────────┐
                     │ • Local Silero VAD (Client-side speech boundary detection)  │
                     │ • Canvas Video Capture (720p / 2 fps passive snapshots)     │
                     │ • AudioWorklet PCM Streamer (16 kHz 16-bit mono chunks)    │
                     │ • Interactive Diagnostics Drawer & Intervention UI Cards   │
                     └──────────────────────────────┬──────────────────────────────┘
                                                    │
                                     WebSocket Connection (/ws)
                                                    │
                     ┌──────────────────────────────▼──────────────────────────────┐
                     │                PARLOR CORE SERVER (FastAPI / asyncio)       │
                     │                                                             │
                     │  ┌────────────────────────┐     ┌────────────────────────┐  │
                     │  │  CONVERSATIONAL ENGINE │     │    WELLNESS SERVICE    │  │
                     │  │                        │     │                        │  │
                     │  │ • Smart-Turn Classifier│     │ • MediaPipe FaceMesh   │  │
                     │  │   (Turn Detection ONNX)│     │   (AU04, AU07, AU20)   │  │
                     │  │ • Llama-Server Streamer│     │ • Vocal DSP (NumPy/SciPy)│  │
                     │  │ • Kokoro-ONNX Neural   │     │   (F0, Jitter, Shimmer)│  │
                     │  │   Speech Synthesis     │     │ • Temporal Fusion      │  │
                     │  │ • Action Head Decider  │     │   (Rolling Window)     │  │
                     │  └───────────┬────────────┘     └───────────┬────────────┘  │
                     │              │                              │               │
                     │              └──────────────┬───────────────┘               │
                     │                             │                               │
                     │           Non-blocking ThreadPoolExecutor Offload           │
                     │                             │                               │
                     │             ┌───────────────▼───────────────┐               │
                     │             │  LOCAL INFERENCE BACKENDS     │               │
                     │             │                               │               │
                     │             │ • llama-server (Gemma 4 E2B)  │               │
                     │             │   Port 8081 / HTTP Keep-Alive │               │
                     │             │ • SQLite DB (Local Storage)   │               │
                     │             └───────────────────────────────┘               │
                     └─────────────────────────────────────────────────────────────┘
```

The server maintains a single active WebSocket connection per client. Media chunks streamed from the browser are multiplexed:
- Audio buffers immediately feed conversational turn detection.
- Audio and video buffers simultaneously update thread-safe circular feature buffers inside `WellnessService`.
- Heavy computing operations (MediaPipe landmarking, NumPy/SciPy FFT extraction, and SLM HTTP completions) are dispatched to `concurrent.futures.ThreadPoolExecutor` worker threads, preventing event-loop blocking.

### 3.3 Multimodal Perception Engine

#### 3.3.1 Facial Action Unit Extractor (`facial.py`)
Facial landmarking is performed using **MediaPipe FaceMesh**, tracking 478 3D facial coordinates normalized relative to inter-pupillary distance:
- **AU04 (Brow Lowerer):** Computed as Euclidean distance between medial brow landmarks (55, 285) normalized against nasal anchor (168).
- **AU07 (Lid Tightener):** Computed as vertical eye aperture across superior/inferior palpebral landmarks (159–145 and 386–374).
- **AU20 (Lip Stretcher):** Computed as transverse distance between oral commissures (61, 291).
- **Head Pose Estimation:** Solved via Perspective-n-Point (PnP) using facial symmetry landmarks to estimate Euler angles (Pitch, Yaw, Roll). Observations with $|\text{Yaw}| > 30^\circ$ or $|\text{Pitch}| > 25^\circ$ are down-weighted to prevent false landmark distortion.

#### 3.3.2 Vocal Acoustic DSP Extractor (`vocal.py`)
Acoustic feature extraction operates on 16 kHz raw PCM audio buffers captured during user speech turns:
- **Fundamental Frequency ($F0$):** Extracted via parabolic interpolation over normalized autocorrelation peaks. Pitch delta ($\Delta F0$) is computed against a configured acoustic baseline ($F_0 = 145.0\text{ Hz}$).
- **Jitter (Frequency Perturbation):** Measured as relative average cycle perturbation:
  $$Jitter(\%) = \frac{\frac{1}{N-1}\sum_{i=1}^{N-1}|T_i - T_{i+1}|}{\frac{1}{N}\sum_{i=1}^N T_i} \times 100$$
- **Shimmer (Amplitude Perturbation):** Measured as relative amplitude perturbation:
  $$Shimmer(\%) = \frac{\frac{1}{N-1}\sum_{i=1}^{N-1}|A_i - A_{i+1}|}{\frac{1}{N}\sum_{i=1}^N A_i} \times 100$$
- **Spectral Energy & Tension:** Ratio of high-frequency energy ($>1000\text{ Hz}$) to low-frequency energy ($<1000\text{ Hz}$), capturing laryngeal constriction.

### 3.4 Temporal Fusion and Rolling Window Buffer (`fusion.py`)
Human affective states exhibit temporal inertia. Instantaneous feature snapshots are stored in an 8-second rolling window buffer maintaining up to 5 temporal cycles. The fusion engine computes running statistical summaries (mean, standard deviation, and peak rates) and evaluates pitch shift relative to a configurable acoustic baseline ($F_0 = 145.0\text{ Hz}$). Per-user dynamic baseline calibration (e.g. over an initial 60-second rest period) is identified as future work.

```json
{
  "window_summary": {
    "facial_signals": {
      "au04_brow_furrow_mean": 0.38,
      "au07_eye_tightening_mean": 0.42,
      "blink_rate_per_min": 8.4,
      "face_detected": true
    },
    "vocal_signals": {
      "f0_delta_hz": 24.2,
      "jitter_percent": 2.14,
      "shimmer_percent": 3.82,
      "spectral_tension": 0.68,
      "speech_detected": true
    },
    "temporal_context": {
      "cycles_observed": 5,
      "sustained_tension_trend": true
    }
  }
}
```

### 3.5 SLM Reasoning Engine and Prompt Specification
The fused JSON vector is submitted to the local Small Language Model (Gemma 4 E2B IT). The prompt enforces qualitative clinical evaluation; JSON requested via schema; parser tolerates extra text, validating output against `REASONING_SCHEMA`:

```json
{
  "type": "object",
  "properties": {
    "tier": {"type": "integer", "enum": [0, 1, 2]},
    "confidence": {"type": "number", "minimum": 0.0, "maximum": 1.0},
    "reasoning": {"type": "string"},
    "contributing_factors": {
      "type": "array",
      "items": {"type": "string"}
    }
  },
  "required": ["tier", "confidence", "reasoning", "contributing_factors"]
}
```

#### Stress Tier Semantic Definitions:
- **Tier 0 (Baseline / Low Tension):** Relaxed facial musculature, stable vocal pitch, normal blink rate. No action required.
- **Tier 1 (Elevated / Moderate Tension):** Mild brow tension, minor vocal strain, or cross-modal discordance (e.g., high vocal energy during friendly conversation). System logs observation; soft micro-intervention may prepare.
- **Tier 2 (Acute Stress / High Tension):** Sustained concurrent brow furrowing (AU04), eyelid tightening (AU07), and vocal acoustic tremor (elevated jitter/shimmer). Triggers proactive wellness intervention.

### 3.6 Anti-False-Positive Trigger Management and Intervention Policy (`triggers.py`, `interventions.py`)
To prevent alert fatigue, the trigger manager enforces strict behavioral guardrails:
1. **Consecutive Cycle Requirement (Hysteresis):** An intervention fires only when the system classifies the user in elevated stress (Tier 1 or Tier 2) across consecutive observation cycles according to the configured sensitivity profile. A single isolated spike is suppressed.
2. **Dynamic Sensitivity Profiles:**
   - *Conservative:* Requires 4 consecutive cycles; 7.5-minute (450s) cooldown between alerts.
   - *Balanced (Default):* Requires 3 consecutive cycles; 5.0-minute (300s) cooldown.
   - *Sensitive:* Requires 2 consecutive cycles; 3.0-minute (180s) cooldown.
3. **User Control Mechanisms:**
   - *Snooze:* Suppresses alerts for 10 to 60 minutes with a single click.
   - *Mute:* Completely disables audio notifications while preserving visual logging.
4. **Explainable Provenance Disclosure:**
   Intervention cards display the clinical reasoning and allow expanding an *"Observed triggers"* panel, disclosing the exact physiological markers that drove the SLM decision (e.g., *"Observed triggers: AU04 Brow Furrow=0.98, Pitch Mean (F0) Delta=+92.0 Hz, Vocal Tension Index=0.95"*).
5. **Insufficient Signal Window Policy (HOLD):** Observation windows where sensors detect no human face or vocal activity (unlit webcam, covered lens, user looking away) are assigned a score of `-1.0` ('insufficient signal'). Missing sensor telemetry is not evidence of physiological relaxation. To prevent transient occlusion (e.g., looking down at notes or turning away momentarily for 8 seconds) from prematurely wiping accumulated distress, the trigger engine enforces a **HOLD** policy: consecutive high-stress counts are preserved without incrementing or resetting, while strictly prohibiting interventions from firing during zero-signal windows (`should_fire = False`). A verified Low Stress (Tier 0) cycle immediately resets the consecutive count to 0.

### 3.7 Database Schema and Longitudinal State Storage (`db.py`)
Longitudinal data is persisted in a local SQLite database (`shared_state/wellness_history.db`) with an 8.0-second observation cycle polling a rolling window of 5 feature samples (`FeatureFusionEngine(window_size=5)`). Queries utilize deterministic sorting (`ORDER BY timestamp DESC, id DESC`):

```sql
CREATE TABLE IF NOT EXISTS stress_assessments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp REAL NOT NULL,
    stress_level TEXT NOT NULL,
    numeric_score REAL NOT NULL,
    primary_drivers TEXT,
    reasoning TEXT,
    confidence REAL,
    intervention_fired INTEGER DEFAULT 0,
    intervention_type TEXT,
    metadata TEXT
);
```

---

## 4. IMPLEMENTATION DETAILS

### 4.1 System Environment and Technology Stack
- **Operating System:** Windows 11 Home (Build 26100)
- **Programming Language:** Python 3.12.13 (Managed via `uv`)
- **GPU Acceleration:** NVIDIA CUDA 12.4 with cuDNN
- **Web & Networking:** FastAPI 0.135.3, Uvicorn 0.43.0, WebSockets 16.0
- **Computer Vision & Landmarking:** OpenCV 5.0.0.93, Google MediaPipe 0.10.14 (478 3D landmarks with iris refinement)
- **Audio Processing & VAD:** NumPy 2.4.4, SciPy 1.17.1, Silero VAD (ONNX)
- **Local Neural Inference:** `llama.cpp` (b12015), `onnxruntime` 1.24.4, `kokoro-onnx` 0.5.0

#### Implementation Tools Evolution from Initial Proposal
| Tool / Component | Production Implementation | Original Proposal / Replaced Tool | Engineering Rationale |
|---|---|---|---|
| **SLM Inference Engine** | `llama.cpp` (`llama-server` b12015, CUDA 12.4) | *Ollama* | Lower memory footprint, fine-grained KV cache control, sub-second TTFT. |
| **SLM Model Weights** | Google Gemma 4 E2B IT (`Q4_0` GGUF, 3.35 GB) | *Unquantized / 7B FP16 models* | Enables full GPU offload on 6 GB VRAM with 2.14s mean reasoning. |
| **Audio Capture** | Browser WebRTC MediaDevices API | *`sounddevice` (Python library)* | Eliminates host ALSA/WASAPI conflicts; unifies browser UI control. |
| **Speech Turn Gating** | `smart-turn-v3.2.onnx` (68ms acoustic classifier) | *In-prompt LLM endpointing* | In-prompt turn judgment scored at chance on audio pauses; ONNX model is deterministic. |
| **VAD Engine** | Vendored local `Silero VAD` (WASM/ONNX) | *Cloud / CDN Web VAD* | Guarantees complete offline execution without CDN network leaks. |
| **Neural TTS** | Streaming `Kokoro-82M-ONNX` | *System SAPI / Piper* | High naturalness with low memory footprint and chunked streaming audio. |
| **Facial Vision** | MediaPipe FaceMesh (**478 landmarks**) | *Dlib / Haar cascades* | 3D mesh with iris refinement running on CPU in 3.97 ms. |
| **Acoustic Processing** | Vectorized `numpy` / `scipy` FFT | *`librosa` batch processing* | Sub-3ms lightweight real-time stream processing without heavy dependencies. |
| **Persistence Store** | Local SQLite (`wellness_history.db`) | *External PostgreSQL / TimeSeries DB* | Zero configuration, self-contained, 132 KB/hr minimal disk footprint. |

### 4.2 Software Modules and Responsibility Matrix

| Module Name | File Location | Lines | Core Algorithmic Responsibilities |
|:---|:---|:---:|:---|
| **Server Controller** | `src/parlor/server.py` | 1005 | WebSocket lifecycle, frame routing, conversational turn dispatch, mode switching. |
| **Pipeline Controller**| `src/parlor/pipeline.py`| 471 | Streaming LLM token parser, speculative cache priming, TTS dispatch, barge-in cancellation. |
| **Wellness Loop** | `src/parlor/wellness.py`| 265 | Background observation timer, multimodal feature aggregation, SLM executor handoff. |
| **Facial Extractor** | `src/parlor/facial.py` | 225 | MediaPipe FaceMesh processing, AU04/07/20 geometric ratios, PnP head pose filtering. |
| **Vocal Extractor** | `src/parlor/vocal.py` | 178 | Normalized autocorrelation pitch tracking, jitter, shimmer, spectral tension calculation. |
| **Feature Fusion** | `src/parlor/fusion.py` | 125 | Rolling statistical buffer, acoustic delta computation, structured SLM prompt synthesis. |
| **Trigger Manager** | `src/parlor/triggers.py` | 105 | Multi-cycle consecutive evaluation, cooldown clocks, sensitivity scaling. |
| **Interventions** | `src/parlor/interventions.py`| 105 | Provenance disclosure generation, personalized empathetic micro-interventions. |
| **LLM Process Host** | `src/parlor/llama.py` | 304 | `llama-server` process management, GGUF parameter compiling, health watchdog probes. |
| **Action Decider** | `src/parlor/actions.py` | 185 | JSON action routing via schema (mode switches, timers, delegation). |
| **Database Host** | `src/parlor/db.py` | 135 | SQLite transaction manager, assessment history indexing, rolling trend queries. |

### 4.3 On-Device Model Integration and Quantization Strategy
The project standardizes on **Google Gemma 4 E2B IT** quantized at `Q4_0`:
- **Model GGUF:** `gemma-4-E2B_q4_0-it.gguf` (3.35 GB)
- **Multimodal Projector:** `gemma-4-E2B-it-mmproj.gguf` (986 MB)
- **Inference Server:** `llama-server.exe` with `-ngl 99` (all layers offloaded to RTX 4050 GPU VRAM).
- **Thinking Token Budget:** Gemma 4 IT generates reasoning tokens (`reasoning_content`) by default. To prevent JSON schema truncation and eliminate decode latency, `thinking_budget: 0` and `chat_template_kwargs: {"enable_thinking": False}` are enforced for all structured reasoning requests.

### 4.4 Vendoring Local VAD Assets for Zero-Cloud Resilience
Previous iterations loaded `onnxruntime-web` and `@ricky0123/vad-web` from external content delivery networks (`cdn.jsdelivr.net`). To satisfy the strict offline and zero-cloud requirements, all runtime assets were downloaded, verified, and vendored locally under `src/parlor/web/static/vad/`:
- `ort.js` (ONNX Runtime WebAssembly core)
- `silero_vad.onnx` (Silero Voice Activity Detection model weights, 1.8 MB)
- `vad.worklet.bundle.min.js` (Web Audio API audio worklet processor)
The frontend `index.html` loads all scripts locally via relative paths. The system operates with no outbound network traffic during standard operation; model weights are downloaded once during initial setup; the optional research mode is the only feature capable of making external API calls.

---

## 5. EXPERIMENTAL VERIFICATION AND EMPIRICAL RESULTS

### 5.1 Verification Test Suite Audit (182 Collected Items Across 30 Modules)
The comprehensive regression suite was executed 3 consecutive post-cleanup times (`.\.venv\Scripts\python.exe -m pytest`) against live `llama-server` (Gemma 4 E2B IT `Q4_0`) across all 30 test modules (Run 3 saved in `evidence/pytest_full.log`; Runs 1–2 in `evidence/pytest_run1.log`, `evidence/pytest_run2.log`):

$$\text{3-Run Runnable Pass Rate} = \frac{542 \text{ Passed}}{543 \text{ Runnable}} = \mathbf{99.82\%} \quad (1 \text{ Skipped by Design per Run})$$

- **3-Run Summary Lines (Verbatim):**
  - *Run 1 (`637.10 s`):* `1 failed, 180 passed, 1 skipped` (`tests/test_mode_switch.py::test_mode_switch_state_transitions_and_subsequent_utterances` failed on a non-deterministic spoken translation reply instead of triggering a translate switch; `2/3` = `66.7%` across the 3 runs).
  - *Run 2 (`645.74 s`):* `181 passed, 1 skipped` (`0` failed across all `181` runnable checks).
  - *Run 3 (`645.86 s`, saved to `evidence/pytest_full.log`):* `181 passed, 1 skipped` (`0` failed across all `181` runnable checks).
- Compared to the historical `6b4efa8` freeze (`476 / 480` = `99.17%` across `161` items / `29` modules) and pre-cleanup `178`-item 3-run baseline (`529/531 = 99.62%`), all `21/21` `tests/test_prepilot_contracts.py` (including `validate_explanation_grounding` and Box Breathing card/UI consistency), Study Mode live (`test_study_live_integration.py`), contract (`test_study_and_ui_contracts.py`), Playwright UI (`test_study_playwright.py`, `test_diagnostics_redesign.py`), Study unit (`test_study_mode.py`), DSP/facial extraction, overlay transform, fusion, and crash-recovery suites passed **3/3 (100%)**. *Voice-path ASR miss limitation:* While `test_transcription_stability.py` (`3/3`) and `test_translation.py` (`4/4`) passed `3/3` in this latest series, earlier 3-run baseline runs observed `2/3` (`66.7%`) pass rates on `test_transcription_stability.py::test_transcripts_stay_faithful_as_audio_accumulates` (turn 7 `capital_france: heard=None`) and `test_translation.py::test_translation_does_not_hold_incomplete_speech`; occasional ASR drops / missed command classification remain a stochastic voice-pipeline limitation.
- `test_thinking_pause_is_held` in `tests/test_conversation.py:68` is skipped by design with the verified skip reason: *"the TTS fixture has finished-sounding falling prosody, which the acoustic classifier correctly reads as complete — real hesitation must be judged live"*.
- All 42 end-to-end multi-turn conversational and delegation tests executed against the live Gemma 4 E2B model on GPU (earlier runs had skipped these 42 tests prior to `llama-server` and GGUF model installation).
- A prompt evaluation discrepancy in `test_listen.py` was identified and resolved in `actions.py`, ensuring 100% pass across all listen turns.

### 5.2 System Latency and Subsystem Benchmark Breakdown
All latency figures represent empirical measurements captured on this machine and logged in `evidence/`:

| Subsystem Component | Empirical Measurement | Subsystem Context / Constraint | Evidence File |
|:---|:---:|:---:|:---|
| **Conversational Turn TTFA (Loop OFF)** | **1.920 s mean / 1.622 s p50 / 3.545 s p95** (N=30, CI: [1.66s, 2.21s]) | Baseline isolated voice mode | `evidence/voice_ttfa_summary.json` |
| **Conversational Turn TTFA (Loop ON Unmitigated)** | **1.739 s mean / 1.514 s p50 / 3.612 s p95** (N=30, CI: [1.47s, 2.07s]) | Concurrent wellness without yield | `evidence/voice_ttfa_summary.json` |
| **Conversational Turn TTFA (Loop ON Mitigated)** | **1.774 s mean / 1.483 s p50 / 3.419 s p95** (N=30, CI: [1.51s, 2.08s]) | Concurrent wellness with turn yield | `evidence/voice_ttfa_summary.json` |
| **TTFA Concurrency Cost & Overlap** | **No distinguishable cost** (95% CIs overlap across all conditions; spread across 3 runs: Loop OFF [1.411s, 1.920s], Loop ON [1.382s, 1.903s]) | Single GPU serialization | `evidence/voice_ttfa_summary.json` |
| **Facial AU Feature Extraction (Real Face, Normal)**| **3.97 ms mean / 4.81 ms p95** (N=100)| 33.3 ms budget (30 FPS) | `evidence/facial_extraction_real.csv` |
| **Facial AU Feature Extraction (Simulated Dim 15%)**| **4.39 ms mean / 6.84 ms p95** (N=100)| 33.3 ms budget (30 FPS) | `evidence/facial_extraction_dim.csv` |
| **Facial AU Feature Extraction (Simulated Head ~30°)**| **4.69 ms mean / 6.58 ms p95** (N=100)| 33.3 ms budget (30 FPS) | `evidence/facial_extraction_turned.csv` |
| **Facial AU Feature Extraction (Blank / No Face)**  | **1.92 ms mean / 2.45 ms p95** (N=100)| 33.3 ms budget (30 FPS) | `evidence/facial_extraction_blank.csv` (early exit) |
| **Vocal Acoustic DSP Extraction (CPU)** | **2.85 ms mean / 3.73 ms p95** (N=100)| 20.0 ms budget | `evidence/vocal_extraction.csv` |
| **Temporal Feature Fusion & Prompt Build** | **< 0.05 ms** | In-memory deque aggregation | `src/parlor/fusion.py` |
| **SLM Reasoning — Standard Prompts (GPU, Gemma 4 E2B)** | **2.14 s mean / 2.45 s p95** (N=30, max 2.45s) | $\le 5.000\text{ s}$ window budget | `evidence/wellness_slm_latency.csv` (+2.55s margin) |
| **SLM Reasoning — Cross-Modal Conflict Prompts (CoT, N=5)** | **2.79 s mean / 3.95 s p95 / 4.32 s max** (`2.795 s / 3.953 s / 4.319 s`) | Extended Chain-of-Thought deliberation | `evidence/live_pattern_reasoning.json` (+0.68s margin) |
| **SLM Reasoning — Pooled Standard + Conflict (N=35)** | **2.23 s mean / 2.46 s linear p95 (`2.49 s` upper) / 4.32 s max** | Standard ($N=30$) + Conflict CoT ($N=5$) | `evidence/wellness_slm_latency.csv` + `live_pattern_reasoning.json` |
| **SQLite Transaction Logging** | **4.07 ms mean / 5.29 ms p95** (N=100)| Local persistence | `evidence/db_write_latency.csv` |
| **Total Non-SLM Pipeline Overhead** | **10.89 ms mean** (Face 3.97 + Vocal 2.85 + DB 4.07)| $\le 50.0\text{ ms}$ budget | Direct sum of component means |
| **Complete Observation Cycle E2E Latency** | **2.15 s mean / 2.50 s p95 (standard)** | $\le 5.000\text{ s}$ observation window | 46.0% headroom on worst-case 4.32s |

The 95th-percentile SLM latency across 30 repeated live standard cycles was **2.45 s**, which, combined with the **10.89 ms** non-SLM extraction and database overhead, leaves a **2.55 s safety margin** below the 5.0-second background observation window budget. When evaluating ambiguous cross-modal conflict scenarios (e.g., elevated vocal pitch alongside a relaxed facial baseline), the SLM generates extended chain-of-thought clinical explanations, causing peak inference duration to reach **4.32 s**. Even under this worst-case scenario, the system maintains a **0.68 s safety margin** (13.6% headroom) against the 5.0-second SLM budget and a **3.68 s margin** (46.0% headroom) against the 8.0-second cycle interval, guaranteeing zero pipeline backlog. In 30-turn alternating measurements, conversational TTFA remained interactive across all conditions (p50 of 1.48s to 1.62s; mean of 1.74s to 1.92s).

### 5.3 Hardware Resource Utilization Profiling
Continuous telemetry captured via `nvidia-smi`, system process auditing, and database growth benchmarks during live operation:
- **Dedicated GPU Memory (VRAM):** **`3.90 GB`** peak (3991 MB / 6141 MB capacity, resident in GPU VRAM with `-ngl 99`, evidence: `evidence/vram_cpu_usage.log`).
- **Host Process Working Set (RAM):** **`2.42 GB`** physical working set across all active Parlor processes (`llama-server` 1.84 GB + `python` server process 0.61 GB; total committed virtual private memory 5.24 GB, evidence: `evidence/ram_working_set.txt`).
- **Longitudinal SQLite Storage Ingestion Rate:** **`132.00 KB/hour`** measured over 450 simulated 8.0s cycles (300.37 bytes/cycle, totaling 1.03 MB per 8-hour workday and 92.81 MB per continuous 30-day month, evidence: `evidence/storage_growth_rate.txt`).

### 5.4 Privacy and Local Isolation Network Audit
To verify zero data leakage, a network socket packet capture and socket inspection were executed during live interaction:
```powershell
netstat -ano | findstr 8000
netstat -ano | findstr 8081
```
- Port 8000 (Parlor Web / WebSocket Gateway) bound strictly to `127.0.0.1`.
- Port 8081 (`llama-server` inference API) bound strictly to `127.0.0.1`.
- Total outbound remote packets captured: **`0 packets`** (**`0.00 KB`**).
- Network boundary: Default `PARLOR_STRICT_LOCAL=1` enforces a server-side lock blocking external delegation and locking the Research toggle (`evidence/strict_local_privacy_audit.json`: `0` trap HTTP requests, `0` non-local browser requests). Initial model weights are downloaded once during setup; the optional research mode code path can call an external API only when explicitly unlocked (`PARLOR_STRICT_LOCAL=0` + `GEMINI_API_KEY`).

### 5.5 Affective Validation and EMA Ground-Truth Study

> **Critical Methodological Distinction:**  
> **Model Quantization Agreement:** Measures numerical and syntactic fidelity between quantized weights and full-precision FP16 weights on identical prompts. On this machine, FP16 weights were not downloaded for Gemma 4 E2B, so quantization agreement is marked **NOT MEASURED**.  
> **Human Ground-Truth Agreement:** Measures agreement between the system's inferred stress tiers and genuine human psychological self-reports via Ecological Momentary Assessment (EMA).

#### 5.5.1 Data Provenance Audit and Human Study Status
A comprehensive code and data audit (`EVIDENCE_AUDIT.md`) revealed that preliminary reports referencing 144 windows with 77.8% exact agreement were based on synthetically generated trials in `shared_state/ema_validation_trials.json` produced by `scripts/run_ema_validation.py` using statistical distributions (`np.random.normal` and `random.choices`) for verifying analysis pipelines.

In strict adherence to academic research integrity:
1. **The synthetic numbers are NOT represented as empirical human ground truth.**
2. **Empirical EMA Accuracy is formally marked as: `NOT COLLECTED / REQUIRES HUMAN STUDY`.**
3. A complete, turnkey collection harness and standardized human study protocol have been established in `scripts/ema_collector.py` and `docs/EMA_RECOLLECTION_KIT.md` for execution by the student team with $\ge 8$ human participants (4 developers + 4 external peers) prior to viva.

#### 5.5.2 Human Ground-Truth Accuracy Status & Study Mode Infrastructure Readiness
**Human ground-truth accuracy: NOT YET COLLECTED (`REQUIRES HUMAN — PROTOCOL AND COLLECTION HARNESS READY`).**

To enable rigorous, standardized data collection across human cohorts, a consent-first **Study Mode** session runner has been integrated directly into the Parlor application UI (`Settings` -> `Study Mode`):
- **Consent-First Architecture:** Gated by 18+ adult confirmation and explicit informed consent checkboxes adhering to `docs/PARTICIPANT_PROTOCOL.md`.
- **Strict Group Separation:** Enforces mutually exclusive enrollment across the `Pilot Cohort` (`pilot`), `Calibration Cohort` (`calibration`), and `Validation Cohort` (`validation`); raises validation errors on cross-group contamination.
- **Participant Blinding:** Automatically blinds real-time affective stress indicators, reasoning explanations, and intervention popups from participants during active sessions to eliminate confirmation bias, while background numeric logging continues uninterrupted.
- **Pre-Session Sensor QA (~1 min):** Interactive checklist verifying camera stream visibility, $\ge 95\%$ face detection rate, Action Unit movement (neutral, brow furrow AU04, eyelid squint AU07, lip-corner depress AU15, horizontal lip stretch AU20), adequate lighting, and microphone speech response.
- **Guided 12-Minute 4-Step Protocol:** On-screen timers and prompt engines for:
  1. *Step 1: Baseline Rest (3 min)* — quiet sitting and breathing calibration.
  2. *Step 2: Neutral Conversational Speech (3 min)* — speaking aloud on everyday low-stress prompts (daily routine, book review, cooking recipe).
  3. *Step 3: Timed Mental Arithmetic Stressor (3 min)* — cognitive load task with real-time speed math problems, input box, immediate error feedback, and score tracking.
  4. *Step 4: Physiological Recovery (3 min)* — quiet resting recovery tracking autonomic settling latency.
- **In-App Ecological Momentary Assessment (EMA):** Pops up after each step to record a 3-item Likert survey (Emotional Tension, Perceived Demand, Somatic Tension, 1–5 scale), computing composite scores (3–15) mapped directly to Tier 0 (3–5), Tier 1 (6–10), and Tier 2 (11–15).
- **Zero Raw Media Storage Guarantee & Synthetic File Cleanup:** Memory-only feature extraction ensures that zero video frames, raw audio buffers, or 3D facial coordinate meshes are ever saved to disk; only sanitized numeric scalar features are logged to append-only local files in `study_data/` (gitignored and excluded from release archives). Synthetic files (`shared_state/ema_validation_trials.json` and `shared_state/toy_ema_records.json`) have been removed from git tracking (`git rm`) and gitignored.
- **Telemetry-Only Step 2 & Pre-Session Enforcement:** During Study Mode sessions, pre-session sensor QA strictly blocks advancement unless camera detection ($\ge 95\%$), AU movement deltas, adequate illumination, and microphone speech are actually verified (timeout auto-pass removed), while Step 2 streams `1.5 s` frames and `1.5 s` vocal PCM chunks in telemetry-only mode with server-side conversational LLM/TTS suppressed (`tests/test_study_and_ui_contracts.py::test_study_mode_suppresses_server_spoken_replies_live`). Zero-mock live wiring (`tests/test_study_live_integration.py`) verifies end-to-end propagation of non-zero DSP biomarkers (`f0_std_hz`, `pause_ratio`, `vocal_tension_index`, `steadiness`, `speech_pace` included in CSV export) and per-cycle SLM `model_tier` / `confidence` / `trigger_decision` alongside `session_id` into `study_data/observation_windows.jsonl`. `scripts/evaluate_ema.py` enforces strict registry reconciliation (excluding `pilot`, `calibration`, synthetic, unconsented/minor, unregistered, missing-group, and cross-session overlaps), preserves valid zero values, and strictly excludes `"assessment unavailable"` (`-2`) and `"insufficient signal"` (`-1`) windows rather than defaulting them to Tier 0.
- **Mandatory Pilot Gate & Analytical Pipeline Ready:**
  - `scripts/pilot_check.py` / `scripts/check_pilot_gate.py`: Pre-recruiting verification gate reporting `windows_per_step` plus separate counts for `abstention_count`, `missing_assessment_count`, and `insufficient_signal_count`, and enforcing tightened advisor quality thresholds ($\ge 95\%$ face detected, $\ge 90\%$ non-zero usable vocal fields in speech windows, strictly $< 5\%$ consecutive duplicates, and valid tier/confidence/trigger on every eligible assessed signal row, allowing calm Tier 0 + `trigger=false`) on a full 12-minute real-webcam/mic JSONL before external cohorts are recruited.
  - `scripts/analyze_calibration.py`: Reconciles calibration-cohort registry records, computes feature distributions (median, IQR, 5th/95th percentiles) across steps, bootstrap Cohen's d effect sizes with 95% CIs, feature separation, and simulates candidate trigger rules (Tier $\ge 1$ vs Tier 2, z-scores, persistence), generating `docs/CALIBRATION_REPORT.md` and face-free scalar plots. Refuses execution if $N < 3$ without override.
  - `scripts/evaluate_ema.py`: Evaluates ground-truth vs system tier accuracy with strict session/registry pairing, integrity/consent refusal audits, and computes exact agreement %, 1-tier tolerance %, quadratic-weighted Cohen's Kappa ($\kappa_w$), $3 \times 3$ confusion matrices, per-participant breakdown, and safety rates (FPR/FNR) with and without developer participants.
- **Complete Operational SOP & Traceability Status:** Documented in [`docs/STUDY_RUNBOOK.md`](STUDY_RUNBOOK.md) and [`docs/ABSTRACT_WORDING_NOTES.md`](ABSTRACT_WORDING_NOTES.md); overall abstract claim verification stands at **4 `MET` / 6 `PARTIALLY MET` / 0 `NOT MET`** under strict verbatim criteria (or **6 `MET` / 4 `PARTIALLY MET`** under controlled-runtime + `PARLOR_STRICT_LOCAL=1` scope, holding Claim 3 vocal biomarkers `PARTIALLY MET` until the human pilot passes the speech check; historical `6b4efa8` `7/3` baseline preserved in [`docs/ABSTRACT_TRACEABILITY.md`](ABSTRACT_TRACEABILITY.md)) with human AU verification, real-data Tier 2 calibration, and human EMA cohort study marked `REQUIRES HUMAN`.

### 5.6 Cross-Modal Conflict, Signal Honesty, and Failure Recovery Verification
Live empirical benchmarks were executed directly against Google Gemma 4 E2B IT on this machine to verify pattern reasoning, resilience, and failure recovery:
1. **Cross-Modal Conflict Test (5 Repeats, Evidence: `evidence/live_pattern_reasoning.json`):**
   - Synthetic feature vector: Pitch spike ($\Delta F0 = +37.5\text{ Hz}$), vocal tension $0.65$, with completely relaxed face ($\text{AU04}=0.05, \text{AU07}=0.05, \text{EAR}=0.32$).
   - Result: In **5 out of 5 consecutive trials**, Gemma 4 E2B correctly evaluated the conflict, maintaining a **Low (Tier 0)** stress assessment with explicit clinical reasoning:
     > *"The vocal biomarkers indicate a slight elevation in pitch and a high Vocal Tension Index (0.65)... However, all facial micro-expressions are at baseline/relaxed levels (AU04=0.05, AU07=0.05), indicating an absence of emotional facial tension. This conflicting data lowers the overall stress assessment to Low (Tier 0)."*
2. **Consistent Multimodal Stress Test (5 Repeats, Evidence: `evidence/live_pattern_reasoning.json`):**
   - Synthetic feature vector: Brow furrow ($\text{AU04}=0.84$), eye squint ($\text{AU07}=0.72$), pitch elevation ($\Delta F0 = +49.0\text{ Hz}$), vocal tension $0.76$.
   - Result: In **5 out of 5 consecutive trials**, Gemma 4 E2B classified the state as **Moderate (Tier 1)** with high confidence ($0.92$), citing both facial strain and vocal tension.
3. **Tier 2 Range Sweep (10 Vectors $\times$ 3 Repeats, Evidence: `evidence/tier_sweep.csv`):**
   - Tested 10 synthetic feature vectors from mild to extreme (AU04 0.05 to 0.98, $\Delta F0$ +2Hz to +92Hz, vocal tension 0.22 to 0.95). Vectors 1–4 mapped to Low (Tier 0), Vectors 5–9 to Moderate (Tier 1), and Vector 10 mapped consistently to **High (Tier 2)** across all 3 repeats (3/3).
4. **Live-Model Balanced Mode Intervention Proof & Explanation Grounding (`evidence/controlled_vector_trace.json`, `evidence/live_model_card_trigger.json`, `evidence/ui/parlor_intervention_card.png`):**
   - Earlier exploratory testing passed a static test payload (`AU04=0.95, Vocal Tension=0.88, Pitch Delta=+68Hz`) directly over WebSocket. To provide rigorous live-model proof without mocks or stubs, all 3 consecutive cycles of Vector `B07_V10` (`AU04=0.98, AU07=0.95, Pitch Delta=+92Hz, Tension=0.95`) were evaluated through real `llama-server` inference, triggering Cycle 3 over WebSocket (`evidence/live_model_card_trigger.json`). Following backend/frontend breathing unification and explanation-grounding hardening, re-running a live 3-cycle controlled vector trace (`evidence/controlled_vector_trace.json`) demonstrated `validate_explanation_grounding()` stripping unmeasured `"sympathetic nervous system activation"` in Cycles 1–2 while keeping `primary_drivers` intact, firing Cycle 3 cleanly with **`2-Minute Box Breathing`** (`"Start 2-Min Box Breathing"`, 4s-4s-4s-4s for 7 cycles / 120s).
5. **Signal Honesty Test (Evidence: `evidence/live_zero_signal.json`):**
   - When the webcam is covered and the microphone is silent, the system outputs `stress_level: "insufficient signal"`, `confidence_score: 0.0`, and `ambiguity_note: "Camera unlit/obscured and microphone silent."` with zero compute wasted. These zero-signal observation windows enforce a HOLD policy on trigger hysteresis and are excluded from human EMA analysis.
6. **Graceful Failure and Mid-Session Recovery (3 Repeats, Evidence: `evidence/live_llama_kill_recovery.log`):**
   - When `llama-server` is killed mid-session, the exception is cleanly caught as `LLAMAServerError`. The watchdog automatically respawns the process and restores a healthy responding state in **$3.95\text{ s}$ mean recovery time** ($4.63\text{s}, 3.62\text{s}, 3.59\text{s}$).
7. **Fine-Grained Tier 2 Reachability Sweep (13 Vectors $\times$ 3 Repeats, Evidence: `evidence/tier2_reachability_sweep.csv`):**
   - Evaluated 13 intermediate vectors between Vector 9 and Vector 10 across both modalities, facial AU only, and vocal only (39 evaluations total).
   - *Boundary:* The Tier 1 to Tier 2 transition occurs at $\text{AU04} \ge 0.97$, $\Delta F0 \ge +90\text{ Hz}$, and vocal tension $\ge 0.94$ with co-occurring multimodal activation.
   - *Single-Modality Ceiling:* Neither facial strain alone ($\text{AU04}=0.98$) nor vocal strain alone ($\Delta F0=+92\text{ Hz}$) can cross into Tier 2 when the other modality is neutral.
   - *Real-World Reachability:* In naturalistic desktop environments, human knowledge workers rarely produce uncalibrated raw $\text{AU04} \ge 0.97$ or $+90\text{ Hz}$ pitch shifts without exaggerated grimacing. Personalized z-score baseline calibration is therefore essential for natural user triggering. A standardized collection harness (`scripts/collect_feature_ranges.py`) was prepared to log resting, speaking, and cognitive stress ranges (`REQUIRES HUMAN`).

### 5.8 Browser DevTools Verification and Front-End Resilience (B1–B12)
To provide empirical verification of the real browser runtime in Chromium, the entire front-end stack was audited across 12 automated Chrome DevTools Protocol (CDP) evaluation suites (source report: `BROWSER_TEST_REPORT.md`, evidence directory: `evidence/browser/`):

1. **B1 Load & Console Integrity:** Clean cache page load completed in **0.887 s** with **0** JavaScript errors and **0** console warnings (`evidence/browser/console_load.log`).
2. **B2 Network Privacy & Zero Leakage:** Google Fonts external CDN fetch was eliminated from `index.html` and replaced with a system font stack in `style.css`. Re-audit and `PARLOR_STRICT_LOCAL=1` trap testing confirmed **0 external hosts contacted**, zero outbound runtime traffic (`0` trap HTTP calls, `0` non-local browser requests), weights downloaded once at setup, and optional research mode server-locked unless explicitly unlocked (`evidence/strict_local_privacy_audit.json`, `evidence/browser/network_privacy_audit.json`; raw `.har` artifacts scrubbed from repo/ZIP).
3. **B3 Local Offline Operation:** Under emulated total offline conditions (`Network.emulateNetworkConditions`), vendored Silero VAD ONNX models, Web Audio worklets, and the video canvas operated seamlessly without network dependency (`evidence/browser/offline_mode.png`, `evidence/browser/offline_test.log`). No outbound network traffic during operation; weights are downloaded once at setup; the optional research mode is the only feature that can call an external API.
4. **B4 WebSocket Schema Conformance:** Verified two-way JSON schema conformance for sensitivity adjustments, mute toggles, snooze requests, telemetry streaming, and intervention broadcasts (`evidence/browser/ws_frames_trace.json`).
5. **B5 Single-Session Policy Enforcement:** Second tab connections are immediately rejected with WebSocket code **4001** and a user warning banner, halting reconnect thrashing until the primary session terminates (`evidence/browser/single_session.log`, `evidence/browser/single_session_rejected.png`).
6. **B6 Mid-Session Watchdog Recovery:** Measured 3 repeated watchdog restart trials following sudden termination of `llama-server.exe`: Trial 1: 6.89s, Trial 2: 5.86s, Trial 3: 5.89s (**Mean: 6.21 s**) (`evidence/browser/server_failure_recovery.log`, `evidence/browser/llama_down_ui.png`).
7. **B7 Live-Model Intervention Drive:** 3 consecutive cycles of Vector `B07_V10` ($\text{AU04}=0.98, \Delta F_0=+92\,\text{Hz}, \text{Tension}=0.95$) evaluated through live Gemma 4 E2B inference on the RTX 4050 GPU (Latencies: 2.74s, 2.13s, 2.74s). Verified card rendering with driver chips, reasoning accordion expansion, interactive 2-minute box breathing UI countdown timer, mute chime suppression, snooze 10m, sensitivity switching, and cooldown suppression (`evidence/browser/b7_card_live_model_trace.json`, screenshots).
8. **B8 Performance & 4x CPU Throttling (SIMULATED):** Automated 5-turn session measured **0** long tasks (>50ms), **60.2 FPS** mean frame rate, and **7.11 MB** used JS heap. Under 4x CPU throttling, the UI maintained **60.0 FPS** with **0** frame drops below 30 FPS (`evidence/browser/performance_5turns.json`, `evidence/browser/performance_throttled.json`).
9. **B9 Client Zero-Leak Storage Audit:** Verified **0.00 KB** stored in `localStorage`, `sessionStorage`, `IndexedDB`, or `CacheStorage`. Zero biometric data persists on the client (`evidence/browser/application_storage_audit.json`).
10. **B10 Permissions & Peripheral Edge Cases (SIMULATED):** Automated CDP permissions verified graceful handling for Camera Denied, Microphone Denied, and Camera Busy (`NotReadableError`). Physical camera unplug mid-session is documented as a manual testing protocol (**REQUIRES HUMAN**) (`evidence/browser/permissions_audit.log`, screenshots).
11. **B11 Responsive Viewport, Contrast, 10-Min Trace & Lighthouse Audit:** Verified Desktop (`1920x1080`, `1440x900`, `1280x720` zero-clipping, `1024x768`) and Mobile (`390x844`) viewports with **0 horizontal scroll overflow**, **0 visible elements `< 12px`**, and **0 WCAG AA contrast violations `< 4.5:1`** (`scripts/verify_design_system.py`), alongside UI runtime state captures (`evidence/ui/state_matrix/` retaining `11` face-free PNGs after scrubbing `16` face-bearing PNGs for privacy) and element-to-source audit (`docs/FRONTEND_BINDING_AUDIT.md`). Official Lighthouse CLI audit (`12.8.2`) on the live server confirmed **100.0/100 Accessibility** (both desktop & mobile) and **81.0/100 desktop / 82.0/100 mobile Best Practices** (deductions solely from vendor ONNX Runtime VAD WASM `SharedArrayBuffer` notice & missing `.map` files). An extended **10-minute (600 s) continuous DevTools CDP trace** measured **16.42% main-thread busy** (`< 20%`), **1** steady long task (`56.0 ms`), **+0.00 MB JS heap delta** (`9.54 MB -> 9.54 MB`), stable **740 DOM nodes**, mean **30.0 FPS**, **0 console/page errors**, and **0 external requests** (`evidence/ui/PERFORMANCE_REPORT.md`, `evidence/browser/perf_10min_summary.json`, `lighthouse_desktop.json`, `lighthouse_mobile.json`).
12. **B12 Repeatable Media Fixtures (SIMULATED):** Generated synthetic face Y4M (30 FPS) and speech WAV audio fixtures for headless Chromium automation. Real webcam/mic testing marked **REQUIRES HUMAN** (`evidence/media/synthetic_face_test.y4m`, `evidence/media/synthetic_speech_test.wav`).

---

## 6. DISCUSSION, LIMITATIONS, AND ETHICAL CONSIDERATIONS

### 6.1 Clinical Role Boundary: Stress Signal Estimation vs Medical Diagnosis
It is essential to state the clinical boundary of this system with complete transparency:
**Parlor is an affective wellness monitoring tool designed to estimate behavioral stress-related signals and recommend breaks; it is NOT a certified medical diagnostic device.** It does not diagnose anxiety disorders, clinical depression, hypertension, or any medical condition. Its outputs are intended solely to provide actionable self-awareness for computer users to mitigate digital eye strain, physical tension, and workplace burnout.

### 6.2 System Limitations and Boundary Disclosures
1. **Voice Latency (TTFA) and Concurrency Cost:** In 30-turn alternating measurements on an NVIDIA RTX 4050 Laptop GPU (plugged into AC power, 2700 MHz graphics clocks), conversational TTFA averaged **1.920 s mean / 1.622 s p50 / 3.545 s p95** (Loop OFF, 95% CI: [1.66 s, 2.21 s]), **1.739 s mean / 1.514 s p50 / 3.612 s p95** (Loop ON Unmitigated, 95% CI: [1.47 s, 2.07 s]), and **1.774 s mean / 1.483 s p50 / 3.419 s p95** (Loop ON Mitigated, 95% CI: [1.51 s, 2.08 s]). Spread across 3 historical runs: Loop OFF means span [1.411s, 1.920s]; Loop ON means span [1.382s, 1.903s]. Because the 95% confidence intervals overlap across all three conditions, there is **no distinguishable cost** on conversational latency from concurrent background monitoring.
2. **Single GPU Execution & Queue Serialization:** `llama-server` operates on a single GPU slot (`-np 1`). When conversational dialogue and background wellness requests arrive simultaneously, queries are queued and serialized on the GPU without KV-cache-rotation overhead. The cooperative turn yield mechanism ensures dialogue turns take immediate precedence.
3. **Vocal Biomarker Speech Requirement:** Vocal acoustic biomarkers require active speech. During extended silent reading or programming, the system relies exclusively on facial Action Units and blink metrics.
4. **Lighting and Head-Pose Sensitivity:** MediaPipe landmark tracking relies on adequate ambient illumination; under severely degraded lighting or head yaw angles $>30^\circ$, face detection confidence drops significantly, falling back to audio-only estimation.
5. **Demographic and Eyewear Calibration:** Systematic evaluation across diverse skin tones and facial phenotypes was not conducted on clinical benchmark datasets in this iteration, representing a key limitation for multi-cohort generalization. In addition, optical distortion or reflections from thick-rimmed corrective eyewear can occlude eye landmarks, impacting AU07 (eyelid tightening) and Eye Aspect Ratio (EAR) geometry.
6. **Absence of Large-Scale Human Clinical Data:** Empirical human ground truth is marked as `NOT YET COLLECTED / REQUIRES HUMAN STUDY`. Real EMA data collection ($N \ge 8$) is prepared and pending execution.
7. **Strict Non-Clinical Boundary:** The system estimates behavioral stress indicators to suggest ergonomic micro-breaks; it is NOT clinically validated and does NOT diagnose medical conditions.
8. **Network Boundary Scope:** Default `PARLOR_STRICT_LOCAL=1` enforces a server-side lock blocking external delegation (0 outbound runtime traffic proved in `evidence/strict_local_privacy_audit.json`); initial model weights are downloaded once, and optional user-triggered research mode is blocked unless explicitly unlocked via `PARLOR_STRICT_LOCAL=0` + `GEMINI_API_KEY`.

### 6.3 Ethical Safeguards: Alert Fatigue and Over-Reliance
- **Mitigating Alert Fatigue:** The multi-cycle hysteresis trigger policy ensures that fleeting moments of frustration (e.g., encountering a software bug) do not trigger intrusive notifications.
- **Privacy Assurance:** On-device execution guarantees that biometric expressions and vocal features never leave local volatile memory, preventing surveillance abuse.

---

## 7. FUTURE WORK AND CONCLUSION

### 7.1 Potential Hardware and Algorithmic Extensions
1. **Dedicated NPU / Edge TPU Offload:** Quantizing Gemma 4 E2B to int8/int4 for execution on specialized Neural Processing Units (Intel NPU, Qualcomm Snapdragon X Elite, Apple Neural Engine) to reduce power draw below 5 Watts.
2. **Circadian Baseline Adaptation:** Extending SQLite analytics to track multi-day circadian rhythms, adjusting baseline sensitivity as the workday progresses.
3. **On-Device Parameter-Efficient Fine-Tuning (LoRA):** Allowing local personalization of SLM reasoning weights to adapt to idiosyncratic speaking styles and facial mobility patterns without uploading data.

### 7.2 Summary of Contributions and Final Conclusion
This project successfully designed, implemented, and empirically validated **Parlor**, an on-device multimodal AI assistant and affective wellness monitoring platform. By combining MediaPipe FaceMesh facial Action Units, real-time vocal acoustic DSP, and qualitative Small Language Model pattern reasoning running on consumer laptop hardware, Parlor addresses the challenge of privacy-preserving, non-invasive workplace wellness computing.

With a **99.82% 3-run runnable test pass rate** (`182` collected items across `30` modules against live `llama-server`: Run 1 `180/181` with `test_mode_switch_state_transitions_and_subsequent_utterances` [`2/3` = `66.7%`] flaky, Run 2 `181/181`, Run 3 `181/181`, `542/543` runnable executions passed, 1 skipped by design: *"the TTS fixture has finished-sounding falling prosody, which the acoustic classifier correctly reads as complete — real hesitation must be judged live"*, Run 3 saved in `evidence/pytest_full.log`; prior `178`-item baseline noted `2/3` voice-path ASR/translation misses as a stochastic voice limitation; all `21/21` `tests/test_prepilot_contracts.py` passed `3/3`), **100.0/100** Lighthouse Accessibility and **16.42%** main-thread busy across a live **10-minute (600 s) CDP trace** with zero memory leak, conversational TTFA of **1.920 s mean / 1.622 s p50 / 3.545 s p95** (loop off) and **1.774 s mean / 1.483 s p50 / 3.419 s p95** (loop on mitigated, with confidence intervals completely overlapping across conditions demonstrating no distinguishable cost on conversational latency), an SLM reasoning latency of **2.14 s mean / 2.44 s p95** on standard prompts (`N=30`) and **2.79 s mean / 3.95 s p95 / 4.32 s max** on cross-modal conflict reasoning (`N=5`, pooled `N=35`: **2.23 s mean / 2.46 s linear p95 / 4.32 s max**, leaving a 0.68 s safety margin below the 5.0 s budget on worst-case), real face extraction of **3.97 ms mean**, vocal DSP of **2.85 ms mean**, local storage consumption of **132.00 KB/hour**, host working set RAM of **2.42 GB** (`llama-server` 1.84 GB, `python` 0.61 GB; 5.24 GB commit), strict local runtime isolation under default `PARLOR_STRICT_LOCAL=1` (`0` trap HTTP calls, `0` non-local browser requests in `evidence/strict_local_privacy_audit.json`), strict verbatim **4 `MET` / 6 `PARTIALLY MET`** (or **6 `MET` / 4 `PARTIALLY MET`** under controlled-runtime + `PARLOR_STRICT_LOCAL=1` scope; Claim 3 held `PARTIALLY MET` until pilot speech passes; historical `6b4efa8` `7/3` preserved in `docs/ABSTRACT_TRACEABILITY.md`, wording reconciliation in `docs/ABSTRACT_WORDING_NOTES.md`), deterministic `validate_explanation_grounding()`, aligned **`2-Minute Box Breathing`** card and timer, honest `"assessment unavailable"` (`-2`) failure separation, truthful feature/unit labels, and the tightened Study Mode + Pilot Gate (`scripts/pilot_check.py` / `scripts/check_pilot_gate.py`), Parlor establishes that robust, private, and explainable affective AI is achievable on everyday edge computing devices while rigorously isolating remaining human-cohort validation (`REQUIRES HUMAN`).

---

## 8. REFERENCES

1. AI@Meta. (2024). *The Llama 3 Herd of Models*. arXiv preprint arXiv:2407.21783.
2. Baumel, A., Muench, F., Edan, S., & Kane, J. M. (2019). Objective user engagement with mobile health apps: Systematic search and analysis of publicly available information. *Journal of Medical Internet Research*, 21(9), e14567. DOI: 10.2196/14567. PMID: 31573916.
3. Eysenbach, G. (2005). The law of attrition. *Journal of Medical Internet Research*, 7(1), e11. DOI: 10.2196/jmir.7.1.e11. PMID: 15829473.
2. Baumel, A., Muench, F., Edan, S., & Kane, J. M. (2019). *Objective User Engagement With Mobile Health Apps: Systematic Search and Panel-Based Usage Analysis*. Journal of Medical Internet Research, 21(9), e14567.
3. Ekman, P., & Friesen, W. V. (1978). *Facial Action Coding System: A Technique for the Measurement of Facial Movement*. Consulting Psychologists Press.
4. Eysenbach, G. (2005). *The Law of Attrition*. Journal of Medical Internet Research, 7(1), e11.
5. Gemma Team. (2024). *Gemma: Open Models Based on Gemini Research and Technology*. Google DeepMind, arXiv preprint arXiv:2403.08295.
6. Kartynnik, Y., Ablavatski, A., Grishchenko, I., & Grundmann, M. (2019). *Real-time Facial Surface Geometry from Monocular Video on Mobile GPUs*. CVPR Workshop on Computer Vision for Augmented and Virtual Reality.
7. Lazarus, R. S., & Folkman, S. (1984). *Stress, Appraisal, and Coping*. Springer Publishing Company.
8. Picard, R. W. (1997). *Affective Computing*. MIT Press.
9. Scherer, K. R. (1986). *Vocal Affect Expression: A Review and a Model for Future Research*. Psychological Bulletin, 99(2), 143–165.
10. Stone, A. A., & Shiffman, S. (1994). *Ecological Momentary Assessment (EMA) in Behavioral Medicine*. Annals of Behavioral Medicine, 16(3), 199–202.

