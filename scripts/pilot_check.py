#!/usr/bin/env python3
"""Pilot Gate Wrapper CLI (`scripts/pilot_check.py`).

Evaluates one full 12-minute Study Mode session JSONL under `study_data/` and
prints: windows per step, face_detected fraction, speech_detected fraction,
fraction of windows with non-zero vocal fields, distinct tiers seen,
duplicate-row count, and PASS or FAIL against stated thresholds.

REQUIRES HUMAN to run the 12-minute Study Mode pilot session first.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from check_pilot_gate import THRESHOLDS, evaluate_pilot_gate, main  # noqa: E402,F401


if __name__ == "__main__":
    sys.exit(main())
