"""Freeze a larger source-paired corpus. Use new final cases for new experiments."""

import argparse
import json
import random
import subprocess
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np
from metrics import save_json
from prepare import CATALOG, RECORDED, ROOT, SOURCES, VISUAL, digest, split

IPAMJ = SOURCES / "ipamj-reference-font/ipamjm.ttf"
ACGJM = Path.home() / ".local/share/ibisOffice/fonts/ACGJMincho/acgjm.ttf"
RENDER = ROOT / "target/release/examples/gj_grass_render"
PRESETS = [
    ROOT / "presets/mincho-v10-bunsen.json",
    ROOT / "presets/gothic-v7-bunsen.json",
]
VIEWS = ("ref", "src", "dst")


def freeze(out, pool, old, parents=None):
    used = set()
    for part in ("train", "validation", "test"):
        for task in ("noto", "mj"):
            previous = json.loads((old / task / part / "manifest.json").read_text())
            used.update(r["codepoint"] for r in previous["rows"])
    if parents:
        for group in json.loads(parents.read_text())["splits"].values():
            used.update(r["codepoint"] for r in group)
    groups = json.loads(pool.read_text())["splits"]
    keys = set()
    for i, part in enumerate(("train", "validation", "test")):
        available = groups[part]
        if part != "train":
            available = [r for r in available if r["codepoint"] not in used]
        random.Random(1337 + i).shuffle(available)
        take = {"train": len(available), "validation": 384, "test": 1024}[part]
        if len(available) < take:
            raise ValueError("not enough fresh " + part + " glyphs")
        rows = available[:take]
        for row in rows:
            if split(row["radical"]) != part:
                raise ValueError("incorrect partition")
            for k in ("id", "codepoint", "source", "kage"):
                v = (k, row[k])
                if v in keys:
                    raise ValueError(f"duplicate {k}")
                keys.add(v)
            row["strokes"] = row["kage"].count("$") + 1
        print(
            part, len(rows), "dense", sum(r["strokes"] >= 24 for r in rows), flush=True
        )
        save_json(out / f"{part}.json", rows)


def batch_render(rows, font, deps, sizes):
    batch = {
        "dependencies": deps,
        "glyphs": {r["id"]: [r["kage"]] for r in rows},
        "sizes": sizes,
        "styles": [["mincho", 400], ["gothic", 400]],
    }
    raw = subprocess.check_output([RENDER, font], input=json.dumps(batch).encode())
    tiles = np.frombuffer(raw, np.uint8).reshape(
        len(rows), 3, sum(s * s for s in sizes)
    )
    # The Rust renderer iterates a BTreeMap. Restore the seeded input order.
    positions = {name: i for i, name in enumerate(sorted(batch["glyphs"]))}
    return tiles[[positions[r["id"]] for r in rows]]


def render_split(path, rows, font, deps, sizes, source):
    path.mkdir(parents=True, exist_ok=True)
    files = {
        (view, s): np.memmap(
            path / f"{view}{s}.raw", mode="w+", dtype=np.uint8, shape=(len(rows), s, s)
        )
        for view in VIEWS
        for s in sizes
    }
    blocks = [rows[i : i + 128] for i in range(0, len(rows), 128)]
    start = 0
    with ThreadPoolExecutor(max_workers=6) as executor:
        for batch in executor.map(
            partial(batch_render, font=font, deps=deps, sizes=sizes), blocks
        ):
            stop = start + len(batch)
            offset = 0
            for s in sizes:
                tiles = batch[:, :, offset : offset + s * s].reshape(
                    len(batch), 3, s, s
                )
                if np.any(tiles.max(axis=(2, 3)) == 0):
                    raise ValueError(f"missing ink at {path} near {start}")
                for v, view in enumerate(VIEWS):
                    files[view, s][start:stop] = tiles[:, v]
                offset += s * s
            start = stop
            if stop % 2048 == 0:
                print(path, stop, flush=True)
    if start != len(rows):
        raise ValueError("partial render")
    for file in files.values():
        file.flush()
    meta = {
        "rows": [{k: v for k, v in row.items() if k != "kage"} for row in rows],
        "masks": {
            Path(a.filename).name: digest(Path(a.filename)) for a in files.values()
        },
        "sources": {str(p): digest(p) for p in [source, font, RENDER, *PRESETS]},
    }
    save_json(path / "manifest.json", meta)
    print("Saved", path, len(rows), flush=True)


def images(path, view, size, check=True):
    meta = json.loads((path / "manifest.json").read_text())
    p = path / f"{view}{size}.raw"
    if check and digest(p) != meta["masks"][p.name]:
        raise ValueError(f"incorrect input {p}")
    return np.memmap(p, dtype=np.uint8, mode="r", shape=(len(meta["rows"]), size, size))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path)
    p.add_argument("--previous", type=Path, default=ROOT / "work/issue-133/lab")
    p.add_argument("--parents", type=Path)
    p.add_argument(
        "--parts",
        nargs="+",
        choices=["train", "validation", "test", "gj"],
        default=["validation", "test", "gj", "train"],
    )
    p.add_argument("--freeze", action="store_true")
    args = p.parse_args()
    if args.freeze:
        freeze(args.out, args.out / "full/split.json", args.previous, args.parents)
    for part in args.parts:
        if part == "gj":
            catalog = json.loads(CATALOG.read_text())
            rows = [
                {
                    "id": r["figure_name"].lower(),
                    "kage": r["kage"],
                    "cursive": int(r["figure_name"][2:]) in RECORDED | VISUAL,
                }
                for r in catalog["items"]
            ]
            rows.sort(key=lambda r: r["id"])
            render_split(
                args.out / part,
                rows,
                ACGJM,
                catalog["dependencies"],
                [128, 256],
                CATALOG,
            )
        else:
            source = args.out / f"{part}.json"
            rows = json.loads(source.read_text())
            render_split(args.out / part, rows, IPAMJ, {}, [128, 256], source)


if __name__ == "__main__":
    main()
