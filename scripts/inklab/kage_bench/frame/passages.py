"""Trace the white spaces of the 71 matched glyphs in six pairs of fonts.

Tests on generated outlines. The 71 characters were selected for a change
of warnings at 128 px, not for an improvement in this measurement. One
pair of points per original marked region, fixed across cuts and formats.
"""

import argparse
import json
import logging
import subprocess
from collections import Counter
from contextlib import ExitStack
from pathlib import Path

import cv2
import numpy as np
import pyclipper as clip
from check_definition_prints import LEVELS, placed
from fontTools.ttLib import TTFont
from sources import hash_of

from .aperture import SCALE, SEEK, Paths, grow, state
from .plates import HOME, PANEL, ROOT, check, pull, read

CUTS = ("Regular", "Light", "Medium")
FORMS = ("ttf", "otf")
TOL = 0.003
BOUND = 80.0
# These two white regions are distinct at 128 px in BOTH printings.
# Measure between the top and bottom white strips of the right-hand box.
SECOND = {"𧔫": [628.0, 480.0]}


def mate(seed, before, after):
    """Pick a second point in a chamber enclosed by an outer box.

    A different white component in the earlier 128px rendering that
    joins the first in the later rendering. Favor points clear of both
    sets of edges. This finds witnesses; it does not prove connectivity
    at the resolution of the outlines.
    """
    n = len(before)
    r, c = [int(p * n / 1000) for p in seed[::-1]]
    a, b = (
        cv2.connectedComponents((ar < LEVELS[0]).astype(np.uint8), connectivity=4)[1]
        for ar in (before, after)
    )
    area = (b == b[r, c]) & (a != 0) & (a != a[r, c])
    if not b[r, c] or not a[r, c] or not area.any():
        return None
    d = (
        cv2.distanceTransform(area.astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
        * 1000
        / n
    )
    yy, xx = np.ogrid[0:n, 0:n]
    y, x = divmod(
        int(
            (
                np.minimum(22.0, d) / (80 + 1000.0 / n * np.hypot(yy - r, xx - c))
            ).argmax()
        ),
        n,
    )
    return [(v + 0.5) * 1000 / n for v in (x, y)]


def second_point(paths, row, patch):
    if patch["after"]["status"] != "enclosed":
        return None
    ch = row["character"]
    pair = mate(patch["seed"], *[placed(p, SEEK, 0).draw(ch) for p in paths])
    if pair is None:
        check(ch in SECOND, "inspect the two points manually")
        return SECOND[ch]
    check(ch not in SECOND, "unexpected joined patch")
    return pair


def offset_pair(rings, start, end, error=0.004):
    """Independent circular dilations. Same point-in-polygon signature
    in a union of simple rings means same face of the complement."""
    a, b = [tuple(round(t * SCALE) for t in p) for p in [start, end]]

    def connected(radius):
        layer = grow(rings, radius, error)
        if any(state(layer, p) == "ink" for p in [a, b]):
            return False
        return all(
            clip.PointInPolygon(a, path) == clip.PointInPolygon(b, path)
            for path in layer
        )

    if not connected(0.0):
        return 0.0
    low, high = 0.0, BOUND / 2
    while high - low > 0.002:
        mid = (low + high) / 2
        if connected(mid):
            low = mid
        else:
            high = mid
    return low + high


def run(binary, requests):
    data = "".join(
        json.dumps(v, allow_nan=False, separators=(",", ":")) + "\n" for v in requests
    )
    pipe = subprocess.run(
        [binary], input=data, text=True, capture_output=True, check=True
    )
    values = [json.loads(line) for line in pipe.stdout.splitlines()]
    check(len(values) == len(requests), "incomplete run")
    for v in values:
        check("error" not in v, str(v))
    return values


def files(root, policy, weight, fmt):
    suffix = "-" + weight if weight != "Regular" else ""
    folder = root / "plans" / policy
    name = PANEL + suffix.lower()
    stamp = read(folder / (name + "-check.json"))
    path = folder / (name + ".json")
    check(
        stamp["verified"] and stamp["sha256"] == hash_of(path), "unverified selection"
    )
    plan = read(path)
    check(plan["optical"]["weight"] == weight, "wrong cut")
    paths = []
    hashes = []
    for i, (loc, kind) in enumerate([("next", ""), (policy, "-BookCombined")]):
        p = root / "fonts" / loc / f"BunsenMincho{suffix}{kind}-MJ.{fmt}"
        sha = hash_of(p)
        check(sha == stamp["measurements"][fmt][i]["compiled"]["mj"], "stale volume")
        hashes.append(sha)
        paths.append(p)
    allowed = set(plan["allow"])

    def decision(name):
        return plan["subset"].get(
            name, "BookCombined" if name in allowed else "Original"
        )

    return paths, hashes, decision


def input_for(g, seed, end):
    em, asc, d = g
    return {
        "paths": [d],
        "units": em,
        "ascent": asc,
        "start": seed,
        "end": end,
        "tolerance": TOL,
        "maximum": BOUND,
    }


def value_type(v):
    if v["limit"] in ["ink", "at_least", "start", "end"]:
        return v["limit"]
    return "contact" if v["diameter"] <= 2 * TOL else "open"


def classify(pair):
    limits = [value_type(v) for v in pair]
    if not all(v in ("contact", "open") for v in limits):
        return "probe"
    delta = pair[1]["diameter"] - pair[0]["diameter"]
    if abs(delta) < 0.02:
        return "same"
    return "wider" if delta > 0 else "narrower"


def collect(root, binary, anchors, policy):
    records = anchors["records"]
    check(
        len(records) == 71 and not anchors["subset"] and anchors["policy"] == policy,
        "wrong anchors",
    )
    cases = {}
    sources = {}
    tasks = []
    for cut in CUTS:
        for fmt in FORMS:
            label = cut + "/" + fmt
            paths, hashes, decision = files(root, policy, cut, fmt)
            sources[label] = hashes
            with ExitStack() as stack:
                fonts = [stack.enter_context(TTFont(p)) for p in paths]
                if cut == "Regular":
                    check(
                        hashes
                        == [
                            anchors["sources"][folder + "-" + fmt]
                            for folder in ("next", policy)
                        ],
                        "stale anchors",
                    )
                    pens = [Paths(f, 0.00625) for f in fonts]
                for name, example in records.items():
                    ch = example["character"]
                    key = f"u{ord(ch):04x}"
                    rec = cases.setdefault(
                        key,
                        {
                            "name": name,
                            "character": ch,
                            "sites": [],
                            "decisions": {},
                            "paths": {},
                        },
                    )
                    check(rec["name"] == name, "duplicate character")
                    pen = decision(name)
                    check(
                        rec["decisions"].setdefault(cut, pen) == pen,
                        "cross-format decision",
                    )
                    if cut == "Regular":
                        check(pen == example["pen"], "different choice")
                    pair = [pull(f, ch) for f in fonts]
                    check(
                        pen != "Original" or pair[0] == pair[1],
                        "unexpected outline change",
                    )
                    rec["paths"][label] = pair
                    for i, entry in enumerate(example[fmt]):
                        init = example["ttf"][i]
                        if cut == "Regular" and fmt == "ttf":
                            rec["sites"].append(
                                {
                                    "start": init["seed"],
                                    "end": second_point(paths, example, init),
                                    "box": init["box"],
                                    "volumes": {},
                                }
                            )
                        site = rec["sites"][i]
                        check(
                            max(
                                abs(p - q)
                                for p, q in zip(entry["box"], site["box"], strict=True)
                            )
                            <= 3,
                            "unmatched patch",
                        )
                        bucket = site["volumes"].setdefault(label, [])
                        for index, glyph in enumerate(pair):
                            ref = None
                            if cut == "Regular":
                                if site["end"]:
                                    f = fonts[index]
                                    rings = pens[index].paths(f.getBestCmap()[ord(ch)])
                                    ref = offset_pair(rings, site["start"], site["end"])
                                stage = "after" if index else "before"
                                # Also reproduce the single-point test for
                                # each of the 296 original exterior probes.
                                external = entry[stage]["width"]
                                if entry["seed"] != site["start"] or site["end"]:
                                    tasks.append(
                                        (
                                            "exterior",
                                            input_for(glyph, entry["seed"], None),
                                            external,
                                            None,
                                        )
                                    )
                                else:
                                    ref = external
                            tasks.append(
                                (
                                    "pair" if site["end"] else "exterior",
                                    input_for(glyph, site["start"], site["end"]),
                                    ref,
                                    bucket,
                                )
                            )
    values = run(binary, [row[1] for row in tasks])
    deviations = {"pair": [], "exterior": []}
    for (kind, request, test, bucket), value in zip(tasks, values, strict=True):
        if test is not None:
            err = abs(value["diameter"] - test)
            check(err < 0.05, f"disagreement at {request['start']} {value} vs {test}")
            deviations[kind].append(err)
        if bucket is not None:
            bucket.append(value)
    check(
        len(deviations["exterior"]) == 296 and len(deviations["pair"]) == 16,
        "missing control",
    )
    all_sites = [s for r in cases.values() for s in r["sites"]]
    check(
        len(all_sites) == 74 and sum(s["end"] is not None for s in all_sites) == 4,
        "wrong probes",
    )
    summary = {
        label: Counter(classify(s["volumes"][label]) for s in all_sites)
        for label in sources
    }
    joint = Counter()
    for s in all_sites:
        for cut in CUTS:
            both = [classify(s["volumes"][cut + "/" + f]) for f in FORMS]
            if both == ["wider", "wider"]:
                joint[cut] += 1
        joint["all"] += int(all(classify(r) == "wider" for r in s["volumes"].values()))
    return {
        "format": 1,
        "scope": "Fixed white-space witnesses on 71 selected MJ glyphs. Anchor from the Regular TTF. Width in 1000/em. Pair inside the same outer box for four sites. No hinting. Same means within 0.02. Probe means one endpoint or the search bound limits the result. These are selection data, neither a blind legibility test nor visual ratings.",
        "policy": policy,
        "sources": sources,
        "comparison": {
            k: {"n": len(ds), "maxAbs": max(ds), "medianAbs": float(np.median(ds))}
            for k, ds in deviations.items()
        },
        "summary": summary,
        "both": joint,
        "tolerance": TOL,
        "maximum": BOUND,
        "cases": cases,
    }


def compact(value):
    return (
        json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        + "\n"
    )


def without_paths(report):
    return {
        **report,
        "cases": {
            key: {k: v for k, v in r.items() if k != "paths"}
            for key, r in report["cases"].items()
        },
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--policy", choices=("subset", "press"), default="press")
    p.add_argument("--binary", type=Path, default=ROOT / "white/pass")
    p.add_argument("--out", type=Path, default=HOME / "export")
    args = p.parse_args()
    logging.getLogger("fontTools.ttLib.tables._h_e_a_d").setLevel(logging.ERROR)
    cv2.setNumThreads(1)
    proof = collect(
        ROOT,
        args.binary,
        read(args.out / ("aperture-" + args.policy + ".json")),
        args.policy,
    )
    (args.out / ("passages-" + args.policy + ".json")).write_text(compact(proof))
    (args.out / ("witnesses-" + args.policy + ".json")).write_text(
        compact(without_paths(proof))
    )
    print(proof["comparison"], proof["summary"], proof["both"])
