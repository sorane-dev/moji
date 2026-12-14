"""Build the local review tiles and check that no new IVS pair collapses."""

import csv
import json
import sys
from multiprocessing import get_context
from pathlib import Path

import cv2
import numpy as np
from junctions import tile


def plates(job):
    root, out, n, batch = job
    masks = np.memmap(out / "render" / f"{n:03}.bin", dtype="u1", mode="r").reshape(
        -1, 2, 256, 256
    )
    spacing = any("spacing" in case for case in batch)
    strip = np.full((8, 256, 6 if spacing else 5, 256), 255, np.uint8)
    for i, case in enumerate(batch):
        if i % 8 == 0:
            strip.fill(255)
        pos = case["index"]
        r = tile(root / "site", pos // 8)[pos % 8]
        old, new = masks[i]
        if not np.array_equal(old, r[6]):
            raise ValueError(case["kage"])
        views = [r[0], r[4], old, new, r[1]]
        if spacing:
            views.append(
                np.fromfile(out / "joined" / f"{pos}.bin", np.uint8).reshape(256, 256)
                if "spacing" in case
                else new
            )
        strip[i % 8] = 255 - np.stack(views, axis=1)
        if i % 8 == 7 or i + 1 == len(batch):
            path = out / "site/tiles" / f"{n * 16 + i // 8}.png"
            if not cv2.imwrite(
                str(path), strip.reshape(2048, -1), [cv2.IMWRITE_PNG_COMPRESSION, 1]
            ):
                raise OSError(path)


def variant_masks(job):
    root, out, n, items = job
    rows = tile(root / "site", n)
    result = {}
    for key, index, slot in items:
        old = rows[index % 8, 6]
        new = (
            old
            if slot is None
            else np.memmap(
                out / "render" / f"{slot // 128:03}.bin",
                dtype="u1",
                mode="r",
                offset=(2 * (slot % 128) + 1) * 65536,
                shape=(256, 256),
            )
        )
        result[key] = (
            np.packbits(old >= 128).tobytes(),
            np.packbits(new >= 128).tobytes(),
        )
    return result


def run(root, out):
    cases = json.loads((out / "cases.json").read_text())
    (out / "site/tiles").mkdir(parents=True, exist_ok=True)
    slots = {c["index"]: i for i, c in enumerate(cases)}
    with (root / "site/comparison.csv").open() as f:
        index = {r["kage"]: int(r["index"]) for r in csv.DictReader(f)}
    with (root / "site/variants.csv").open() as f:
        variants = list(csv.DictReader(f))
    need = {}
    for r in variants:
        for k in [r["base"], r["kage"]]:
            i = index[k]
            need.setdefault(i // 8, {})[k] = (k, i, slots.get(i))
    with get_context("spawn").Pool(
        5, initializer=cv2.setNumThreads, initargs=(1,)
    ) as pool:
        pool.map(
            plates,
            [
                (root, out, i // 128, cases[i : i + 128])
                for i in range(0, len(cases), 128)
            ],
        )
        pairs = {}
        for result in pool.imap(
            variant_masks,
            [(root, out, n, list(v.values())) for n, v in need.items()],
            chunksize=16,
        ):
            pairs.update(result)
    # Compare all four selections so the report can change its acceptance
    # criteria without repeating the full mask extraction.
    with (out / "ivs.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["base", "variant", "old_old", "old_new", "new_old", "new_new"])
        for r in variants:
            a, b = r["base"], r["kage"]
            flags = [int(x == y) for x in pairs[a] for y in pairs[b]]
            if flags[0] != (int(r["selected_diff"]) == 0):
                raise ValueError(b)
            w.writerow([a, b, *flags])
    print(len(cases), "tiles checked", len(variants), "IVS checked")


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
