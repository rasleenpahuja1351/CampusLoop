"""LightGBM forecasters. Importing this package first makes sure LightGBM can find OpenMP.

LightGBM's Linux wheel needs the system library libgomp.so.1, which Vercel's Python runtime does not have.
scikit-learn ships its own copy under a private name, so when the system one is missing we load that copy
under the name LightGBM asks for. Anywhere libgomp is installed (Docker, most PCs) this does nothing.
"""
from __future__ import annotations

import ctypes
import logging
import sys
import tempfile
from importlib.util import find_spec
from pathlib import Path

log = logging.getLogger("campusloop.ml")


def _ensure_libgomp() -> None:
    if not sys.platform.startswith("linux"):
        return
    try:
        ctypes.CDLL("libgomp.so.1", mode=ctypes.RTLD_GLOBAL)
        return
    except OSError:
        pass
    try:
        libs = Path(find_spec("sklearn").origin).parent.parent / "scikit_learn.libs"
        src = next(libs.glob("libgomp-*.so*"))
        private, wanted = src.name.encode() + b"\0", b"libgomp.so.1\0"
        with tempfile.NamedTemporaryFile(prefix="libgomp-", suffix=".so.1", delete=False) as f:
            f.write(src.read_bytes().replace(private, wanted.ljust(len(private), b"\0")))
        ctypes.CDLL(f.name, mode=ctypes.RTLD_GLOBAL)
        Path(f.name).unlink()  # stays loaded in this process
    except Exception as e:  # noqa: BLE001
        log.warning("OpenMP library not found, forecasts will be unavailable: %s", e)


_ensure_libgomp()
