"""Native quadratic checks on integer TrueType outlines and expanded IUP vectors."""

from __future__ import annotations

import ctypes
import os
import subprocess
import tempfile
from functools import cache
from pathlib import Path

import numpy as np


@cache
def library():
    # Build once per interpreter. Never load a stale binary from the current directory.
    root = Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / "gothic_geometry.so"
        subprocess.run(
            [
                os.environ.get("CXX", "c++"),
                "-std=c++20",
                "-O3",
                "-fPIC",
                "-shared",
                "-I",
                str(root.parent),
                str(root / "gothic_geometry.cc"),
                "-o",
                str(out),
            ],
            check=True,
        )
        lib = ctypes.CDLL(str(out))
        shape = [ctypes.c_void_p] * 3 + [ctypes.c_int] * 2
        lib.hits.argtypes = shape
        lib.hits.restype = ctypes.c_int
        lib.protect.argtypes = [
            *shape,
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
        ]
        lib.protect.restype = ctypes.c_int
        return lib


class Outline:
    def __init__(self, glyph):
        self.xy = np.ascontiguousarray(glyph.coordinates, dtype=np.float64)
        self.flags = np.ascontiguousarray(glyph.flags, dtype=np.uint8)
        self.ends = np.ascontiguousarray(glyph.endPtsOfContours, dtype=np.int32)
        n = len(self.xy)
        if (
            not 0 < n <= 65535
            or self.xy.shape != (n, 2)
            or self.flags.shape != (n,)
            or self.ends.ndim != 1
            or not len(self.ends)
            or self.ends[0] < 0
            or self.ends[-1] != n - 1
            or np.any(np.diff(self.ends) <= 0)
            or not np.isfinite(self.xy).all()
        ):
            raise ValueError("Invalid simple TrueType outline")
        self.args = (
            self.xy.ctypes.data,
            self.flags.ctypes.data,
            self.ends.ctypes.data,
            n,
            len(self.ends),
        )

    def hits(self):
        """A negative result denotes a degenerate contour."""
        return library().hits(*self.args)

    def protect(self, delta, side, steps, *, edit=False):
        if (
            delta.dtype != np.float64
            or delta.shape != self.xy.shape
            or not delta.flags.c_contiguous
            or (edit and not delta.flags.writeable)
            or not np.isfinite(delta).all()
            or side not in (0, 1)
            or not 1 <= steps <= 10000
        ):
            raise ValueError("Invalid motion vector or axis")
        return library().protect(*self.args, delta.ctypes.data, side, steps, int(edit))
