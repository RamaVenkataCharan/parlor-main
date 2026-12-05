"""Pilot Gate Verification Script for Parlor Study Mode Sessions.

Evaluates a recorded human pilot session (12-minute protocol under Study Mode)
to verify real end-to-end sensor & model health BEFORE recruiting external participants.

Checks & Default Pass Thresholds:
1. Protocol Completeness: >= 100 windows, all 4 steps ('rest', 'speech', 'stressor', 'recovery')
   covered, and 4 paired EMA responses submitted.
2. Face Detection Coverage: >= 90% of observation windows have face_detected == True.
3. Speech Detection Coverage: >= 12% overall AND >= 45% during Step 2 ('speech').
4. Non-Zero Vocal Fields: >= 85% of speech_detected windows carry non-zero pitch_hz AND
   non-zero vocal biomarkers (jitter_pct / shimmer_pct / steadiness / speech_pace);
   >= 12% non-zero vocal coverage overall.
5. Model Tier & Assessment Variance: >= 2 distinct model_tier values (or >= 2 distinct
   confidence levels when triggers vary) AND insufficient_signal rate <= 15%.
6. Duplicate Row Guard: <= 25% consecutive rows with identical biometric + tier tuples.

Exits with status 0 on PASS, or status 1 (FAIL LOUDLY) if any metric is out of range
or if study data does not exist yet (REQUIRES HUMAN).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_STUDY_DIR = ROOT / "study_data"

REQUIRED_STEPS = ("rest", "speech", "stressor", "recovery")

THRESHOLDS = {
    "min_windows": 100,
    "min_ema_responses": 4,
    "min_face_detected_frac": 0.90,
    "min_speech_detected_overall_frac": 0.12,
    "min_speech_step_detected_frac": 0.45,
    "min_nonzero_vocal_in_speech_frac": 0.85,
    "min_nonzero_vocal_overall_frac": 0.12,
    "min_distinct_tiers": 2,
    "max_insufficient_signal_frac": 0.15,
    "max_duplicate_row_frac": 0.25,
}


def _row_signature(w: Dict[str, Any]) -> Tuple[Any, ...]:
    """Canonical sensor+model tuple used to detect stale consecutive duplicate rows."""
    return (
        w.get("step", ""),
        bool(w.get("face_detected", False)),
        bool(w.get("speech_detected", False)),
        round(float(w.get("au04", 0.0) or 0.0), 4),
        round(float(w.get("au07", 0.0) or 0.0), 4),
        round(float(w.get("au15", 0.0) or 0.0), 4),
        round(float(w.get("au20", 0.0) or 0.0), 4),
        round(float(w.get("pose_yaw", 0.0) or 0.0), 2),
        round(float(w.get("pose_pitch", 0.0) or 0.0), 2),
        round(float(w.get("pose_roll", 0.0) or 0.0), 2),
        round(float(w.get("pitch_hz", 0.0) or 0.0), 2),
        round(float(w.get("jitter_pct", 0.0) or 0.0), 4),
        round(float(w.get("shimmer_pct", 0.0) or 0.0), 4),
        round(float(w.get("steadiness", 0.0) or 0.0), 3),
        round(float(w.get("speech_pace", 0.0) or 0.0), 2),
        w.get("model_tier"),
        round(float(w.get("confidence", 0.0) or 0.0), 3),
        bool(w.get("trigger_decision", False)),
    )


def _has_nonzero_vocal(w: Dict[str, Any]) -> bool:
    """Checks that pitch and acoustic stability/pace fields are genuinely populated."""
    pitch = float(w.get("pitch_hz", 0.0) or 0.0)
    jitter = float(w.get("jitter_pct", 0.0) or 0.0)
    shimmer = float(w.get("shimmer_pct", 0.0) or 0.0)
    steady = float(w.get("steadiness", 0.0) or 0.0)
    pace = float(w.get("speech_pace", 0.0) or 0.0)
    nonzero_count = sum(1 for v in (jitter, shimmer, steady, pace) if v > 0.0)
    return pitch > 0.0 and nonzero_count >= 2


def evaluate_pilot_gate(
    study_dir: Path = DEFAULT_STUDY_DIR,
    participant_code: Optional[str] = None,
    min_windows: int = THRESHOLDS["min_windows"],
    min_distinct_tiers: int = THRESHOLDS["min_distinct_tiers"],
) -> Tuple[bool, Dict[str, Any], List[str]]:
    """Evaluates JSONL logs in study_dir against strict pilot gate thresholds."""
    win_file = study_dir / "observation_windows.jsonl"
    ema_file = study_dir / "ema_responses.jsonl"

    if not win_file.exists():
        return False, {}, [f"REQUIRES HUMAN: Missing {win_file} (no pilot session recorded yet)."]

    all_windows: List[Dict[str, Any]] = []
    with open(win_file, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                try:
                    all_windows.append(json.loads(line))
                except Exception:
                    pass

    if not all_windows:
        return False, {}, [f"REQUIRES HUMAN: {win_file} contains 0 valid records."]

    target_code = (
        participant_code.strip().upper()
        if participant_code
        else str(all_windows[-1].get("participant_code", "")).upper()
    )
    windows = [w for w in all_windows if str(w.get("participant_code", "")).upper() == target_code]
    if not windows:
        return False, {}, [f"No observation windows found for participant '{target_code}'."]

    emas: List[Dict[str, Any]] = []
    if ema_file.exists():
        with open(ema_file, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    try:
                        rec = json.loads(line)
                        if str(rec.get("participant_code", "")).upper() == target_code:
                            emas.append(rec)
                    except Exception:
                        pass

    n = len(windows)
    windows_per_step = dict(Counter(str(w.get("step", "")).lower() for w in windows))
    steps_seen = sorted(windows_per_step.keys())
    speech_step_wins = [w for w in windows if str(w.get("step", "")).lower() == "speech"]

    face_count = sum(1 for w in windows if bool(w.get("face_detected", False)))
    speech_wins = [w for w in windows if bool(w.get("speech_detected", False))]
    speech_count = len(speech_wins)
    speech_step_detected = sum(1 for w in speech_step_wins if bool(w.get("speech_detected", False)))

    nonzero_vocal_overall = sum(1 for w in windows if _has_nonzero_vocal(w))
    nonzero_vocal_in_speech = sum(1 for w in speech_wins if _has_nonzero_vocal(w))

    insufficient_count = sum(1 for w in windows if bool(w.get("insufficient_signal", False)))
    tiers = [w.get("model_tier") for w in windows if w.get("model_tier") is not None]
    distinct_tiers = sorted({t for t in tiers if isinstance(t, (int, float)) and t >= 0})
    tier_counts = dict(Counter(tiers))
    confs = sorted({round(float(w.get("confidence", 0.0) or 0.0), 3) for w in windows})
    trigger_count = sum(1 for w in windows if bool(w.get("trigger_decision", False)))

    # Consecutive duplicate detection
    dup_count = 0
    for i in range(1, n):
        if _row_signature(windows[i]) == _row_signature(windows[i - 1]):
            dup_count += 1

    face_frac = face_count / n
    speech_frac = speech_count / n
    speech_step_frac = (speech_step_detected / len(speech_step_wins)) if speech_step_wins else 0.0
    vocal_overall_frac = nonzero_vocal_overall / n
    vocal_in_speech_frac = (nonzero_vocal_in_speech / speech_count) if speech_count > 0 else 0.0
    insufficient_frac = insufficient_count / n
    dup_frac = (dup_count / (n - 1)) if n > 1 else 0.0

    summary = {
        "participant_code": target_code,
        "total_windows": n,
        "windows_per_step": windows_per_step,
        "ema_count": len(emas),
        "steps_seen": steps_seen,
        "face_detected_frac": round(face_frac, 4),
        "speech_detected_frac": round(speech_frac, 4),
        "speech_step_detected_frac": round(speech_step_frac, 4),
        "nonzero_vocal_overall_frac": round(vocal_overall_frac, 4),
        "nonzero_vocal_in_speech_frac": round(vocal_in_speech_frac, 4),
        "distinct_tiers": distinct_tiers,
        "tier_counts": tier_counts,
        "distinct_confidences": confs,
        "trigger_true_count": trigger_count,
        "insufficient_signal_frac": round(insufficient_frac, 4),
        "duplicate_consecutive_rows": dup_count,
        "duplicate_consecutive_frac": round(dup_frac, 4),
    }

    failures: List[str] = []
    if n < min_windows:
        failures.append(f"total_windows={n} < {min_windows}")
    missing_steps = [s for s in REQUIRED_STEPS if s not in steps_seen]
    if missing_steps:
        failures.append(f"missing protocol steps: {missing_steps}")
    if len(emas) < THRESHOLDS["min_ema_responses"]:
        failures.append(f"ema_count={len(emas)} < {THRESHOLDS['min_ema_responses']}")
    if face_frac < THRESHOLDS["min_face_detected_frac"]:
        failures.append(f"face_detected_frac={face_frac:.3f} < {THRESHOLDS['min_face_detected_frac']:.2f}")
    if speech_frac < THRESHOLDS["min_speech_detected_overall_frac"]:
        failures.append(f"speech_detected_frac={speech_frac:.3f} < {THRESHOLDS['min_speech_detected_overall_frac']:.2f}")
    if speech_step_frac < THRESHOLDS["min_speech_step_detected_frac"]:
        failures.append(f"speech_step_detected_frac={speech_step_frac:.3f} < {THRESHOLDS['min_speech_step_detected_frac']:.2f}")
    if vocal_in_speech_frac < THRESHOLDS["min_nonzero_vocal_in_speech_frac"]:
        failures.append(f"nonzero_vocal_in_speech_frac={vocal_in_speech_frac:.3f} < {THRESHOLDS['min_nonzero_vocal_in_speech_frac']:.2f}")
    if vocal_overall_frac < THRESHOLDS["min_nonzero_vocal_overall_frac"]:
        failures.append(f"nonzero_vocal_overall_frac={vocal_overall_frac:.3f} < {THRESHOLDS['min_nonzero_vocal_overall_frac']:.2f}")
    if len(distinct_tiers) < min_distinct_tiers:
        failures.append(f"distinct_tiers={distinct_tiers} (count={len(distinct_tiers)} < {min_distinct_tiers})")
    if insufficient_frac > THRESHOLDS["max_insufficient_signal_frac"]:
        failures.append(f"insufficient_signal_frac={insufficient_frac:.3f} > {THRESHOLDS['max_insufficient_signal_frac']:.2f}")
    if dup_frac > THRESHOLDS["max_duplicate_row_frac"]:
        failures.append(f"duplicate_consecutive_frac={dup_frac:.3f} > {THRESHOLDS['max_duplicate_row_frac']:.2f}")

    return len(failures) == 0, summary, failures


def main() -> int:
    parser = argparse.ArgumentParser(description="Parlor Pilot Session JSONL Quality Gate")
    parser.add_argument("--study-dir", default=str(DEFAULT_STUDY_DIR), help="Directory containing JSONL study logs")
    parser.add_argument("--participant", default=None, help="Participant code to check (defaults to most recent)")
    parser.add_argument("--min-windows", type=int, default=THRESHOLDS["min_windows"], help="Minimum required windows")
    parser.add_argument("--min-distinct-tiers", type=int, default=THRESHOLDS["min_distinct_tiers"], help="Minimum distinct valid tiers")
    args = parser.parse_args()

    passed, summary, failures = evaluate_pilot_gate(
        study_dir=Path(args.study_dir),
        participant_code=args.participant,
        min_windows=args.min_windows,
        min_distinct_tiers=args.min_distinct_tiers,
    )

    print("=" * 75)
    print(" PARLOR STUDY MODE PILOT GATE SUMMARY")
    print("=" * 75)
    if summary:
        for k, v in summary.items():
            print(f"  {k:<32}: {v}")
    print("-" * 75)

    if passed:
        print("[PILOT GATE PASSED] All telemetry, model tier, and uniqueness thresholds satisfied.")
        return 0

    print("[PILOT GATE FAILED]")
    for reason in failures:
        print(f"  - FAIL: {reason}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
