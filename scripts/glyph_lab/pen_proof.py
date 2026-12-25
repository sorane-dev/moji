"""Re-evaluate actual one-stroke suggestions on the entire Bunsen family.

The detector has not seen its current test glyph or its near duplicates. A
proposal on an unmodified glyph is a hypothesis, never a confirmed omission.
"""

import argparse
from collections import Counter
from pathlib import Path

import numpy as np
from edit_proof import build, local, screen
from fidelity import Master
from join_proof import classify
from metrics import save_json
from outline import compile_otf
from pen_data import parse
from pen_study import evidence
from prepare import digest
from quality import SIZES
from scale_data import teach
from style_review import audit
from terminal_data import SCALES, source

FOLDER = "pen/proof"


def pool(root):
    rows, lines, deps, font = source(root, "gj")
    margins, entries = evidence(root, rows)
    items = []
    for i, pen in enumerate(entries["current"]):
        if not pen:
            continue
        strength = margins["current"][i]
        result = parse(pen)
        if strength <= 0 or result is None:
            raise ValueError("invalid model proposal")
        xy = result[1]
        bounds = np.stack((xy.min(0), xy.max(0))).tolist()
        items.append(
            {
                "id": rows[i]["id"],
                "master": i,
                "trial": i,
                "cursive": rows[i]["cursive"],
                "original": lines[i],
                "candidate": lines[i] + "$" + pen,
                "prior": ["追加前"],
                "new": pen,
                "strong": True,
                "operator": "append",
                "bounds": bounds,
                "score": float(strength),
                "caption": "一画の追加候補　未確認",
            }
        )
    guide = Master(font, [rows[r["master"]] for r in items])
    return items, deps, guide


def region(items, side):
    coords = (np.arange(side) + 0.5) * 200 / side
    xy = np.stack(np.meshgrid(coords, coords, indexing="xy"), -1)
    boxes = np.asarray([r["bounds"] for r in items])
    return (
        (xy >= boxes[:, None, None, 0] - 9) & (xy <= boxes[:, None, None, 1] + 9)
    ).all(-1)


def run(root):
    items, deps, teacher = pool(root)
    pairs = [(r["original"], r["candidate"]) for r in items]
    guide = {s: teach(teacher, s) for s in SIZES}
    all_checks = audit(pairs, deps, guide)
    ink, _, _ = compile_otf(
        {
            "glyphs": [p for pair in pairs for p in pair],
            "dependencies": deps,
            "weight": 400,
        },
        SCALES,
    )
    merits = local(
        {s: v[::2] for s, v in ink.items()},
        {s: v[1::2] for s, v in ink.items()},
        guide,
        lambda s: region(items, s),
    )
    results = []
    reasons = Counter()
    for item, trial, scores in zip(items, all_checks, merits, strict=True):
        full = classify({**trial, "agreement": scores.tolist()})
        rejected = [
            k for k in ("grammar", "preserve", "pixels", "guides") if not full[k]
        ]
        if not full["primary"] and not rejected:
            rejected.append("connections")
        reasons.update(rejected)
        results.append(
            {
                "id": item["id"],
                "entry": item["new"],
                "rejections": rejected,
                "checks": full,
            }
        )
    report = {
        "inputs": digest(root / "pen/report.json"),
        "reasons": dict(reasons),
        "items": results,
    }
    save_json(root / "pen/actual.json", report)
    print(
        "all",
        len(items),
        "excluded",
        sum(bool(q["rejections"]) for q in results),
        reasons,
        flush=True,
    )
    config = {
        "source": report["inputs"],
        "check": digest(root / "pen/actual.json"),
        "bounds": 9,
    }
    out = root / FOLDER
    screen(root, out, items, config, region)
    build(
        root,
        out,
        config,
        "文選明朝　一画追加の検証",
        "欠画の模擬試験から得た仮説です。書体の違いでも検出するため、原字と字形上の意図の確認が必要です。",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    a = parser.parse_args()
    run(a.root)
