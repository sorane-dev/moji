"""Inspect out-of-fold repairs using actual OTF tiles and a separate answer arm."""

import argparse
from pathlib import Path

import numpy as np
from comparison import read
from fidelity import Master
from highres import ACGJM
from infill_outline import paint, proposals
from infill_study import ARMS, absolute, context
from prepare import digest
from review_board import PAGE, SCALES, atlas, write
from scale_data import teach

CHUNK = 8 * PAGE
TITLES = {
    "current": "現行GJ",
    "omitted": "一画を除いた試験",
    "repeat": "別の画で再試験",
}
MODELS = {
    "refine": "濃淡の分布を学習した補修",
    "ink": "位置と濃淡の同時推定",
    "infill": "画像補完",
    "hybrid": "統合モデル",
    "pen": "一画の再構成",
}


def certified(path, expected):
    if digest(path) != expected:
        raise ValueError("changed specimen")
    return path.read_bytes()


def render(root, name):
    folder = root / name
    output = folder / "review"
    output.mkdir(exist_ok=True)
    rows, inputs, keep, doc = context(root)
    if name == "pen":
        from pen_study import evidence

        margins, annotations = evidence(root, rows)
    else:
        _, margins, _ = proposals(root, name, rows)
        annotations = None
    directory = folder / "outline"
    check = read(directory / "report.json")
    if check["source"] != digest(folder / "report.json"):
        raise ValueError("outdated outline comparison")
    answer = certified(directory / "current-base.otf", check["arms"]["current"]["base"])
    groups = {}
    for a in ARMS:
        data = check["arms"][a]
        report = data["alerts"]
        before = certified(directory / f"{a}-base.otf", data["base"])
        after = certified(directory / f"{a}-alerts.otf", report["font"])
        edited = np.asarray(report["choices"]) >= 0
        allowed = keep[a].copy()
        allowed[report["withheld"]] = False
        selected = edited & allowed
        if np.any(selected & (margins[a] <= 0)):
            raise ValueError("proposal without an alert")
        stats = report["sizes"]["128"]
        if int(selected.sum()) != stats["changed"] or int(allowed.sum()) != stats["n"]:
            raise ValueError("scope changed")
        ids = np.flatnonzero(selected)
        ids = ids[np.argsort(-margins[a][ids], kind="stable")]
        records = []
        for lo in range(0, len(ids), CHUNK):
            idx = ids[lo : lo + CHUNK]
            teacher = Master(ACGJM, [rows[i] for i in idx])
            base = paint(before, idx)[0]
            revised = paint(after, idx)[0]
            truth = base if a == "current" else paint(answer, idx)[0]
            if not np.array_equal(base[128], inputs[a][0][idx]):
                raise ValueError("unexpected input image")
            err = []
            for s in SCALES:
                guide = teach(teacher, s)
                if s == 128 and not np.array_equal(guide, inputs[a][1][idx]):
                    raise ValueError("wrong guide for this glyph")
                atlas(
                    output,
                    a,
                    lo,
                    s,
                    base[s],
                    revised[s],
                    guide,
                    truth[s] if a != "current" else None,
                )
                prev = absolute(truth[s], base[s])
                now = absolute(truth[s], revised[s])
                err.append(np.stack((prev, now), 1))
            errors = np.stack(err, 1)
            for i, scores in zip(idx, errors, strict=True):
                entry = {
                    "id": rows[i]["id"].upper(),
                    "fold": doc["fold"][i],
                    "cursive": rows[i]["cursive"],
                    "score": float(margins[a][i]),
                    "errors": scores.tolist(),
                    "index": len(records),
                }
                if annotations is not None:
                    entry["note"] = annotations[a][i]
                records.append(entry)
        known = a != "current"
        if known and any(
            sum(
                (r["errors"][2][1] - r["errors"][2][0]) * direction > 0 for r in records
            )
            != stats[key]
            for direction, key in ((-1, "improved"), (1, "worse"))
        ):
            raise ValueError("failed to reproduce edited outcomes")
        groups[a] = {
            "title": TITLES[a],
            "known": known,
            "n": stats["n"],
            "rows": records,
            "improved": stats["improved"],
            "worse": stats["worse"],
            "gain": stats["gain"],
            "withheld": len(report["withheld"]),
            "flagged": stats["flagged"],
        }
        print(a, len(records), stats["n"], stats["gain"], flush=True)
    write(
        output,
        {"model": name, "title": MODELS[name], "groups": groups},
        digest(directory / "report.json"),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("model", choices=MODELS)
    a = parser.parse_args()
    render(a.root, a.model)
