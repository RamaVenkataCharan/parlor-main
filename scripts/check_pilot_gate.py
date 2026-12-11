"""Pilot Gate Verification Script for Parlor Study Mode Sessions.

Evaluates a recorded human pilot session (12-minute protocol under Study Mode)
to verify real end-to-end sensor & model health BEFORE recruiting external participants.

Checks & Default Pass Thresholds:
1. Protocol Completeness: >= 100 windows, all 4 steps ('rest', 'speech', 'stressor', 'recovery')
   covered, and >= 4 paired EMA responses submitted.
2. Face Detection Coverage: >= 95% of observation windows have face_detected == True.
3. Speech Detection Coverage: >= 12% overall AND >= 45% during Step 2 ('speech').
4. Usable Vocal Fields: >= 90% of speech_detected windows carry non-zero pitch_hz AND
   non-zero vocal biomarkers (jitter_pct / shimmer_pct / steadiness / speech_pace);
   >= 12% usable vocal coverage overall.
5. Eligible Assessed Signal Fields: Every eligible assessed signal row (active signal,
   neither insufficient_signal nor assessment_unavailable) must carry valid model_tier
   in {0, 1, 2}, finite confidence in [0.0, 1.0], and boolean trigger_decision.
   Observed distinct_tiers is reported without forcing a high tier to pass, while
   insufficient_signal, assessment_unavailable abstentions, missing assessments, and
   stale duplicate rows are reported separately.
6. Duplicate Row Guard: Strictly < 5% (< 0.05) consecutive rows with identical biometric
   + model tuples (an exact 5.0% duplicate rate fails).

Exits with status 0 on PASS, or status 1 (FAIL LOUDLY) if any metric is out of range
or if study data does not exist yet (REQUIRES HUMAN).
"""

from __future__ import annotations

import argparse
import json
import math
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
    "min_face_detected_frac": 0.95,
    "min_speech_detected_overall_frac": 0.12,
    "min_speech_step_detected_frac": 0.45,
    "min_nonzero_vocal_in_speech_frac": 0.90,
    "min_nonzero_vocal_overall_frac": 0.12,
    "min_distinct_tiers": 1,
    "max_insufficient_signal_frac": 0.15,
    "max_duplicate_row_frac_exclusive": 0.05,
}


def _row_signature(w: Dict[str, Any]) -> Tuple[Any, ...]:
    """Canonical sensor+model tuple used to detect stale consecutive duplicate rows."""
    raw_conf = w.get("confidence")
    conf_key = (
        round(float(raw_conf), 3)
        if isinstance(raw_conf, (int, float)) and not isinstance(raw_conf, bool) and math.isfinite(float(raw_conf))
        else None
    )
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
        conf_key,
        bool(w.get("assessment_unavailable", False)),
        w.get("trigger_decision"),
    )


def _is_valid_assessed_fields(w: Dict[str, Any]) -> bool:
    """Return True iff model_tier in {0,1,2}, finite confidence in [0,1], and trigger_decision is bool."""
    tier = w.get("model_tier")
    if isinstance(tier, bool) or not isinstance(tier, (int, float)) or int(tier) != float(tier):
        return False
    if int(tier) not in (0, 1, 2):
        return False

    conf = w.get("confidence")
    if isinstance(conf, bool) or not isinstance(conf, (int, float)):
        return False
    conf_f = float(conf)
    if not math.isfinite(conf_f) or conf_f < 0.0 or conf_f > 1.0:
        return False

    if not isinstance(w.get("trigger_decision"), bool):
        return False
    return True


def _has_nonzero_vocal(w: Dict[str, Any]) -> bool:
    """Checks that pitch and acoustic stability/pace fields are genuinely populated."""
    pitch = float(w.get("pitch_hz", 0.0) or 0.0)
    jitter = float(w.get("jitter_pct", 0.0) or 0.0)
    shimmer = float(w.get("shimmer_pct", 0.0) or 0.0)
    steady = float(w.get("steadiness", 0.0) or 0.0)
    pace = float(w.get("speech_pace", 0.0) or 0.0)
    nonzero_count = sum(1 for v in (jitter, shimmer, steady, pace) if v > 0.0)
    return pitch > 0.0 and nonzero_count >= 2


def _clean_sid(rec: Dict[str, Any]) -> str:
    """Return stripped non-boolean session_id string, or empty string if missing."""
    raw = rec.get("session_id")
    if raw is None or isinstance(raw, bool):
        return ""
    return str(raw).strip()


def evaluate_pilot_gate(
    study_dir: Path = DEFAULT_STUDY_DIR,
    participant_code: Optional[str] = None,
    session_id: Optional[str] = None,
    allow_legacy_missing_session: bool = False,
    min_windows: int = THRESHOLDS["min_windows"],
    min_distinct_tiers: int = THRESHOLDS["min_distinct_tiers"],
) -> Tuple[bool, Dict[str, Any], List[str]]:
    """Evaluates one (participant_code, session_id) pair in study_dir against strict pilot gate thresholds."""
    win_file = study_dir / "observation_windows.jsonl"
    ema_file = study_dir / "ema_responses.jsonl"
    sess_file = study_dir / "study_sessions.jsonl"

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

    if participant_code is not None:
        target_code = str(participant_code).strip().upper()
        if not target_code:
            return False, {"participant_code": None, "session_id": None}, ["Participant code cannot be empty."]
    else:
        win_codes = sorted({
            str(w.get("participant_code", "")).strip().upper()
            for w in all_windows
            if str(w.get("participant_code", "")).strip()
        })
        if not win_codes:
            return False, {"participant_code": None, "session_id": None}, ["No valid participant_code found in observation windows."]
        if len(win_codes) > 1:
            return (
                False,
                {"participant_code": None, "session_id": None, "available_participants": win_codes},
                [
                    f"Multiple participants found in observation windows: {', '.join(win_codes)}. "
                    "Re-run with --participant <CODE> to isolate one participant."
                ],
            )
        target_code = win_codes[0]

    participant_windows = [w for w in all_windows if str(w.get("participant_code", "")).strip().upper() == target_code]
    if not participant_windows:
        return False, {"participant_code": target_code, "session_id": None}, [
            f"No observation windows found for participant '{target_code}'."
        ]

    participant_emas: List[Dict[str, Any]] = []
    if ema_file.exists():
        with open(ema_file, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    try:
                        rec = json.loads(line)
                        if str(rec.get("participant_code", "")).strip().upper() == target_code:
                            participant_emas.append(rec)
                    except Exception:
                        pass

    win_named_sids = sorted({s for s in (_clean_sid(w) for w in participant_windows) if s})
    ema_named_sids = sorted({s for s in (_clean_sid(e) for e in participant_emas) if s})
    all_named_sids = sorted(set(win_named_sids) | set(ema_named_sids))
    missing_win_sid_count = sum(1 for w in participant_windows if not _clean_sid(w))
    missing_ema_sid_count = sum(1 for e in participant_emas if not _clean_sid(e))
    has_missing_ids = (missing_win_sid_count > 0) or (missing_ema_sid_count > 0)

    if session_id is not None:
        req_sid = str(session_id).strip()
        if not req_sid:
            return (
                False,
                {"participant_code": target_code, "session_id": None, "available_session_ids": all_named_sids},
                ["Requested --session-id cannot be empty."],
            )
        windows = [w for w in participant_windows if _clean_sid(w) == req_sid]
        emas = [e for e in participant_emas if _clean_sid(e) == req_sid]
        if not windows:
            avail_desc = ", ".join(all_named_sids) if all_named_sids else "none (records are missing session_id)"
            extra = " Matching surveys exist without observation windows." if req_sid in ema_named_sids else ""
            return (
                False,
                {
                    "participant_code": target_code,
                    "session_id": None,
                    "requested_session_id": req_sid,
                    "available_session_ids": all_named_sids,
                },
                [
                    f"Unknown or empty session_id '{req_sid}' for participant '{target_code}' "
                    f"(0 matching observation windows). Available session IDs: {avail_desc}.{extra}"
                ],
            )
        selected_sid = req_sid
        selection_mode = "explicit_session_id"
    else:
        if len(all_named_sids) > 1:
            win_counts = {sid: sum(1 for w in participant_windows if _clean_sid(w) == sid) for sid in all_named_sids}
            ema_counts = {sid: sum(1 for e in participant_emas if _clean_sid(e) == sid) for sid in all_named_sids}
            sid_details = "; ".join(
                f"{sid} (windows={win_counts[sid]}, surveys={ema_counts[sid]})" for sid in all_named_sids
            )
            return (
                False,
                {
                    "participant_code": target_code,
                    "session_id": None,
                    "available_session_ids": all_named_sids,
                    "missing_session_id_windows": missing_win_sid_count,
                    "missing_session_id_surveys": missing_ema_sid_count,
                },
                [
                    f"Multiple sessions exist for participant '{target_code}': [{sid_details}]. "
                    "Re-run with --session-id <SESSION_ID> to evaluate one session."
                ],
            )
        if len(all_named_sids) == 1 and has_missing_ids:
            only_sid = all_named_sids[0]
            return (
                False,
                {
                    "participant_code": target_code,
                    "session_id": None,
                    "available_session_ids": all_named_sids,
                    "missing_session_id_windows": missing_win_sid_count,
                    "missing_session_id_surveys": missing_ema_sid_count,
                },
                [
                    f"Ambiguous session records for participant '{target_code}': named session '{only_sid}' "
                    f"coexists with legacy records missing session_id "
                    f"(windows={missing_win_sid_count}, surveys={missing_ema_sid_count}). "
                    f"Re-run with --session-id {only_sid} to isolate '{only_sid}'."
                ],
            )
        if len(all_named_sids) == 0:
            summary_sids: List[str] = []
            if sess_file.exists():
                seen_s: set = set()
                with open(sess_file, "r", encoding="utf-8") as sf:
                    for line in sf:
                        if line.strip():
                            try:
                                srec = json.loads(line)
                                if str(srec.get("participant_code", "")).strip().upper() == target_code:
                                    s_val = _clean_sid(srec)
                                    if s_val:
                                        seen_s.add(s_val)
                            except Exception:
                                pass
                summary_sids = sorted(seen_s)
            if not allow_legacy_missing_session:
                return (
                    False,
                    {
                        "participant_code": target_code,
                        "session_id": None,
                        "session_selection_mode": "legacy_missing_session_id_rejected",
                        "available_session_ids": summary_sids,
                        "missing_session_id_windows": missing_win_sid_count,
                        "missing_session_id_surveys": missing_ema_sid_count,
                    },
                    [
                        f"Missing verifiable session linkage: participant '{target_code}' has legacy records "
                        f"missing session_id (windows={missing_win_sid_count}, surveys={missing_ema_sid_count}) "
                        "that cannot be tied to one session (a single registry or summary entry cannot verify "
                        "which run produced untagged observations). Re-run with --allow-legacy-missing-session "
                        "for diagnostic counts only (still exits nonzero)."
                    ],
                )
            # Diagnostic-only mode: compute full telemetry summary across untagged rows, NEVER grant PASS/exit 0.
            selected_sid = None
            windows = participant_windows
            emas = participant_emas
            selection_mode = "legacy_missing_session_id_diagnostic"
        else:
            selected_sid = all_named_sids[0]
            windows = [w for w in participant_windows if _clean_sid(w) == selected_sid]
            emas = [e for e in participant_emas if _clean_sid(e) == selected_sid]
            selection_mode = "single_identifiable_session"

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

    # Separate denominators and state counters cleanly
    insufficient_rows = [
        w for w in windows
        if bool(w.get("insufficient_signal", False)) or w.get("model_tier") == -1
    ]
    insufficient_count = len(insufficient_rows)

    active_signal_rows = [
        w for w in windows
        if not (bool(w.get("insufficient_signal", False)) or w.get("model_tier") == -1)
        and (bool(w.get("face_detected", False)) or bool(w.get("speech_detected", False)))
    ]
    abstention_rows = [
        w for w in active_signal_rows
        if bool(w.get("assessment_unavailable", False))
        or w.get("model_tier") == -2
        or "unavailable" in str(w.get("stress_level", "")).lower()
    ]
    missing_assessment_rows = [
        w for w in active_signal_rows
        if w not in abstention_rows and w.get("model_tier") is None
    ]
    eligible_assessed_rows = [
        w for w in active_signal_rows
        if w not in abstention_rows and w.get("model_tier") is not None
    ]
    invalid_assessed_rows = [w for w in eligible_assessed_rows if not _is_valid_assessed_fields(w)]

    valid_tiers_observed = [
        int(w["model_tier"])
        for w in eligible_assessed_rows
        if isinstance(w.get("model_tier"), (int, float))
        and not isinstance(w.get("model_tier"), bool)
        and int(w["model_tier"]) in (0, 1, 2)
    ]
    distinct_tiers = sorted(set(valid_tiers_observed))
    tier_counts = dict(Counter(w.get("model_tier") for w in windows if w.get("model_tier") is not None))
    confs = sorted({
        round(float(w["confidence"]), 3)
        for w in eligible_assessed_rows
        if isinstance(w.get("confidence"), (int, float))
        and not isinstance(w.get("confidence"), bool)
        and math.isfinite(float(w["confidence"]))
    })
    trigger_count = sum(1 for w in eligible_assessed_rows if w.get("trigger_decision") is True)

    # Consecutive duplicate detection (stale samples across N - 1 transitions)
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
        "session_id": selected_sid,
        "session_selection_mode": selection_mode,
        "available_session_ids": all_named_sids,
        "excluded_other_session_windows": len(participant_windows) - len(windows),
        "excluded_other_session_surveys": len(participant_emas) - len(emas),
        "total_windows": n,
        "windows_per_step": windows_per_step,
        "ema_count": len(emas),
        "steps_seen": steps_seen,
        "face_detected_count": face_count,
        "face_detected_frac": round(face_frac, 4),
        "speech_detected_count": speech_count,
        "speech_detected_frac": round(speech_frac, 4),
        "speech_step_window_count": len(speech_step_wins),
        "speech_step_detected_frac": round(speech_step_frac, 4),
        "nonzero_vocal_overall_frac": round(vocal_overall_frac, 4),
        "nonzero_vocal_in_speech_frac": round(vocal_in_speech_frac, 4),
        "active_signal_windows": len(active_signal_rows),
        "eligible_assessed_windows": len(eligible_assessed_rows),
        "invalid_assessed_rows": len(invalid_assessed_rows),
        "abstention_count": len(abstention_rows),
        "missing_assessment_count": len(missing_assessment_rows),
        "insufficient_signal_count": insufficient_count,
        "insufficient_signal_frac": round(insufficient_frac, 4),
        "distinct_tiers": distinct_tiers,
        "tier_counts": tier_counts,
        "distinct_confidences": confs,
        "trigger_true_count": trigger_count,
        "stale_duplicate_rows": dup_count,
        "duplicate_transitions_checked": max(0, n - 1),
        "duplicate_consecutive_rows": dup_count,
        "duplicate_consecutive_frac": round(dup_frac, 4),
    }

    failures: List[str] = []
    has_verifiable_session = (
        bool(selected_sid)
        and selection_mode in ("single_identifiable_session", "explicit_session_id")
        and len(windows) > 0
        and all(_clean_sid(w) == selected_sid for w in windows)
        and all(_clean_sid(e) == selected_sid for e in emas)
    )
    if not has_verifiable_session:
        failures.append(
            f"unverifiable session linkage for participant '{target_code}' "
            f"(windows={len(windows)}, surveys={len(emas)}, mode={selection_mode}): "
            "untagged records lack non-empty session_id linkage across all counted windows and surveys, "
            "so exit 0 and passing gate status are withheld (diagnostic inspection only)"
        )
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
    if len(eligible_assessed_rows) == 0:
        failures.append("eligible_assessed_windows=0 (no assessed active signal rows)")
    if len(invalid_assessed_rows) > 0:
        failures.append(
            f"invalid_assessed_rows={len(invalid_assessed_rows)}/{len(eligible_assessed_rows)} "
            "(missing/invalid model_tier, confidence, or trigger_decision)"
        )
    if len(distinct_tiers) < min_distinct_tiers:
        failures.append(f"distinct_tiers={distinct_tiers} (count={len(distinct_tiers)} < {min_distinct_tiers})")
    if insufficient_frac > THRESHOLDS["max_insufficient_signal_frac"]:
        failures.append(f"insufficient_signal_frac={insufficient_frac:.3f} > {THRESHOLDS['max_insufficient_signal_frac']:.2f}")
    if dup_frac >= THRESHOLDS["max_duplicate_row_frac_exclusive"]:
        failures.append(
            f"duplicate_consecutive_frac={dup_frac:.4f} >= {THRESHOLDS['max_duplicate_row_frac_exclusive']:.2f} (must be strictly < 5%)"
        )

    return len(failures) == 0, summary, failures


def main() -> int:
    parser = argparse.ArgumentParser(description="Parlor Pilot Session JSONL Quality Gate")
    parser.add_argument("--study-dir", default=str(DEFAULT_STUDY_DIR), help="Directory containing JSONL study logs")
    parser.add_argument("--participant", default=None, help="Participant code to check (auto-selected only when 1 exists)")
    parser.add_argument("--session-id", default=None, help="Explicit session_id to evaluate (required if >1 session exists)")
    parser.add_argument(
        "--allow-legacy-missing-session",
        action="store_true",
        help="Print diagnostic telemetry counts for untagged pre-session_id logs (always exits nonzero; does not grant a gate pass).",
    )
    parser.add_argument("--min-windows", type=int, default=THRESHOLDS["min_windows"], help="Minimum required windows")
    parser.add_argument("--min-distinct-tiers", type=int, default=THRESHOLDS["min_distinct_tiers"], help="Minimum distinct valid tiers")
    args = parser.parse_args()

    passed, summary, failures = evaluate_pilot_gate(
        study_dir=Path(args.study_dir),
        participant_code=args.participant,
        session_id=args.session_id,
        allow_legacy_missing_session=args.allow_legacy_missing_session,
        min_windows=args.min_windows,
        min_distinct_tiers=args.min_distinct_tiers,
    )

    print("=" * 75)
    print(" PARLOR STUDY MODE PILOT GATE SUMMARY")
    print("=" * 75)
    if summary:
        p_disp = summary.get("participant_code") or "UNKNOWN"
        s_disp = summary.get("session_id") or "UNRESOLVED"
        print(f"  target_selection                : participant={p_disp}, session_id={s_disp}")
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
