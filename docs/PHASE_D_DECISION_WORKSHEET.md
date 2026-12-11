# Phase D Trigger-Rule Decision Worksheet (Pre-Collection Offline Template)

> **Status:** **`PENDING HUMAN`** — Offline analysis and worksheet ready; no live calibration data exists (`study_data/` empty, `docs/CALIBRATION_REPORT.md` absent). Do **not** populate human cells or alter `src/parlor/triggers.py` until **Phase B** (`check_face_signals.py` + `PILOT01` via `pilot_check.py`) and **Phase C** (`3–4` consenting calibration adults) finish and are reviewed by the team.  
> **Data-Separation Rule:** Phase D decisions use **only Phase C calibration data** summarized in `docs/CALIBRATION_REPORT.md`. Calibration participants must never appear in Phase E validation. Reserve `docs/CALIBRATION_REPORT.md` exclusively for genuine human observations.

---

## 1. Exact Production Policy & Replay Candidate Rules Checked in Checkout

### 1.1 Production Policy Verification (`src/parlor/triggers.py:12-141`)
`TriggerManager` exposes three sensitivity presets (`set_sensitivity`, `src/parlor/triggers.py:33-47`):
- **`balanced` (Default):** `consecutive_required = 3`, `cooldown_sec = 300.0` (`5.0 min`), `burnout_cycles_threshold = 15`, `ema_alpha = 0.3`.
- **`sensitive`:** `consecutive_required = 2`, `cooldown_sec = 180.0` (`3.0 min`), `burnout_cycles_threshold = 15`, `ema_alpha = 0.3`.
- **`conservative`:** `consecutive_required = 4`, `cooldown_sec = 450.0` (`7.5 min`), `burnout_cycles_threshold = 15`, `ema_alpha = 0.3`.

#### Exact Signal Interaction Rules in Balanced Mode (`triggers.py:70-141`, mirrored by `simulate_trigger_rule_on_session` in `analyze_calibration.py:197-274`)
Verified equivalent via **`tests/test_prepilot_contracts.py::test_calibration_simulator_matches_production_trigger_manager`**:
1. **Valid Tier `1` or Tier `2` (Elevated):** Updates `ema_stress_score = 0.30 * tier + 0.70 * prev_ema` and increments the **shared acute streak counter** (`consecutive_high_stress_count += 1`). **Tier `2` also increments the separate cumulative burnout counter** (`total_high_stress_cycles += 1`).
2. **Valid Tier `0` (Calm):** Updates `ema_stress_score` (`0.30 * 0 + 0.70 * prev_ema`) and resets `consecutive_high_stress_count = 0`, while **preserving `total_high_stress_cycles`** across calm windows.
3. **Tier `-1` (`insufficient_signal`) and Tier `-2` (`assessment_unavailable`):** Both return early (`insufficient_signal_held` / `assessment_unavailable_held`) **without updating `ema_stress_score`, without resetting or incrementing `consecutive_high_stress_count` or `total_high_stress_cycles`, and without firing**.
4. **Cooldown Interaction (`cooldown_sec = 300.0`):** Checked *after* updating counters/EMA and *before* firing (`triggers.py:122-125`). While cooldown is active, incoming valid windows continue updating streaks/EMA internally, while firing is suppressed (`cooldown_active`).
5. **Priority of Firing Checks (When Not in Cooldown):**
   - First checks cumulative burnout (`total_high_stress_cycles >= 15`) $\rightarrow$ fires `"burnout_warning"`, sets cooldown timestamp, resets **both** `consecutive_high_stress_count = 0` and `total_high_stress_cycles = 0`.
   - Next checks acute trigger (`consecutive_high_stress_count >= 3` **OR** smoothed-score shortcut `ema_stress_score >= 1.4`) $\rightarrow$ fires `"acute_stress"`, sets cooldown timestamp, and resets `consecutive_high_stress_count = 0` (`total_high_stress_cycles` stays intact unless `burnout_warning` fired).

### 1.2 Implementation Status of Candidate Alternatives in Current Checkout
| Candidate Rule | Codebase Implementation Status | Exact Implementation Location |
| :--- | :--- | :--- |
| **Current Production (`Balanced`, Tier >= 1, N=3, EMA >= 1.4, 300s CD, burnout=15 T2)** | **Implemented** in `TriggerManager` & calibration replay | `src/parlor/triggers.py:42-141`<br>`scripts/analyze_calibration.py:295` |
| **Sustained Tier >= 1 (N=3, 300s CD, No EMA Shortcut)** | **Implemented** in calibration replay (`include_ema_shortcut=False`) | `scripts/analyze_calibration.py:296` |
| **Sensitive Tier >= 1 (N=2, EMA >= 1.4, 180s CD)** | **Implemented** in `TriggerManager` & calibration replay | `src/parlor/triggers.py:39-41`<br>`scripts/analyze_calibration.py:297` |
| **Sustained Tier 2 Only (N=3, 300s CD, No EMA Shortcut)** | **Implemented** in calibration replay (`tier_min=2`) | `scripts/analyze_calibration.py:298` |
| **Conservative Tier >= 1 (N=4, EMA >= 1.4, 450s CD)** | **In `TriggerManager`, NOT yet in `analyze_calibration.py` replay list** | `src/parlor/triggers.py:36-38` (add 1 spec line in Phase D if selected) |
| **Per-User Calibration Score (`AU04 > Rest Med + 1.5*IQR` / Z-score)** | **Single-window reference check only (`analyze_calibration.py:638-649`); NOT YET implemented as a session persistence/cooldown replay rule or runtime trigger** | Requires Phase D implementation in `triggers.py` & `analyze_calibration.py` if selected |

---

## 2. Units, Replay vs. Confirmed UI Display, & Denominator Accounting

| Quantity | Exact Unit & Formula | How Gaps, Repeated Windows & Session Boundaries Affect Denominators |
| :--- | :--- | :--- |
| **Monitored Hours** | `sum((max_ts - min_ts) / 3600.0)` over valid timestamps in each `(participant_code, session_id)`. | Internal sensor gaps stay inside elapsed session span (`max_ts - min_ts`); sessions with `< 2` timestamps contribute `0.0 h`. Inter-session breaks between distinct sessions are never summed. |
| **Assessed Windows & Assessment Coverage** | `assessed_windows`: windows with `model_tier in {0, 1, 2}`. `coverage = assessed_windows / total_eligible_windows` (`%`). | Missing/blank sensors (`-1`), model/runtime abstentions (`-2`), and unassessed active rows (`None`) stay in denominator `total_eligible_windows` (`-1`/`-2` counted separately) and reduce coverage, without entering `assessed_windows`. Repeated/duplicate rows inflate raw counts until flagged/scrubbed during session QA (`pilot_check.py`). |
| **Recorded Trigger Flags** | Count of capture-time rows where `trigger_decision == True`. | Reflects live `TriggerManager` state active during data collection; not re-evaluated under counterfactual candidate rules. |
| **Replayed Alert Events** | Count of simulated fires emitted by `simulate_trigger_rule_on_session()` after persistence + cooldown. | Counters, `ema_score`, and cooldown timers **hard-reset at every `(participant_code, session_id)` boundary** so trailing streaks never bleed into subsequent sessions (`test_analyze_calibration_session_isolation_alerts_and_ema_separation`). |
| **Survey-Rated Blocks** | Count of post-block EMA submissions per `(participant_code, session_id, step)` paired chronologically `(prev_ts < win_ts <= ema_ts)`. | Repeated runs of the same step inside one session are bounded by the prior EMA timestamp in `(participant_code, session_id, step)`; unsubmitted blocks produce no self-report block denominator. |
| **Replayed Alert vs. Confirmed UI Display** | **Replayed alert** = simulated fire from offline JSONL replay. **Confirmed UI display** = actual unblinded intervention card rendered in Chrome DOM. | **Critical Distinction:** During Study Mode calibration/validation, `STUDY_SESSION_ACTIVE` **blinds UI pop-up cards** to prevent participant bias. Offline replay events and `trigger_decision` flags measure server-side policy firing readiness—never visual card delivery during Study sessions (live card rendering is verified separately in unblinded diagnostics traces such as `evidence/controlled_vector_trace.json`). |

---

## 3. Side-by-Side Candidate Comparison Matrix (Populated Only After Phase C)

Run `.\.venv\Scripts\python.exe scripts\analyze_calibration.py` once `3–4` calibration participants complete Study Mode to populate every cell from `docs/CALIBRATION_REPORT.md`:

| Candidate Rule | Alert Events / Monitored Hr | Alerts During Rest (`Task-Condition`) | Alerts Paired to Calm Self-Report (`Tier 0`) | Elevated Self-Report Blocks (`Tier >= 1`) w/ No Alert | Assessment Coverage (%) | Between-Participant Variation (Min–Max / IQR Across Persons) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Current Production Balanced** (`Tier >= 1`, `N=3` or `EMA >= 1.4`, `300s` CD, burnout=`15` T2) *[Implemented]* | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` |
| **Sustained Tier >= 1, No EMA Shortcut** (`Tier >= 1`, `N=3`, `300s` CD) *[Implemented replay]* | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` |
| **Sensitive Tier >= 1** (`Tier >= 1`, `N=2` or `EMA >= 1.4`, `180s` CD) *[Implemented]* | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` |
| **Sustained Tier 2 Only** (`Tier == 2`, `N=3`, `300s` CD, No EMA) *[Implemented replay]* | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` |
| **Conservative Tier >= 1** (`Tier >= 1`, `N=4`, `450s` CD) *[In `triggers.py`; add replay line if evaluated]* | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` |
| **Per-User Calibrated Z/IQR Score** *[Single-window check only; requires Phase D implementation if selected]* | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` |

### Per-Participant Check Table (`N = 3–4` Calibration Adults, Disjoint from Pilot & Validation)
| Participant Code | Valid Sessions Included | Monitored Hours | Valid Assessment Coverage (%) | Balanced Alerts (/ Hr) | Rest Alerts (`Calm EMA?`) | Median Rest $\rightarrow$ Stressor `AU04` / Vocal Delta | Notes / Reruns |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- | :--- |
| `CAL01` | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` |
| `CAL02` | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` |
| `CAL03` | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` |
| `CAL04` *(if enrolled)* | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` | `PENDING HUMAN` |

---

## 4. Pre-Locked Selection Procedure (Before Viewing Any Validation Data)

1. **Check Signal Separation First:** Inspect per-participant distributions and Cohen's `d` (`Rest` vs `Stressor`) across `AU04`, `AU07`, and vocal features in `docs/CALIBRATION_REPORT.md` to confirm effects are consistent across participants rather than single-subject artifacts.
2. **Inspect Model Tier Behavior:** Record how frequently real participants actually trigger `Tier 1` vs `Tier 2` windows. (Synthetic sweeps reached `Tier 2` only at extreme multi-modal activation `AU04 >= 0.97`, `+90 Hz`, `Vocal Tension >= 0.94`.)
3. **Compare False Alarms vs. Missed Elevations:** Compare candidates primarily on `Alerts Paired to Calm Self-Report`, `Alerts During Rest`, and `Elevated Self-Report Blocks with No Alert` per monitored hour, inspecting **between-participant spread** rather than pooled averages alone.
4. **Select & Lock Before Phase E:** Retaining the **current Production Balanced rule** is explicitly a valid outcome if sustained Tier 1/2 yields acceptable rest stability or if `N=3–4` evidence is sparse/ambiguous (documenting the observed uncertainty explicitly). Any threshold edits occur **only in Phase D** after written team sign-off citing `docs/CALIBRATION_REPORT.md`, re-verifying replay parity, sweep, and live WS triggering **before** unblinding or collecting Phase E validation data.

- **Locked Decision (`Retain Current Balanced` / `Sustained Tier>=1 No EMA` / `Per-User Rule` / `Keep Tier 2 Rare`):** `PENDING HUMAN`
- **Tradeoff & Uncertainty Summary:** `PENDING HUMAN`
- **Team Sign-Off & Date:** `PENDING HUMAN`
