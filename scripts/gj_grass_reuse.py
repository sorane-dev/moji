# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "scipy", "pillow", "scikit-image"]
# ///
"""Compare component references with the nine direct split-grass trials offline."""

import argparse
import itertools
import json
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import label, maximum_filter
from skimage.morphology import skeletonize

PART = "moji-grass-cross"
CROSS = "1:0:0:0:100:200:100$1:0:0:100:0:100:200"
SIZES = [128, 48, 24]
STYLES = [(s, w) for s in ("mincho", "gothic") for w in (400, 300, 700)]


def pivot(fraction):
    # The destination pivot is integral. Move the source pivot by a
    # fraction of a unit to compensate for rounding in the 99 transform.
    target = min(200, max(0, 200 * fraction))
    integer = round(target)
    if integer == target or integer in (0, 200):
        return integer - 100, 0
    if integer > target:
        source = 100 * integer / target
    else:
        source = 200 - 100 * (200 - integer) / (200 - target)
    return integer - 100, round(source - 100, 1)


def components(direct, shrink):
    lines = [list(map(float, item.split(":")[3:])) for item in direct.split("$")]
    lines[0][2] -= shrink[0]
    lines[1][0] += shrink[1]
    lines[0][1] += shrink[2]
    lines[1][1] += shrink[2]
    refs = []
    for horizontal, vertical in zip(lines[:2], lines[2:]):
        left, y, right, _ = horizontal
        x, top, _, bottom = vertical
        if not left < right or not top < y < bottom:
            return None
        sx, px = pivot((x - left) / (right - left))
        sy, py = pivot((y - top) / (bottom - top))
        refs.append(
            f"99:{sx}:{sy}:{left:.1f}:{top:.1f}:{right:.1f}:{bottom:.1f}:{PART}:0:{px}:{py}"
        )
    return "$".join(refs)


def variants(raw, case):
    strokes = raw.split("$")
    source = case["source"]
    omit = case["omit"]
    for stroke in [source, *omit]:
        if strokes.count(stroke) != 1:
            raise ValueError(f"catalog mismatch for {stroke}")

    def build(head, removed):
        return "$".join(head if s == source else s for s in strokes if s not in removed)

    trials = {"current": raw, "direct": build(case["direct"], omit)}
    offsets = list(itertools.product(range(7), range(7), [0]))
    offsets.extend((i, i, dy) for i in [2, 4, 6, 8, 10] for dy in [-1, -2, -3])
    offsets.extend((i, 0, 0) for i in (8, 10, 12))
    offsets.extend((0, i, 0) for i in (8, 10, 12))
    for gap in offsets:
        head = components(case["direct"], gap)
        if not head:
            continue
        for n in range(len(omit) + 1):
            for removed in itertools.combinations(omit, n):
                trials[gap, removed] = build(head, removed)
    return trials


def rasterize(args, deps, name, trials):
    items = {name: list(trials.values())}
    batch = {"dependencies": deps, "glyphs": items, "styles": STYLES, "sizes": SIZES}
    data = subprocess.check_output(
        [args.renderer, args.font], input=json.dumps(batch).encode()
    )
    offset = 0

    def tiles():
        nonlocal offset
        result = {}
        for size in SIZES:
            result[size] = np.frombuffer(
                data, dtype=np.uint8, count=size * size, offset=offset
            ).reshape(size, size)
            offset += size * size
        return result

    ref = tiles()
    masks = {k: {style: tiles() for style in STYLES} for k in trials}
    if offset != len(data):
        raise ValueError("renderer output size mismatch")
    return ref, masks


def iou(a, b):
    return float(np.minimum(a, b).sum() / np.maximum(a, b).sum())


def bridge(mask, source, t):
    x1, y1, x2, y2 = map(float, source.split(":")[3:7])
    k = len(mask) / 200
    x = (x1 + x2) / 2 * k
    y = (y1 + (y2 - y1) * 0.195) * k
    w = (x2 - x1) * 0.1 * k
    h = max(5 / 0.64, (y2 - y1) * 0.05) * k
    area = mask[max(0, int(y - h)) : int(y + h) + 1, int(x - w) : int(x + w) + 1]
    labels, _ = label(area >= t, np.ones((3, 3)))
    return bool((set(labels[:, 0]) & set(labels[:, -1])) - {0})


def crossings(ink):
    # Count runs of ink on the perimeter of a 9x9 square around each skeleton pixel.
    sk = skeletonize(ink)
    ring = [(-4, i) for i in range(-4, 4)] + [(i, 4) for i in range(-4, 4)]
    ring += [(4, -i) for i in range(-4, 4)] + [(-i, -4) for i in range(-4, 4)]
    y, x = np.nonzero(sk[4:-4, 4:-4])
    y, x = y + 4, x + 4
    bits = np.array([sk[y + dy, x + dx] for dy, dx in ring])
    arms = (bits & ~np.roll(bits, 1, axis=0)).sum(axis=0)
    out = np.zeros_like(ink)
    out[y, x] = arms >= 4
    return out


def loss(before, after, reference):
    marks = 0
    missing_by_threshold = []
    for t in (102, 128):
        a, b = before >= t, after >= t
        ids, n = label(a, np.ones((3, 3)))
        area = np.bincount(ids.ravel(), minlength=n + 1)
        overlap = np.bincount(ids[b], minlength=n + 1)
        marks = max(marks, int(((area[1:] >= 4) & (overlap[1:] == 0)).sum()))
        expected = crossings(reference >= t)
        missing = (
            expected
            & maximum_filter(crossings(a), size=7)
            & ~maximum_filter(crossings(b), size=7)
        )
        missing_by_threshold.append(missing)
    # Thinning is sensitive to antialiasing. Keep one-threshold changes
    # visible separately; spatially corroborated losses block a candidate.
    low, high = missing_by_threshold
    stable = low & maximum_filter(high, size=7)
    intersections = label(stable, np.ones((3, 3)))[1]
    unstable = bool(
        (low & ~maximum_filter(high, size=7)).any()
        or (high & ~maximum_filter(low, size=7)).any()
    )
    return {"lost_marks": marks, "lost_crossings": intersections, "unstable": unstable}


REGULAR = ("mincho", 400)


def scores(ref, rendered):
    return [iou(ref[n], rendered[REGULAR][n]) for n in SIZES]


def choose(trials, masks, case, ref):
    old = scores(ref, masks["current"])
    if any(bridge(ref[128], case["source"], t) for t in [102, 128]):
        return {"status": "reference_connected"}
    ranked = []
    for key in list(trials)[2:]:
        candidate = masks[key]
        quality = scores(ref, candidate)
        if all(a > b for a, b in zip(quality, old)):
            ranked.append((sum(quality), key))
    rejected = {"bridge": 0, "loss": 0, "unstable": 0}
    fallback = None
    for _, key in sorted(ranked, reverse=True):
        gap, removed = key
        candidate = masks[key]
        if any(
            bridge(candidate[style][n], case["source"], t)
            for style in STYLES
            for n in SIZES
            for t in (102, 128)
        ):
            rejected["bridge"] += 1
            continue
        comparisons = {
            "kept": masks[gap, ()],
            "direct": masks["direct"],
            "current": masks["current"],
        }
        for stroke in removed:
            comparisons[stroke] = masks[gap, tuple(s for s in removed if s != stroke)]
        unstable = []
        lost = False
        for comparison, prior in comparisons.items():
            for style in STYLES:
                result = loss(prior[style][128], candidate[style][128], ref[128])
                if result["unstable"]:
                    unstable.append((comparison, style))
                if result["lost_marks"] or result["lost_crossings"]:
                    lost = True
                    break
                if fallback and unstable:
                    break
            if lost or (fallback and unstable):
                break
        if lost:
            rejected["loss"] += 1
            continue
        proposal = {
            "status": "held" if unstable else "candidate",
            "unstable": unstable,
            "kage": trials[key],
            "current": old,
            "direct": scores(ref, masks["direct"]),
            "reused": scores(ref, candidate),
            "gap": gap,
            "omitted": removed,
            "rejected": rejected,
            "tested": len(trials) - 2,
            "checks": len(comparisons) * len(STYLES),
        }
        if not unstable:
            return proposal
        rejected["unstable"] += 1
        if not fallback:
            fallback = proposal
    return fallback or {
        "status": "held",
        "rejected": rejected,
        "tested": len(trials) - 2,
    }


def dependencies(items, store):
    selected = {}

    def add(raw):
        for s in raw.split("$"):
            if s.startswith("99:"):
                key = s.split(":")[7]
                if key not in selected:
                    selected[key] = store[key]
                    add(store[key])

    for item in items:
        add(item["kage"])
    return selected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("font", type=Path)
    parser.add_argument(
        "--renderer", type=Path, default=Path("target/release/examples/gj_grass_render")
    )
    parser.add_argument("--out", type=Path, default=Path("target/gj-grass-reuse"))
    parser.add_argument(
        "--check-catalog",
        action="store_true",
        help="verify selected definitions, held baselines and the shared component",
    )
    args = parser.parse_args()
    cases = json.loads(Path("data/gj-grass-trials.json").read_text())
    catalog = json.loads(
        Path("crates/moji-kage-editor/public/gj-catalog.json").read_text()
    )
    raw = {item["figure_name"]: item["kage"] for item in catalog["items"]}
    deps = catalog["dependencies"]
    if args.check_catalog and PART not in deps:
        raise ValueError("missing published component")
    if PART in deps and deps[PART] != CROSS:
        raise ValueError("component name collision")
    deps[PART] = CROSS
    items = {name: variants(case["baseline"], case) for name, case in cases.items()}
    sheet = Image.new("L", (650, 24 + 68 * len(items)), 255)
    draw = ImageDraw.Draw(sheet)
    for j, title in enumerate(["Baseline", "Direct", "References", "acgjm", "Gothic"]):
        draw.text((75 + 115 * j, 4), title, fill=0)
    report = {}
    regular = REGULAR
    for row, (name, trials) in enumerate(items.items()):
        ref, masks = rasterize(args, deps, name, trials)
        info = choose(trials, masks, cases[name], ref)
        current, direct = masks["current"], masks["direct"]
        if "kage" in info:
            reused = masks[info["gap"], info["omitted"]]
        else:
            reused = current
        report[name] = info
        draw.text((3, 40 + 68 * row), name, fill=0)
        if info["status"] != "candidate":
            draw.text((3, 53 + 68 * row), "HELD", fill=0)
        for j, mask in enumerate(
            [
                current[regular][128],
                direct[regular][128],
                reused[regular][128],
                ref[128],
                reused["gothic", 400][128],
            ]
        ):
            sheet.paste(
                Image.fromarray(255 - mask[:66]).resize((114, 59)),
                (75 + 115 * j, 24 + 68 * row),
            )
    args.out.mkdir(exist_ok=True, parents=True)
    sheet.save(args.out / "comparison.png")
    (args.out / "report.json").write_text(json.dumps(report, indent=2))
    experimental = [
        {"figure_name": k, "kage": v["kage"]} for k, v in report.items() if "kage" in v
    ]
    (args.out / "experimental.json").write_text(
        json.dumps(
            {"dependencies": dependencies(experimental, deps), "items": experimental},
            indent=2,
        )
    )
    selected = [
        {"figure_name": k, "kage": v["kage"]}
        for k, v in report.items()
        if v["status"] == "candidate"
    ]
    (args.out / "candidates.json").write_text(
        json.dumps(
            {"dependencies": dependencies(selected, deps), "items": selected}, indent=2
        )
    )

    if args.check_catalog:
        expected = {name: case["baseline"] for name, case in cases.items()}
        requests = [
            {"figure_name": name, "kage": kage}
            for item in selected
            for name in [item["figure_name"]]
            for kage in [expected[name], item["kage"]]
        ]
        results = json.loads(
            subprocess.check_output(
                ["node", "scripts/eval_gj_wasm.mjs"],
                input=json.dumps(requests),
                text=True,
            )
        )
        if len(results) != len(requests) or any(not r["ok"] for r in results):
            raise ValueError("incomplete WASM evaluation")
        published = []
        for item, old, new in zip(selected, results[::2], results[1::2], strict=True):
            name = item["figure_name"]
            before, after = old["after"], new["after"]
            if (
                after["status"] == "HighConfidence"
                and after["iou"] > before["iou"]
                and not any(after["topology"].values())
                and not after["naturalness"]["p0_count"]
                and after["naturalness"]["p1_count"]
                <= before["naturalness"]["p1_count"]
            ):
                expected[name] = item["kage"]
                published.append(name)
        print("WASM accepted:", ", ".join(published))
        mismatches = [name for name, kage in expected.items() if raw.get(name) != kage]
        if mismatches:
            raise ValueError(f"catalog differs from trial results: {mismatches}")


if __name__ == "__main__":
    main()
