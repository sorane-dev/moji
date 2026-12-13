# /// script
# requires-python = ">=3.12"
# dependencies = ["freetype-py==2.5.1", "numpy==2.5.5", "pillow==13.0.0", "scipy==1.18.1"]
# ///
"""Opt-in multi-font fitting for standard KAGE hentaigana."""

import argparse
import base64
import json
import subprocess
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from scipy.ndimage import label
from score_hentaigana import (
    Shape,
    alpha,
    compare,
    data_url,
    load_rows,
    noto_face,
    render,
)


def reduce_mask(mask):
    half = ((mask.astype(np.uint16).reshape(128, 2, 128, 2).sum(axis=(1, 3)) + 2) // 4).astype(
        np.uint8
    )
    return base64.b64encode(half.tobytes()).decode()


def search(rows, font, jobs):
    work = []
    for row in rows:
        noto = render(font, int(row["cp"].removeprefix("U+"), 16), 400)
        work.append(
            json.dumps(
                {
                    "id": row["id"],
                    "seed": row["proposed"],
                    "ipa": reduce_mask(alpha(row["drawings"][0])),
                    "noto": reduce_mask(noto),
                    "skip": row["nested"] or not row["match"] or "参照先例外" in row["flags"],
                }
            )
        )

    def worker(index):
        payload = "\n".join(work[index::jobs])
        result = subprocess.run(
            ["node", str(Path(__file__).with_suffix(".cjs"))],
            input=payload,
            text=True,
            capture_output=True,
            check=False,
        )
        if result.returncode:
            raise RuntimeError(result.stderr)
        return [json.loads(line) for line in result.stdout.splitlines()]

    with ThreadPoolExecutor(jobs) as pool:
        items = {
            item["id"]: item["candidates"]
            for batch in pool.map(worker, range(jobs))
            for item in batch
        }
    if set(items) != {r["id"] for r in rows}:
        raise ValueError("incomplete search")
    return items


def structure(mask):
    n = len(mask)
    ink = mask >= 128
    regions, _ = label(ink, np.ones((3, 3)))
    holes, _ = label(np.pad(~ink, 1, constant_values=True))
    limit = 12 if n == 256 else 2
    return (
        int((np.bincount(holes.ravel())[2:] >= limit).sum()),
        int((np.bincount(regions.ravel())[1:] >= limit).sum()),
    )


def counts(mask):
    small = ((mask.reshape(64, 4, 64, 4).sum(axis=(1, 3)) + 8) // 16).astype(np.uint8)
    return (*structure(mask), *structure(small))


def pattern(raw):
    return [s.split(":")[:3] for s in raw.split("$")]


def measure(candidate, row, refs, target):
    mask = np.frombuffer(zlib.decompress(base64.b64decode(candidate["pixels"])), np.uint8).reshape(
        256, 256
    )
    shape = Shape(mask)
    ipa, noto = [compare(shape, ref) for ref in refs]
    raw = candidate["raw"]
    if pattern(raw) != pattern(row["proposed"]):
        raise ValueError("changed stroke or ornament")
    topology = counts(mask)
    gap = [abs(a - b) for a, b in zip(topology, target)]
    flags = [
        s for s in row["flags"] if s not in ("構造差64", "構造差256", "枠外座標", "一致度低下")
    ]
    if any(gap[:2]):
        flags.append("構造差256")
    if any(gap[2:]):
        flags.append("構造差64")
    if shape.raw[[0, -1], :].any() or shape.raw[:, [0, -1]].any():
        flags.append("描画枠に接触")
    if any(not 0 <= int(x) <= 200 for s in raw.split("$") for x in s.split(":")[3:]):
        flags.append("枠外座標")
    if ipa["raw"] <= row["original"]:
        flags.append("一致度低下")
    return {
        "weight": candidate["weight"],
        "step": candidate["step"],
        "raw": raw,
        "flags": flags,
        "gap": gap,
        "ipa": ipa,
        "noto": noto,
        "score": (ipa["score"] + noto["score"]) / 2,
        "mask": mask,
    }


def allowed(item, seed):
    return (
        not set(item["flags"]).difference(seed["flags"])
        and all(x <= y for x, y in zip(item["gap"], seed["gap"]))
        and item["ipa"]["raw"] >= seed["ipa"]["raw"] - 0.03
        and item["ipa"]["score"] >= seed["ipa"]["score"] - 0.025
    )


def choose(items):
    seed = items[0]
    valid = [item for item in items if allowed(item, seed)]
    control = max((item for item in valid if not item["weight"]), key=lambda r: r["ipa"]["score"])
    # Rerank all searches, including the IPA-only control, against both references.
    shared = max(
        (item for item in valid if item["noto"]["score"] >= seed["noto"]["score"]),
        key=lambda r: r["score"],
    )
    return seed, control, shared


def select(row, pool, font):
    ref = alpha(row["drawings"][0])
    target = counts(ref)
    noto = render(font, int(row["cp"].removeprefix("U+"), 16), 400)
    refs = Shape(ref), Shape(noto)
    items = [measure(item, row, refs, target) for item in pool]
    seed, control, shared = choose(items)
    if (
        seed["raw"] != row["proposed"]
        or not np.array_equal(seed["mask"], alpha(row["drawings"][2]))
        or abs(seed["ipa"]["raw"] - row["score"]) > 1e-7
    ):
        raise ValueError("input or renderer mismatch: " + row["id"])
    if set(seed["flags"]) - {"描画枠に接触"} != set(row["flags"]):
        raise ValueError("structure mismatch: " + row["id"])
    result = {
        name: {k: v for k, v in item.items() if k != "mask"}
        for name, item in zip(("seed", "control", "shared"), (seed, control, shared))
    }
    result["seed_url"] = row["drawings"][2]
    result["control_url"] = data_url(control["mask"])
    return {
        **row,
        "proposed": shared["raw"],
        "flags": shared["flags"],
        "score": shared["ipa"]["raw"],
        "drawings": [*row["drawings"][:2], data_url(shared["mask"])],
        "fit": result,
    }


def run(args):
    if args.inputs.resolve() == (args.out / "inputs.json").resolve():
        raise ValueError("choose a separate output directory to preserve the original KAGE")
    args.out.mkdir(exist_ok=True, parents=True)
    rows = load_rows(args.source)
    inputs = {r["kage"]: r for r in json.loads(args.inputs.read_text())}
    font = noto_face(args.noto)
    pool = search(rows, font, args.jobs)
    selected = []
    bases = []
    for row in rows:
        item = select(row, pool[row["id"]], font)
        source = inputs[row["id"]]
        if source["cp"] != row["cp"]:
            raise ValueError("wrong source mapping")
        bases.append(
            {
                "kage": row["id"],
                "cp": row["cp"],
                "gid": source["gid"],
                "raw": item["proposed"],
                "deps": {},
            }
        )
        for field in ("rank", "dual", "width"):
            item.pop(field, None)
        item.pop("large", None)
        item.pop("tiny", None)
        item.pop("retouch", None)
        item.pop("pilot", None)
        selected.append(item)
    for name, data in (("standard", selected), ("inputs", bases)):
        (args.out / (name + ".json")).write_text(json.dumps(data, separators=(",", ":")))
    for key in ("seed", "control", "shared"):
        records = [r["fit"][key] for r in selected]
        print(
            key,
            "updated",
            sum(r["weight"] is not None for r in records),
            "flagged",
            sum(bool(r["flags"]) for r in records),
            "mean IPA IoU, IPA, Noto, composite",
            np.mean(
                [
                    [r["ipa"]["raw"], r["ipa"]["score"], r["noto"]["score"], r["score"]]
                    for r in records
                ],
                axis=0,
            ),
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="planning/review.html or check.json")
    parser.add_argument("inputs", type=Path, help="original fit-cursive inputs.json")
    parser.add_argument("noto", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--jobs", type=int, default=4)
    run(parser.parse_args())
