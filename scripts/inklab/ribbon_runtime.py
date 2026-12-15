"""Serialize the column reader without executable model objects."""

from ctypes import CDLL, c_size_t, c_float, POINTER, c_double, c_ubyte
from pathlib import Path
import numpy as np

from panel_context import read_json
from ribbon_eye import FOLDER
from sources import hash_of


def tensor_data(root, name="mixture", width=None, layers=None):
    file = root / FOLDER / (name + ".npz")
    if width is None:
        meta = read_json(file.with_suffix(".json"))
        assert hash_of(file) == meta["sha"]
        width = meta["width"]
        layers = meta["dilation"]
    assert width > 0 and width % 16 == 0
    items = [np.array([width, len(layers)])]
    with np.load(file) as f:
        used = []

        def add(k):
            items.append(f[k])
            used.append(k)

        def module(k):
            for s in ("weight", "bias"):
                add(k + "." + s)

        add("phase")
        module("entry")
        for j, delta in enumerate(layers):
            items.append(np.array([delta]))
            for k in ("norm", "first", "second"):
                module(f"net.{j}." + k)
        module("norm")
        module("masks")
        assert sorted(used) == sorted(f.files)
    return np.concatenate([p.ravel() for p in items]).astype("<f4")


def array(point, shape):
    if not point:
        raise ValueError("no result")
    return np.ctypeslib.as_array(point, shape)


class Runtime:
    def __init__(self, root, params):
        self.lib = lib = CDLL(str((Path(root) / FOLDER / "desk.so").resolve()))
        lib.values.argtypes = [c_size_t]
        lib.values.restype = POINTER(c_float)
        for name, ty in [
            ("install", c_size_t),
            ("lens", POINTER(c_float)),
            ("page", POINTER(c_ubyte)),
            ("traces", POINTER(c_double)),
        ]:
            getattr(lib, name).argtypes = []
            getattr(lib, name).restype = ty
        lib.develop.argtypes = [c_size_t]
        lib.develop.restype = c_size_t
        array(lib.values(params.size), params.shape)[:] = params
        if not lib.install():
            raise ValueError("invalid network")

    def infer(self, x):
        array(self.lib.values(x.size), x.shape)[:] = x
        return array(self.lib.lens(), (96, 96)).copy()

    def __call__(self, ink, axes=3):
        lib = self.lib
        assert ink.shape == (128, 128) and ink.dtype == np.uint8
        array(lib.page(), ink.shape)[:] = ink
        n = lib.develop(axes)
        if n > 1812 or n % 151:
            raise ValueError("broken profile")
        if not n:
            return np.empty((0, 151))
        return array(lib.traces(), (n // 151, 151)).copy()
