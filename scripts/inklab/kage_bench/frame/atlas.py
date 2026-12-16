"""Pack all paired enclosure traces on the held-out sample.

A drawing in this atlas is always a KAGE contour. The supervised target
contributes one aggregate error per pair, never the reference contour.
All repeated sites of one character share the same acceptance bit.
"""

import json
import re
from collections import Counter
from pathlib import Path

import numpy as np

from .pairs import SPLITS
from .teacher import HOME

PATH = re.compile(r"[MmLlHhVvQqTtCcSsZz0-9eE.+, -]+")


def read(p):
    return json.loads(p.read_bytes())


def check(st, reason):
    if not st:
        raise ValueError(reason)


def preference(err):
    if abs(err[0] - err[2]) < 1.0e-7:
        return "same"
    return "better" if err[0] > err[2] else "worse"


def book(root=HOME, compare_fixed=False):
    data = dict(np.load(root / "measured.npz"))
    test = data["k"] == SPLITS.index("test")
    wanted = test & np.isin(data["h"], [1, 3])
    key = {}
    for i in np.flatnonzero(wanted):
        triple = data["c"][i], int(data["h"][i]), int(data["index"][i])
        check(triple not in key, "ambiguous site")
        key[triple] = i
    chars = set(data["c"][wanted])
    notes = set("日口高草晴") | {"GJ006562"}
    letters = chars | notes
    base = {
        c: [q[5] for q in rows]
        for c, n, rows in map(json.loads, (root / "data.jsonl").open())
        if c in letters
    }
    check(set(base) == letters, "missing base")
    for v in base.values():
        check(all(PATH.fullmatch(s) for s in v), "unknown path")
    # Read the independently checked plans, including explicit holds.
    from .control import reviewed

    plans = [
        reviewed(root.parent, policy)[0]
        for policy in ["frame/book-frame", "frame/wide-frame"]
    ]
    fixed = (
        reviewed(root.parent, "frame-fixed/book-frame-fixed")[0]
        if compare_fixed
        else None
    )
    raw = read(root / "curves.json")["splits"]["test"]
    scores = read(root / ("separate.json" if compare_fixed else "independent.json"))[
        "results"
    ]["test"]
    result = {
        "letters": {},
        "sites": [[], []],
        "examples": {},
        "fixedOwnSelection": compare_fixed,
    }
    for c, n, (frames, hands) in map(json.loads, (root / "proofs.jsonl").open()):
        if c not in letters:
            continue
        shape = {
            "name": n,
            "paths": base[c],
            "corners": [],
            "allowed": [n in k for k in plans],
            "fixed": [
                n in fixed if fixed is not None else n in plans[0],
                n in plans[1],
            ],
        }
        result["letters"][c] = shape
        for frame_i, f in enumerate(frames):
            indices = f["stems"]
            box = {
                "id": f["bar"],
                "stems": indices,
                "x": f["x"],
                "y": f["y"],
                "hands": [],
            }
            shape["corners"].append(box)
            for h, label in enumerate(("book", "wide")):
                rows = [q for q in hands if q[0] == 0 and q[1] == label]
                check(len(rows) == 1, "missing contour hand")
                _, _, stock, options = rows[0]
                check(
                    all(base[c][v] == stock[frame_i][k] for k, v in enumerate(indices)),
                    "wrong native base",
                )
                paths = [trial["paths"][frame_i] for trial in options]
                check(
                    all(PATH.fullmatch(path) for pair in paths for path in pair),
                    "missing drawing",
                )
                marks = [trial["marks"][2 * frame_i]["decision"] for trial in options]
                box["hands"].append({"paths": paths, "marker": marks})
                j = key.pop((c, 2 * h + 1, f["bar"]), None)
                if j is None:
                    continue
                original = data["base"][j]
                err = np.abs(
                    data["target"][j] - np.stack([original, *data["proof"][j]])
                ).mean((1, 2))
                actual = [
                    err[0],
                    err[1] if shape["fixed"][h] else err[0],
                    err[2] if shape["allowed"][h] else err[0],
                ]
                result["sites"][h].append(
                    {
                        "c": c,
                        "i": frame_i,
                        "tag": preference(err),
                        "after": preference(actual),
                        "error": err.tolist(),
                    }
                )
            if c in notes and frame_i == 0:
                result["examples"][c] = frame_i
    check(not key, "missing sites")
    summaries = []
    for h, (k, style) in enumerate([("noto400", "rounded"), ("biz", "flat")]):
        entries = result["sites"][h]
        before = raw[k]
        after = scores[style]["total"]
        for pos, table in [("tag", before), ("after", after)]:
            counts = Counter(v[pos] for v in entries)
            check(all(counts[k] == table[k] for k in ("better", "worse")), "counts")
            if pos == "tag":
                continue
            mean = np.mean(
                [
                    [
                        e["error"][0],
                        e["error"][1]
                        if result["letters"][e["c"]]["fixed"][h]
                        else e["error"][0],
                        e["error"][2]
                        if result["letters"][e["c"]]["allowed"][h]
                        else e["error"][0],
                    ]
                    for e in entries
                ],
                axis=0,
            )
            check(np.allclose(mean, after["means"], atol=1e-9), "error mismatch")
        summaries.append({"before": before, "after": after})
    result["summary"] = summaries
    return result


if __name__ == "__main__":
    from argparse import ArgumentParser

    a = ArgumentParser()
    a.add_argument("--separate", action="store_true")
    a.add_argument("out", type=Path)
    args = a.parse_args()
    result = book(compare_fixed=args.separate)
    args.out.write_text(
        json.dumps(result, ensure_ascii=False, separators=(",", ":")) + "\n"
    )
    print(len(result["letters"]), list(map(len, result["sites"])))
