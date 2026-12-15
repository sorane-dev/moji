"""Signed ink in em coordinates. CPU raster kernel, differentiable once."""

import subprocess
import tempfile
from ctypes import CDLL, c_int, c_size_t, c_void_p
from functools import lru_cache
from pathlib import Path

import numpy as np
import torch
from sources import HERE


@lru_cache(maxsize=1)
def rust():
    with tempfile.TemporaryDirectory() as temp:
        lib = Path(temp) / "flux.so"
        subprocess.run(
            [
                "rustc",
                "--edition=2024",
                "-O",
                "--crate-type",
                "cdylib",
                str(HERE / "nest_flux.rs"),
                "-o",
                str(lib),
            ],
            check=True,
        )
        fn = CDLL(str(lib)).contour_flux
        fn.argtypes = (c_size_t,) * 4 + (c_void_p,) * 4
        fn.restype = c_int
        return fn


def integrate(points, flags, n=64, steps=6, adjoint=None):
    v = np.require(points, dtype=np.float32, requirements=["C", "A"])
    op = np.require(flags, dtype=np.uint8, requirements=["C", "A"])
    m, stride = op.shape
    if v.shape != (m, stride, 2) or not 0 < steps <= 128 or not 0 < n <= 4096:
        raise ValueError("invalid shapes")
    g = None
    if adjoint is None:
        image = np.empty((m, n, n), np.float32)
    else:
        image = np.require(adjoint, dtype=np.float32, requirements=["C", "A"])
        if image.shape != (m, n, n):
            raise ValueError("invalid cotangent")
        g = np.empty_like(v)
    if (
        rust()(
            m,
            stride,
            n,
            steps,
            v.ctypes.data,
            op.ctypes.data,
            image.ctypes.data,
            None if g is None else g.ctypes.data,
        )
        != 1
    ):
        raise ValueError("malformed contour or nonfinite coordinates")
    return image if g is None else g


class Flux(torch.autograd.Function):
    @staticmethod
    def forward(ctx, x, flags, n, steps):
        ctx.xy = x.detach().to(device="cpu", dtype=torch.float32).numpy()
        ctx.op = flags.detach().cpu().numpy()
        ctx.args = (n, steps)
        y = integrate(ctx.xy, ctx.op, n, steps)
        return torch.from_numpy(y).to(x.device)

    @staticmethod
    def backward(ctx, grad):
        z = integrate(ctx.xy, ctx.op, *ctx.args, grad.detach().cpu().numpy())
        return torch.from_numpy(z).to(grad.device), None, None, None


def raster(x, flags, n=64, steps=6):
    return Flux.apply(x, flags, n, steps)


def pack(data, ids):
    ix = np.concatenate([np.arange(data.loop[k], data.loop[k + 1]) for k in ids])
    op = 1 + 2 * data.anchor[ix]
    op[np.cumsum([data.loop[k + 1] - data.loop[k] for k in ids]) - 1] |= 4
    return data.coords[ix].astype("float32") * 0.001, op
