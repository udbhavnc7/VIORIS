"""Single source of truth for the local data directory.

``VIORIS_DATA_DIR`` is the canonical override. A handful of older connector
modules read the misspelled ``VIORUS_DATA_DIR``; that spelling is still honoured
as a fallback so existing local setups keep working. When neither is set we use
``vioris_data`` relative to the current working directory, matching the
original runtime.
"""

from __future__ import annotations

import os
from pathlib import Path

CANONICAL_ENV = "VIORIS_DATA_DIR"
LEGACY_ENV = "VIORUS_DATA_DIR"
DEFAULT_DIR = "vioris_data"


def data_dir() -> Path:
    """Return the configured data directory (not guaranteed to exist)."""
    raw = os.getenv(CANONICAL_ENV) or os.getenv(LEGACY_ENV) or DEFAULT_DIR
    return Path(raw)


def data_path(*parts: str) -> Path:
    """Return a path inside the configured data directory."""
    return data_dir().joinpath(*parts)
