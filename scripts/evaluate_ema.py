"""Evaluate EMA: Evaluates Ground-Truth vs System Tier accuracy from human session data.

Reads `shared_state/ema_records.json` (or a specified path) and computes:
- Strict Refusal Check (missing participant ID, timestamp, or consent flag)
- EMA Tier Class Distribution
- Majority-Class Baseline Agreement
- Exact-Tier Agreement Rate (%) with 95% Bootstrap CI
- One-Tier-Tolerance Agreement Rate (%) with 95% Bootstrap CI
- Quadratic-Weighted Cohen's Kappa (kappa_w)
- Full 3x3 Confusion Matrix (System vs EMA Ground Truth)
- Per-Participant Agreement Breakdown
- Clinical Safety Rates (Tier 2 FPR and FNR) with and without developer participants
"""

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_EMA_DATA_PATH = ROOT / "shared_state" / "ema_records.json"
DEFAULT_STUDY_DIR = ROOT / "study_data"


def _new_audit_counts() -> Dict[str, int]:
    return {
        "total_raw_ema": 0,
        "admitted": 0,
        "excluded_pilot": 0,
        "excluded_calibration": 0,
        "excluded_test_synthetic": 0,
        "excluded_withdrawn": 0,
        "excluded_unregistered": 0,
        "excluded_unknown_group": 0,
        "excluded_missing_consent": 0,
        "excluded_minor": 0,
        "excluded_overlap": 0,
        "excluded_missing_metadata": 0,
        "excluded_missing_scores": 0,
        "excluded_insufficient_signal": 0,
        "excluded_assessment_unavailable": 0,
        "excluded_missing_assessment": 0,
    }


def _extract_gt_tier(rec: Dict[str, Any]) -> Tuple[bool, int | None, str]:
    """Validate ground-truth EMA score strictly without inventing defaults."""
    if "mapped_tier" in rec and rec["mapped_tier"] is not None:
        mt = rec["mapped_tier"]
        if isinstance(mt, bool) or not isinstance(mt, (int, float)) or int(mt) != float(mt) or int(mt) not in (0, 1, 2):
            return False, None, "invalid_mapped_tier"
        return True, int(mt), ""

    if "ground_truth_tier" in rec and rec["ground_truth_tier"] is not None:
        gt = rec["ground_truth_tier"]
        if isinstance(gt, bool) or not isinstance(gt, (int, float)) or int(gt) != float(gt) or int(gt) not in (0, 1, 2):
            return False, None, "invalid_ground_truth_tier"
        return True, int(gt), ""

    q1 = rec.get("q1_emotional_tension")
    q2 = rec.get("q2_perceived_demand")
    q3 = rec.get("q3_somatic_symptoms")
    for q in (q1, q2, q3):
        if q is None or isinstance(q, bool) or not isinstance(q, (int, float)) or int(q) != float(q) or int(q) < 1 or int(q) > 5:
            return False, None, "missing_or_invalid_ema_scores"

    comp = int(q1) + int(q2) + int(q3)
    return True, (0 if comp <= 5 else (1 if comp <= 10 else 2)), ""


def _valid_timestamp(ts: Any) -> bool:
    return ts is not None and not isinstance(ts, bool) and isinstance(ts, (int, float)) and np.isfinite(float(ts)) and float(ts) >= 0.0


def load_dataset_with_audit(target_path: Path) -> Tuple[List[Dict[str, Any]], str, Dict[str, int]]:
    """Loads eligible validation records strictly across JSONL and JSON paths, tracking exact exclusions."""
    audit = _new_audit_counts()

    # 1. Study directory or JSONL files
    if target_path.is_dir() or target_path.suffix == ".jsonl" or (not target_path.exists() and DEFAULT_STUDY_DIR.exists()):
        study_dir = target_path if target_path.is_dir() else (target_path.parent if target_path.suffix == ".jsonl" else DEFAULT_STUDY_DIR)
        ema_file = study_dir / "ema_responses.jsonl"
        win_file = study_dir / "observation_windows.jsonl"
        sess_file = study_dir / "study_sessions.jsonl"
        registry_file = study_dir / "participants_registry.json"

        if not ema_file.exists():
            return [], f"No study EMA responses found at {ema_file}", audit

        registry: Dict[str, Dict[str, Any]] = {}
        if registry_file.exists():
            try:
                with open(registry_file, "r", encoding="utf-8") as rf:
                    registry = {str(k).strip().upper(): v for k, v in json.load(rf).items()}
            except Exception:
                registry = {}

        # Load windows & detect group memberships across registry, windows, sessions, and EMAs
        raw_windows: List[Dict[str, Any]] = []
        groups_by_participant: Dict[str, set] = {}
        for p_key, reg_entry in registry.items():
            g = str(reg_entry.get("group") or "").strip().lower()
            if g in ("pilot", "calibration", "validation"):
                groups_by_participant.setdefault(p_key, set()).add(g)

        if win_file.exists():
            with open(win_file, "r", encoding="utf-8") as wf:
                for line in wf:
                    if not line.strip():
                        continue
                    try:
                        w = json.loads(line)
                    except Exception:
                        continue
                    raw_windows.append(w)
                    p = str(w.get("participant_code") or "").strip().upper()
                    g = str(w.get("group") or "").strip().lower()
                    if p and g in ("pilot", "calibration", "validation"):
                        groups_by_participant.setdefault(p, set()).add(g)

        if sess_file.exists():
            with open(sess_file, "r", encoding="utf-8") as sf:
                for line in sf:
                    if not line.strip():
                        continue
                    try:
                        s_rec = json.loads(line)
                        p = str(s_rec.get("participant_code") or "").strip().upper()
                        g = str(s_rec.get("group") or "").strip().lower()
                        if p and g in ("pilot", "calibration", "validation"):
                            groups_by_participant.setdefault(p, set()).add(g)
                    except Exception:
                        pass

        session_flags: Dict[str, Dict[str, Any]] = {}
        if sess_file.exists():
            with open(sess_file, "r", encoding="utf-8") as sf:
                for line in sf:
                    if not line.strip():
                        continue
                    try:
                        s_rec = json.loads(line)
                    except Exception:
                        continue
                    sid = str(s_rec.get("session_id") or "").strip()
                    if not sid:
                        continue
                    p = str(s_rec.get("participant_code") or "").strip().upper()
                    g = str(s_rec.get("group") or "").strip().lower()
                    info = session_flags.setdefault(sid, {"owners": set(), "groups": set(), "withdrawn": False, "synthetic": False})
                    if p:
                        info["owners"].add(p)
                    if g:
                        info["groups"].add(g)
                    if s_rec.get("withdrawn") is True:
                        info["withdrawn"] = True
                    if s_rec.get("is_simulated") is True or s_rec.get("is_test") is True or s_rec.get("synthetic") is True:
                        info["synthetic"] = True

        raw_emas: List[Tuple[int, Dict[str, Any]]] = []
        with open(ema_file, "r", encoding="utf-8") as ef:
            for idx, line in enumerate(ef):
                if not line.strip():
                    continue
                audit["total_raw_ema"] += 1
                try:
                    ema = json.loads(line)
                except Exception:
                    audit["excluded_missing_metadata"] += 1
                    continue
                p = str(ema.get("participant_code") or "").strip().upper()
                g = str(ema.get("group") or "").strip().lower()
                if p and g in ("pilot", "calibration", "validation"):
                    groups_by_participant.setdefault(p, set()).add(g)
                raw_emas.append((idx, ema))

        overlapping_participants = {p for p, gs in groups_by_participant.items() if len(gs) > 1}

        # Index windows by (participant_code, step) excluding test/synthetic/withdrawn/cross-owner rows
        windows_by_pair: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
        for w in raw_windows:
            if w.get("is_simulated") is True or w.get("is_test") is True or w.get("synthetic") is True or w.get("withdrawn") is True:
                continue
            w_sid = str(w.get("session_id") or "").strip()
            s_info = session_flags.get(w_sid) if w_sid else None
            if s_info:
                if s_info["withdrawn"] or s_info["synthetic"]:
                    continue
                if len(s_info["owners"]) > 1:
                    continue
            w_grp = str(w.get("group") or "").strip().lower()
            if w_grp and w_grp != "validation":
                continue
            p = str(w.get("participant_code") or "").strip().upper()
            if s_info and s_info["owners"] and p not in s_info["owners"]:
                continue
            s = str(w.get("step") or "").strip().lower()
            if p and s:
                windows_by_pair.setdefault((p, s), []).append(w)

        # Track chronological EMA timestamps per (participant_code, session_id, step) for preceding-window bounds
        sorted_emas = sorted(
            raw_emas,
            key=lambda item: (float(item[1]["timestamp"]) if _valid_timestamp(item[1].get("timestamp")) else float("inf"), item[0]),
        )
        last_ema_ts_by_step: Dict[Tuple[str, str, str], float] = {}
        seen_response_ids: set = set()

        paired_records: List[Dict[str, Any]] = []
        for idx, ema in sorted_emas:
            p_code = str(ema.get("participant_code") or "").strip().upper()
            st = str(ema.get("step") or "").strip().lower()
            ts = ema.get("timestamp")
            if not p_code or not st or not _valid_timestamp(ts):
                audit["excluded_missing_metadata"] += 1
                continue
            ema_ts = float(ts)
            ema_sid = str(ema.get("session_id") or "").strip()
            resp_id = str(ema.get("response_id") or "").strip()
            if resp_id and resp_id in seen_response_ids:
                audit["excluded_overlap"] += 1
                continue
            if resp_id:
                seen_response_ids.add(resp_id)

            s_info = session_flags.get(ema_sid) if ema_sid else None
            if ema.get("withdrawn") is True or (s_info and s_info["withdrawn"]):
                audit["excluded_withdrawn"] += 1
                continue
            if ema.get("is_simulated") is True or ema.get("is_test") is True or ema.get("synthetic") is True or (s_info and s_info["synthetic"]):
                audit["excluded_test_synthetic"] += 1
                continue
            if s_info and (len(s_info["owners"]) > 1 or (s_info["owners"] and p_code not in s_info["owners"])):
                audit["excluded_overlap"] += 1
                continue
            if p_code not in registry:
                audit["excluded_unregistered"] += 1
                continue

            reg = registry[p_code]
            if reg.get("withdrawn") is True:
                audit["excluded_withdrawn"] += 1
                continue
            if reg.get("is_simulated") is True or reg.get("is_test") is True or reg.get("synthetic") is True:
                audit["excluded_test_synthetic"] += 1
                continue
            if p_code in overlapping_participants:
                audit["excluded_overlap"] += 1
                continue

            ema_grp = str(ema.get("group") or "").strip().lower()
            reg_grp = str(reg.get("group") or "").strip().lower()
            if ema_grp and reg_grp and ema_grp != reg_grp:
                audit["excluded_overlap"] += 1
                continue
            grp = ema_grp or reg_grp
            if grp == "pilot":
                audit["excluded_pilot"] += 1
                continue
            if grp == "calibration":
                audit["excluded_calibration"] += 1
                continue
            if grp in ("test", "synthetic", "demo"):
                audit["excluded_test_synthetic"] += 1
                continue
            if grp != "validation":
                audit["excluded_unknown_group"] += 1
                continue

            adult_ok = (reg.get("is_adult") is True) and (ema.get("is_adult") is None or ema.get("is_adult") is True)
            if not adult_ok:
                audit["excluded_minor"] += 1
                continue
            consent_ok = (reg.get("consent_given") is True) and (ema.get("consent_given") is None or ema.get("consent_given") is True)
            if not consent_ok:
                audit["excluded_missing_consent"] += 1
                continue

            score_ok, gt_tier, _ = _extract_gt_tier(ema)
            if not score_ok or gt_tier is None:
                audit["excluded_missing_scores"] += 1
                continue

            # Strict role resolution: a missing or conflicting role must NOT silently qualify for External-only reporting
            ema_role_raw = str(ema.get("role") or "").strip().lower()
            reg_role_raw = str(reg.get("role") or "").strip().lower()
            if ema_role_raw and reg_role_raw and ema_role_raw != reg_role_raw:
                role = "conflict"
                is_dev: Optional[bool] = None
            else:
                eff_role = ema_role_raw or reg_role_raw
                if eff_role == "team":
                    role = "team"
                    is_dev = True
                elif eff_role == "external":
                    role = "external"
                    is_dev = False
                else:
                    role = "unknown"
                    is_dev = None

            sess_step_key = (p_code, ema_sid, st)
            prev_ts = last_ema_ts_by_step.get(sess_step_key)
            last_ema_ts_by_step[sess_step_key] = ema_ts

            # Pair exclusively within matching (participant_code, session_id, step) and preceding window (prev_ts < w_ts <= ema_ts)
            pair_wins: List[Dict[str, Any]] = []
            for w in windows_by_pair.get((p_code, st), []):
                w_sid = str(w.get("session_id") or "").strip()
                if ema_sid:
                    if w_sid != ema_sid:
                        continue
                elif w_sid:
                    continue
                w_ts_raw = w.get("timestamp")
                if not _valid_timestamp(w_ts_raw):
                    continue
                w_ts = float(w_ts_raw)
                if w_ts > ema_ts:
                    continue
                if prev_ts is not None and w_ts <= prev_ts:
                    continue
                pair_wins.append(w)

            valid_tiers: List[int] = []
            has_unavailable = False
            has_insufficient = False
            for w in pair_wins:
                t_raw = w.get("model_tier")
                s_low = str(w.get("stress_level") or "").lower()
                is_unavail = bool(w.get("assessment_unavailable", False)) or t_raw == -2 or "unavailable" in s_low
                is_insuff = bool(w.get("insufficient_signal", False)) or t_raw == -1 or "insufficient" in s_low
                if is_unavail:
                    has_unavailable = True
                    continue
                if is_insuff:
                    has_insufficient = True
                    continue
                if t_raw is not None and not isinstance(t_raw, bool) and isinstance(t_raw, (int, float)) and int(t_raw) in (0, 1, 2):
                    valid_tiers.append(int(t_raw))

            if valid_tiers:
                # Standard symmetric round-half-up (avoids NumPy banker's rounding asymmetry at 0.5 vs 1.5)
                pred_tier: int | None = int(math.floor(float(np.mean(valid_tiers)) + 0.5))
                stress_lvl = f"Tier {pred_tier}"
            elif has_unavailable:
                pred_tier = -2
                stress_lvl = "assessment unavailable"
            elif has_insufficient:
                pred_tier = -1
                stress_lvl = "insufficient signal"
            else:
                pred_tier = None
                stress_lvl = "missing assessment"

            audit["admitted"] += 1
            paired_records.append({
                "record_id": ema.get("response_id", f"ema_{idx}"),
                "participant_id": p_code,
                "session_id": ema_sid or None,
                "timestamp": ema_ts,
                "consent_given": True,
                "is_adult": True,
                "ground_truth_tier": gt_tier,
                "group": grp,
                "role": role,
                "is_developer": is_dev,
                "system_assessment": {
                    "tier": pred_tier,
                    "stress_level": stress_lvl,
                    "assessment_unavailable": (pred_tier == -2),
                },
            })

        return paired_records, f"Loaded {len(paired_records)} eligible validation records from {study_dir}", audit

    # 2. Legacy JSON file — apply the same strict eligibility filters without permissive defaults
    if target_path.exists():
        with open(target_path, "r", encoding="utf-8") as f:
            try:
                raw_records = json.load(f)
            except Exception as e:
                return [], f"Failed reading JSON from {target_path}: {e}", audit

        if not isinstance(raw_records, list):
            return [], f"Invalid JSON format in {target_path}: expected array", audit

        # Also reconcile against adjacent participants_registry.json if present
        adj_registry_file = target_path.parent / "participants_registry.json"
        adj_registry: Dict[str, Dict[str, Any]] = {}
        if adj_registry_file.exists():
            try:
                with open(adj_registry_file, "r", encoding="utf-8") as rf:
                    adj_registry = {str(k).strip().upper(): v for k, v in json.load(rf).items()}
            except Exception:
                adj_registry = {}

        groups_seen: Dict[str, set] = {}
        for rec in raw_records:
            p = str(rec.get("participant_id") or rec.get("participant_code") or "").strip().upper()
            g = str(rec.get("group") or "").strip().lower()
            if p and g in ("pilot", "calibration", "validation"):
                groups_seen.setdefault(p, set()).add(g)
        for p, r_entry in adj_registry.items():
            g = str(r_entry.get("group") or "").strip().lower()
            if g in ("pilot", "calibration", "validation"):
                groups_seen.setdefault(p, set()).add(g)
        overlapping = {p for p, gs in groups_seen.items() if len(gs) > 1}

        admitted: List[Dict[str, Any]] = []
        for idx, r in enumerate(raw_records):
            audit["total_raw_ema"] += 1
            if not isinstance(r, dict):
                audit["excluded_missing_metadata"] += 1
                continue
            p_id = str(r.get("participant_id") or r.get("participant_code") or "").strip().upper()
            ts = r.get("timestamp")
            if not p_id or p_id == "P_ANON" or not _valid_timestamp(ts):
                audit["excluded_missing_metadata"] += 1
                continue
            if r.get("withdrawn") is True:
                audit["excluded_withdrawn"] += 1
                continue
            if r.get("is_simulated") is True or r.get("is_test") is True or r.get("synthetic") is True:
                audit["excluded_test_synthetic"] += 1
                continue
            if p_id in overlapping:
                audit["excluded_overlap"] += 1
                continue
            reg = adj_registry.get(p_id, {})
            if adj_registry and p_id not in adj_registry:
                audit["excluded_unregistered"] += 1
                continue

            raw_grp = str(r.get("group") or "").strip().lower()
            reg_grp = str(reg.get("group") or "").strip().lower()
            if raw_grp and reg_grp and raw_grp != reg_grp:
                audit["excluded_overlap"] += 1
                continue
            grp = raw_grp or reg_grp
            if grp == "pilot":
                audit["excluded_pilot"] += 1
                continue
            if grp == "calibration":
                audit["excluded_calibration"] += 1
                continue
            if grp in ("test", "synthetic", "demo"):
                audit["excluded_test_synthetic"] += 1
                continue
            if grp != "validation":
                audit["excluded_unknown_group"] += 1
                continue

            consent_ok = (r.get("consent_given") is True) and (not adj_registry or reg.get("consent_given") is True)
            adult_ok = (r.get("is_adult") is True) and (not adj_registry or reg.get("is_adult") is True)
            if not adult_ok:
                audit["excluded_minor"] += 1
                continue
            if not consent_ok:
                audit["excluded_missing_consent"] += 1
                continue

            score_ok, gt_tier, _ = _extract_gt_tier(r)
            if not score_ok or gt_tier is None:
                audit["excluded_missing_scores"] += 1
                continue

            norm = dict(r)
            norm["participant_id"] = p_id
            norm["group"] = grp
            norm["ground_truth_tier"] = gt_tier

            # Strict role check on legacy JSON: missing or conflicting role/is_developer must NOT silently qualify as External
            raw_role_rec = str(norm.get("role") or "").strip().lower()
            raw_role_reg = str(reg.get("role") or "").strip().lower()
            raw_is_dev = norm.get("is_developer")
            if raw_role_rec and raw_role_reg and raw_role_rec != raw_role_reg:
                norm["role"] = "conflict"
                norm["is_developer"] = None
            else:
                eff_role = raw_role_rec or raw_role_reg
                if eff_role and eff_role not in ("team", "external"):
                    norm["role"] = "unknown"
                    norm["is_developer"] = None
                elif eff_role in ("team", "external") and isinstance(raw_is_dev, bool):
                    expected_dev = (eff_role == "team")
                    if raw_is_dev != expected_dev:
                        norm["role"] = "conflict"
                        norm["is_developer"] = None
                    else:
                        norm["role"] = eff_role
                        norm["is_developer"] = expected_dev
                elif isinstance(raw_is_dev, bool):
                    norm["role"] = "team" if raw_is_dev else "external"
                    norm["is_developer"] = raw_is_dev
                elif eff_role in ("team", "external"):
                    norm["role"] = eff_role
                    norm["is_developer"] = (eff_role == "team")
                else:
                    norm["role"] = "unknown"
                    norm["is_developer"] = None

            audit["admitted"] += 1
            admitted.append(norm)

        return admitted, f"Loaded {len(admitted)} eligible validation records from {target_path}", audit

    return [], f"File not found: {target_path}", audit


def load_dataset(target_path: Path) -> Tuple[List[Dict[str, Any]], str]:
    """Loads eligible validation records from study_data JSONL or JSON file."""
    records, msg, _ = load_dataset_with_audit(target_path)
    return records, msg


def assess_kappa_coverage_warning(
    y_true: List[int], y_pred: List[int], num_classes: int = 3
) -> Optional[str]:
    """Return a limited-class-coverage warning separate from the kappa metric when either side lacks tier variation."""
    if not y_true or not y_pred or len(y_true) != len(y_pred):
        return None
    gt_classes = {int(t) for t in y_true if not isinstance(t, bool) and 0 <= int(t) < num_classes}
    pred_classes = {int(p) for p in y_pred if not isinstance(p, bool) and 0 <= int(p) < num_classes}
    if not gt_classes or not pred_classes:
        return None
    if len(gt_classes) < 2 and len(pred_classes) < 2:
        gt_only = next(iter(gt_classes))
        pr_only = next(iter(pred_classes))
        if gt_only == pr_only:
            return f"Limited class coverage: only Tier {gt_only} observed in both reference and predictions."
        return f"Limited class coverage: constant reference Tier {gt_only} and constant prediction Tier {pr_only}."
    if len(gt_classes) < 2:
        return f"Limited class coverage: only ground-truth Tier {next(iter(gt_classes))} observed."
    if len(pred_classes) < 2:
        return f"Limited class coverage: constant system predictions on Tier {next(iter(pred_classes))} only."
    return None


def assess_quadratic_weighted_kappa(
    y_true: List[int], y_pred: List[int], num_classes: int = 3
) -> Tuple[Optional[float], str]:
    """Compute quadratic-weighted Cohen's kappa over fixed tiers [0..num_classes-1]."""
    if not y_true or not y_pred or len(y_true) != len(y_pred):
        return None, "not estimable (0 paired samples)"

    O = np.zeros((num_classes, num_classes), dtype=float)
    for t, p in zip(y_true, y_pred):
        if not isinstance(t, bool) and not isinstance(p, bool):
            ti, pi = int(t), int(p)
            if 0 <= ti < num_classes and 0 <= pi < num_classes:
                O[ti, pi] += 1.0

    n = float(O.sum())
    if n <= 0.0:
        return None, "not estimable (0 paired samples)"

    row_sums = O.sum(axis=1)
    col_sums = O.sum(axis=0)
    E = np.outer(row_sums, col_sums) / n

    W = np.zeros((num_classes, num_classes), dtype=float)
    max_dist_sq = float((num_classes - 1) ** 2)
    for i in range(num_classes):
        for j in range(num_classes):
            W[i, j] = ((i - j) ** 2) / max_dist_sq

    num = float(np.sum(W * O))
    den = float(np.sum(W * E))
    if den <= 1e-12:
        return None, "not estimable (zero expected disagreement)"

    val = float(1.0 - (num / den))
    if abs(val) < 1e-12:
        val = 0.0
    return val, f"{val:.3f}"


def compute_quadratic_weighted_kappa(y_true: List[int], y_pred: List[int], num_classes: int = 3) -> Optional[float]:
    """Computes quadratic-weighted Cohen's kappa, or None if undefined (empty or zero expected disagreement)."""
    val, _ = assess_quadratic_weighted_kappa(y_true, y_pred, num_classes=num_classes)
    return val


def bootstrap_participant_stats(
    y_true: List[int],
    y_pred: List[int],
    metric_fn,
    participant_ids: List[str],
    n_bootstraps: int = 1000,
    ci: float = 0.95,
    seed: int = 42,
) -> Dict[str, Any]:
    """Participant-cluster bootstrap returning CI bounds, participant count, seed, and usable resamples."""
    clusters: Dict[str, Tuple[List[int], List[int]]] = {}
    for pid, yt, yp in zip(participant_ids, y_true, y_pred):
        pkey = str(pid)
        if pkey not in clusters:
            clusters[pkey] = ([], [])
        clusters[pkey][0].append(int(yt))
        clusters[pkey][1].append(int(yp))

    cluster_list = [clusters[k] for k in sorted(clusters.keys())]
    k = len(cluster_list)
    if k < 2:
        return {
            "lower": None,
            "upper": None,
            "usable_resamples": 0,
            "total_resamples": n_bootstraps,
            "distinct_participants": k,
            "seed": seed,
            "point_weighting": "survey_weighted (equal weight 1/M per paired survey; clusters resampled per participant)",
        }

    rng = np.random.RandomState(seed)
    scores: List[float] = []
    for _ in range(n_bootstraps):
        sampled_idxs = rng.choice(k, size=k, replace=True)
        b_yt: List[int] = []
        b_yp: List[int] = []
        for idx in sampled_idxs:
            c_yt, c_yp = cluster_list[int(idx)]
            b_yt.extend(c_yt)
            b_yp.extend(c_yp)
        val = metric_fn(b_yt, b_yp)
        if val is not None and not isinstance(val, bool) and math.isfinite(float(val)):
            scores.append(float(val))

    if len(scores) < 2:
        return {
            "lower": None,
            "upper": None,
            "usable_resamples": len(scores),
            "total_resamples": n_bootstraps,
            "distinct_participants": k,
            "seed": seed,
            "point_weighting": "survey_weighted (equal weight 1/M per paired survey; clusters resampled per participant)",
        }

    alpha = (1.0 - ci) / 2.0
    return {
        "lower": float(np.percentile(scores, alpha * 100)),
        "upper": float(np.percentile(scores, (1.0 - alpha) * 100)),
        "usable_resamples": len(scores),
        "total_resamples": n_bootstraps,
        "distinct_participants": k,
        "seed": seed,
        "point_weighting": "survey_weighted (equal weight 1/M per paired survey; clusters resampled per participant)",
    }


def bootstrap_ci(
    y_true: List[int],
    y_pred: List[int],
    metric_fn,
    n_bootstraps: int = 1000,
    ci: float = 0.95,
    participant_ids: Optional[List[str]] = None,
) -> Tuple[Optional[float], Optional[float]]:
    """Compute two-sided bootstrap CI, resampling whole participants when participant_ids are given."""
    if not y_true:
        return (None, None)

    if participant_ids is not None:
        res = bootstrap_participant_stats(
            y_true, y_pred, metric_fn, participant_ids=participant_ids, n_bootstraps=n_bootstraps, ci=ci, seed=42
        )
        return (res["lower"], res["upper"])

    rng = np.random.RandomState(42)
    n = len(y_true)
    if n < 2:
        val = metric_fn(y_true, y_pred)
        if val is None:
            return (None, None)
        return (float(val), float(val))

    scores = []
    y_true_arr = np.array(y_true)
    y_pred_arr = np.array(y_pred)
    for _ in range(n_bootstraps):
        idxs = rng.choice(n, size=n, replace=True)
        val = metric_fn(y_true_arr[idxs], y_pred_arr[idxs])
        if val is not None and math.isfinite(float(val)):
            scores.append(float(val))

    if len(scores) < 2:
        return (None, None)
    alpha = (1.0 - ci) / 2.0
    return (float(np.percentile(scores, alpha * 100)), float(np.percentile(scores, (1.0 - alpha) * 100)))


def _format_rate(rate: Optional[float], numer: int, denom: int, positive_label: str) -> str:
    if rate is None or denom == 0:
        return f"not estimable ({numer}/{denom} {positive_label} reference cases)"
    return f"{rate:.1f}% ({numer}/{denom} {positive_label} trials)"


def compute_evaluation_metrics(
    records: List[Dict[str, Any]], audit: Optional[Dict[str, int]] = None
) -> Dict[str, Any]:
    """Compute participant-clustered agreement, kappa, confusion matrix, coverage, and safety rates."""
    local_audit = dict(audit) if audit is not None else _new_audit_counts()

    invalid_records = []
    for idx, r in enumerate(records):
        rec_id = r.get("record_id", f"index_{idx}")
        p_id = r.get("participant_id")
        ts = r.get("timestamp")
        consent = r.get("consent_given")
        is_adult = r.get("is_adult")

        reasons = []
        if not p_id or str(p_id).strip() == "" or p_id == "P_Anon":
            reasons.append("Missing/invalid participant_id")
        if not _valid_timestamp(ts):
            reasons.append("Missing/invalid timestamp")
        if consent is not True:
            reasons.append("Missing confirmed informed consent flag")
        if is_adult is not True:
            reasons.append("Missing confirmed adult (18+) flag")
        if reasons:
            invalid_records.append((rec_id, reasons))

    if invalid_records:
        return {
            "status": "refused",
            "invalid_records": invalid_records,
            "audit": local_audit,
        }

    excluded_insufficient = 0
    excluded_unavailable = 0
    excluded_missing_assessment = 0
    paired: List[Dict[str, Any]] = []
    for r in records:
        sys_ass = r.get("system_assessment")
        if not sys_ass or sys_ass.get("tier") is None:
            excluded_missing_assessment += 1
            continue
        stress_lvl = str(sys_ass.get("stress_level", "")).lower()
        tier_val = sys_ass.get("tier")
        if bool(sys_ass.get("assessment_unavailable", False)) or tier_val == -2 or "unavailable" in stress_lvl:
            excluded_unavailable += 1
            continue
        if "insufficient" in stress_lvl or tier_val == -1 or str(tier_val) in ["-1", "None", "insufficient signal"]:
            excluded_insufficient += 1
            continue
        if not isinstance(tier_val, (int, float)) or isinstance(tier_val, bool) or int(tier_val) not in (0, 1, 2):
            excluded_missing_assessment += 1
            continue
        paired.append(r)

    local_audit["excluded_insufficient_signal"] += excluded_insufficient
    local_audit["excluded_assessment_unavailable"] += excluded_unavailable
    local_audit["excluded_missing_assessment"] += excluded_missing_assessment

    eligible_ema_count = len(records)
    eligible_participants = sorted({str(r["participant_id"]) for r in records})
    eligible_sessions = sorted({(str(r["participant_id"]), str(r.get("session_id") or "__unassigned__")) for r in records})

    if not paired:
        return {
            "status": "no_paired_assessments",
            "audit": local_audit,
            "eligible_ema_count": eligible_ema_count,
            "eligible_participant_count": len(eligible_participants),
            "eligible_session_count": len(eligible_sessions),
            "paired_count": 0,
            "participant_count": 0,
            "session_count": 0,
            "coverage_pct": 0.0,
            "excluded_insufficient": excluded_insufficient,
            "excluded_unavailable": excluded_unavailable,
            "excluded_missing_assessment": excluded_missing_assessment,
        }

    def _summarize_subset(subset: List[Dict[str, Any]]) -> Dict[str, Any]:
        s_total = len(subset)
        s_yt = [int(r["ground_truth_tier"]) for r in subset]
        s_yp = [int(r["system_assessment"]["tier"]) for r in subset]
        s_pids = [str(r["participant_id"]) for r in subset]
        s_parts = sorted(set(s_pids))
        s_sessions = sorted({(str(r["participant_id"]), str(r.get("session_id") or "__unassigned__")) for r in subset})
        exact_fn = lambda yt, yp: float(np.mean(np.array(yt) == np.array(yp)) * 100.0)
        tol_fn = lambda yt, yp: float(np.mean(np.abs(np.array(yt) - np.array(yp)) <= 1) * 100.0)
        exact_val = exact_fn(s_yt, s_yp)
        tol_val = tol_fn(s_yt, s_yp)
        ex_boot = bootstrap_participant_stats(s_yt, s_yp, exact_fn, participant_ids=s_pids)
        tol_boot = bootstrap_participant_stats(s_yt, s_yp, tol_fn, participant_ids=s_pids)
        kw_val, kw_status = assess_quadratic_weighted_kappa(s_yt, s_yp, num_classes=3)
        kw_warning = assess_kappa_coverage_warning(s_yt, s_yp, num_classes=3)
        if kw_val is None:
            kw_boot = {
                "lower": None,
                "upper": None,
                "usable_resamples": 0,
                "total_resamples": 1000,
                "distinct_participants": len(s_parts),
                "seed": 42,
                "point_weighting": ex_boot["point_weighting"],
            }
        else:
            kw_boot = bootstrap_participant_stats(
                s_yt, s_yp, lambda yt, yp: compute_quadratic_weighted_kappa(yt, yp, num_classes=3), participant_ids=s_pids
            )

        negs = sum(1 for gt in s_yt if gt in (0, 1))
        fps = sum(1 for gt, pr in zip(s_yt, s_yp) if gt in (0, 1) and pr == 2)
        pos = sum(1 for gt in s_yt if gt == 2)
        fns = sum(1 for gt, pr in zip(s_yt, s_yp) if gt == 2 and pr in (0, 1))
        return {
            "n": s_total,
            "participants": len(s_parts),
            "sessions": len(s_sessions),
            "exact_acc": exact_val,
            "exact_ci": (ex_boot["lower"], ex_boot["upper"]),
            "exact_bootstrap": ex_boot,
            "tol_acc": tol_val,
            "tol_ci": (tol_boot["lower"], tol_boot["upper"]),
            "tol_bootstrap": tol_boot,
            "kappa_w": kw_val,
            "kappa_status": kw_status,
            "kappa_warning": kw_warning,
            "kappa_ci": (kw_boot["lower"], kw_boot["upper"]),
            "kappa_bootstrap": kw_boot,
            "fpr": (fps / negs * 100.0) if negs > 0 else None,
            "fnr": (fns / pos * 100.0) if pos > 0 else None,
            "negs": negs,
            "pos": pos,
            "fps": fps,
            "fns": fns,
        }

    overall = _summarize_subset(paired)
    n_total = overall["n"]
    y_true = [int(r["ground_truth_tier"]) for r in paired]
    y_pred = [int(r["system_assessment"]["tier"]) for r in paired]
    participants = sorted({str(r["participant_id"]) for r in paired})
    n_participants = len(participants)
    n_sessions = overall["sessions"]
    coverage_pct = (n_total / eligible_ema_count * 100.0) if eligible_ema_count > 0 else 0.0

    counts = {0: y_true.count(0), 1: y_true.count(1), 2: y_true.count(2)}
    maj_class = max(counts, key=lambda c: counts[c])
    maj_count = counts[maj_class]
    maj_pct = (maj_count / n_total) * 100.0

    matrix = np.zeros((3, 3), dtype=int)
    for gt, pred in zip(y_true, y_pred):
        if 0 <= gt < 3 and 0 <= pred < 3:
            matrix[gt, pred] += 1

    per_participant = []
    for p in participants:
        p_recs = [r for r in paired if str(r["participant_id"]) == p]
        p_yt = [int(r["ground_truth_tier"]) for r in p_recs]
        p_yp = [int(r["system_assessment"]["tier"]) for r in p_recs]
        p_sessions = len({str(r.get("session_id") or "__unassigned__") for r in p_recs})
        # Strictly distinguish External / Developer / Unknown|Conflict role
        roles_for_p = {r.get("is_developer") for r in p_recs}
        if roles_for_p == {True}:
            p_role = "Developer"
        elif roles_for_p == {False}:
            p_role = "External"
        else:
            p_role = "Unknown/Conflict"
        per_participant.append({
            "participant_id": p,
            "role": p_role,
            "sessions": p_sessions,
            "surveys": len(p_recs),
            "exact_pct": float(np.mean(np.array(p_yt) == np.array(p_yp)) * 100.0),
            "tol_pct": float(np.mean(np.abs(np.array(p_yt) - np.array(p_yp)) <= 1) * 100.0),
        })

    # Enforce strict role gating for external-only summary: missing/unknown or conflicting role NEVER qualifies silently
    non_dev_recs = [r for r in paired if r.get("is_developer") is False]
    dev_recs = [r for r in paired if r.get("is_developer") is True]
    unknown_role_recs = [r for r in paired if r.get("is_developer") is None]

    external_summary = _summarize_subset(non_dev_recs) if non_dev_recs else None
    dev_summary = _summarize_subset(dev_recs) if dev_recs else None

    return {
        "status": "ok",
        "audit": local_audit,
        "eligible_ema_count": eligible_ema_count,
        "eligible_participant_count": len(eligible_participants),
        "eligible_session_count": len(eligible_sessions),
        "paired_count": n_total,
        "participant_count": n_participants,
        "session_count": n_sessions,
        "coverage_pct": coverage_pct,
        "excluded_insufficient": excluded_insufficient,
        "excluded_unavailable": excluded_unavailable,
        "excluded_missing_assessment": excluded_missing_assessment,
        "role_excluded_from_external_count": len(unknown_role_recs),
        "counts": counts,
        "majority_class": maj_class,
        "majority_pct": maj_pct,
        "exact_acc": overall["exact_acc"],
        "exact_ci": overall["exact_ci"],
        "exact_bootstrap": overall["exact_bootstrap"],
        "tol_acc": overall["tol_acc"],
        "tol_ci": overall["tol_ci"],
        "tol_bootstrap": overall["tol_bootstrap"],
        "kappa_w": overall["kappa_w"],
        "kappa_status": overall["kappa_status"],
        "kappa_warning": overall["kappa_warning"],
        "kappa_ci": overall["kappa_ci"],
        "kappa_bootstrap": overall["kappa_bootstrap"],
        "confusion_matrix": matrix,
        "per_participant": per_participant,
        "external_summary": external_summary,
        "safety_all": {k: overall[k] for k in ("n", "participants", "sessions", "fpr", "fnr", "negs", "pos", "fps", "fns")},
        "safety_external": {k: external_summary[k] for k in ("n", "participants", "sessions", "fpr", "fnr", "negs", "pos", "fps", "fns")} if external_summary else None,
        "safety_developer": {k: dev_summary[k] for k in ("n", "participants", "sessions", "fpr", "fnr", "negs", "pos", "fps", "fns")} if dev_summary else None,
    }


def evaluate(file_path: Path) -> Dict[str, Any]:
    print("=" * 75)
    print(" PARLOR EMA GROUND-TRUTH ACCURACY EVALUATION")
    print(f" Target Path: {file_path}")
    print("=" * 75)

    records, msg, audit = load_dataset_with_audit(file_path)
    print(f"[LOADER] {msg}")
    if not records:
        print(f"[ELIGIBILITY AUDIT] {json.dumps(audit)}")
        print("\n[STATUS] REQUIRES HUMAN — PROTOCOL AND COLLECTION HARNESS READY")
        print("No eligible human validation EMA records collected yet. Run Study Mode sessions (Settings -> Study Mode).")
        return {"status": "empty", "audit": audit}

    res = compute_evaluation_metrics(records, audit=audit)
    print(f"[ELIGIBILITY AUDIT] {json.dumps(res['audit'])}")

    if res["status"] == "refused":
        invalid_records = res["invalid_records"]
        print(f"\n[REFUSAL] Integrity check failed on {len(invalid_records)} record(s):")
        for rec_id, reasons in invalid_records[:5]:
            print(f"  - Record {rec_id}: {', '.join(reasons)}")
        if len(invalid_records) > 5:
            print(f"  ... and {len(invalid_records) - 5} more.")
        print("\n[ABORTED] Evaluation refused due to unverified consent or missing identification metadata.")
        return res

    if res["excluded_insufficient"] > 0:
        print(f"[FILTER] Excluded {res['excluded_insufficient']} zero-signal / 'insufficient signal' window(s) from EMA accuracy calculation.")
    if res["excluded_unavailable"] > 0:
        print(f"[FILTER] Excluded {res['excluded_unavailable']} 'assessment unavailable' abstention window(s) from EMA accuracy calculation.")
    if res["excluded_missing_assessment"] > 0:
        print(f"[FILTER] Excluded {res['excluded_missing_assessment']} window(s) missing a paired assessment.")

    if res["status"] == "no_paired_assessments":
        print("\n[STATUS] REQUIRES HUMAN — NO PAIRED SYSTEM ASSESSMENTS FOUND")
        print(
            f"Found {res['eligible_ema_count']} valid EMA submissions across {res['eligible_participant_count']} participant(s) "
            f"and {res['eligible_session_count']} distinct session(s), but none have paired system assessments (Coverage: 0.0%)."
        )
        return res

    n_total = res["paired_count"]
    n_participants = res["participant_count"]
    n_sessions = res["session_count"]
    counts = res["counts"]

    print(
        f"\n--- 1. DATASET & COVERAGE ({n_participants} Participants, {n_sessions} Distinct Sessions, "
        f"{res['eligible_ema_count']} Eligible Surveys, {n_total} Paired Assessments) ---"
    )
    print(
        f"  Assessment Coverage       : {n_total} / {res['eligible_ema_count']} eligible surveys ({res['coverage_pct']:.1f}%)"
        f" [Abstentions (-2)={res['excluded_unavailable']}, Insufficient (-1)={res['excluded_insufficient']}, Missing={res['excluded_missing_assessment']}]"
    )
    if res["role_excluded_from_external_count"] > 0:
        print(
            f"  Role Audit Notice         : {res['role_excluded_from_external_count']} record(s) with missing or conflicting role excluded from External-only subset."
        )
    print(
        f"  Ground Truth Distribution : Tier 0={counts[0]} ({counts[0]/n_total*100:.1f}%), "
        f"Tier 1={counts[1]} ({counts[1]/n_total*100:.1f}%), Tier 2={counts[2]} ({counts[2]/n_total*100:.1f}%)"
    )
    print(f"  Majority Class Baseline   : {res['majority_pct']:.1f}% (Always predicting Tier {res['majority_class']})")

    def _fmt_ci(ci_pair: Tuple[Optional[float], Optional[float]], boot_info: Dict[str, Any], precision: int = 1, unit: str = "%") -> str:
        usable = boot_info["usable_resamples"]
        total_b = boot_info["total_resamples"]
        k_p = boot_info["distinct_participants"]
        seed_v = boot_info["seed"]
        if ci_pair[0] is None or ci_pair[1] is None:
            return f"CI not estimable (distinct participants={k_p}, usable resamples={usable}/{total_b}, seed={seed_v})"
        return (
            f"95% participant CI: [{ci_pair[0]:.{precision}f}{unit}, {ci_pair[1]:.{precision}f}{unit}] "
            f"(participants={k_p}, usable={usable}/{total_b}, seed={seed_v})"
        )

    ex_b = res["exact_bootstrap"]
    kw_b = res["kappa_bootstrap"]
    print("\n--- 2. AGREEMENT METRICS (Participant-Clustered Bootstrap) ---")
    print(f"  Weighting & Resampling    : {ex_b['point_weighting']}")
    print(f"  Exact Tier Agreement      : {res['exact_acc']:.1f}% ({_fmt_ci(res['exact_ci'], ex_b)})")
    print(f"  One-Tier Tolerance Agree  : {res['tol_acc']:.1f}% ({_fmt_ci(res['tol_ci'], res['tol_bootstrap'])})")
    if res["kappa_w"] is None:
        print(f"  Quadratic-Weighted Kappa  : {res['kappa_status']} (CI not estimable; usable={kw_b['usable_resamples']}/{kw_b['total_resamples']}, seed={kw_b['seed']})")
    else:
        print(f"  Quadratic-Weighted Kappa  : {res['kappa_status']} ({_fmt_ci(res['kappa_ci'], kw_b, precision=3, unit='')})")
    if res.get("kappa_warning"):
        print(f"  Class Coverage Note       : {res['kappa_warning']}")

    ext = res["external_summary"]
    if ext:
        print(
            f"\n--- 2b. EXTERNAL-ONLY AGREEMENT ({ext['participants']} Participants, {ext['sessions']} Sessions, {ext['n']} Paired Surveys) ---"
        )
        print(f"  Exact Tier Agreement      : {ext['exact_acc']:.1f}% ({_fmt_ci(ext['exact_ci'], ext['exact_bootstrap'])})")
        print(f"  One-Tier Tolerance Agree  : {ext['tol_acc']:.1f}% ({_fmt_ci(ext['tol_ci'], ext['tol_bootstrap'])})")
        if ext["kappa_w"] is None:
            print(f"  Quadratic-Weighted Kappa  : {ext['kappa_status']}")
        else:
            print(f"  Quadratic-Weighted Kappa  : {ext['kappa_status']} ({_fmt_ci(ext['kappa_ci'], ext['kappa_bootstrap'], precision=3, unit='')})")
        if ext.get("kappa_warning"):
            print(f"  Class Coverage Note       : {ext['kappa_warning']}")
    else:
        print("\n--- 2b. EXTERNAL-ONLY AGREEMENT ---")
        print("  External Cohort: Not estimable (0 eligible external-only records).")

    matrix = res["confusion_matrix"]
    print("\n--- 3. 3x3 CONFUSION MATRIX ---")
    print("                           System Prediction")
    print("Ground Truth (EMA)      Tier 0    Tier 1    Tier 2     Total")
    for row_idx, label in enumerate(["Tier 0 (Low)", "Tier 1 (Moderate)", "Tier 2 (High)"]):
        row = matrix[row_idx]
        print(f"  {label:<18}   {row[0]:>6}    {row[1]:>6}    {row[2]:>6}     {sum(row):>5}")
    col_totals = matrix.sum(axis=0)
    print(f"  {'Total Pred':<18}   {col_totals[0]:>6}    {col_totals[1]:>6}    {col_totals[2]:>6}     {n_total:>5}")

    print(f"\n--- 4. PER-PARTICIPANT BREAKDOWN ({n_participants} Participants) ---")
    print(f"  {'Participant':<15} {'Role':<18} {'Sessions':<9} {'Surveys':<9} {'Exact Agree':<15} {'1-Tier Agree':<15}")
    for row in res["per_participant"]:
        print(
            f"  {row['participant_id']:<15} {row['role']:<18} {row['sessions']:<9} {row['surveys']:<9} "
            f"{row['exact_pct']:>5.1f}%          {row['tol_pct']:>5.1f}%"
        )

    print("\n--- 5. TIER 2 SAFETY ANALYSIS (With & Without Developers) ---")
    sa = res["safety_all"]
    print(f"  Overall Cohort ({sa['participants']} Participants, {sa['sessions']} Sessions, {sa['n']} Paired Surveys):")
    print(f"    - False Positive Rate (FPR): {_format_rate(sa['fpr'], sa['fps'], sa['negs'], 'non-Tier 2')}")
    print(f"    - False Negative Rate (FNR): {_format_rate(sa['fnr'], sa['fns'], sa['pos'], 'Tier 2')}")
    se = res["safety_external"]
    if se:
        print(f"  External / Non-Developer Cohort ({se['participants']} Participants, {se['sessions']} Sessions, {se['n']} Paired Surveys):")
        print(f"    - False Positive Rate (FPR): {_format_rate(se['fpr'], se['fps'], se['negs'], 'non-Tier 2')}")
        print(f"    - False Negative Rate (FNR): {_format_rate(se['fnr'], se['fns'], se['pos'], 'Tier 2')}")
    else:
        print("  External Cohort: Not estimable (0 verified external records).")
    sd = res["safety_developer"]
    if sd:
        print(f"  Developer Cohort ({sd['participants']} Participants, {sd['sessions']} Sessions, {sd['n']} Paired Surveys):")
        print(f"    - False Positive Rate (FPR): {_format_rate(sd['fpr'], sd['fps'], sd['negs'], 'non-Tier 2')}")
        print(f"    - False Negative Rate (FNR): {_format_rate(sd['fnr'], sd['fns'], sd['pos'], 'Tier 2')}")

    print("\n" + "=" * 75)
    return res


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Evaluate EMA Accuracy")
    parser.add_argument("file", nargs="?", default=str(DEFAULT_EMA_DATA_PATH), help="Path to EMA records JSON file")
    args = parser.parse_args()
    evaluate(Path(args.file))
