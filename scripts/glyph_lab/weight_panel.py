"""Primary CFF tests for safe KAGE width changes, prior to ranking.

All primary observations and all negative decisions remain in the local
trial cache. A width modifier changes neither stroke type nor coordinates.
Check this property explicitly instead of using an IoU threshold as a proxy.
"""

import argparse
import gzip
import json
from collections import Counter
from pathlib import Path
from time import monotonic

from catalogue_quality import FACES, LINKS, TYPES
from comparison import read
from fidelity import Master
from metrics import save_json
from prepare import digest
from quality import SIZES
from scale_data import teach
from style_review import STYLES, compare_pair, family
from terminal_data import source
from weight_features import EXE
from weight_trials import GROUP, delta, passing, records, replace, spec

BLOCK = 160
NAME = "primary"


def base(root):
    return {
        "search": digest(root / GROUP / "trials/manifest.json"),
        "compiler": digest(EXE),
        "control": spec(),
        "styles": [list(k) for k in STYLES],
        "sizes": list(SIZES),
    }


def classify(proposal):
    primary = proposal["faces"]["400"]
    tests = primary["sizes"]
    ok = (
        not primary["lost"]
        and not primary["worse"]
        and all(tests[str(s)]["iou"] > 0 for s in (128, 256))
        and all(
            t["missing"] <= 0 and (t["before"] or not t["after"])
            for t in tests.values()
        )
    )
    all_styles = all(not r["lost"] for r in proposal["faces"].values())
    no_change = all(r["same"] for r in proposal["faces"].values())
    return {
        "pixels": ok,
        "all_styles": all_styles,
        "invariant": no_change,
        "eligible": ok and all_styles,
        "conservative": ok and no_change,
    }


def evaluate(data, rows, lines, deps, src, *, custom=False):
    n = len(data)
    examples = [rows[r["master"]] for r in data]
    teacher = Master(src, examples)
    guide = {s: teach(teacher, s) for s in SIZES}
    paths = []
    for r in data:
        original = lines[r["master"]]
        if custom:
            if (
                r["id"] != rows[r["master"]]["id"]
                or r["original"] != original
                or r["candidate"] == original
            ):
                raise ValueError("unexpected candidate pair")
            paths.extend([original, r["candidate"]])
            continue
        k = r["pen"]
        new = replace(original, k)
        if replace(new, k) != original or r["id"] != rows[r["master"]]["id"]:
            raise ValueError("invalid reversible modifier")
        paths.extend([original, new])
    for style in STYLES:
        key = "gothic" if style[1] else str(style[0])
        masks, _, clip = family(paths, deps, style)
        a = {s: v[::2] for s, v in masks.items()}
        b = {s: v[1::2] for s, v in masks.items()}
        if len(a[24]) != n:
            raise ValueError("incomplete rendering")
        for i, r in enumerate(data):
            r.setdefault("faces", {})[key] = compare_pair(
                a, b, clip, guide if key == "400" else None, i
            )
    for r in data:
        r["tests"] = classify(r)


def run(root):
    start = monotonic()
    rows, lines, deps, font = source(root, "gj")
    table = {r["id"]: i for i, r in enumerate(rows)}
    out = root / GROUP
    expected = base(root)
    candidates = [{**v, "master": table[v["id"]]} for v in records(root) if passing(v)]
    counts = Counter()
    touched = set()
    for j in range(0, len(candidates), BLOCK):
        block = candidates[j : j + BLOCK]
        evaluate(block, rows, lines, deps, font)
        for r in block:
            counts.update(k for k, v in r["tests"].items() if v)
            if r["tests"]["eligible"]:
                touched.add(r["id"])
                counts["counter_gain"] += int(delta(r, "mincho", TYPES) < 0)
                counts["link_gain"] += int(any(delta(r, k, LINKS) < 0 for k in FACES))
        if j % (5 * BLOCK) == 0 or j + len(block) == len(candidates):
            print(
                j + len(block),
                len(candidates),
                len(touched),
                dict(counts),
                round(monotonic() - start, 2),
                flush=True,
            )
    path = out / f"{NAME}.json.gz"
    with gzip.open(path, "xt", compresslevel=2) as f:
        json.dump(candidates, f, allow_nan=False)
    save_json(
        out / f"{NAME}.json",
        {
            "config": expected,
            "trials": len(candidates),
            "eligible_glyphs": len(touched),
            "outcomes": dict(counts),
            "screen": digest(path),
        },
    )


def primary(root):
    file = root / GROUP / f"{NAME}.json"
    info = read(file)
    p = file.with_suffix(".json.gz")
    if info["config"] != base(root) or info["screen"] != digest(p):
        raise ValueError("stale primary tests")
    with gzip.open(p, "rt") as f:
        result = json.load(f)
    if len(result) != info["trials"] or any(
        not passing(r) or r["tests"] != classify(r) for r in result
    ):
        raise ValueError("unverified primary measurement")
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    run(p.parse_args().root)
