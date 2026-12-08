"""Multimodal Feature Fusion Engine for Explainable SLM Stress Reasoning.

Fuses facial micro-expression features (from facial.py) and vocal acoustic biomarkers
(from vocal.py) over a rolling window buffer into a structured, interpretable Markdown prompt.
Generates structured system prompts demanding explainable reasoning, primary biomarker citation,
and confidence/ambiguity evaluations.
"""

from collections import deque
from typing import Dict, Any, List, Optional
import numpy as np


EXPLAINABLE_SYSTEM_PROMPT = (
    "You are an expert Affective Neuroscience & Stress Monitoring AI. "
    "Analyze the provided multimodal feature vector (vocal acoustic biomarkers and facial Action Units). "
    "Your evaluation must be structured, grounded strictly in the numerical signals provided, and fully explainable.\n\n"
    "Respond using the following JSON schema:\n"
    "{\n"
    '  "stress_level": "Low (Tier 0)" | "Moderate (Tier 1)" | "High (Tier 2)",\n'
    '  "primary_drivers": ["biomarker 1 (e.g. AU04 Brow Furrow=0.78)", "biomarker 2 (e.g. Pitch F0 Delta=+39Hz)"],\n'
    '  "explainable_reasoning": "Clear 2-3 sentence clinical explanation linking observed signals to physiological tension.",\n'
    '  "confidence_score": 0.0 to 1.0,\n'
    '  "ambiguity_note": "Note any conflicting signals or missing face/audio data, else None"\n'
    "}"
)


class FeatureFusionEngine:
    """Aggregates rolling windows of facial & vocal feature dicts and formats them into SLM prompts."""

    def __init__(self, window_size: int = 5, f0_baseline_hz: float = 145.0):
        self.window_size = window_size
        self.f0_baseline_hz = f0_baseline_hz
        self.facial_history = deque(maxlen=window_size)
        self.vocal_history = deque(maxlen=window_size)

    def add_frame(self, facial_features: Dict[str, Any], vocal_features: Dict[str, Any]) -> None:
        """Push new facial and vocal feature dicts into the rolling buffer."""
        if facial_features:
            self.facial_history.append(facial_features)
        if vocal_features:
            self.vocal_history.append(vocal_features)

    def clear(self) -> None:
        """Clear rolling buffer history."""
        self.facial_history.clear()
        self.vocal_history.clear()

    def aggregate_features(self) -> Dict[str, Any]:
        """Aggregate history buffer into mean/max normalized metrics."""
        # 1. Aggregate Facial Features
        valid_faces = [f for f in self.facial_history if f.get("face_detected", False)]
        if valid_faces:
            face_detected = True
            face_conf = float(np.mean([f.get("confidence", 0.95) for f in valid_faces]))
            au04 = float(np.max([f.get("au04_brow_furrow", 0.0) for f in valid_faces]))
            au07 = float(np.mean([f.get("au07_lid_tightener", 0.0) for f in valid_faces]))
            au15 = float(np.mean([f.get("au15_lip_depressor", 0.0) for f in valid_faces]))
            au20 = float(np.mean([f.get("au20_lip_stretcher", 0.0) for f in valid_faces]))
            ear = float(np.mean([f.get("ear", 0.30) for f in valid_faces]))
            pitch = float(np.mean([f.get("head_pitch", 0.0) for f in valid_faces]))
            yaw = float(np.mean([f.get("head_yaw", 0.0) for f in valid_faces]))
            roll = float(np.mean([f.get("head_roll", 0.0) for f in valid_faces]))
        else:
            face_detected = False
            face_conf = 0.0
            au04, au07, au15, au20 = 0.0, 0.0, 0.0, 0.0
            ear = 0.30
            pitch, yaw, roll = 0.0, 0.0, 0.0

        # 2. Aggregate Vocal Features
        valid_voices = [v for v in self.vocal_history if v.get("speech_detected", False)]
        if valid_voices:
            speech_detected = True
            rms = float(np.mean([v.get("rms_energy", 0.0) for v in valid_voices]))
            f0_mean = float(np.mean([v.get("f0_mean_hz", 0.0) for v in valid_voices]))
            f0_std = float(np.mean([v.get("f0_std_hz", 0.0) for v in valid_voices]))
            jitter = float(np.max([v.get("jitter_local", v.get("jitter_local_pct", 0.0)) for v in valid_voices]))
            shimmer = float(np.max([v.get("shimmer_local", v.get("shimmer_local_pct", 0.0)) for v in valid_voices]))
            pause_ratio = float(np.mean([v.get("pause_ratio", 1.0) for v in valid_voices]))
            speech_pace = float(np.mean([v.get("speech_pace_relative", v.get("speech_pace", 0.0)) for v in valid_voices]))
            tension = float(np.mean([v.get("vocal_tension_index", 0.0) for v in valid_voices]))
            steadiness = max(0.0, min(1.0, 1.0 - ((jitter * 4.0 + shimmer * 3.0) / 100.0)))
        else:
            speech_detected = False
            rms = 0.0
            f0_mean = 0.0
            f0_std = 0.0
            jitter = 0.0
            shimmer = 0.0
            pause_ratio = 1.0
            speech_pace = 0.0
            tension = 0.0
            steadiness = 0.0

        f0_delta = round(f0_mean - self.f0_baseline_hz, 1) if speech_detected else 0.0

        return {
            "window_samples": max(len(self.facial_history), len(self.vocal_history)),
            "face_detected": face_detected,
            "face_confidence": round(face_conf, 2),
            "au04_brow_furrow": round(au04, 3),
            "au07_lid_tightener": round(au07, 3),
            "au15_lip_depressor": round(au15, 3),
            "au20_lip_stretcher": round(au20, 3),
            "ear": round(ear, 3),
            "head_pitch": round(pitch, 1),
            "head_yaw": round(yaw, 1),
            "head_roll": round(roll, 1),
            "speech_detected": speech_detected,
            "rms_energy": round(rms, 4),
            "f0_mean_hz": round(f0_mean, 1),
            "f0_baseline_hz": self.f0_baseline_hz,
            "f0_delta_hz": f0_delta,
            "f0_std_hz": round(f0_std, 1),
            "jitter_local_pct": round(jitter, 2),
            "shimmer_local_pct": round(shimmer, 2),
            "voice_steadiness": round(steadiness, 3),
            "speech_pace_relative": round(speech_pace, 2),
            "pause_ratio": round(pause_ratio, 2),
            "vocal_tension_index": round(tension, 3)
        }

    def format_prompt(self, agg: Optional[Dict[str, Any]] = None) -> str:
        """Format aggregated feature vector into a structured Markdown prompt for the SLM."""
        if agg is None:
            agg = self.aggregate_features()

        face_detected = agg.get("face_detected", False)
        speech_detected = agg.get("speech_detected", False)
        face_status = "DETECTED" if face_detected else "NOT DETECTED / POOR LIGHTING"
        speech_status = "DETECTED" if speech_detected else "SILENCE / NO SPEECH"
        window_samples = agg.get("window_samples", 0)

        jitter_val = float(agg.get("jitter_local_pct", agg.get("jitter_local", 0.0)) or 0.0)
        shimmer_val = float(agg.get("shimmer_local_pct", agg.get("shimmer_local", 0.0)) or 0.0)
        if agg.get("voice_steadiness") is not None:
            steadiness_val = round(float(agg["voice_steadiness"]), 3)
        elif agg.get("steadiness") is not None:
            steadiness_val = round(float(agg["steadiness"]), 3)
        elif speech_detected:
            steadiness_val = round(max(0.0, min(1.0, 1.0 - ((jitter_val * 4.0 + shimmer_val * 3.0) / 100.0))), 3)
        else:
            steadiness_val = 0.0
        pace_val = round(float(agg.get("speech_pace_relative", agg.get("speech_pace", 0.0)) or 0.0), 2)

        prompt = f"""[MULTIMODAL AFFECTIVE FEATURE VECTOR - ROLLING WINDOW ({window_samples} SAMPLES)]

--- FACIAL MICRO-EXPRESSIONS (MediaPipe FaceMesh) ---
- Status: {face_status} (Confidence: {agg.get('face_confidence', 0.0)})
- AU04 Brow Furrow (Inner Brow Lowering): {agg.get('au04_brow_furrow', 0.0)} (0.0=Relaxed, >0.5=Elevated Furrow)
- AU07 Lid Tightener (Eyelid Narrowing / Squint): {agg.get('au07_lid_tightener', 0.0)} (0.0=Relaxed, >0.5=Squinting)
- AU15 Lip Depressor (Mouth Corner Drop): {agg.get('au15_lip_depressor', 0.0)} (0.0=Neutral, >0.4=Depressed)
- AU20 Lip Stretcher (Horizontal Lip Stretch): {agg.get('au20_lip_stretcher', 0.0)} (0.0=Neutral, >0.5=Horizontally Stretched)
- Eye Aspect Ratio (EAR): {agg.get('ear', 0.30)} (Normal: 0.28-0.35, <0.20=Eye Closure/Blink)
- Head Pose: Pitch={agg.get('head_pitch', 0.0)}°, Yaw={agg.get('head_yaw', 0.0)}°, Roll={agg.get('head_roll', 0.0)}°

--- VOCAL ACOUSTIC BIOMARKERS (16kHz Audio) ---
- Status: {speech_status} (RMS Energy: {agg.get('rms_energy', 0.0)})
- Pitch Mean (F0): {agg.get('f0_mean_hz', 0.0)} Hz (Baseline: {agg.get('f0_baseline_hz', self.f0_baseline_hz)} Hz, Baseline Pitch Shift Delta: {agg.get('f0_delta_hz', 0.0):+} Hz)
- Pitch Variability (Within-Window F0 SD): {agg.get('f0_std_hz', 0.0)} Hz (Distinct from F0 Delta; micro-tremor / pitch dispersion indicator)
- Local Jitter (Period Perturbation): {jitter_val}% (Normal <1.5%, High >3.0%)
- Local Shimmer (Amplitude Perturbation): {shimmer_val}% (Normal <2.0%, High >3.5%)
- Voice Steadiness Index (Derived from Jitter & Shimmer): {steadiness_val} (0.00-1.00; 1.00=Steady, lower=Perturbed)
- Speech Pace (Energy-Envelope Syllable Burst Rate): {pace_val} bursts/s (Normalized voiced speaking rate)
- Pause Ratio: {agg.get('pause_ratio', 1.0)} (0.0=Constant Speech, 1.0=Full Silence)
- Vocal Tension Index (HF Energy >1kHz Ratio): {agg.get('vocal_tension_index', 0.0)} (Normal <0.40, High >0.65)

TASK: Evaluate the physiological and behavioral stress state based strictly on the biomarkers above. Cite exact measured feature names and units when explaining drivers. Output the JSON schema with stress level, primary drivers, explainable reasoning, confidence score, and ambiguity notes.
"""
        return prompt
