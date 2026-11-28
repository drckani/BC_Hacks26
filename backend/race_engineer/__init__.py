"""FSAE Race Engineer Platform — backend package.

Development layout note
-----------------------
The monorepo intentionally needs no packaging step: the strategy package lives
in ``/strategy`` and is imported directly. This bootstrap makes ``fsae_strategy``
resolvable for `uvicorn`, `pytest` and scripts without requiring a
``PYTHONPATH`` incantation, while remaining a no-op once the package is
installed (``find_spec`` succeeds and the path entry is skipped).
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_STRATEGY_ROOT = Path(__file__).resolve().parents[2] / "strategy"
if _STRATEGY_ROOT.is_dir() and importlib.util.find_spec("fsae_strategy") is None:
    sys.path.insert(0, str(_STRATEGY_ROOT))

__version__ = "1.0.0"
