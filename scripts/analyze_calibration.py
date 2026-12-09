"""Analyze Calibration: Evaluates feature distributions, rest vs stressor effect sizes,
feature separation, and trigger rule simulations from calibration study sessions.

Mandates:
- Reads `study_data/observation_windows.jsonl` (or custom path).
- Filters for `group == "calibration"`.
- Refuses to run on <3 participants with clear warning unless `--allow-small-n` is set.
- Computes feature distributions per step (median, IQR, 5th, 95th percentiles).
- Computes bootstrap effect sizes (Rest vs Stressor) with 95% CI.
- Simulates candidate trigger rules (Tier >= 1, Tier 2, baseline z-scores, persistence).
- Writes `docs/CALIBRATION_REPORT.md` and saves face-free scalar plots to `evidence/calibration_plots/`.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_WINDOWS_PATH = ROOT / "study_data" / "observation_windows.jsonl"
DEFAULT_REPORT_PATH = ROOT / "docs" / "CALIBRATION_REPORT.md"
DEFAULT_PLOTS_DIR = ROOT / "evidence" / "calibration_plots"

TARGET_FEATURES = [
    ("au04", "AU04 Brow Furrow"),
    ("au07", "AU07 Eyelid Tighten"),
    ("au15", "AU15 Lip Depressor"),
    ("au20", "AU20 Lip Stretch"),
    ("pose_pitch", "Head Pitch (deg)"),
    ("pitch_delta_hz", "Pitch Delta (Hz)"),
    ("jitter_pct", "Voice Jitter (%)"),
    ("shimmer_pct", "Voice Shimmer (%)"),
    ("steadiness", "Voice Steadiness (0-1)"),
    ("speech_pace", "Speech Pace Proxy"),
]

STEPS = ["rest", "speech", "stressor", "recovery"]


def compute_distribution(vals: List[float]) -> Dict[str, float]:
    """Computes sample size, median, interquartile range (IQR), 5th and 95th percentiles."""
    if not vals:
        return {"n": 0, "median": 0.0, "iqr": 0.0, "p05": 0.0, "p95": 0.0}
    arr = np.array(vals, dtype=float)
    p25 = float(np.percentile(arr, 25))
    p75 = float(np.percentile(arr, 75))
    return {
        "n": len(arr),
        "median": float(np.median(arr)),
        "iqr": float(p75 - p25),
        "p05": float(np.percentile(arr, 5)),
        "p95": float(np.percentile(arr, 95)),
    }


def compute_cohens_d(x1: np.ndarray, x2: np.ndarray) -> float:
    """Computes Cohen's d effect size between two groups."""
    n1, n2 = len(x1), len(x2)
    if n1 < 2 or n2 < 2:
        return 0.0
    # Compute unbiased sample variances and pooled standard deviation
    s1_sq = float(np.var(x1, ddof=1))
    s2_sq = float(np.var(x2, ddof=1))
    pooled_s = math.sqrt(((n1 - 1) * s1_sq + (n2 - 1) * s2_sq) / (n1 + n2 - 2))
    if pooled_s <= 1e-8:
        return 0.0
    return float((np.mean(x2) - np.mean(x1)) / pooled_s)


def bootstrap_effect_size_ci(
    x_rest: List[float], x_stress: List[float], n_bootstraps: int = 1000, ci: float = 0.95
) -> Tuple[float, float, float]:
    """Computes Cohen's d with two-sided bootstrap confidence interval."""
    if len(x_rest) < 2 or len(x_stress) < 2:
        return (0.0, 0.0, 0.0)
    arr_rest = np.array(x_rest, dtype=float)
    arr_stress = np.array(x_stress, dtype=float)

    point_d = compute_cohens_d(arr_rest, arr_stress)
    # Resample with replacement to compute empirical bootstrap distribution
    rng = np.random.RandomState(42)
    boot_ds = []

    for _ in range(n_bootstraps):
        b_rest = rng.choice(arr_rest, size=len(arr_rest), replace=True)
        b_stress = rng.choice(arr_stress, size=len(arr_stress), replace=True)
        boot_ds.append(compute_cohens_d(b_rest, b_stress))

    alpha = (1.0 - ci) / 2.0
    lower = float(np.percentile(boot_ds, alpha * 100))
    upper = float(np.percentile(boot_ds, (1.0 - alpha) * 100))
    return (point_d, lower, upper)


def _parse_valid_tier(win: Dict[str, Any]) -> Optional[int]:
    """Return -2 (unavailable), -1 (insufficient signal), 0/1/2 (valid tier), or None (missing/invalid)."""
    if bool(win.get("assessment_unavailable", False)) or "unavailable" in str(win.get("stress_level", "") or "").lower():
        return -2
    if bool(win.get("insufficient_signal", False)) or "insufficient" in str(win.get("stress_level", "") or "").lower():
        return -1
    raw = win.get("model_tier")
    if raw is None or isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    val = int(raw)
    if val != float(raw):
        return None
    if val in (-2, -1, 0, 1, 2):
        return val
    return None


def _extract_ema_tier(em: Dict[str, Any]) -> Optional[int]:
    """Extract self-reported EMA tier (0/1/2) strictly without defaulting missing scores."""
    mt = em.get("mapped_tier")
    if isinstance(mt, (int, float)) and not isinstance(mt, bool) and int(mt) in (0, 1, 2):
        return int(mt)
    q1, q2, q3 = em.get("q1_emotional_tension"), em.get("q2_perceived_demand"), em.get("q3_somatic_symptoms")
    if (
        q1 is not None and not isinstance(q1, bool)
        and q2 is not None and not isinstance(q2, bool)
        and q3 is not None and not isinstance(q3, bool)
    ):
        total = int(q1) + int(q2) + int(q3)
        return 0 if total <= 5 else (1 if total <= 10 else 2)
    return None


def _load_calibration_emas(
    ema_path: Optional[Path],
    registry: Dict[str, Dict[str, Any]],
    overlapping: set,
) -> Dict[Tuple[str, str, str], List[Dict[str, Any]]]:
    """Load eligible calibration EMAs grouped by (participant_code, session_id, step)."""
    grouped: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = {}
    if not ema_path or not ema_path.exists():
        return grouped

    with open(ema_path, "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            try:
                em = json.loads(line)
            except Exception:
                continue
            p_code = str(em.get("participant_code", "")).strip().upper()
            if not p_code or p_code in overlapping:
                continue
            if em.get("is_simulated") is True or em.get("is_test") is True or em.get("synthetic") is True:
                continue
            if em.get("withdrawn") is True:
                continue
            reg = registry.get(p_code, {})
            if registry and p_code not in registry:
                continue
            grp = str(em.get("group") if em.get("group") is not None else reg.get("group") or "").strip().lower()
            if grp != "calibration":
                continue
            if registry:
                if reg.get("consent_given") is not True or reg.get("is_adult") is not True:
                    continue
            tier = _extract_ema_tier(em)
            if tier is None:
                continue
            sid = str(em.get("session_id") or "__default__")
            st = str(em.get("step", "")).strip().lower()
            rec = dict(em)
            rec["_ema_tier"] = tier
            rec["_ts"] = float(em.get("timestamp", 0) or 0)
            grouped.setdefault((p_code, sid, st), []).append(rec)

    for lst in grouped.values():
        lst.sort(key=lambda r: r["_ts"])
    return grouped


def _match_window_ema(
    win_ts: float,
    candidates: List[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Pair a window chronologically to the first following EMA response in the same block."""
    prev_ts = float("-inf")
    for em in candidates:
        em_ts = em["_ts"]
        if prev_ts < win_ts <= em_ts:
            return em
        prev_ts = em_ts
    return None


def simulate_trigger_rule_on_session(
    session_windows: List[Dict[str, Any]],
    *,
    min_consecutive: int = 3,
    cooldown_sec: float = 300.0,
    tier_min: int = 1,
    include_ema_shortcut: bool = True,
    burnout_cycles_threshold: int = 15,
    ema_alpha: float = 0.3,
) -> Dict[str, Any]:
    """Simulate alert delivery over one chronologically ordered session.

    Starts with zeroed persistence, EMA, and cooldown state so counters/cooldowns never leak across sessions.
    """
    ordered = sorted(
        enumerate(session_windows),
        key=lambda pair: (float(pair[1].get("timestamp", 0) or 0), pair[0]),
    )
    consec = 0
    total_tier2 = 0
    ema_score = 0.0
    last_alert_ts: Optional[float] = None

    delivered_events: List[Dict[str, Any]] = []
    cooldown_suppressed = 0
    elevated_windows = 0

    for _, win in ordered:
        tier = _parse_valid_tier(win)
        ts = float(win.get("timestamp", 0) or 0)
        step = str(win.get("step", "")).strip().lower()

        if tier is None or tier < 0:
            # Missing / insufficient (-1) / unavailable (-2): HOLD streak and EMA cleanly
            continue

        if tier >= tier_min:
            elevated_windows += 1

        ema_score = (ema_alpha * float(tier)) + ((1.0 - ema_alpha) * ema_score)
        if tier >= tier_min:
            consec += 1
            if tier >= 2:
                total_tier2 += 1
        else:
            consec = 0

        candidate_due = (
            total_tier2 >= burnout_cycles_threshold
            or consec >= min_consecutive
            or (include_ema_shortcut and ema_score >= 1.4)
        )
        if last_alert_ts is not None and (ts - last_alert_ts) < cooldown_sec:
            if candidate_due:
                cooldown_suppressed += 1
            continue

        if candidate_due:
            category = "burnout_warning" if total_tier2 >= burnout_cycles_threshold else "acute_stress"
            last_alert_ts = ts
            consec = 0
            if category == "burnout_warning":
                total_tier2 = 0
            delivered_events.append({
                "window_id": win.get("window_id", ""),
                "timestamp": ts,
                "step": step,
                "tier": tier,
                "category": category,
            })

    return {
        "elevated_windows": elevated_windows,
        "delivered_alerts": len(delivered_events),
        "rest_alerts": sum(1 for ev in delivered_events if ev["step"] == "rest"),
        "cooldown_suppressed": cooldown_suppressed,
        "events": delivered_events,
    }


def summarize_calibration_alerts(
    calib_records: List[Dict[str, Any]],
    ema_path: Optional[Path] = None,
    registry: Optional[Dict[str, Dict[str, Any]]] = None,
    overlapping: Optional[set] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Compute per-session and cohort alert-delivery metrics separated from self-report agreement."""
    reg = registry or {}
    ovl = overlapping or set()
    emas_by_key = _load_calibration_emas(ema_path, reg, ovl)

    sessions: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for rec in calib_records:
        p_code = str(rec.get("participant_code", "")).strip().upper()
        sid = str(rec.get("session_id") or "__default__")
        sessions.setdefault((p_code, sid), []).append(rec)

    candidate_specs = [
        ("Production Balanced (Tier>=1, N=3, 300s CD)", dict(min_consecutive=3, cooldown_sec=300.0, tier_min=1, include_ema_shortcut=True, burnout_cycles_threshold=15)),
        ("Sustained Tier>=1 (N=3, 300s CD, no EMA)", dict(min_consecutive=3, cooldown_sec=300.0, tier_min=1, include_ema_shortcut=False, burnout_cycles_threshold=999999)),
        ("Sensitive Tier>=1 (N=2, 180s CD)", dict(min_consecutive=2, cooldown_sec=180.0, tier_min=1, include_ema_shortcut=True, burnout_cycles_threshold=15)),
        ("Sustained Tier 2 Only (N=3, 300s CD)", dict(min_consecutive=3, cooldown_sec=300.0, tier_min=2, include_ema_shortcut=False, burnout_cycles_threshold=999999)),
    ]

    session_metrics: List[Dict[str, Any]] = []
    cohort_totals: Dict[str, Dict[str, Any]] = {
        name: {
            "elevated_windows": 0,
            "delivered_alerts": 0,
            "rest_alerts": 0,
            "rest_alerts_on_ema_calm": 0,
            "cooldown_suppressed": 0,
            "alerts_on_ema_calm": 0,
            "alerts_on_ema_elevated": 0,
            "unpaired_alerts": 0,
            "missed_ema_elevated_blocks": 0,
        }
        for name, _ in candidate_specs
    }

    total_duration_sec = 0.0
    for (p_code, sid) in sorted(sessions.keys()):
        wins = sorted(
            sessions[(p_code, sid)],
            key=lambda w: float(w.get("timestamp", 0) or 0),
        )
        timestamps = [
            float(w["timestamp"])
            for w in wins
            if w.get("timestamp") is not None and not isinstance(w.get("timestamp"), bool) and math.isfinite(float(w["timestamp"]))
        ]
        duration_sec = max(0.0, max(timestamps) - min(timestamps)) if len(timestamps) >= 2 else 0.0
        observed_hours = duration_sec / 3600.0
        total_duration_sec += duration_sec

        tiers = [_parse_valid_tier(w) for w in wins]
        tier1_cnt = sum(1 for t in tiers if t == 1)
        tier2_cnt = sum(1 for t in tiers if t == 2)
        insuf_cnt = sum(1 for t in tiers if t == -1)
        unav_cnt = sum(1 for t in tiers if t == -2)
        elev_cnt = tier1_cnt + tier2_cnt
        rec_trig_cnt = sum(1 for w in wins if w.get("trigger_decision") is True)

        # Collect eligible EMAs belonging to this session (falling back to __default__ if legacy)
        session_emas: List[Dict[str, Any]] = []
        for (ep, esid, _), em_list in emas_by_key.items():
            if ep == p_code and (esid == sid or (sid == "__default__" and esid == "__default__")):
                session_emas.extend(em_list)

        rule_outputs: Dict[str, Dict[str, Any]] = {}
        for r_name, spec in candidate_specs:
            sim = simulate_trigger_rule_on_session(wins, **spec)
            rate = (sim["delivered_alerts"] / observed_hours) if observed_hours > 0.0 else None

            alerts_calm = 0
            alerts_elev = 0
            rest_alerts_calm = 0
            unpaired_cnt = 0
            alert_ema_ids: set = set()
            for ev in sim["events"]:
                candidates = emas_by_key.get((p_code, sid, ev["step"]), [])
                if not candidates and sid == "__default__":
                    candidates = emas_by_key.get((p_code, "__default__", ev["step"]), [])
                paired = _match_window_ema(ev["timestamp"], candidates)
                if paired is not None:
                    alert_ema_ids.add(paired.get("response_id") or (ev["step"], paired["_ts"]))
                    if paired["_ema_tier"] == 0:
                        alerts_calm += 1
                        if ev["step"] == "rest":
                            rest_alerts_calm += 1
                    else:
                        alerts_elev += 1
                else:
                    unpaired_cnt += 1

            missed_elev_blocks = sum(
                1
                for em in session_emas
                if em["_ema_tier"] >= 1
                and (em.get("response_id") or (str(em.get("step", "")).lower(), em["_ts"])) not in alert_ema_ids
            )

            rule_outputs[r_name] = {
                **sim,
                "alerts_per_hour": round(rate, 4) if rate is not None else None,
                "rest_alerts_on_ema_calm": rest_alerts_calm,
                "alerts_on_ema_calm": alerts_calm,
                "alerts_on_ema_elevated": alerts_elev,
                "unpaired_alerts": unpaired_cnt,
                "missed_ema_elevated_blocks": missed_elev_blocks,
            }
            ct = cohort_totals[r_name]
            ct["elevated_windows"] += sim["elevated_windows"]
            ct["delivered_alerts"] += sim["delivered_alerts"]
            ct["rest_alerts"] += sim["rest_alerts"]
            ct["rest_alerts_on_ema_calm"] += rest_alerts_calm
            ct["cooldown_suppressed"] += sim["cooldown_suppressed"]
            ct["alerts_on_ema_calm"] += alerts_calm
            ct["alerts_on_ema_elevated"] += alerts_elev
            ct["unpaired_alerts"] += unpaired_cnt
            ct["missed_ema_elevated_blocks"] += missed_elev_blocks

        session_metrics.append({
            "participant_code": p_code,
            "session_id": sid,
            "duration_sec": duration_sec,
            "observed_hours": observed_hours,
            "total_windows": len(wins),
            "elevated_windows": elev_cnt,
            "tier1_windows": tier1_cnt,
            "tier2_windows": tier2_cnt,
            "insufficient_windows": insuf_cnt,
            "unavailable_windows": unav_cnt,
            "recorded_trigger_windows": rec_trig_cnt,
            "rules": rule_outputs,
        })

    total_observed_hours = total_duration_sec / 3600.0
    for ct in cohort_totals.values():
        ct["alerts_per_hour"] = round(ct["delivered_alerts"] / total_observed_hours, 4) if total_observed_hours > 0.0 else None

    return session_metrics, {
        "total_sessions": len(session_metrics),
        "total_duration_sec": total_duration_sec,
        "total_observed_hours": total_observed_hours,
        "rules": cohort_totals,
    }


def run_analysis(
    windows_path: Path,
    report_path: Path,
    plots_dir: Path,
    allow_small_n: bool = False,
) -> bool:
    print("=" * 75)
    print(" PARLOR CALIBRATION COHORT FEATURE ANALYSIS")
    print(f" Target Windows: {windows_path}")
    print("=" * 75)

    if not windows_path.exists():
        print("\n[STATUS] REQUIRES HUMAN — CALIBRATION PROTOCOL AND ANALYSIS HARNESS READY")
        print(f"File not found: {windows_path}")
        print("Run calibration sessions via Study Mode in the Parlor UI (Settings -> Study Mode).")
        return False

    records: List[Dict[str, Any]] = []
    with open(windows_path, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                try:
                    records.append(json.loads(line))
                except Exception:
                    pass

    if not records:
        print("\n[STATUS] REQUIRES HUMAN — DATASET IS EMPTY")
        return False

    registry_file = windows_path.parent / "participants_registry.json"
    registry: Dict[str, Dict[str, Any]] = {}
    if registry_file.exists():
        try:
            with open(registry_file, "r", encoding="utf-8") as rf:
                registry = json.load(rf)
        except Exception:
            registry = {}

    # Detect cross-group overlap across registry and windows
    groups_by_participant: Dict[str, set] = {}
    for p_key, reg_entry in registry.items():
        g = str(reg_entry.get("group", "")).strip().lower()
        if g in ("pilot", "calibration", "validation"):
            groups_by_participant.setdefault(str(p_key).strip().upper(), set()).add(g)
    for r in records:
        p_key = str(r.get("participant_code", "")).strip().upper()
        g = str(r.get("group", "")).strip().lower()
        if p_key and g in ("pilot", "calibration", "validation"):
            groups_by_participant.setdefault(p_key, set()).add(g)
    overlapping = {p for p, gs in groups_by_participant.items() if len(gs) > 1}

    exclusion_counts = {
        "excluded_pilot": 0,
        "excluded_validation": 0,
        "excluded_unknown_group": 0,
        "excluded_test_synthetic": 0,
        "excluded_withdrawn_unregistered": 0,
        "excluded_missing_consent_or_minor": 0,
        "excluded_overlap": 0,
    }
    calib_records: List[Dict[str, Any]] = []
    for r in records:
        p_code = str(r.get("participant_code", "")).strip().upper()
        reg = registry.get(p_code, {})
        if r.get("is_simulated") is True or r.get("is_test") is True or r.get("synthetic") is True:
            exclusion_counts["excluded_test_synthetic"] += 1
            continue
        if r.get("withdrawn") is True or (registry and p_code not in registry):
            exclusion_counts["excluded_withdrawn_unregistered"] += 1
            continue
        if p_code in overlapping:
            exclusion_counts["excluded_overlap"] += 1
            continue

        raw_grp = r.get("group") if r.get("group") is not None else reg.get("group")
        grp = str(raw_grp or "").strip().lower()
        if grp == "pilot":
            exclusion_counts["excluded_pilot"] += 1
            continue
        if grp == "validation":
            exclusion_counts["excluded_validation"] += 1
            continue
        if grp in ("test", "synthetic", "demo"):
            exclusion_counts["excluded_test_synthetic"] += 1
            continue
        if grp != "calibration":
            exclusion_counts["excluded_unknown_group"] += 1
            continue

        if registry:
            consent_ok = (reg.get("consent_given") is True) and (r.get("consent_given") is None or r.get("consent_given") is True)
            adult_ok = (reg.get("is_adult") is True) and (r.get("is_adult") is None or r.get("is_adult") is True)
            if not (consent_ok and adult_ok):
                exclusion_counts["excluded_missing_consent_or_minor"] += 1
                continue

        calib_records.append(r)

    print(f"[ELIGIBILITY] Admitted calibration windows: {len(calib_records)} | Exclusions: {exclusion_counts}")
    if not calib_records:
        print("\n[STATUS] REQUIRES HUMAN — NO ELIGIBLE CALIBRATION RECORDS FOUND")
        print(f"Found {len(records)} total observation windows, but none passed calibration eligibility checks.")
        return False

    participants = sorted(list(set(str(r.get("participant_code", "")).upper() for r in calib_records)))
    print(f"\n[COHORT] Found {len(calib_records)} calibration observation windows across {len(participants)} participant(s): {', '.join(participants)}")

    # Check N >= 3 requirement
    if len(participants) < 3 and not allow_small_n:
        print("\n" + "!" * 75)
        print(f"[REFUSAL] Insufficient calibration cohort size (N = {len(participants)} < 3).")
        print("Protocol mandates at least 3 distinct human participants to compute population baselines.")
        print("Use '--allow-small-n' only for automated unit testing or developer simulation.")
        print("!" * 75)
        return False

    # Extract non-insufficient sensor features per step
    step_data: Dict[str, Dict[str, List[float]]] = {s: {feat[0]: [] for feat in TARGET_FEATURES} for s in STEPS}
    step_records: Dict[str, List[Dict[str, Any]]] = {s: [] for s in STEPS}
    facial_keys = {"au04", "au07", "au15", "au20", "pose_pitch"}

    for r in calib_records:
        st = str(r.get("step", "")).strip().lower()
        if st in step_data:
            step_records[st].append(r)
            is_insuf = bool(r.get("insufficient_signal", False)) or r.get("model_tier") == -1
            if is_insuf:
                continue
            face_ok = r.get("face_detected")
            if face_ok is None and isinstance(r.get("face"), dict):
                face_ok = r["face"].get("face_detected")
            for f_key, _ in TARGET_FEATURES:
                if f_key in facial_keys and face_ok is False:
                    continue
                v = r.get(f_key)
                if v is None and "face" in r and isinstance(r["face"], dict):
                    v = r["face"].get(f_key)
                if v is None and "vocal" in r and isinstance(r["vocal"], dict):
                    v = r["vocal"].get(f_key)
                if v is not None and not isinstance(v, bool) and isinstance(v, (int, float)) and math.isfinite(float(v)):
                    step_data[st][f_key].append(float(v))

    print("\n--- 1. FEATURE DISTRIBUTIONS PER PROTOCOL STEP ---")
    dist_table: Dict[str, Dict[str, Dict[str, float]]] = {}
    for st in STEPS:
        print(f"\nStep: {st.upper()} (N = {len(step_records[st])} windows)")
        dist_table[st] = {}
        for f_key, f_label in TARGET_FEATURES:
            d = compute_distribution(step_data[st][f_key])
            dist_table[st][f_key] = d
            print(f"  {f_label:<25} : Median={d['median']:>6.3f}, IQR={d['iqr']:>6.3f}, P05={d['p05']:>6.3f}, P95={d['p95']:>6.3f}")

    print("\n--- 2. REST VS STRESSOR EFFECT SIZES (Cohen's d + 95% Bootstrap CI) ---")
    effects_table: Dict[str, Tuple[float, float, float]] = {}
    for f_key, f_label in TARGET_FEATURES:
        r_vals = step_data["rest"][f_key]
        s_vals = step_data["stressor"][f_key]
        d_val, ci_lo, ci_hi = bootstrap_effect_size_ci(r_vals, s_vals)
        effects_table[f_key] = (d_val, ci_lo, ci_hi)
        sig = " (Moderate/Large)" if abs(d_val) >= 0.5 else " (Small/Negligible)"
        print(f"  {f_label:<25} : d = {d_val:>+6.3f} [95% CI: {ci_lo:>+6.3f}, {ci_hi:>+6.3f}]{sig}")

    print("\n--- 3. SESSION-ISOLATED TRIGGER & ALERT-EVENT ANALYSIS ---")
    ema_path = windows_path.parent / "ema_responses.jsonl"
    session_metrics, cohort_alert_summary = summarize_calibration_alerts(
        calib_records,
        ema_path=ema_path if ema_path.exists() else None,
        registry=registry,
        overlapping=overlapping,
    )

    print(
        f"  {'Participant':<12} {'Session':<14} {'Dur(m)':>7} {'Wins':>5} {'Elev(T1/T2)':>12} "
        f"{'Insuf(-1)':>9} {'Unav(-2)':>8} {'RecTrig':>8} {'ProdAlerts':>10} {'/Hr':>6} {'RestAlerts':>10}"
    )
    for sm in session_metrics:
        prod_stat = sm["rules"]["Production Balanced (Tier>=1, N=3, 300s CD)"]
        rate_str = f"{prod_stat['alerts_per_hour']:>5.1f}" if prod_stat["alerts_per_hour"] is not None else "  N/A"
        elev_str = f"{sm['elevated_windows']}({sm['tier1_windows']}/{sm['tier2_windows']})"
        print(
            f"  {sm['participant_code']:<12} {sm['session_id']:<14} {sm['duration_sec']/60.0:>7.2f} "
            f"{sm['total_windows']:>5} {elev_str:>12} {sm['insufficient_windows']:>9} "
            f"{sm['unavailable_windows']:>8} {sm['recorded_trigger_windows']:>8} "
            f"{prod_stat['delivered_alerts']:>10} {rate_str:>6} {prod_stat['rest_alerts']:>10}"
        )

    print("\n--- 4. CANDIDATE TRIGGER RULES (AFTER PERSISTENCE & COOLDOWN) ---")
    print(
        f"  {'Candidate Rule':<46} {'ElevWin':>7} {'Alerts':>7} {'Rate/Hr':>8} "
        f"{'RestObs':>8} {'RestCalm':>9} {'AnyCalm':>8} {'EMA>=1':>7} {'Unpair':>7} {'Missed':>7}"
    )
    for r_name, agg in cohort_alert_summary["rules"].items():
        rate_s = f"{agg['alerts_per_hour']:>7.2f}" if agg["alerts_per_hour"] is not None else "    N/A"
        print(
            f"  {r_name:<46} {agg['elevated_windows']:>7} {agg['delivered_alerts']:>7} {rate_s:>8} "
            f"{agg['rest_alerts']:>8} {agg['rest_alerts_on_ema_calm']:>9} {agg['alerts_on_ema_calm']:>8} "
            f"{agg['alerts_on_ema_elevated']:>7} {agg['unpaired_alerts']:>7} {agg['missed_ema_elevated_blocks']:>7}"
        )

    # Single-window threshold separation check (reported alongside, not confused with alert events)
    rest_wins = step_records["rest"]
    stress_wins = step_records["stressor"]

    def _window_tier1(win: dict) -> bool:
        t = _parse_valid_tier(win)
        return t is not None and t >= 1

    def _window_tier2(win: dict) -> bool:
        t = _parse_valid_tier(win)
        return t is not None and t == 2

    au04_thresh = dist_table["rest"]["au04"]["median"] + 1.5 * dist_table["rest"]["au04"]["iqr"]

    def _window_au04_z(win: dict) -> bool:
        if bool(win.get("insufficient_signal", False)) or win.get("model_tier") == -1:
            return False
        return float(win.get("au04", 0.0) or 0.0) > au04_thresh

    win_rules = [
        ("Window Tier >= 1 (Single-Window Rate)", _window_tier1),
        ("Window Tier == 2 (Single-Window Rate)", _window_tier2),
        (f"Window AU04 > Rest Med + 1.5 IQR (> {au04_thresh:.2f})", _window_au04_z),
    ]
    sim_results = []
    for r_name, r_fn in win_rules:
        r_obs = (sum(1 for w in rest_wins if r_fn(w)) / len(rest_wins) * 100.0) if rest_wins else 0.0
        s_tpr = (sum(1 for w in stress_wins if r_fn(w)) / len(stress_wins) * 100.0) if stress_wins else 0.0
        sim_results.append((r_name, r_obs, s_tpr, s_tpr - r_obs))

    # Generate Plots
    plots_dir.mkdir(parents=True, exist_ok=True)
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        # Plot 1: Rest vs Stressor Boxplots for key biomarkers
        fig, axes = plt.subplots(1, 3, figsize=(15, 5))
        plot_keys = [("au04", "AU04 Brow Furrow"), ("pitch_delta_hz", "Pitch Delta (Hz)"), ("steadiness", "Voice Steadiness")]
        for ax, (k, lbl) in zip(axes, plot_keys):
            data_to_plot = [step_data[s][k] for s in STEPS if step_data[s][k]]
            labels_to_plot = [s.capitalize() for s in STEPS if step_data[s][k]]
            if data_to_plot:
                ax.boxplot(data_to_plot, tick_labels=labels_to_plot, patch_artist=True)
            ax.set_title(lbl, fontsize=12, fontweight="bold")
            ax.grid(True, linestyle="--", alpha=0.5)

        plt.tight_layout()
        plot1_path = plots_dir / "calibration_feature_distributions.png"
        fig.savefig(plot1_path, dpi=150)
        plt.close(fig)
        print(f"\n[PLOTS] Generated face-free scalar distribution chart: {plot1_path}")
    except Exception as e:
        print(f"\n[PLOTS NOTE] Could not render matplotlib plot ({e}). Proceeding with text report.")

    # Write CALIBRATION_REPORT.md with formatted tables and metric interpretations
    report_path.parent.mkdir(parents=True, exist_ok=True)
    with open(report_path, "w", encoding="utf-8") as f:
        f.write("# Parlor Human Calibration Analysis Report\n\n")
        f.write(f"**Cohort Size:** N = {len(participants)} Participants ({', '.join(participants)})\n")
        f.write(f"**Calibration Sessions Analyzed:** {cohort_alert_summary['total_sessions']} | ")
        f.write(f"**Observed Monitored Time:** {cohort_alert_summary['total_observed_hours']:.3f} hr ({cohort_alert_summary['total_duration_sec']/60.0:.1f} min)\n")
        f.write(f"**Total Admitted Calibration Windows:** {len(calib_records)} | **Exclusions:** `{exclusion_counts}`\n")
        f.write(f"**Data Source:** `{windows_path.name}` (Strict numeric features only; zero raw media)\n\n")
        f.write("---\n\n")

        f.write("## 1. Feature Distributions Across Protocol Steps\n\n")
        f.write("| Feature | Step | N | Median | IQR | 5th % | 95th % |\n")
        f.write("|:---|:---|:---:|:---:|:---:|:---:|:---:|\n")
        for st in STEPS:
            for f_key, f_label in TARGET_FEATURES:
                d = dist_table[st][f_key]
                f.write(f"| {f_label} | {st.capitalize()} | {d['n']} | {d['median']:.3f} | {d['iqr']:.3f} | {d['p05']:.3f} | {d['p95']:.3f} |\n")

        f.write("\n---\n\n")
        f.write("## 2. Rest vs Stressor Effect Sizes (Cohen's d)\n\n")
        f.write("| Biomarker | Cohen's d | 95% Bootstrap CI | Interpretation |\n")
        f.write("|:---|:---:|:---:|:---|\n")
        for f_key, f_label in TARGET_FEATURES:
            d_val, ci_lo, ci_hi = effects_table[f_key]
            interp = "Moderate/Large Effect" if abs(d_val) >= 0.5 else "Small Effect"
            f.write(f"| {f_label} | {d_val:+.3f} | [{ci_lo:+.3f}, {ci_hi:+.3f}] | {interp} |\n")

        f.write("\n---\n\n")
        f.write("## 3. Session-Isolated Elevated Windows vs Delivered Alerts\n\n")
        f.write("> Counters, EMA scores, and cooldown timers reset at every `(participant_code, session_id)` boundary. ")
        f.write("Windows marked `insufficient_signal` (`-1`) or `assessment_unavailable` (`-2`) hold streaks cleanly without resetting or incrementing.\n\n")
        f.write("| Participant | Session | Duration (min / hr) | Windows (Total / Elev T>=1 [T1/T2] / -1 / -2) | Recorded `trigger_decision` | Production Delivered Alerts | Alerts / Hr | Observed Rest Alerts |\n")
        f.write("|:---|:---|:---:|:---:|:---:|:---:|:---:|:---:|\n")
        for sm in session_metrics:
            prod_stat = sm["rules"]["Production Balanced (Tier>=1, N=3, 300s CD)"]
            rate_str = f"{prod_stat['alerts_per_hour']:.2f}" if prod_stat["alerts_per_hour"] is not None else "N/A"
            dur_str = f"{sm['duration_sec']/60.0:.2f}m / {sm['observed_hours']:.3f}h"
            w_str = f"{sm['total_windows']} / {sm['elevated_windows']} [{sm['tier1_windows']}/{sm['tier2_windows']}] / {sm['insufficient_windows']} / {sm['unavailable_windows']}"
            f.write(
                f"| {sm['participant_code']} | {sm['session_id']} | {dur_str} | {w_str} | "
                f"{sm['recorded_trigger_windows']} | {prod_stat['delivered_alerts']} | {rate_str} | {prod_stat['rest_alerts']} |\n"
            )

        f.write("\n### 3.1 Candidate Trigger Policy Comparison (After Persistence & Cooldown)\n\n")
        f.write("> **Reference Criterion for False Alarms:** An observed rest-block alert is not automatically a false alarm. ")
        f.write("**Criterion A (Task-Condition)** treats instructed `'rest'` alerts as unwanted; ")
        f.write("**Criterion B (Participant Self-Report)** treats a delivered alert as a false alarm only when the contemporaneous paired EMA rating is `Calm (Tier 0, composite <= 5)`.\n\n")
        f.write("| Trigger Policy | Elevated Windows | Delivered Alerts | Alerts / Hr | Observed Rest Alerts | Rest Alerts w/ Calm EMA | All Alerts w/ Calm EMA | Alerts w/ Elevated EMA (>=1) | Unpaired Alerts | Missed Elevated EMA Blocks | Cooldown Suppressed |\n")
        f.write("|:---|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|\n")
        for r_name, agg in cohort_alert_summary["rules"].items():
            rate_s = f"{agg['alerts_per_hour']:.2f}" if agg["alerts_per_hour"] is not None else "N/A"
            f.write(
                f"| {r_name} | {agg['elevated_windows']} | {agg['delivered_alerts']} | {rate_s} | "
                f"{agg['rest_alerts']} | {agg['rest_alerts_on_ema_calm']} | {agg['alerts_on_ema_calm']} | {agg['alerts_on_ema_elevated']} | "
                f"{agg['unpaired_alerts']} | {agg['missed_ema_elevated_blocks']} | {agg['cooldown_suppressed']} |\n"
            )

        f.write("\n### 3.2 Single-Window Threshold Separation (Window-Level Reference)\n\n")
        f.write("| Single-Window Predicate | Rest-Block Rate (%) | Stressor-Block Rate (%) | Net Separation (%) |\n")
        f.write("|:---|:---:|:---:|:---:|\n")
        for r_name, r_obs, s_tpr, sep in sim_results:
            f.write(f"| {r_name} | {r_obs:.1f}% | {s_tpr:.1f}% | {sep:+.1f}% |\n")

        f.write("\n---\n\n")
        f.write("## 4. Methodological Transparency & Limitations\n\n")
        f.write("- **Zero Media Leak:** All distributions and plots are strictly numeric scalars; no webcam frames, landmark coordinate meshes, or audio files are ever stored.\n")
        f.write(f"- **Sample Size:** Current analysis reflects N = {len(participants)} participant(s) across {cohort_alert_summary['total_sessions']} session(s). Full clinical validation requires larger heterogeneous cohorts.\n")

    print(f"\n[REPORT] Calibration report successfully written to: {report_path}")
    print("=" * 75)
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Analyze Parlor Calibration Cohort Data", epilog="Example: python scripts/analyze_calibration.py --allow-small-n")
    parser.add_argument("--windows", default=str(DEFAULT_WINDOWS_PATH), help="Path to observation_windows.jsonl")
    parser.add_argument("--report", default=str(DEFAULT_REPORT_PATH), help="Path to write CALIBRATION_REPORT.md")
    parser.add_argument("--plots-dir", default=str(DEFAULT_PLOTS_DIR), help="Directory to save face-free plots")
    parser.add_argument("--allow-small-n", action="store_true", help="Allow running on N < 3 participants for testing")
    args = parser.parse_args()

    run_analysis(
        windows_path=Path(args.windows),
        report_path=Path(args.report),
        plots_dir=Path(args.plots_dir),
        allow_small_n=args.allow_small_n,
    )
