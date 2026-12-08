"""Affective Stress & Wellness Monitoring Controller.

Unifies real-time facial micro-expression extraction, vocal acoustic biomarker extraction,
multimodal feature fusion, explainable SLM reasoning, anti-false-positive trigger policies,
local SQLite persistence, and WebSocket intervention dispatch into a single event loop.
"""

import asyncio
import json
import math
import os
import re
import time
from typing import Dict, Any, Optional, Callable, List, Tuple

import numpy as np

from parlor import db, llama
from parlor.facial import FacialExtractor
from parlor.fusion import FeatureFusionEngine, EXPLAINABLE_SYSTEM_PROMPT
from parlor.interventions import InterventionGenerator
from parlor.triggers import TriggerManager
from parlor.vocal import VocalExtractor

SHARED_FILE_PATH = os.path.join("shared_state", "latest_features.json")
TEMP_FILE_PATH = os.path.join("shared_state", "latest_features.json.tmp")


def write_features_atomically(vector: dict) -> None:
    """Atomically writes feature vector to shared_state/latest_features.json for dev/file inspection."""
    try:
        os.makedirs("shared_state", exist_ok=True)
        with open(TEMP_FILE_PATH, "w", encoding="utf-8") as f:
            json.dump(vector, f, indent=2)
        os.replace(TEMP_FILE_PATH, SHARED_FILE_PATH)
    except Exception as e:
        print(f"[WELLNESS] Failed to write shared features file: {e}")


class BaselineCalibrator:
    """In-memory personal baseline calibrator.
    
    Accumulates natural resting vocal pitch (F0) and facial baseline features
    over the first 60 seconds of active user interaction.
    """

    def __init__(self, target_duration_sec: float = 60.0, default_f0: float = 145.0):
        self.target_duration_sec = target_duration_sec
        self.default_f0 = default_f0
        self.calibrated = False
        self.accumulated_active_sec = 0.0
        self._last_sample_time: Optional[float] = None
        
        self.f0_samples: List[float] = []
        self.au04_samples: List[float] = []
        self.au07_samples: List[float] = []
        self.au15_samples: List[float] = []
        self.au20_samples: List[float] = []

    def update_vocal(self, vocal_res: Dict[str, Any]) -> None:
        if self.calibrated or not vocal_res.get("speech_detected"):
            return
        now = time.time()
        if self._last_sample_time is not None:
            delta = min(now - self._last_sample_time, 2.0)
            self.accumulated_active_sec += delta
        self._last_sample_time = now
        f0 = vocal_res.get("f0_mean_hz")
        if f0 and f0 > 50.0:
            self.f0_samples.append(float(f0))
        self._check_completion()

    def update_face(self, face_res: Dict[str, Any]) -> None:
        if self.calibrated or not face_res.get("face_detected"):
            return
        now = time.time()
        if self._last_sample_time is not None:
            delta = min(now - self._last_sample_time, 2.0)
            self.accumulated_active_sec += delta
        self._last_sample_time = now
        for au, arr in [
            ("au04_brow_furrow", self.au04_samples),
            ("au07_lid_tightener", self.au07_samples),
            ("au15_lip_depressor", self.au15_samples),
            ("au20_lip_stretcher", self.au20_samples),
        ]:
            val = face_res.get(au)
            if val is not None:
                arr.append(float(val))
        self._check_completion()

    def _check_completion(self) -> None:
        if self.accumulated_active_sec >= self.target_duration_sec:
            self.calibrated = True

    def get_baseline_f0(self) -> float:
        if self.f0_samples:
            return float(np.median(self.f0_samples))
        return self.default_f0

    def get_status(self) -> Dict[str, Any]:
        elapsed = min(self.target_duration_sec, self.accumulated_active_sec)
        used = bool(len(self.f0_samples) > 0)
        if self.calibrated or elapsed >= self.target_duration_sec:
            return {
                "status": "active",
                "calibrated": True,
                "used": used,
                "elapsed_sec": int(self.target_duration_sec),
                "target_sec": int(self.target_duration_sec),
                "f0_baseline_hz": round(self.get_baseline_f0(), 1),
            }
        return {
            "status": f"calibrating ({int(elapsed)}/{int(self.target_duration_sec)} s)",
            "calibrated": False,
            "used": False,
            "elapsed_sec": int(elapsed),
            "target_sec": int(self.target_duration_sec),
            "f0_baseline_hz": round(self.get_baseline_f0(), 1),
        }


_ALLOWED_TIER_PATTERNS: Tuple[Tuple[re.Pattern, int, str], ...] = (
    (re.compile(r"^(?:low(?:\s*\(\s*tier\s*0\s*\))?|tier\s*0(?:\s*\(\s*low\s*\))?)$", re.IGNORECASE), 0, "Low (Tier 0)"),
    (re.compile(r"^(?:moderate(?:\s*\(\s*tier\s*1\s*\))?|tier\s*1(?:\s*\(\s*moderate\s*\))?)$", re.IGNORECASE), 1, "Moderate (Tier 1)"),
    (re.compile(r"^(?:high(?:\s*\(\s*tier\s*2\s*\))?|tier\s*2(?:\s*\(\s*high\s*\))?)$", re.IGNORECASE), 2, "High (Tier 2)"),
)


def build_unavailable_slm_output(reason: str, detail: str = "") -> Dict[str, Any]:
    """Construct an explicit 'assessment unavailable' structure distinct from Tier 0 calm and insufficient signal."""
    clean_reason = str(reason or "invalid_output").strip() or "invalid_output"
    clean_detail = detail.strip() if detail else ""
    explanation = (
        f"Affective assessment unavailable ({clean_reason})"
        + (f": {clean_detail}" if clean_detail else "; previous stress state held without issuing a calm or stress classification.")
    )
    return {
        "stress_level": "assessment unavailable",
        "assessment_unavailable": True,
        "unavailable_reason": clean_reason,
        "primary_drivers": [],
        "explainable_reasoning": explanation,
        "confidence_score": None,
        "ambiguity_note": clean_detail or clean_reason,
    }


def validate_slm_output(parsed: Any) -> Tuple[bool, Optional[Dict[str, Any]], Optional[str]]:
    """Validate SLM JSON keys, field types, allowed tier labels, and confidence score bounds [0.0, 1.0]."""
    if not isinstance(parsed, dict):
        return False, None, "invalid_payload_type: SLM response must be a JSON object"

    required_keys = ("stress_level", "primary_drivers", "explainable_reasoning", "confidence_score")
    missing = [k for k in required_keys if k not in parsed]
    if missing:
        return False, None, f"missing_required_keys: {', '.join(missing)}"

    raw_level = parsed.get("stress_level")
    if not isinstance(raw_level, str) or not raw_level.strip():
        return False, None, "invalid_stress_level_type: expected non-empty string"

    matched_tier: Optional[int] = None
    canonical_level: Optional[str] = None
    stripped_level = raw_level.strip()
    for pat, t_int, canonical in _ALLOWED_TIER_PATTERNS:
        if pat.match(stripped_level):
            matched_tier = t_int
            canonical_level = canonical
            break
    if matched_tier is None:
        return False, None, f"unknown_stress_tier: {stripped_level!r}"

    drivers = parsed.get("primary_drivers")
    if not isinstance(drivers, list) or not all(isinstance(item, str) for item in drivers):
        return False, None, "invalid_primary_drivers: expected list of strings"

    reasoning = parsed.get("explainable_reasoning")
    if not isinstance(reasoning, str) or not reasoning.strip():
        return False, None, "invalid_explainable_reasoning: expected non-empty string"

    conf = parsed.get("confidence_score")
    if isinstance(conf, bool) or not isinstance(conf, (int, float)):
        return False, None, f"invalid_confidence_type: {type(conf).__name__}"
    conf_f = float(conf)
    if not math.isfinite(conf_f) or conf_f < 0.0 or conf_f > 1.0:
        return False, None, f"confidence_out_of_bounds: {conf_f} not in [0.0, 1.0]"

    ambiguity = parsed.get("ambiguity_note")
    if ambiguity is not None and not isinstance(ambiguity, str):
        return False, None, f"invalid_ambiguity_note_type: {type(ambiguity).__name__}"

    validated = dict(parsed)
    validated["stress_level"] = canonical_level
    validated["confidence_score"] = round(conf_f, 4)
    validated["assessment_unavailable"] = False
    return True, validated, None


class WellnessService:
    """Orchestrates real-time wellness monitoring on the server asyncio loop."""

    def __init__(
        self,
        cycle_interval_sec: float = 8.0,
        on_intervention: Optional[Callable[[Dict[str, Any]], Any]] = None,
        on_assessment: Optional[Callable[[Dict[str, Any]], Any]] = None,
    ):
        self.cycle_interval_sec = cycle_interval_sec
        self.on_intervention = on_intervention
        self.on_assessment = on_assessment

        # Core Engines
        self.facial_extractor = FacialExtractor()
        self.vocal_extractor = VocalExtractor()
        self.fusion_engine = FeatureFusionEngine(window_size=5)
        self.baseline_calibrator = BaselineCalibrator(target_duration_sec=60.0)
        self.trigger_manager = TriggerManager(consecutive_required=3, cooldown_sec=300.0)
        self.intervention_generator = InterventionGenerator()

        # Signal Buffers for Live Stream
        self._latest_face_res: Optional[Dict[str, Any]] = None
        self._latest_vocal_res: Optional[Dict[str, Any]] = None
        self._latest_assessment: Optional[Dict[str, Any]] = None
        self._audio_chunks_buffer: List[np.ndarray] = []

        # State & Resilience
        self._running = False
        self._task: Optional[asyncio.Task] = None
        self._consecutive_slm_errors = 0
        self._history: List[Dict[str, Any]] = []
        self._voice_active: bool = False
        self._last_voice_turn_time: float = 0.0
        self._last_fusion_frame_time: float = 0.0
        self.concurrency_mitigation_enabled: bool = True

        # Initialize SQLite DB
        db.init_db()

    def set_sensitivity(self, mode: str) -> None:
        """Update sensitivity mode: conservative, balanced, sensitive."""
        self.trigger_manager.set_sensitivity(mode)
        print(f"[WELLNESS] Sensitivity updated to '{self.trigger_manager.sensitivity_mode}' "
              f"(N={self.trigger_manager.consecutive_required}, cooldown={self.trigger_manager.cooldown_sec}s)")

    def set_muted(self, muted: bool) -> None:
        """Enable or mute wellness interventions."""
        self.trigger_manager.enabled = not muted
        print(f"[WELLNESS] Wellness alerts {'MUTED' if muted else 'ACTIVE'}")

    def set_voice_active(self, active: bool) -> None:
        """Mark whether a conversational voice turn or user speech is in progress.
        
        When active, background wellness SLM reasoning calls are deferred to prevent
        GPU contention and avoid evicting the conversational prompt KV cache.
        """
        self._voice_active = active
        if active:
            self._last_voice_turn_time = time.time()

    def snooze(self, minutes: float = 10.0) -> None:
        """Snooze interventions for a given number of minutes."""
        now = time.time()
        self.trigger_manager.last_intervention_time = now + (minutes * 60.0 - self.trigger_manager.cooldown_sec)
        print(f"[WELLNESS] Interventions snoozed for {minutes} minutes")

    def get_baseline_status(self) -> Dict[str, Any]:
        """Return the current personal baseline calibration status."""
        return self.baseline_calibrator.get_status()

    def feed_frame(self, image_data: Any, record_fusion: bool = True) -> None:
        """Ingest live image frame (Base64 JPEG string or numpy array) from WebSocket."""
        try:
            prev_detected = bool(self._latest_face_res and self._latest_face_res.get("face_detected"))
            res = self.facial_extractor.extract(image_data)
            self._latest_face_res = res
            self.baseline_calibrator.update_face(res)
            now = time.time()
            cur_detected = bool(res.get("face_detected"))
            # Rate-limit history appends so high-FPS overlay tracking does not flood 5-sample fusion window
            if record_fusion and ((now - self._last_fusion_frame_time >= 0.8) or (cur_detected != prev_detected)):
                self._last_fusion_frame_time = now
                self.fusion_engine.facial_history.append(res)
        except Exception as e:
            print(f"[WELLNESS] Error extracting facial features: {e}")

    def clear_transient_state(self) -> None:
        """Clear transient live face/vocal snapshots when a user session ends."""
        self._latest_face_res = None
        self._latest_vocal_res = None
        self._latest_assessment = None
        self._audio_chunks_buffer.clear()
        self._last_fusion_frame_time = 0.0
        if hasattr(self, "facial_extractor") and hasattr(self.facial_extractor, "reset"):
            self.facial_extractor.reset()
        self.fusion_engine.clear()
        self.set_voice_active(False)

    def get_face_snapshot(self) -> Dict[str, Any]:
        """Return only the latest compact face-feature vector for the local UI."""
        fields = (
            "face_detected", "confidence", "au04_brow_furrow",
            "au07_lid_tightener", "au15_lip_depressor",
            "au20_lip_stretcher", "ear", "head_pitch", "head_yaw",
            "head_roll", "mesh_points", "latency_ms",
        )
        latest = self._latest_face_res or {}
        res = {key: latest.get(key) for key in fields}
        res["baseline"] = self.get_baseline_status()
        return res

    def get_vocal_snapshot(self) -> Dict[str, Any]:
        """Return only the latest compact vocal-feature vector for the local UI."""
        fields = (
            "speech_detected", "rms_energy", "f0_mean_hz",
            "f0_std_hz", "jitter_local", "shimmer_local",
            "pause_ratio", "speech_pace_relative", "vocal_tension_index", "latency_ms",
        )
        latest = self._latest_vocal_res or {}
        res = {key: latest.get(key) for key in fields}

        speech_detected = bool(latest.get("speech_detected", False))
        f0_mean = float(latest.get("f0_mean_hz") or 0.0)
        baseline_f0 = float(self.fusion_engine.f0_baseline_hz)
        jitter_pct = float(latest.get("jitter_local") or 0.0)
        shimmer_pct = float(latest.get("shimmer_local") or 0.0)

        res["f0_baseline_hz"] = round(baseline_f0, 1)
        res["f0_delta_hz"] = round(f0_mean - baseline_f0, 2) if (speech_detected and f0_mean > 0.0) else 0.0
        res["jitter_local_pct"] = round(jitter_pct, 4)
        res["shimmer_local_pct"] = round(shimmer_pct, 4)
        if speech_detected:
            steadiness = max(0.0, min(1.0, 1.0 - ((jitter_pct * 4.0 + shimmer_pct * 3.0) / 100.0)))
            res["steadiness"] = round(steadiness, 3)
        else:
            res["steadiness"] = 0.0

        res["baseline"] = self.get_baseline_status()
        return res

    @staticmethod
    def _parse_tier(stress_level_str: Any) -> int:
        """Map validated SLM stress_level string to integer tier (-2 unavailable/invalid, -1 insufficient, 0, 1, 2)."""
        if not isinstance(stress_level_str, str) or not stress_level_str.strip():
            return -2
        low = stress_level_str.strip().lower()
        if "unavailable" in low:
            return -2
        if "insufficient" in low:
            return -1
        for pat, t_int, _ in _ALLOWED_TIER_PATTERNS:
            if pat.match(stress_level_str.strip()):
                return t_int
        return -2

    def get_latest_assessment(self) -> Optional[Dict[str, Any]]:
        """Return the latest per-cycle SLM assessment metadata."""
        return self._latest_assessment

    def feed_audio(self, audio_data: Any) -> None:
        """Ingest live audio PCM chunk from WebSocket."""
        try:
            res = self.vocal_extractor.extract(audio_data)
            self._latest_vocal_res = res
            self.baseline_calibrator.update_vocal(res)
            if self.baseline_calibrator.calibrated:
                self.fusion_engine.f0_baseline_hz = self.baseline_calibrator.get_baseline_f0()
            self.fusion_engine.vocal_history.append(res)
        except Exception as e:
            print(f"[WELLNESS] Error extracting vocal features: {e}")

    async def _call_slm_reasoning(self, prompt: str) -> Dict[str, Any]:
        """Calls local llama-server via non-blocking executor with strict JSON and schema validation."""
        loop = asyncio.get_running_loop()

        messages = [
            {"role": "system", "content": EXPLAINABLE_SYSTEM_PROMPT},
            {"role": "user", "content": prompt}
        ]

        def _blocking_call():
            # Check llama-server health first
            if not llama.is_healthy(timeout=1.0):
                raise RuntimeError("llama-server is currently unreachable or offline")

            raw = llama.chat_blocking(
                messages=messages,
                max_tokens=512,
                temperature=0.1
            )
            return raw

        raw_response = await loop.run_in_executor(None, _blocking_call)

        # Parse JSON response strictly
        cleaned = str(raw_response or "").strip()
        if cleaned.startswith("```json"):
            cleaned = cleaned[7:].strip()
        elif cleaned.startswith("```"):
            cleaned = cleaned[3:].strip()
        if cleaned.endswith("```"):
            cleaned = cleaned[:-3].strip()
        if "{" in cleaned and "}" in cleaned:
            cleaned = cleaned[cleaned.find("{"):cleaned.rfind("}") + 1]

        try:
            parsed = json.loads(cleaned.strip())
        except Exception as e:
            print(f"[WELLNESS] SLM response JSON decode error: {e}. Raw: {str(raw_response)[:100]}")
            return build_unavailable_slm_output("malformed_json", str(e))

        ok, validated, err_reason = validate_slm_output(parsed)
        if not ok or validated is None:
            print(f"[WELLNESS] SLM schema validation rejected output: {err_reason}")
            reason_code = (err_reason or "invalid_schema").split(":", 1)[0]
            return build_unavailable_slm_output(reason_code, err_reason or "")
        return validated

    def _build_assessment_pkg(
        self,
        slm_output: Dict[str, Any],
        should_fire: bool,
        category: str,
        meta: Dict[str, Any],
        reason_override: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Assemble normalized WebSocket assessment payload from validated or unavailable SLM output."""
        tier_int = -2 if slm_output.get("assessment_unavailable") else self._parse_tier(slm_output.get("stress_level", ""))
        is_unavailable = bool(slm_output.get("assessment_unavailable") or tier_int == -2)
        is_insufficient = (not is_unavailable) and (tier_int == -1)
        conf_val = slm_output.get("confidence_score")
        conf_out = None if (is_unavailable or conf_val is None) else float(conf_val)
        return {
            "timestamp": time.time(),
            "tier": tier_int,
            "stress_level": slm_output.get("stress_level", "assessment unavailable"),
            "confidence_score": conf_out,
            "primary_drivers": slm_output.get("primary_drivers", []),
            "explainable_reasoning": slm_output.get("explainable_reasoning", ""),
            "ambiguity_note": slm_output.get("ambiguity_note"),
            "insufficient_signal": is_insufficient,
            "assessment_unavailable": is_unavailable,
            "unavailable_reason": reason_override or slm_output.get("unavailable_reason"),
            "trigger_decision": bool(should_fire),
            "intervention_category": category,
            "meta": meta,
        }

    async def step_cycle(self) -> Optional[Dict[str, Any]]:
        """Executes a single observation & reasoning cycle."""
        # Aggregate features from rolling window
        agg = self.fusion_engine.aggregate_features()

        # Update fallback shared_state/latest_features.json for file inspection/dev tools
        combined_export = {
            "timestamp": time.time(),
            "face": {
                "face_detected": agg["face_detected"],
                "au04_brow_furrow": agg["au04_brow_furrow"],
                "au07_lid_tightener": agg["au07_lid_tightener"],
                "au15_lip_depressor": agg["au15_lip_depressor"],
                "au20_lip_stretcher": agg["au20_lip_stretcher"],
                "ear": agg["ear"],
                "confidence": agg["face_confidence"]
            },
            "audio": {
                "voice_detected": agg["speech_detected"],
                "pitch_delta": agg["f0_delta_hz"],
                "pitch_variance": agg["f0_std_hz"],
                "jitter": agg["jitter_local_pct"],
                "shimmer": agg["shimmer_local_pct"],
                "steadiness": agg["voice_steadiness"],
                "speech_pace_relative": agg["speech_pace_relative"],
                "pause_ratio": agg["pause_ratio"],
                "vocal_tension": agg["vocal_tension_index"]
            }
        }
        write_features_atomically(combined_export)

        # Insufficient Signal Check: If neither face nor audio is detected, stay honest
        if not agg["face_detected"] and not agg["speech_detected"]:
            # Do not waste compute or hallucinate stress when no user signals exist
            honest_slm = {
                "stress_level": "insufficient signal",
                "primary_drivers": ["No active signals detected"],
                "explainable_reasoning": "No facial or vocal signals detected in the current observation window.",
                "confidence_score": 0.0,
                "ambiguity_note": "Camera unlit/obscured and microphone silent."
            }
            _, _, meta = self.trigger_manager.evaluate(honest_slm)
            db.log_assessment(honest_slm, intervention_fired=False, meta={"reason": "no_signals"})
            assessment_pkg = self._build_assessment_pkg(honest_slm, False, "none", {"reason": "no_signals"})
            self._latest_assessment = assessment_pkg
            if self.on_assessment:
                try:
                    res = self.on_assessment(assessment_pkg)
                    if asyncio.iscoroutine(res):
                        await res
                except Exception as e:
                    print(f"[WELLNESS] Error dispatching assessment: {e}")
            return None

        # Voice Turn Deferral: If conversational voice turn is active or recently active (< 5s),
        # defer SLM reasoning to prevent GPU contention and avoid evicting conversational prompt KV cache.
        if self.concurrency_mitigation_enabled and (self._voice_active or (time.time() - self._last_voice_turn_time < 5.0)):
            return None

        # Format prompt
        prompt = self.fusion_engine.format_prompt(agg)

        # Reason via local SLM with honest failure & schema validation (never collapse invalid/offline to Calm Tier 0)
        try:
            slm_output = await self._call_slm_reasoning(prompt)
            if not isinstance(slm_output, dict) or slm_output.get("assessment_unavailable"):
                self._consecutive_slm_errors += 1
                if not isinstance(slm_output, dict):
                    slm_output = build_unavailable_slm_output("invalid_payload_type", f"got {type(slm_output).__name__}")
            else:
                ok, validated, err_reason = validate_slm_output(slm_output)
                if not ok or validated is None:
                    self._consecutive_slm_errors += 1
                    reason_code = (err_reason or "invalid_schema").split(":", 1)[0]
                    slm_output = build_unavailable_slm_output(reason_code, err_reason or "")
                else:
                    slm_output = validated
                    self._consecutive_slm_errors = 0
        except Exception as e:
            self._consecutive_slm_errors += 1
            backoff_msg = f"backing off (consecutive failures: {self._consecutive_slm_errors})"
            print(f"[WELLNESS] Local SLM reasoning unavailable ({e}) — {backoff_msg}")
            slm_output = build_unavailable_slm_output("engine_unavailable", str(e))

        # Evaluate against TriggerManager (HOLD state if assessment_unavailable; never count as calm or emit suggestion)
        should_fire, category, meta = self.trigger_manager.evaluate(slm_output)

        if slm_output.get("assessment_unavailable"):
            reason = str(slm_output.get("unavailable_reason") or "assessment_unavailable")
            meta["assessment_unavailable"] = True
            meta["unavailable_reason"] = reason
            assessment_pkg = self._build_assessment_pkg(slm_output, False, "none", meta, reason_override=reason)
            self._latest_assessment = assessment_pkg
            db.log_assessment(
                slm_output=slm_output,
                intervention_fired=False,
                intervention_pkg=None,
                meta=meta,
            )
            if self.on_assessment:
                try:
                    res = self.on_assessment(assessment_pkg)
                    if asyncio.iscoroutine(res):
                        await res
                except Exception as e:
                    print(f"[WELLNESS] Error dispatching assessment: {e}")
            return None

        assessment_pkg = self._build_assessment_pkg(slm_output, should_fire, category, meta)
        self._latest_assessment = assessment_pkg
        if self.on_assessment:
            try:
                res = self.on_assessment(assessment_pkg)
                if asyncio.iscoroutine(res):
                    await res
            except Exception as e:
                print(f"[WELLNESS] Error dispatching assessment: {e}")

        intervention_pkg = None
        if should_fire:
            intervention_pkg = self.intervention_generator.generate(category, slm_output)
            print(f"[WELLNESS] *** INTERVENTION TRIGGERED *** Category: {category}, Title: {intervention_pkg['title']}")
            if self.on_intervention:
                try:
                    res = self.on_intervention(intervention_pkg)
                    if asyncio.iscoroutine(res):
                        await res
                except Exception as e:
                    print(f"[WELLNESS] Error dispatching intervention: {e}")

        # Record to local SQLite store
        db.log_assessment(
            slm_output=slm_output,
            intervention_fired=should_fire,
            intervention_pkg=intervention_pkg,
            meta=meta
        )

        return intervention_pkg

    async def run_loop(self) -> None:
        """Main background loop polling observation windows."""
        print(f"[WELLNESS] Starting background monitoring loop (cycle={self.cycle_interval_sec}s)...")
        self._running = True
        try:
            while self._running:
                await asyncio.sleep(self.cycle_interval_sec)
                # Apply exponential backoff if SLM is persistently unreachable
                if self._consecutive_slm_errors >= 3:
                    await asyncio.sleep(20.0)

                await self.step_cycle()
        except asyncio.CancelledError:
            print("[WELLNESS] Background monitoring loop cancelled cleanly.")
        except Exception as e:
            print(f"[WELLNESS] Unexpected loop exception: {e}")

    def start(self) -> asyncio.Task:
        """Start the wellness monitoring background loop on the active event loop."""
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self.run_loop())
        return self._task

    def stop(self) -> None:
        """Stop the background loop."""
        self._running = False
        if self._task and not self._task.done():
            self._task.cancel()
