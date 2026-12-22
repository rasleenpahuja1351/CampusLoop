"""Shared paths for data and trained artifacts (override with env vars)."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get("CAMPUSLOOP_DATA_DIR", ROOT / "data" / "out"))
ARTIFACTS = Path(os.environ.get("CAMPUSLOOP_ARTIFACTS_DIR", ROOT / "artifacts"))
