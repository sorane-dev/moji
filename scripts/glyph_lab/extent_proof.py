"""Fonts for blinded endpoint restoration and screened catalogue proposals."""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
from edit_proof import build, screen
from extent_data import GROUP, MIN_LENGTH, geometry, replace
from extent_net import MODES
from extent_sites import read_sites
from extent_study import EXPLORE, RATE, alternatives, known, learn, report
from metrics import save_json
from outline import compile_otf
from prepare import digest
from quality import SIZES, compare
from style_review import STYLES
from terminal_data import source

MARGIN = 9.0
CHUNK = 192


def pool(root, key, expand):
    data = read_sites(root, key, "gj")
    predictions = alternatives(data, learn(root, key)[0])
    docs = report(root, key)
    scores, proposed = predictions["match"]
    cuts = docs["thresholds"]["match"]
    low, high = cuts[str(EXPLORE)], cuts[str(RATE)]
    rows, lines, _, _ = source(root, "gj")
    items = []
    for j, d in zip(*np.where(scores > low), strict=True):
        gid, k, axis, h, a, b = data["info"][j]
        gid, k, axis, d = map(int, (gid, k, axis, d))
        before = lines[gid]
        pen = before.split("$")[k]
        if geometry(pen) != (axis, h, a, b):
            raise ValueError("misaligned segment")
        endpoint = proposed[j, d]
        old, anchor = (a, b) if d == 0 else (b, a)
        direction = ("縦画" if axis else "横画") + ("の始点" if not d else "の終点")
        options = [endpoint]
        if expand:
            for name in ("learned", "regress", "match"):
                value = predictions[name][1][j, d]
                options.extend(value + np.array([-2.0, -1.0, 0.0, 1.0, 2.0]))
            options.extend(
                data["pos"][j, d] + q for q in data["links"][j, d, :3] if abs(q) < 4.5
            )
        for value in sorted({round(float(t), 1) for t in options}):
            if not (
                0 <= value <= 200
                and (value - anchor) * (2 * d - 1) >= MIN_LENGTH + 0.05
                and abs(value - old) >= 3
                and abs(value - endpoint) <= 5
            ):
                continue
            line = replace(before, k, d, value)
            items.append(
                {
                    "id": rows[gid]["id"],
                    "master": gid,
                    "trial": int(2 * j + d),
                    "cursive": bool(rows[gid]["cursive"]),
                    "axis": axis,
                    "level": float(h),
                    "endpoint": d,
                    "pen": k,
                    "position": value,
                    "old": float(old),
                    "prior": [pen],
                    "new": line.split("$")[k],
                    "candidate": line,
                    "original": before,
                    "strong": bool(scores[j, d] > high),
                    "score": float(scores[j, d]),
                    "operator": "extent",
                    "predicted": float(endpoint),
                    "caption": f"{k + 1}画目　{direction}　{old:g} → {value:g}",
                }
            )
    return items


def region(batch, s):
    h, old, point = np.array(
        [[r[k] for k in ("level", "old", "position")] for r in batch]
    ).T[:, :, None, None]
    axis = np.array([r["axis"] for r in batch])[:, None, None]
    p = (np.arange(s) + 0.5) * 200 / s
    x = np.where(axis, p[:, None], p[None, :])
    y = np.where(axis, p[None, :], p[:, None])
    return (
        (x >= np.minimum(point, old) - MARGIN)
        & (x <= np.maximum(point, old) + MARGIN)
        & (abs(y - h) <= MARGIN)
    )


def actual(root, key, expand):
    dest = root / GROUP / (key + ("-variants" if expand else "-straight"))
    options = pool(root, key, expand)
    config = {
        "model": digest(root / GROUP / key / "blind.json"),
        "expand": expand,
        "margin": MARGIN,
        "probability": RATE,
        "loose": EXPLORE,
    }
    print(key, len(options), len({r["id"] for r in options}), flush=True)
    screen(root, dest, options, config, region)
    build(
        root,
        dest,
        config,
        "文選明朝　画の長さの比較",
        "原字の濃淡と対象の一画を除いた周囲の形から、端の位置を推定した案です。既存の異体字との区別や筆意は未確認です。",
    )


def restore_fonts(root, key, part):
    started = monotonic()
    rows, arms, exact = known(root, key, part, "match", RATE)
    result = {}
    for weight, gothic in STYLES:
        stats = []
        for j in range(0, len(rows), CHUNK):
            sl = slice(j, j + CHUNK)
            ids = [r["id"] for r in rows[sl]]
            views = []
            limits = []
            for arm in arms:
                m, _, clips = compile_otf(
                    {
                        "glyphs": arm[sl],
                        "dependencies": {},
                        "weight": weight,
                        "gothic": gothic,
                    },
                    SIZES,
                )
                views.append(m)
                mask = np.ones(len(ids), bool)
                for idx in clips.values():
                    mask[np.asarray(idx, int) - 1] = False
                limits.append(mask)
            valid = limits[0] & limits[1]
            masks = []
            for ii in (1, 2):
                check = compare(views[0], views[ii], {s: [] for s in SIZES}, ids)
                same = np.asarray([v["pass"] for v in check["rows"]]) & limits[ii]
                quality = np.asarray(
                    [[v[str(s)]["iou"] for s in SIZES] for v in check["rows"]]
                ).mean(1)
                masks.append((same, quality))
            (a, x), (b, y) = masks
            stats.append(np.column_stack([valid, a, b, y - x, limits[2]]))
        z = np.concatenate(stats)
        _, a, b, delta, inside = z[z[:, 0] > 0].T
        record = {
            "eligible": len(a),
            "before": int(a.sum()),
            "after": int(b.sum()),
            "recovered": int(np.sum(a < b)),
            "regressed": int(np.sum(a > b)),
            "overflow": int((inside == 0).sum()),
            "gain": float(delta.mean()),
            "improved": int(np.sum(delta > 1e-9)),
            "worse": int(np.sum(delta < -1e-9)),
        }
        face = "gothic" if gothic else str(weight)
        print(key, part, face, record, round(monotonic() - started, 2), flush=True)
        result[face] = record
    save_json(
        root / GROUP / key / f"{part}-font.json",
        {
            "input": digest(root / GROUP / key / "blind.json"),
            "sides": list(SIZES),
            "rate": RATE,
            "total": len(rows),
            "exact_strings": exact,
            "scores": result,
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("key", choices=MODES)
    p.add_argument("--expand", action="store_true")
    p.add_argument(
        "--challenge",
        nargs="+",
        choices=("peer-short", "peer-long", "peer-fine", "test-mixed", "confirm-short"),
    )
    a = p.parse_args()
    if a.challenge:
        for part in a.challenge:
            restore_fonts(a.root, a.key, part)
    else:
        actual(a.root, a.key, a.expand)
