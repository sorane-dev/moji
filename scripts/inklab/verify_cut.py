"""Numerical checks of boundary derivatives with both signs of winding."""

from argparse import ArgumentParser
from pathlib import Path
from fontTools.pens.areaPen import AreaPen
import numpy as np
import torch

from cut_geometry import prepare, paths_from
from cut_gradient import Boundary
from elastic_curves import Contours, Form
from sources import ROOT, fonts


def tensors(v, device="cpu"):
    x, z, adj, view, base = [
        torch.as_tensor(v[k], device=device).unsqueeze(0)
        for k in ["x", "geo", "adj", "view", "base"]
    ]
    m = torch.ones_like(x[:, :, 0], dtype=torch.bool)
    return x, z, adj.long(), m, view, base


def rectangles():
    from cut_motion import outline_info, positive_links, freetype_motion
    from cut_space import pairs, protect
    from cut_style import miter_motion
    from cut_model import Pressure

    rng = np.random.default_rng(751)
    for transpose in (False, True):
        for flip in (1, -1):

            def rect(z):
                points = np.asarray(
                    [[z, 20.0], [z + 7.0, 20.0], [z + 7.0, 108.0], [z, 108.0]], float
                )[::flip]
                if transpose:
                    points = points[:, ::-1]
                return (("moveTo", "lineTo", "lineTo", "lineTo", "closePath"), points.copy())

            item = prepare([rect(45.0), rect(55.0)])
            x = item["x"].astype(float)
            mat, r, white, info = pairs(item, detail=True)
            from cut_rays import observe, labels
            from print_data import distance
            from elastic_curves import render

            cov, view, center, u = observe(info, np.flatnonzero(white))
            measured = labels(center, u, cov[:, 0], np.zeros(16), distance(item["img"]))
            assert abs(np.median(measured) - 3.0) < 0.07
            assert white.sum() > 45 and (~white).sum() > 90
            assert abs(np.median(r[white]) - 3.0) < 0.04
            assert abs(np.median(r[~white]) - 7.0) < 0.04
            assert np.allclose(mat @ x.ravel(), r)
            condition = np.zeros(16)
            condition[:2] = 2.0
            step = miter_motion(item["base"], x, condition, "direction")
            native = freetype_motion(x, *outline_info(item), condition)
            assert np.max(abs(native - step)) < 0.01
            full = render(x + step, *outline_info(item))
            shut = labels(center, u, cov[:, 0], condition, distance(full))
            assert np.median(shut) < 0.0

            # The proposed thickness closes the gap. A guarded proposal
            # should preserve it where the two long parallel stems meet.
            def clearance(v):
                return np.min((r + mat @ v.ravel())[white])

            fixed = protect(item, step, "clear")
            print("parallel", transpose, flip, len(r), clearance(step), clearance(fixed))
            assert clearance(step) < -0.90 and clearance(fixed) > 0.75
            j = item["adj"][:, 1]
            for sigma in (1, 20, 100):
                d = positive_links(x, j, rng.normal(size=x.shape) * sigma)
                y = x + d
                assert ((y[j] - y) * (x[j] - x) + 1.0e-6 >= 0.14 * (x[j] - x) ** 2).all()
                assert np.allclose((y[j] - y)[x == x[j]], 0.0)
            with torch.inference_mode():
                net = Pressure()
                args = tensors(item)
                zero = net(*args, torch.zeros((1, 16)), torch.zeros(1))
                assert float(zero.abs().max()) == 0.0


def checks(root=ROOT, device="cpu"):
    rectangles()
    # f=1. The exact weighted area is given by the line integral of x dy-y dx.
    # Its derivative for a smooth vector field is integrated on an independent
    # exact function of the unrounded cubic controls.
    rng = np.random.default_rng(121)
    fn = Boundary(8).to(device)
    errors = []
    for name in ["NotoSansCJK-Regular", "ShipporiMincho-Regular", "KleeOne-Regular"]:
        face = Contours(fonts(root)[name])
        for c in "日雲あネ":
            paths = face.get(c)
            a = prepare(paths)
            x, g, adj, mask, _, _ = tensors(a, device)
            assert (g[..., 44] == a["sign"]).all()
            form = Form(paths)
            mapped = Form(paths_from(a, paths, a["x"]))
            assert np.max(np.abs(mapped.x - form.x)) < 1.0e-4
            zero = torch.zeros((1, 128, 128), dtype=torch.uint8, device=device)
            x = x.requires_grad_()
            variation, _ = fn(x, g, adj, mask, zero, 0.25)
            variation.sum().backward()
            r, v = fn.points(x.detach(), g, adj, mask)
            total = float(torch.linalg.vector_norm(v, dim=-1).sum())
            grad = x.grad[0].cpu().numpy() * total
            # Independent analytic integral from fontTools.
            axis = (a["x"] - 64.0) / 32.0 + rng.normal(size=a["x"].shape) * 0.5
            delta = 0.002

            def area(t):
                pen = AreaPen()
                for ops, pts in form.write(form.x + t * axis):
                    j = 0
                    for cmd in ops:
                        k = {"moveTo": 1, "lineTo": 1, "curveTo": 3, "closePath": 0}[cmd]
                        getattr(pen, cmd)(*map(tuple, pts[j : j + k]))
                        j += k
                    assert j == len(pts)
                return pen.value * form.sign

            actual = (axis * grad).sum()
            numeric = (area(delta) - area(-delta)) / (2 * delta)
            # Isotropic dilation doubles area to first order.
            ref = 2 * a["area"]
            exact = (grad * (a["x"] - 64.0)).sum()
            err = np.array(
                [
                    abs(actual - numeric) / max(1.0, abs(numeric)),
                    abs(ref - exact) / ref,
                    abs(a["area"] - (r * v).sum().item() * 0.5) / a["area"],
                ]
            )
            print(name, c, round(actual, 4), round(numeric, 4), err, flush=True)
            errors.append(err)
        face.close()
    peak = np.max(errors, axis=0)
    print("max", peak)
    assert (peak < np.array([0.0001, 0.00004, 0.00004])).all()


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    checks(**vars(p.parse_args()))
