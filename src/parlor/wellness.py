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


_UNMEASURED_CLAIM_PATTERNS: Tuple[Tuple[str, re.Pattern], ...] = (
    (
        "unmeasured_claim:sympathetic_nervous_system",
        re.compile(
            r"\bsympathetic(?:\s+nervous)?\s+system(?:\s+(?:activation|arousal|response|activity|tone))?"
            r"|\bsympathetic\s+(?:activation|arousal|response|tone)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "unmeasured_claim:parasympathetic_nervous_system",
        re.compile(
            r"\bparasympathetic(?:\s+(?:nervous\s+system|activation|withdrawal|response|tone))?\b",
            re.IGNORECASE,
        ),
    ),
    (
        "unmeasured_claim:autonomic_nervous_system",
        re.compile(
            r"\bautonomic(?:\s+nervous\s+system)?(?:\s+(?:activation|arousal|response|dysregulation|activity|tone))?"
            r"|\bautonomic\s+arousal\b",
            re.IGNORECASE,
        ),
    ),
    (
        "unmeasured_claim:vagal_or_hpa_or_fight_flight",
        re.compile(r"\bvagal(?:\s+tone|\s+activity)?\b|\bhpa\s+axis\b|\bfight[- ]or[- ]flight(?:\s+response)?\b", re.IGNORECASE),
    ),
    (
        "unmeasured_claim:stress_hormones",
        re.compile(r"\b(?:cortisol|adrenaline|epinephrine|norepinephrine|dopamine|serotonin|oxytocin)\b", re.IGNORECASE),
    ),
    (
        "unmeasured_claim:cardiovascular",
        re.compile(
            r"\b(?:heart\s+rate\s+variability|\bhrv\b|heart\s+rate|pulse\s+rate|blood\s+pressure|tachycardia|cardiac\s+(?:output|rate)|\bbpm\b)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "unmeasured_claim:electrodermal",
        re.compile(
            r"\b(?:skin\s+conductance|galvanic\s+skin|\bgsr\b|\beda\b|electrodermal(?:\s+activity)?|perspiration|sweat\s+glands?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "unmeasured_claim:pupillometry",
        re.compile(r"\bpupil(?:lary)?\s+(?:dilation|constriction|size|response)\b", re.IGNORECASE),
    ),
    (
        "unmeasured_claim:respiratory_rate",
        re.compile(r"\b(?:respiratory\s+rate|breathing\s+rate|hyperventilat(?:ion|ing))\b", re.IGNORECASE),
    ),
    (
        "unmeasured_claim:jaw_tension_unmeasured",
        re.compile(r"\b(?:jaw\s+(?:tension|clench(?:ing|ed)?|tightness|bracing)|clenched\s+jaw|masseter|\btmj\b)\b", re.IGNORECASE),
    ),
    (
        "unmeasured_claim:clinical_diagnosis",
        re.compile(r"\b(?:major\s+depressive|depression|anxiety\s+disorder|panic\s+attack|hypertension|ptsd)\b", re.IGNORECASE),
    ),
)

_FACIAL_CLAIM_RE = re.compile(
    r"\b(?:au0?4|au0?7|au15|au20|brow\s+furrow|lid\s+tightener|squint(?:ing)?|"
    r"lip\s+depressor|lip\s+stretch(?:er)?|eye\s+aspect\s+ratio|\bear\b|head\s+(?:pitch|yaw|roll))\b",
    re.IGNORECASE,
)
_VOCAL_CLAIM_RE = re.compile(
    r"\b(?:f0\s*(?:mean|delta|sd|std|variability|baseline)?|pitch\s+(?:mean|delta|shift|variability|sd|std|baseline)|"
    r"jitter|shimmer|voice\s+steadiness|steadiness|speech\s+pace|bursts/s|vocal\s+tension|rms\s+energy)\b",
    re.IGNORECASE,
)
_ABSENCE_QUALIFIER_RE = re.compile(
    r"\b(?:not\s+detected|no\s+(?:fac(?:e|ial)|speech|vocal|audio)|absent|unavailable|missing|silent|silence|poor\s+lighting)\b",
    re.IGNORECASE,
)

# Metric regexes ordered longest/most specific first so compound labels bind cleanly before shorter aliases.
_GROUNDING_METRIC_SPECS: Tuple[Tuple[str, re.Pattern, float, float], ...] = (
    ("au04", re.compile(r"\bau0?4(?:\s+brow\s+furrow)?\b|\bbrow\s+furrow\b", re.I), 0.06, 0.10),
    ("au07", re.compile(r"\bau0?7(?:\s+lid\s+tightener)?\b|\blid\s+tightener\b|\beye\s+squint(?:ing)?\b", re.I), 0.06, 0.10),
    ("au15", re.compile(r"\bau15(?:\s+lip\s+(?:corner\s+)?depressor)?\b|\blip\s+(?:corner\s+)?depress(?:or|ion)\b", re.I), 0.06, 0.10),
    ("au20", re.compile(r"\bau20(?:\s+(?:horizontal\s+)?lip\s+stretch(?:er)?)?\b|\b(?:horizontal\s+)?lip\s+stretch(?:er)?\b", re.I), 0.06, 0.10),
    ("ear", re.compile(r"\beye\s+aspect\s+ratio(?:\s*\(\s*ear\s*\))?\b|\bear\b", re.I), 0.05, 0.12),
    ("head_pitch", re.compile(r"\bhead\s+pitch\b", re.I), 2.0, 0.10),
    ("head_yaw", re.compile(r"\b(?:head\s+)?yaw\b", re.I), 2.0, 0.10),
    ("head_roll", re.compile(r"\b(?:head\s+)?roll\b", re.I), 2.0, 0.10),
    ("rms_energy", re.compile(r"\brms\s+energy\b", re.I), 0.02, 0.15),
    ("f0_delta_hz", re.compile(r"\b(?:baseline\s+)?pitch\s+(?:shift\s+)?delta\b|\bpitch\s+shift\b|\bf0\s+delta\b|\bpitch\s+change\b", re.I), 3.0, 0.08),
    ("f0_std_hz", re.compile(r"\bpitch\s+variability\b|\b(?:within[- ]window\s+)?f0\s+(?:sd|std|variability)\b", re.I), 2.5, 0.10),
    ("f0_baseline_hz", re.compile(r"\bbaseline\s+(?:pitch|f0)\b|\b(?:pitch|f0)\s+baseline\b", re.I), 3.0, 0.05),
    ("f0_mean_hz", re.compile(r"\bpitch\s+mean(?:\s*\(\s*f0\s*\))?\b|\bf0\s+mean\b|\bf0_mean_hz\b", re.I), 3.0, 0.05),
    ("jitter_local_pct", re.compile(r"\b(?:local\s+)?jitter\b|\bjitter_local(?:_pct)?\b", re.I), 0.20, 0.10),
    ("shimmer_local_pct", re.compile(r"\b(?:local\s+)?shimmer\b|\bshimmer_local(?:_pct)?\b", re.I), 0.25, 0.10),
    ("voice_steadiness", re.compile(r"\bvoice\s+steadiness(?:\s+index)?\b|\bsteadiness(?:\s+index)?\b", re.I), 0.06, 0.10),
    ("speech_pace_relative", re.compile(r"\bspeech\s+pace\b|\bspeech_pace_relative\b", re.I), 0.30, 0.10),
    ("pause_ratio", re.compile(r"\bpause\s+ratio\b", re.I), 0.08, 0.12),
    ("vocal_tension_index", re.compile(r"\bvocal\s+tension(?:\s+index)?\b", re.I), 0.06, 0.10),
)

_NUMBER_RE = re.compile(r"([+-]?\d+(?:\.\d+)?)")
_THRESHOLD_PREFIX_RE = re.compile(
    r"(?:[<>]=?|\b(?:normal|threshold|thresh|vs\.?|above|below|exceed(?:s|ed|ing)?|greater\s+than|less\s+than|between|range|expected|baseline)\s*(?:\(|of|is|was|:)?\s*)$",
    re.I,
)
_DANGLING_TAIL_RE = re.compile(
    r"(?:,?\s*\b(?:and|or|with|as\s+well\s+as|reflect(?:s|ed|ing)?|indicat(?:es?|ed|ing)|suggest(?:s|ed|ing)|"
    r"signal(?:s|ed|ing)?|show(?:s|n|ing)?|caus(?:es?|ed|ing)|point(?:s|ed|ing)?\s+to|due\s+to|driven\s+by|"
    r"associated\s+with|characterized\s+by|for|of|by|to|in|from|is|are|the|a|an))+\s*$",
    re.I,
)


def _extract_grounding_metrics(agg_features: Optional[Dict[str, Any]]) -> Dict[str, float]:
    """Extract canonical numeric metric values from aggregated (or test fixture) feature dicts."""
    if not isinstance(agg_features, dict):
        return {}
    out: Dict[str, float] = {}

    def _first_num(*keys: str) -> Optional[float]:
        for k in keys:
            v = agg_features.get(k)
            if v is not None and not isinstance(v, bool) and isinstance(v, (int, float)) and math.isfinite(float(v)):
                return float(v)
        return None

    mapping = {
        "au04": ("au04_brow_furrow", "au04"),
        "au07": ("au07_lid_tightener", "au07"),
        "au15": ("au15_lip_depressor", "au15"),
        "au20": ("au20_lip_stretcher", "au20"),
        "ear": ("ear",),
        "head_pitch": ("head_pitch", "pose_pitch"),
        "head_yaw": ("head_yaw", "pose_yaw"),
        "head_roll": ("head_roll", "pose_roll"),
        "rms_energy": ("rms_energy",),
        "f0_mean_hz": ("f0_mean_hz",),
        "f0_baseline_hz": ("f0_baseline_hz",),
        "f0_delta_hz": ("f0_delta_hz", "pitch_delta_hz"),
        "f0_std_hz": ("f0_std_hz",),
        "jitter_local_pct": ("jitter_local_pct", "jitter_local", "jitter_pct"),
        "shimmer_local_pct": ("shimmer_local_pct", "shimmer_local", "shimmer_pct"),
        "voice_steadiness": ("voice_steadiness", "steadiness"),
        "speech_pace_relative": ("speech_pace_relative", "speech_pace"),
        "pause_ratio": ("pause_ratio",),
        "vocal_tension_index": ("vocal_tension_index",),
    }
    for canonical, keys in mapping.items():
        val = _first_num(*keys)
        if val is not None:
            out[canonical] = val

    if "f0_delta_hz" not in out and "f0_mean_hz" in out and "f0_baseline_hz" in out:
        if agg_features.get("speech_detected", True):
            out["f0_delta_hz"] = round(out["f0_mean_hz"] - out["f0_baseline_hz"], 1)
    if "voice_steadiness" not in out and agg_features.get("speech_detected") and ("jitter_local_pct" in out or "shimmer_local_pct" in out):
        j = out.get("jitter_local_pct", 0.0)
        s = out.get("shimmer_local_pct", 0.0)
        out["voice_steadiness"] = round(max(0.0, min(1.0, 1.0 - ((j * 4.0 + s * 3.0) / 100.0))), 3)
    return out


def _sanitize_grounding_text(
    text: str,
    agg_features: Optional[Dict[str, Any]],
    metrics: Dict[str, float],
) -> Tuple[str, List[str]]:
    """Verify physiological/modality/numeric claims in a reasoning string; strip ungrounded clauses or sentences."""
    if not text or not text.strip():
        return text, []

    flags: List[str] = []
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"\'\(\[])", text.strip())
    kept_sentences: List[str] = []

    face_absent = isinstance(agg_features, dict) and ("face_detected" in agg_features) and (not bool(agg_features.get("face_detected")))
    speech_absent = isinstance(agg_features, dict) and ("speech_detected" in agg_features) and (not bool(agg_features.get("speech_detected")))

    for raw_sent in sentences:
        sent = raw_sent.strip()
        if not sent:
            continue
        drop_sentence = False

        # 1. Strip unmeasured physiological / anatomical / diagnostic phrases
        for label, pat in _UNMEASURED_CLAIM_PATTERNS:
            matches = list(pat.finditer(sent))
            if matches:
                for m in matches:
                    flags.append(f"{label} ({m.group(0)})")
                strip_re = re.compile(
                    r"(?:,\s*(?:suggesting|indicating|reflecting|causing|pointing\s+to|potentially|with|and|or)\s+|"
                    r"\s+(?:and|or|with|suggesting|indicating|reflecting|causing)\s+)?"
                    r"(?:potential(?:ly)?\s+|possible\s+|likely\s+|heightened\s+|elevated\s+|increased\s+|acute\s+|chronic\s+)*"
                    r"(?:" + pat.pattern + r")",
                    re.IGNORECASE,
                )
                sent = strip_re.sub("", sent)

        sent = re.sub(r"\(\s*(?:e\.?g\.?,?\s*)?\)", "", sent)
        sent = re.sub(r"\s{2,}", " ", sent).strip()
        sent = re.sub(r"\s+([.,;!?])", r"\1", sent)
        sent = re.sub(r",\s*\.", ".", sent)
        sent = re.sub(r"^(?:and|or|with|by|of|is|are)\s+", "", sent, flags=re.IGNORECASE).strip()

        # Trim trailing dangling verbs/conjunctions left by stripping an unmeasured predicate phrase
        end_punct = "." if not sent or sent[-1] not in ".!?" else sent[-1]
        core = sent.rstrip(".!? ").strip()
        cleaned_core = _DANGLING_TAIL_RE.sub("", core).rstrip(",;: ").strip()
        if len(cleaned_core) < 12 or not re.search(r"[a-zA-Z]{2,}", cleaned_core):
            drop_sentence = True
        else:
            sent = cleaned_core + end_punct

        # 2. Check missing-modality hallucinations
        if not drop_sentence and face_absent and _FACIAL_CLAIM_RE.search(sent) and not _ABSENCE_QUALIFIER_RE.search(sent):
            flags.append(f"missing_modality_facial: {sent}")
            drop_sentence = True
        if not drop_sentence and speech_absent and _VOCAL_CLAIM_RE.search(sent) and not _ABSENCE_QUALIFIER_RE.search(sent):
            flags.append(f"missing_modality_vocal: {sent}")
            drop_sentence = True

        # 3. Check paired numeric biomarker claims against actual input values
        if not drop_sentence and metrics:
            # Find all metric label spans in this sentence so slice bounds don't bleed across metrics
            spans: List[Tuple[int, int, str, float, float]] = []
            occupied: List[Tuple[int, int]] = []
            for key, pat, abs_tol, rel_tol in _GROUNDING_METRIC_SPECS:
                if key not in metrics:
                    continue
                for m in pat.finditer(sent):
                    s0, s1 = m.start(), m.end()
                    if any(not (s1 <= a0 or s0 >= a1) for a0, a1 in occupied):
                        continue
                    occupied.append((s0, s1))
                    spans.append((s0, s1, key, abs_tol, rel_tol))
            spans.sort(key=lambda item: item[0])

            for idx, (_s0, s1, key, abs_tol, rel_tol) in enumerate(spans):
                actual = metrics[key]
                next_metric_start = spans[idx + 1][0] if idx + 1 < len(spans) else len(sent)
                tail_end = min(len(sent), s1 + 48, next_metric_start)
                tail = sent[s1:tail_end]
                for num_m in _NUMBER_RE.finditer(tail):
                    n0, n1 = num_m.start(), num_m.end()
                    prefix = tail[:n0]
                    suffix = tail[n1:]
                    if _THRESHOLD_PREFIX_RE.search(prefix):
                        continue
                    if re.match(r"^\s*[-–]\s*\d", suffix) or re.match(r"^\s*khz\b", suffix, re.IGNORECASE):
                        continue
                    # Do not grab a sample count / tier number in unrelated parenthetical text
                    if re.search(r"\b(?:samples?|tier|cycles?|seconds?|sec|mins?|minutes?)\b", suffix[:18], re.IGNORECASE):
                        continue
                    claimed = float(num_m.group(1))
                    tol = max(abs_tol, rel_tol * abs(actual))
                    if abs(claimed - actual) > tol:
                        flags.append(f"numeric_mismatch:{key} claimed={claimed} measured={actual}")
                        drop_sentence = True
                    break
                if drop_sentence:
                    break

        if not drop_sentence:
            kept_sentences.append(sent)

    return " ".join(kept_sentences).strip(), flags


def validate_explanation_grounding(
    slm_output: Dict[str, Any],
    agg_features: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Check SLM explanation & ambiguity notes against measured input features, stripping ungrounded claims while keeping primary_drivers."""
    validated = dict(slm_output)
    metrics = _extract_grounding_metrics(agg_features)
    prior_flags = [
        str(item) for item in (validated.get("ungrounded_claims") or []) if isinstance(item, str) and item.strip()
    ]
    all_flags: List[str] = list(prior_flags)

    raw_reasoning = str(validated.get("explainable_reasoning") or "").strip()
    cleaned_reasoning, r_flags = _sanitize_grounding_text(raw_reasoning, agg_features, metrics)
    all_flags.extend(r_flags)

    if not cleaned_reasoning:
        drivers = [d for d in (validated.get("primary_drivers") or []) if isinstance(d, str) and d.strip()]
        if drivers:
            cleaned_reasoning = f"Grounded measured drivers: {'; '.join(drivers)}."
        else:
            cleaned_reasoning = "Assessment grounded only in measured facial and vocal telemetry."

    validated["explainable_reasoning"] = cleaned_reasoning

    raw_amb = validated.get("ambiguity_note")
    if isinstance(raw_amb, str) and raw_amb.strip():
        cleaned_amb, a_flags = _sanitize_grounding_text(raw_amb, agg_features, metrics)
        all_flags.extend(a_flags)
        validated["ambiguity_note"] = cleaned_amb if cleaned_amb else None

    # Deduplicate flags while preserving insertion order
    seen = set()
    unique_flags: List[str] = []
    for f in all_flags:
        if f not in seen:
            seen.add(f)
            unique_flags.append(f)

    validated["ungrounded_claims"] = unique_flags
    validated["grounding_valid"] = len(unique_flags) == 0
    return validated


def validate_slm_output(
    parsed: Any,
    agg_features: Optional[Dict[str, Any]] = None,
) -> Tuple[bool, Optional[Dict[str, Any]], Optional[str]]:
    """Validate SLM JSON keys, field types, allowed tier labels, confidence bounds, and explanation grounding."""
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
    validated = validate_explanation_grounding(validated, agg_features=agg_features)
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

    async def _call_slm_reasoning(
        self,
        prompt: str,
        agg_features: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Calls local llama-server via non-blocking executor with strict JSON, schema, and grounding validation."""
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

        ok, validated, err_reason = validate_slm_output(parsed, agg_features=agg_features)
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
            "grounding_valid": bool(slm_output.get("grounding_valid", True)),
            "ungrounded_claims": list(slm_output.get("ungrounded_claims") or []),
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
            slm_output = await self._call_slm_reasoning(prompt, agg_features=agg)
            if not isinstance(slm_output, dict) or slm_output.get("assessment_unavailable"):
                self._consecutive_slm_errors += 1
                if not isinstance(slm_output, dict):
                    slm_output = build_unavailable_slm_output("invalid_payload_type", f"got {type(slm_output).__name__}")
            else:
                ok, validated, err_reason = validate_slm_output(slm_output, agg_features=agg)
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
