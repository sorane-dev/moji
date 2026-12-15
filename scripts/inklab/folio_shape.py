"""Sensitivity to ink amount, location and line width in book contrasts.

Use the frozen book-style observer only as a probe under distribution
shift. Normalize each glyph independently (no paired information, no
template and no learned scale). Retain the real-to-real control.
"""

import argparse
from pathlib import Path
import json
from time import monotonic
import cv2
import numpy as np
from skimage.morphology import skeletonize

from folio_data import load
from folio_eye import describe, read_eye
from folio_proofs import path, checked
from folio_scale import charts, scale
from score_folio import compare, blocks
from sources import ROOT, hash_of

cv2.setNumThreads(1)
DIRECTIONS = np.indices((64, 64))[::-1].reshape(2, -1).astype(np.float64)


def level(im, center=True, number=512):
    # Rank the signed distance field; use softened ink and the raster
    # position to break ties deterministically. Each bitmap has exactly
    # the same number of black pixels. No image is selected by the model.
    mask = (im >= 128).astype(np.uint8)
    if center:
        if not mask.any():
            raise ValueError("empty input")
        center_of_mass = DIRECTIONS @ mask.ravel() / mask.sum()
        dx, dy = 31.5 - center_of_mass
        mask = cv2.warpAffine(
            mask, np.array([[1, 0, dx], [0, 1, dy]]), (64, 64), flags=cv2.INTER_NEAREST
        )

    def dist(t):
        return cv2.distanceTransform(t, cv2.DIST_L2, 5)

    z = dist(mask) - dist(1 - mask)
    # Smoothing suppresses stair-step corners, without an extra
    # size estimate or a global grayscale input.
    rank = cv2.GaussianBlur(z, (0, 0), 0.85).ravel()
    idx = np.argsort(-rank, kind="stable")[:number]
    out = np.zeros(4096, np.uint8)
    out[idx] = 255
    return out.reshape(64, 64)


def bone(im):
    # Equal radius at every point of a one-pixel thinning.
    mask = skeletonize(im >= 128)
    return cv2.dilate(
        mask.astype(np.uint8) * 255, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    )


NORMALIZERS = {"mass": level, "fixed_width": bone}


def assess(root, split, trials, seed, methods, conditions):
    t = monotonic()
    proofs, _ = checked(root, split)
    source = path(root, split)
    data, meta = load(root, split, True)
    keys = np.arange(meta["queries"])
    assert all(np.array_equal(g["keys"], keys) for g in proofs.values())
    eye = read_eye(root)
    result = dict(
        seed=seed,
        trials=trials,
        proofs=hash_of(source / "ready.json"),
        split=split,
        eye=hash_of(root / "folio-eye/model.safetensors"),
        methods={},
    )
    for condition in conditions:
        func = NORMALIZERS[condition]
        results = result["methods"][condition] = {}
        for name in ["real", *(methods or list(proofs))]:
            images = data["ink"] if name == "real" else proofs[name]["ink"]
            mat = np.stack([func(im) for im in images])
            if condition == "mass":
                assert (mat.sum((1, 2)) == 512 * 255).all()
            desc = describe(eye, mat, True)
            if name == "real":
                target = desc
                actual = [charts(k, data, keys, target) for k in (0, 1)]
            levels = results[name] = {}
            for k, kind in enumerate(("kana", "kanji")):
                view = charts(k, data, keys, desc)
                general = (
                    compare(desc, target, blocks(data, keys, k), blocks(data, keys, k), k)
                    if name != "real"
                    else compare(
                        desc, target, blocks(data, keys, k, 0), blocks(data, keys, k, 1), k
                    )
                )
                levels[kind] = dict(whole=general, sizes=scale(actual[k], view, trials, seed))
            print(
                condition,
                name,
                [
                    [
                        round(v["whole"]["pairs"] * 21, 1),
                        v["whole"]["contrast"],
                        *[round(t1["mean"], 3) for t1 in v["sizes"].values()],
                    ]
                    for v in levels.values()
                ],
                round(monotonic() - t, 1),
                flush=True,
            )
    (source / "shape.json").write_text(json.dumps(result, indent=1, allow_nan=False) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--split", choices=["val", "test"], default="test")
    p.add_argument("--trials", type=int, default=1024)
    p.add_argument("--seed", type=int, default=511180)
    p.add_argument("--methods", nargs="+")
    p.add_argument("--conditions", nargs="+", choices=list(NORMALIZERS), default=list(NORMALIZERS))
    assess(**vars(p.parse_args()))
