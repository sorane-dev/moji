"""Teach restoration of existing Mincho outlines on simulated editing errors.

Damage the vector strokes, not their rendered coverage. A second channel is
always an external font at inference. The optional aligned training guide
uses optical flow from a known clean training glyph (never a test target).
"""

import argparse
import random
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from comparison import read
from fidelity import Master
from highres import ACGJM, IPAMJ
from metrics import save_json
from outline import compile_otf
from prepare import ROOT, digest, split
from quality import SIZES
from weight import reference

SEED = 233021
BLOCK = 80
COMPILER = ROOT / "target/release/examples/glyph_lab_otf"
KINDS = ("intact", "loss", "loss", "shift", "end", "extra", "rough", "rough")
TRAIN = 16384


def displace(pen, rng, all_points, amplitude):
    tokens = pen.split(":")
    coords = list(map(float, tokens[3:]))
    if len(coords) not in (4, 6, 8):
        raise ValueError("expected flattened strokes")
    offset = [rng.uniform(-amplitude, amplitude) for _ in range(2)]
    first = 0 if all_points else rng.choice([0, len(coords) - 2])
    last = len(coords) if all_points else first + 2
    delta = coords.copy()
    for i in range(first, last):
        delta[i] = round(coords[i] + offset[i % 2], 1)
    if min(delta) < 1 or max(delta) > 199:
        return pen
    if any(
        delta[i : i + 2] == delta[i + 2 : i + 4] for i in range(0, len(delta) - 2, 2)
    ):
        return pen
    return ":".join(tokens[:3] + [f"{x:g}" for x in delta])


def length(pen):
    coords = list(map(float, pen.split(":")[3:]))
    return sum((x - y) ** 2 for x, y in zip(coords[:2], coords[-2:], strict=True))


def damage(original, kind, seed):
    rng = random.Random(seed)
    strokes = original.split("$")
    if kind == "intact":
        return original
    if kind not in KINDS:
        raise ValueError("unknown perturbation")
    if kind == "loss" and len(strokes) > 1:
        # Prefer small marks but keep some full missing strokes.
        short = sorted(range(len(strokes)), key=lambda i: length(strokes[i]))
        pos = int((rng.random() ** 2.5) * len(short))
        del strokes[short[pos]]
    elif kind == "extra":
        n = rng.randrange(len(strokes))
        strokes.insert(n, displace(strokes[n], rng, True, 11))
    elif kind == "rough":
        for i, a in enumerate(strokes):
            if rng.random() < 0.62:
                strokes[i] = displace(a, rng, rng.random() < 0.6, rng.uniform(1.5, 4.5))
            if rng.random() < 0.18:
                p = strokes[i].split(":")
                p[rng.choice((1, 2))] = "0"
                strokes[i] = ":".join(p)
    else:
        n = rng.randrange(len(strokes))
        strokes[n] = displace(strokes[n], rng, kind == "shift", rng.uniform(5.0, 13.0))
    return "$".join(strokes)


def register(anchor, guide):
    """Warp the external guide towards the supplied anchor at a coarse scale."""
    import cv2 as cv

    if (
        anchor.shape != guide.shape
        or anchor.dtype != np.uint8
        or guide.dtype != np.uint8
        or anchor.shape[1:] != (128, 128)
    ):
        raise ValueError("registration requires two 128px coverage arrays")
    grid = np.stack(np.mgrid[:128, :128][::-1], -1).astype(np.float32)
    dis = cv.DISOpticalFlow_create(cv.DISOPTICAL_FLOW_PRESET_MEDIUM)
    out = np.empty_like(guide)
    for i, (frame, other) in enumerate(zip(anchor, guide, strict=True)):
        field = dis.calc(frame, other, None)
        field = cv.GaussianBlur(field, (0, 0), 2.25)
        out[i] = cv.remap(other, grid + field, None, cv.INTER_LINEAR)
    return out


def similarity(a, b):
    return float(
        np.mean(
            np.minimum(a, b).sum(axis=(1, 2))
            / np.maximum(1, np.maximum(a, b).sum(axis=(1, 2)))
        )
    )


def source(root, part):
    f = root / part / "manifest.json"
    meta = read(f)
    if part != "gj":
        raw = root / f"{part}.json"
        records = read(raw)
        if digest(raw) != meta["sources"][str(raw)] or [r["id"] for r in records] != [
            r["id"] for r in meta["rows"]
        ]:
            raise ValueError("inconsistent definitions")
        if any(split(r["radical"]) != part for r in records):
            raise ValueError("unexpected radical")
    else:
        records = meta["rows"]
    if part == "train":
        records = records[:TRAIN]
    return records, digest(f)


def storage(root, part):
    return root / "damage" / part


def setup(root, part, workers=2):
    import cv2 as cv

    cv.setNumThreads(1)
    then = time.monotonic()
    rows, signature = source(root, part)
    n = len(rows)
    dest = storage(root, part)
    dest.mkdir(exist_ok=True, parents=True)
    if (dest / "dataset.json").exists():
        raise FileExistsError(dest)
    offsets = {"train": 0, "validation": 100000, "test": 200000}
    guide_font = ACGJM if part == "gj" else IPAMJ
    columns = (
        ["edited", "ref", "warped"]
        if part == "gj"
        else ["edited", "ref", "warped", "clean"]
    )
    if part == "train":
        columns.extend(["aligned", "weighted"])
    arrays = {
        k: np.memmap(dest / f"{k}128.raw", np.uint8, "w+", shape=(n, 128, 128))
        for k in columns
    }
    kinds = []
    saved = {}

    def make(first):
        current = rows[first : first + BLOCK]
        ref = Master(guide_font, current).images(128)
        if part == "gj":
            edits = np.memmap(
                root / "repair/gj/catalogue-128.raw", np.uint8, "r", shape=(n, 128, 128)
            )[first : first + len(current)]
            return {"edited": edits, "ref": ref, "warped": register(edits, ref)}, [], []
        names = [KINDS[i % len(KINDS)] for i in range(first, first + len(current))]
        altered = [
            damage(r["kage"], kind, SEED + offsets[part] + first + i)
            for i, (r, kind) in enumerate(zip(current, names, strict=True))
        ]
        true = [r["kage"] for r in current]

        def render(glyphs):
            return compile_otf(
                {"glyphs": glyphs, "dependencies": {}, "weight": 400}, (128,)
            )[0][128]

        clean = render(true)
        edits = render(altered)
        output = {
            "ref": ref,
            "edited": edits,
            "clean": clean,
            "warped": register(edits, ref),
        }
        if part == "train":
            output["aligned"] = register(clean, ref)
            # Emphasize the neighbourhood, not just the direction of a change.
            area = np.array(
                [
                    cv.dilate(cv.absdiff(a, b), np.ones((3, 3), np.uint8))
                    for a, b in zip(clean, edits, strict=True)
                ]
            )
            output["weighted"] = area
        return output, names, altered

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for i, (data, labels, altered) in enumerate(pool.map(make, range(0, n, BLOCK))):
            left = i * BLOCK
            right = left + len(data["ref"])
            kinds.extend(labels)
            if part in ("validation", "test"):
                saved.update(
                    {r["id"]: v for r, v in zip(rows[left:right], altered, strict=True)}
                )
            for k, a in data.items():
                arrays[k][left:right] = a
            if i % 20 == 0:
                print(part, right, n, round(time.monotonic() - then, 1), flush=True)
    for data in arrays.values():
        data.flush()
    if part == "gj":
        truth, _ = reference(root, "gj", 400, sizes=(128,))
        if not np.array_equal(truth[128], arrays["edited"]):
            raise ValueError("catalogue mismatch")
    if saved:
        save_json(dest / "perturbed.json", saved)
    control = arrays["clean"] if part != "gj" else arrays["edited"]
    stats = {
        k: similarity(control, v)
        for k, v in arrays.items()
        if k not in ("clean", "weighted")
    }
    print(part, stats, flush=True)
    details = {
        "split": part,
        "signature": signature,
        "n": n,
        "categories": kinds,
        "seed": SEED,
        "compiler": digest(COMPILER),
        "font": digest(guide_font),
        "cv": cv.__version__,
        "overlap": stats,
        "files": {k: digest(dest / f"{k}128.raw") for k in arrays},
    }
    if saved:
        details["perturbed"] = digest(dest / "perturbed.json")
    save_json(dest / "dataset.json", details)


def dataset(root, part):
    rows, signature = source(root, part)
    folder = storage(root, part)
    meta = read(folder / "dataset.json")
    if (
        meta["signature"] != signature
        or meta["split"] != part
        or meta["compiler"] != digest(COMPILER)
        or meta["n"] != len(rows)
        or meta["font"] != digest(ACGJM if part == "gj" else IPAMJ)
    ):
        raise ValueError("damaged set changed")
    arrays = {}
    for k, v in meta["files"].items():
        p = folder / f"{k}128.raw"
        if digest(p) != v:
            raise ValueError("modified input")
        if part != "train" and k in ("aligned", "weighted"):
            raise ValueError("training-only guide")
        arrays[k] = np.memmap(p, np.uint8, "r", shape=(len(rows), 128, 128))
    return rows, arrays, meta


def test_pair(root, part):
    if part not in ("validation", "test"):
        raise ValueError("requires clean labels")
    rows, data, meta = dataset(root, part)
    path = storage(root, part) / "perturbed.json"
    if meta["perturbed"] != digest(path):
        raise ValueError("changed perturbations")
    modified = read(path)
    before, _, outside = compile_otf(
        {
            "glyphs": [modified[v["id"]] for v in rows],
            "dependencies": {},
            "weight": 400,
        },
        SIZES,
    )
    target, over = reference(root, part, 400)
    if not np.array_equal(before[128], data["edited"]) or not np.array_equal(
        target[128], data["clean"]
    ):
        raise ValueError("invalid control")
    return before, outside, target, over


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument(
        "parts", nargs="+", choices=["train", "validation", "test", "gj"]
    )
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    for part in args.parts:
        if args.verify:
            dataset(args.root, part)
        else:
            setup(args.root, part, args.workers)
