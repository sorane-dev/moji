"""Screen slope proposals without replacing the original GJ catalogue."""

import argparse
from pathlib import Path

import numpy as np
from comparison import read
from edit_proof import build, screen
from prepare import digest
from stem_data import ROOT, dataset, geometry
from stem_study import MODES, RATE, scores
from terminal_data import source

NAME = "angles"
NEAR = 1.5


def rewrite(pen, level):
    data = geometry(pen)
    if (
        data is None
        or data[3] == data[4]
        or not np.isfinite(level)
        or not 0 < level < 200
    ):
        raise ValueError("only an oblique stem may be projected")
    fields = pen.split(":")
    minor = 4 - data[0]
    fields[minor] = fields[minor + 2] = f"{level:.2f}".rstrip("0").rstrip(".")
    return ":".join(fields)


def pool(root, expanded=False):
    rows, lines, _, _ = source(root, "gj")
    _, info, keep, ids = dataset(root, "gj")
    key, cut, proposals = scores(root, "gj")
    if ids != [r["id"] for r in rows] or info[:, -1].any():
        raise ValueError("misidentified slope subjects")
    plan = read(root / ROOT / "decision.json")
    limits = {k: plan["calibration"][k][str(RATE)]["cut"] for k in MODES}
    trials = []
    for j in np.flatnonzero(keep):
        gid, index, axis, a, b, h, z = info[j, :7]
        gid, index, axis = map(int, (gid, index, axis))
        level, score = proposals[key][j, :2]
        yes = [k for k in MODES if proposals[k][j, 1] > limits[k]]
        if (
            score <= 0
            and not yes
            and not (expanded and any(proposals[k][j, 1] > 0 for k in MODES))
        ):
            continue
        before = lines[gid]
        parts = before.split("$")
        pen = parts[index]
        if geometry(pen) != (axis, a, b, h, z):
            raise ValueError("misaligned line")
        centers = [level] if not expanded else [proposals[k][j, 0] for k in MODES]
        candidates = [
            center + q
            for center in centers
            for q in (0.0, -0.5, 0.5, -1.0, 1.0, -NEAR, NEAR)
        ]
        candidates.extend(
            x for x in (h, z, (h + z) / 2) if min(abs(x - v) for v in centers) <= NEAR
        )
        direction = "縦画" if axis else "横画"
        for value in sorted({round(float(x), 2) for x in candidates if 0 < x < 200}):
            new = rewrite(pen, value)
            changed = parts.copy()
            changed[index] = new
            trials.append(
                {
                    "trial": int(j),
                    "master": gid,
                    "id": ids[gid],
                    "pen": index,
                    "cursive": bool(rows[gid]["cursive"]),
                    "operator": "stem",
                    "axis": axis,
                    "span": [a, b, h, z],
                    "prior": [pen],
                    "new": new,
                    "original": before,
                    "candidate": "$".join(changed),
                    "score": float(score),
                    "strong": bool(score > cut),
                    "models": yes,
                    "predicted": float(level),
                    "projected": value,
                    "caption": f"{direction}　{index + 1}画目の傾き　{abs(h - z):.1f} → 0",
                }
            )
    return trials


def roi(rows, s):
    a, b, h, z = np.asarray([r["span"] for r in rows])[:, :, None, None].transpose(
        1, 0, 2, 3
    )
    at = np.asarray([r["projected"] for r in rows])[:, None, None]
    vertical = np.array([r["axis"] for r in rows])[:, None, None] == 1
    v = (np.arange(s) + 0.5) * 200 / s
    u = np.where(vertical, v[:, None], v[None, :])
    w = np.where(vertical, v[None, :], v[:, None])
    before = h + (z - h) * (u - a) / (b - a)
    return (u >= a) & (u <= b) & (np.minimum(abs(w - before), abs(w - at)) <= 8.0)


def run(root, proof_only, expanded=False):
    folder = root / ROOT / (NAME + "-union" if expanded else NAME)
    params = {
        "plan": digest(root / ROOT / "decision.json"),
        "scores": digest(root / ROOT / "gj/scores.json"),
        "radius": NEAR,
        "name": NAME,
    }
    if expanded:
        params["search"] = list(MODES)
    if not proof_only:
        screen(root, folder, pool(root, expanded), params, roi)
    build(
        root,
        folder,
        params,
        "文選明朝の傾きを比較する",
        "9か所の断面から画の中心位置を推定した未承認の案です。原字で意図的に傾けた画を水平・垂直にしていないか確認できます。",
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--proof-only", action="store_true")
    p.add_argument("--expand", action="store_true")
    a = p.parse_args()
    run(a.root, a.proof_only, a.expand)
