"""Interchangeable ways to turn planned paths into ink, with editable radii."""

from functools import lru_cache
import numpy as np
import torch

import brush
import nib
import sweep
from prior import to_mask

METHODS = ("nib", "sweep", "curve", "hybrid", "brush")
MIX = 0.45


@lru_cache(maxsize=6)
def get_model(root, device, method):
    return {"nib": nib.load_nib, "sweep": sweep.load_sweep, "brush": brush.load_brush}[method](
        root, device
    )


def combine(field, imprint, ratio=MIX):
    # Keep a similar derivative at the half-tone threshold. Truncating the
    # distance influence keeps a local disagreement from filling a whole gap.
    a = np.clip(field, -1.8, 1.8)
    b = np.clip((imprint - 0.47) * 3.7, -1.8, 1.8)
    return to_mask((1.0 - ratio) * a + ratio * b)


def generate(root, lines, settings, mode, methods, device="cpu", seeds=None, steps=14, extra=False):
    if not set(methods).issubset(METHODS):
        raise ValueError("生成法を確認してください")
    output = {}
    laws = None
    meta = {}
    if "nib" in methods or "hybrid" in methods:
        f = nib.draw(get_model(root, device, "nib"), lines, settings, mode)
        if "nib" in methods:
            output["nib"] = to_mask(f)
        if extra:
            meta["field"] = f
    if "sweep" in methods or "hybrid" in methods or "curve" in methods:
        val, laws = sweep.render(
            get_model(root, device, "sweep"), lines, settings, mode, detail=True
        )
        if "sweep" in methods:
            output["sweep"] = sweep.to_ink(val)
        if "curve" in methods or "hybrid" in methods:
            from sweep_curve import fields

            dense = np.stack(
                [
                    [
                        fields(row[j], floor=0.84 + 0.23 * w).sum(0)
                        for j, (_, w) in enumerate(settings)
                    ]
                    for row in laws
                ]
            )
            if "curve" in methods:
                output["curve"] = sweep.to_ink(dense)
            if "hybrid" in methods:
                val = dense
        if "hybrid" in methods:
            output["hybrid"] = combine(f, val)
        if extra:
            meta["density"] = val
    if "brush" in methods:
        if seeds is None:
            raise ValueError("生成には乱数の開始番号が必要です")
        output["brush"] = brush.render(
            get_model(root, device, "brush"), lines, settings, mode, seeds, steps
        )
    return output, laws, meta


@torch.inference_mode()
def layered(law, n=256, factor=10, smooth=True, weight=0.0):
    p = torch.as_tensor(law, dtype=torch.float32)[None]
    if p.ndim != 4 or p.size(-1) != 4 or not 1 <= p.size(1) <= 42 or p.size(2) != 20:
        raise ValueError("各画を20点の中心座標と縦横の広がりで指定してください")
    if (
        not torch.isfinite(p).all()
        or p[..., :2].abs().max() > 360
        or not ((p[..., 2:] >= 0.08) & (p[..., 2:] <= 40)).all()
    ):
        raise ValueError("筆の位置か広がりが範囲外です")
    mask = torch.ones(p.shape[:2], dtype=torch.bool)
    if smooth:
        from sweep_curve import fields

        stacks = fields(p[0].numpy(), n=n, floor=0.84 + 0.23 * weight)
    else:
        stacks = sweep.imprint(p, mask, n=n, factor=factor, layered=True)[0].numpy()
    return sweep.to_ink(stacks, n), sweep.to_ink(stacks.sum(0), n)
