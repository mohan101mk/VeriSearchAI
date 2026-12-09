"""Faithfulness benchmark for VeriSearch.

Run from the repository root with the backend's environment::

    uv run --project backend python -m evals.run_benchmark --smoke

The harness imports the backend package (``app``) directly, so the backend
directory is put on ``sys.path`` here.
"""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
