"""Reserve new characters and render the candidate outlines for a learned quality gate."""

import argparse
import gzip
import json
import random
from pathlib import Path

import numpy as np
from contours import FONT_ARGS, VARIANTS, rows_for, traced
from fidelity import Master
from highres import IPAMJ
from metrics import save_json
from natural import previous
from outline import compile_otf
from prepare import ROOT, digest, split
from quality import SIZES


def reserve(root, legacy, parents):
    exclude = previous(root, legacy, parents)
    for part in ("validation", "test"):
        exclude.update(
            r["codepoint"]
            for r in json.loads((root / "noto" / part / "manifest.json").read_text())[
                "rows"
            ]
        )
    out = root / "qa"
    pool = json.loads((root / "full/split.json").read_text())["splits"]
    training = json.loads((root / "train/manifest.json").read_text())["rows"]
    seen = set()
    limit = max(
        json.loads((root / f"proxy{s}.json").read_text())["count"] for s in (24, 48)
    )
    if limit < json.loads((root / "edge8-wide.json").read_text())["count"]:
        raise ValueError("unexpected training scope")
    for part, total, seed in (
        ("train", 4096, 0),
        ("validation", 512, 443),
        ("test", 1536, 445),
    ):
        if part == "train":
            rows = training[limit : limit + total]
        else:
            options = [r for r in pool[part] if r["codepoint"] not in exclude]
            random.Random(seed).shuffle(options)
            rows = [
                {
                    "codepoint": r["codepoint"],
                    "id": r["id"],
                    "radical": r["radical"],
                    "source": r["source"],
                    "strokes": r["kage"].count("$") + 1,
                }
                for r in options[:total]
            ]
        if len(rows) != total:
            raise ValueError("incomplete QA split")
        for r in rows:
            if (
                any((k, r[k]) in seen for k in ("id", "codepoint", "source"))
                or split(r["radical"]) != part
            ):
                raise ValueError("duplicate or misplaced QA glyph")
            seen.update((k, r[k]) for k in ("id", "codepoint", "source"))
        path = out / part
        path.mkdir(exist_ok=True, parents=True)
        save_json(
            path / "manifest.json",
            {
                "rows": rows,
                "sources": {str(IPAMJ): digest(IPAMJ)},
                "pool": digest(root / "full/split.json"),
            },
        )
        print(part, total, flush=True)


def reserve_confirmation(root, legacy, parents, count=1536):
    """Last, independent test after the correction experiment on QA validation."""
    exclude = previous(root, legacy, parents)
    for dataset in ("noto", "qa"):
        for p in ("validation", "test"):
            exclude.update(
                x["codepoint"]
                for x in json.loads((root / dataset / p / "manifest.json").read_text())[
                    "rows"
                ]
            )
    path = root / "qa" / "confirm"
    path.mkdir(exist_ok=True, parents=True)
    pool = root / "full/split.json"
    options = [
        r
        for r in json.loads(pool.read_text())["splits"]["test"]
        if r["codepoint"] not in exclude
    ]
    random.Random(448).shuffle(options)
    rows = [
        {
            "codepoint": r["codepoint"],
            "id": r["id"],
            "radical": r["radical"],
            "source": r["source"],
            "strokes": r["kage"].count("$") + 1,
        }
        for r in options[:count]
    ]
    if len(rows) != count or any(split(r["radical"]) != "test" for r in rows):
        raise ValueError("incomplete confirmation split")
    if any(len({r[k] for r in rows}) != count for k in ("codepoint", "id", "source")):
        raise ValueError("duplicate confirmation row")
    meta = {"rows": rows, "sources": {str(IPAMJ): digest(IPAMJ)}, "pool": digest(pool)}
    dest = path / "manifest.json"
    if dest.exists() and json.loads(dest.read_text()) != meta:
        raise ValueError("confirmation population changed")
    save_json(dest, meta)
    print("confirm", len(rows), flush=True)


def load(root, part):
    base = root if part == "gj" else root / "qa"
    rows, font, signature = rows_for(base, part)
    return rows, Master(font, rows), signature


def reserve_refit(root):
    """Reserve the unused suffix after the edge and connection predictors."""
    src = root / "train/manifest.json"
    base = json.loads(src.read_text())
    existing = json.loads((root / "qa/train/manifest.json").read_text())["rows"]
    offset = max(
        json.loads((root / f"proxy{s}.json").read_text())["count"] for s in (24, 48)
    )
    if base["rows"][offset : offset + len(existing)] != existing:
        raise ValueError("expected the first classifier's training block")
    start = offset + len(existing)
    rows = base["rows"][start:]
    if not rows or any(split(r["radical"]) != "train" for r in rows):
        raise ValueError("expected disjoint training glyphs")
    record = {
        "rows": rows,
        "sources": {str(IPAMJ): digest(IPAMJ)},
        "offset": start,
        "training": digest(src),
    }
    path = root / "qa/refit/manifest.json"
    path.parent.mkdir(exist_ok=True)
    if path.exists() and json.loads(path.read_text()) != record:
        raise ValueError("changed reserved training block")
    save_json(path, record)
    print("refit", start, len(rows), flush=True)


def data(root, part, workers=6):
    folder = root / "qa" / part
    folder.mkdir(exist_ok=True, parents=True)
    rows, m, signature = load(root, part)
    raw = m.images(256)
    cache = (
        root / "contours" / "gj" if part == "gj" else folder
    ) / "edge8-wide-r1.json.gz"
    paths, meta = traced(
        cache, raw, root / "edge8-wide.npz", 1, signature, workers=workers
    )
    print(part, "traced", len(rows), flush=True)
    hashes = {}
    for i, strings in enumerate(paths):
        outputs, _, over = compile_otf(
            {"paths": strings, "side": meta["side"]}, SIZES, font_args=FONT_ARGS
        )
        for s, tiles in outputs.items():
            name = folder / f"v{i}-{s}.raw"
            tiles.tofile(name)
            hashes[name.name] = digest(name)
        if any(over.values()):
            raise ValueError(f"candidate extent exceeds the em {part} {i}")
        print(part, "candidate", i, flush=True)
    save_json(
        folder / "tiles.json",
        {"mask_hashes": hashes, "metadata": meta, "paths": digest(cache)},
    )


def cache(root, part):
    """Load paths and predictions only. Control inputs are checked before re-use."""
    folder = root / "qa" / part
    file = (root / "contours/gj" if part == "gj" else folder) / "edge8-wide-r1.json.gz"
    meta = json.loads((folder / "tiles.json").read_text())
    if digest(file) != meta["paths"]:
        raise ValueError("unexpected candidates")
    with gzip.open(file, "rt") as handle:
        data = json.load(handle)
    return data["paths"], data["metadata"]["side"], meta["metadata"]["signature"]


def candidates(root, part):
    rows, master, signature = load(root, part)
    folder = root / "qa" / part
    meta = json.loads((folder / "tiles.json").read_text())
    if meta["metadata"]["signature"] != signature:
        raise ValueError("candidate order changed")

    def render(i, s):
        file = folder / f"v{i}-{s}.raw"
        if digest(file) != meta["mask_hashes"][file.name]:
            raise ValueError("cached candidate changed")
        return np.memmap(file, np.uint8, "r", shape=(len(rows), s, s))

    return (
        rows,
        master,
        {s: [render(i, s) for i in range(len(VARIANTS))] for s in SIZES},
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--reserve", action="store_true")
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--previous", type=Path, default=ROOT / "work/issue-133/lab")
    p.add_argument("--parents", type=Path)
    p.add_argument(
        "--parts",
        nargs="+",
        choices=[
            "train",
            "validation",
            "test",
            "gj",
            "confirm",
            "novel",
            "supplement",
            "other_gj",
            "other_mj",
            "refit",
            "scale_gj",
            "ivs",
            "fresh_gj",
            "fresh_ivs",
            "cal_train",
            "cal_validation",
            "cal_test",
            "cal_gj",
            "view_gj",
            "view_test",
            "integral_ivs",
            "integral_gj",
        ],
        default=["validation", "train", "gj", "test"],
    )
    a = p.parse_args()
    if a.reserve:
        if set(a.parts) & {
            "novel",
            "supplement",
            "other_mj",
            "other_gj",
            "refit",
            "scale_gj",
            "ivs",
            "fresh_gj",
            "fresh_ivs",
            "cal_train",
            "cal_validation",
            "cal_test",
            "cal_gj",
            "view_gj",
            "view_test",
            "integral_ivs",
            "integral_gj",
        }:
            p.error("use reserve_mj.py for the image-only cohorts")
        if any(part != "confirm" for part in a.parts):
            reserve(a.root, a.previous, a.parents)
        if "confirm" in a.parts:
            reserve_confirmation(a.root, a.previous, a.parents)
    for part in a.parts:
        if part == "refit":
            reserve_refit(a.root)
        data(a.root, part, a.workers)
