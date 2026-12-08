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
import sys
from pathlib import Path
from typing import Dict, List, Any, Tuple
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

        # Index windows by (participant_code, step) excluding test/synthetic/withdrawn rows
        windows_by_pair: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
        for w in raw_windows:
            if w.get("is_simulated") is True or w.get("is_test") is True or w.get("synthetic") is True or w.get("withdrawn") is True:
                continue
            w_grp = str(w.get("group") or "").strip().lower()
            if w_grp and w_grp != "validation":
                continue
            p = str(w.get("participant_code") or "").strip().upper()
            s = str(w.get("step") or "").strip().lower()
            if p and s:
                windows_by_pair.setdefault((p, s), []).append(w)

        # Track chronological EMA timestamps per (participant_code, session_id) for preceding-window bounds
        sorted_emas = sorted(
            raw_emas,
            key=lambda item: float(item[1]["timestamp"]) if _valid_timestamp(item[1].get("timestamp")) else float("inf"),
        )
        last_ema_ts_by_session: Dict[Tuple[str, str], float] = {}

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

            if ema.get("withdrawn") is True:
                audit["excluded_withdrawn"] += 1
                continue
            if ema.get("is_simulated") is True or ema.get("is_test") is True or ema.get("synthetic") is True:
                audit["excluded_test_synthetic"] += 1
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

            role = str(ema.get("role") if ema.get("role") is not None else (reg.get("role") or "external")).strip().lower()
            if role not in ("team", "external"):
                role = "external"

            sess_key = (p_code, ema_sid)
            prev_ts = last_ema_ts_by_session.get(sess_key)
            last_ema_ts_by_session[sess_key] = ema_ts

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
                pred_tier: int | None = int(np.round(np.mean(valid_tiers)))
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
                "is_developer": (role == "team"),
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
            audit["admitted"] += 1
            admitted.append(norm)

        return admitted, f"Loaded {len(admitted)} eligible validation records from {target_path}", audit

    return [], f"File not found: {target_path}", audit


def load_dataset(target_path: Path) -> Tuple[List[Dict[str, Any]], str]:
    """Loads eligible validation records from study_data JSONL or JSON file."""
    records, msg, _ = load_dataset_with_audit(target_path)
    return records, msg


def compute_quadratic_weighted_kappa(y_true: List[int], y_pred: List[int], num_classes: int = 3) -> float:
    """Computes quadratic-weighted Cohen's kappa."""
    n = len(y_true)
    if n == 0:
        return 0.0

    # Build observed confusion matrix O
    O = np.zeros((num_classes, num_classes), dtype=float)
    for t, p in zip(y_true, y_pred):
        if 0 <= t < num_classes and 0 <= p < num_classes:
            O[t, p] += 1.0

    # Marginals
    row_sums = O.sum(axis=1)
    col_sums = O.sum(axis=0)

    # Expected matrix E under independence
    E = np.outer(row_sums, col_sums) / n

    # Quadratic weight matrix W: penalty = (i - j)^2 / (k - 1)^2
    W = np.zeros((num_classes, num_classes), dtype=float)
    max_dist_sq = float((num_classes - 1) ** 2)
    for i in range(num_classes):
        for j in range(num_classes):
            W[i, j] = ((i - j) ** 2) / max_dist_sq

    # Weighted observed and expected disagreements
    num = np.sum(W * O)
    den = np.sum(W * E)

    if den == 0.0:
        return 1.0 if num == 0.0 else 0.0

    return float(1.0 - (num / den))


def bootstrap_ci(y_true: List[int], y_pred: List[int], metric_fn, n_bootstraps: int = 1000, ci: float = 0.95) -> Tuple[float, float]:
    """Computes two-sided bootstrap confidence interval."""
    rng = np.random.RandomState(42)
    n = len(y_true)
    if n < 2:
        val = metric_fn(y_true, y_pred)
        return (val, val)

    scores = []
    y_true_arr = np.array(y_true)
    y_pred_arr = np.array(y_pred)

    for _ in range(n_bootstraps):
        idxs = rng.choice(n, size=n, replace=True)
        scores.append(metric_fn(y_true_arr[idxs], y_pred_arr[idxs]))

    alpha = (1.0 - ci) / 2.0
    lower = float(np.percentile(scores, alpha * 100))
    upper = float(np.percentile(scores, (1.0 - alpha) * 100))
    return (lower, upper)


def evaluate(file_path: Path):
    print("=" * 75)
    print(" PARLOR EMA GROUND-TRUTH ACCURACY EVALUATION")
    print(f" Target Path: {file_path}")
    print("=" * 75)

    records, msg, audit = load_dataset_with_audit(file_path)
    print(f"[LOADER] {msg}")
    print(f"[ELIGIBILITY AUDIT] {json.dumps(audit)}")

    if not records:
        print("\n[STATUS] REQUIRES HUMAN — PROTOCOL AND COLLECTION HARNESS READY")
        print("No eligible human validation EMA records collected yet. Run Study Mode sessions (Settings -> Study Mode).")
        return

    # 1. STRICT INTEGRITY & CONSENT REFUSAL CHECK
    print(f"\n[AUDIT] Validating {len(records)} records for participant ID, timestamp, and consent...")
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
        print(f"\n[REFUSAL] Integrity check failed on {len(invalid_records)} record(s):")
        for rec_id, reasons in invalid_records[:5]:
            print(f"  - Record {rec_id}: {', '.join(reasons)}")
        if len(invalid_records) > 5:
            print(f"  ... and {len(invalid_records) - 5} more.")
        print("\n[ABORTED] Evaluation refused due to unverified consent or missing identification metadata.")
        return

    # Filter to paired records (counting insufficient signal, assessment unavailable, and missing assessment separately)
    excluded_insufficient = 0
    excluded_unavailable = 0
    excluded_missing_assessment = 0
    paired = []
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

    if excluded_insufficient > 0:
        print(f"[FILTER] Excluded {excluded_insufficient} zero-signal / 'insufficient signal' window(s) from EMA accuracy calculation.")
    if excluded_unavailable > 0:
        print(f"[FILTER] Excluded {excluded_unavailable} 'assessment unavailable' abstention window(s) from EMA accuracy calculation.")
    if excluded_missing_assessment > 0:
        print(f"[FILTER] Excluded {excluded_missing_assessment} window(s) missing a paired assessment.")
    if not paired:
        print("\n[STATUS] REQUIRES HUMAN — NO PAIRED SYSTEM ASSESSMENTS FOUND")
        print(f"Found {len(records)} valid EMA submissions, but none have paired system assessments.")
        return

    n_total = len(paired)
    y_true = [int(r["ground_truth_tier"]) for r in paired]
    y_pred = [int(r["system_assessment"]["tier"]) for r in paired]

    # 2. CLASS DISTRIBUTION & MAJORITY BASELINE
    counts = {0: y_true.count(0), 1: y_true.count(1), 2: y_true.count(2)}
    maj_class = max(counts, key=counts.get)
    maj_count = counts[maj_class]
    maj_pct = (maj_count / n_total) * 100.0

    print(f"\n--- 1. DATASET CHARACTERISTICS (N = {n_total}) ---")
    print(f"  Ground Truth Distribution : Tier 0={counts[0]} ({counts[0]/n_total*100:.1f}%), "
          f"Tier 1={counts[1]} ({counts[1]/n_total*100:.1f}%), Tier 2={counts[2]} ({counts[2]/n_total*100:.1f}%)")
    print(f"  Majority Class Baseline   : {maj_pct:.1f}% (Always predicting Tier {maj_class})")

    # 3. AGREEMENT METRICS & BOOTSTRAP CIS
    exact_fn = lambda yt, yp: float(np.mean(np.array(yt) == np.array(yp)) * 100.0)
    tol_fn = lambda yt, yp: float(np.mean(np.abs(np.array(yt) - np.array(yp)) <= 1) * 100.0)

    exact_acc = exact_fn(y_true, y_pred)
    exact_ci = bootstrap_ci(y_true, y_pred, exact_fn)

    tol_acc = tol_fn(y_true, y_pred)
    tol_ci = bootstrap_ci(y_true, y_pred, tol_fn)

    qw_kappa = compute_quadratic_weighted_kappa(y_true, y_pred, num_classes=3)

    print(f"\n--- 2. AGREEMENT METRICS ---")
    print(f"  Exact Tier Agreement      : {exact_acc:.1f}% (95% CI: [{exact_ci[0]:.1f}%, {exact_ci[1]:.1f}%])")
    print(f"  One-Tier Tolerance Agree  : {tol_acc:.1f}% (95% CI: [{tol_ci[0]:.1f}%, {tol_ci[1]:.1f}%])")
    print(f"  Quadratic-Weighted Kappa  : {qw_kappa:.3f}")

    # 4. 3x3 CONFUSION MATRIX
    # Fixed-width ASCII confusion matrix terminal output
    matrix = np.zeros((3, 3), dtype=int)
    for gt, pred in zip(y_true, y_pred):
        if 0 <= gt < 3 and 0 <= pred < 3:
            matrix[gt, pred] += 1

    print(f"\n--- 3. 3x3 CONFUSION MATRIX ---")
    print("                           System Prediction")
    print("Ground Truth (EMA)      Tier 0    Tier 1    Tier 2     Total")
    for row_idx, label in enumerate(["Tier 0 (Low)", "Tier 1 (Moderate)", "Tier 2 (High)"]):
        row = matrix[row_idx]
        print(f"  {label:<18}   {row[0]:>6}    {row[1]:>6}    {row[2]:>6}     {sum(row):>5}")
    col_totals = matrix.sum(axis=0)
    print(f"  {'Total Pred':<18}   {col_totals[0]:>6}    {col_totals[1]:>6}    {col_totals[2]:>6}     {n_total:>5}")

    # 5. PER-PARTICIPANT BREAKDOWN
    participants = sorted(list(set(r["participant_id"] for r in paired)))
    print(f"\n--- 4. PER-PARTICIPANT BREAKDOWN ({len(participants)} Participants) ---")
    print(f"  {'Participant':<15} {'Role':<12} {'Windows':<10} {'Exact Agree':<15} {'1-Tier Agree':<15}")
    for p in participants:
        p_recs = [r for r in paired if r["participant_id"] == p]
        p_yt = [int(r["ground_truth_tier"]) for r in p_recs]
        p_yp = [int(r["system_assessment"]["tier"]) for r in p_recs]
        p_role = "Developer" if p_recs[0].get("is_developer", False) else "External"
        p_exact = np.mean(np.array(p_yt) == np.array(p_yp)) * 100.0
        p_tol = np.mean(np.abs(np.array(p_yt) - np.array(p_yp)) <= 1) * 100.0
        print(f"  {p:<15} {p_role:<12} {len(p_recs):<10} {p_exact:>5.1f}%          {p_tol:>5.1f}%")

    # 6. COHORT SAFETY RATES (WITH AND WITHOUT DEVELOPERS)
    # Separate developer from external cohort to audit confirmation bias
    def calc_safety_rates(records_subset: List[Dict[str, Any]]) -> Tuple[float, float, int, int]:
        sub_yt = [int(r["ground_truth_tier"]) for r in records_subset]
        sub_yp = [int(r["system_assessment"]["tier"]) for r in records_subset]
        negs = sum(1 for gt in sub_yt if gt in (0, 1))
        fps = sum(1 for gt, pr in zip(sub_yt, sub_yp) if gt in (0, 1) and pr == 2)
        pos = sum(1 for gt in sub_yt if gt == 2)
        fns = sum(1 for gt, pr in zip(sub_yt, sub_yp) if gt == 2 and pr in (0, 1))
        fpr = (fps / negs * 100.0) if negs > 0 else 0.0
        fnr = (fns / pos * 100.0) if pos > 0 else 0.0
        return fpr, fnr, negs, pos

    fpr_all, fnr_all, neg_all, pos_all = calc_safety_rates(paired)
    non_dev_recs = [r for r in paired if not r.get("is_developer", False)]
    fpr_ext, fnr_ext, neg_ext, pos_ext = calc_safety_rates(non_dev_recs) if non_dev_recs else (0.0, 0.0, 0, 0)
    dev_recs = [r for r in paired if r.get("is_developer", False)]
    fpr_dev, fnr_dev, neg_dev, pos_dev = calc_safety_rates(dev_recs) if dev_recs else (0.0, 0.0, 0, 0)

    print(f"\n--- 5. TIER 2 SAFETY ANALYSIS (With & Without Developers) ---")
    print(f"  Overall Cohort (N={n_total}):")
    print(f"    - False Positive Rate (FPR): {fpr_all:.1f}% ({neg_all} non-Tier 2 trials)")
    print(f"    - False Negative Rate (FNR): {fnr_all:.1f}% ({pos_all} Tier 2 trials)")
    if non_dev_recs:
        print(f"  External / Non-Developer Cohort (N={len(non_dev_recs)}):")
        print(f"    - False Positive Rate (FPR): {fpr_ext:.1f}% ({neg_ext} non-Tier 2 trials)")
        print(f"    - False Negative Rate (FNR): {fnr_ext:.1f}% ({pos_ext} Tier 2 trials)")
    else:
        print("  External Cohort: No non-developer records present.")
    if dev_recs:
        print(f"  Developer Cohort (N={len(dev_recs)}):")
        print(f"    - False Positive Rate (FPR): {fpr_dev:.1f}% ({neg_dev} non-Tier 2 trials)")
        print(f"    - False Negative Rate (FNR): {fnr_dev:.1f}% ({pos_dev} Tier 2 trials)")

    print("\n" + "=" * 75)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Evaluate EMA Accuracy")
    parser.add_argument("file", nargs="?", default=str(DEFAULT_EMA_DATA_PATH), help="Path to EMA records JSON file")
    args = parser.parse_args()
    evaluate(Path(args.file))
