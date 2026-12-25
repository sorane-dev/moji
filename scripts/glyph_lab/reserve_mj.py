"""Reserve a fresh image-only cohort directly from the font's Unicode cmap.

A KAGE definition is *not* required here. Include characters outside the
earlier KAGE training corpus. Ignore IVS, aliases and non-Japanese post names.
"""

import argparse
import random
from collections import Counter
from hashlib import sha256
from pathlib import Path

import freetype as ft
from comparison import read
from fidelity import Master
from highres import ACGJM, IPAMJ
from metrics import save_json
from outline import set_origin
from prepare import RECORDED, ROOT, VISUAL, digest, render, split
from quality import SIZES

COHORTS = {"supplement": ("validation", 512, 453), "novel": ("test", 1536, 457)}


def used_files(root, legacy, inverse):
    files = [
        root / p / "manifest.json"
        for p in (
            "train",
            "validation",
            "test",
            "raster",
            "qa/validation",
            "qa/test",
            "qa/confirm",
            "noto/validation",
            "noto/test",
        )
    ]
    files += [
        legacy / t / p / "manifest.json"
        for p in ("validation", "test")
        for t in ("mj", "noto")
    ]
    files += [
        inverse / model / "frozen-split.json" for model in ("parent-v1", "paired-v1")
    ]
    return files


def reserve(root, legacy, inverse, *, holdout=False):
    files = used_files(root, legacy, inverse)
    groups = COHORTS
    if holdout:
        files.extend(root / "qa" / key / "manifest.json" for key in COHORTS)
        files.append(legacy / "mj/train/manifest.json")
        groups = {"other_mj": ("test", 512, 7331)}
    excluded = set()
    names = set()
    seen = set()
    for file in files:
        data = read(file)
        rows = [data["rows"]] if "rows" in data else data["splits"].values()
        for part in rows:
            excluded.update(r["codepoint"] for r in part)
            names.update(r["id"] for r in part if "id" in r)
        if str(IPAMJ) in data.get("sources", {}) and "rows" in data:
            for start in range(0, len(data["rows"]), 128):
                master = Master(IPAMJ, data["rows"][start : start + 128])
                seen.update(sha256(image).digest() for image in master.images(256))
    radicals = inverse / "radicals.tsv"
    table = {
        int(cp, 16): int(r)
        for cp, r in (line.split() for line in radicals.read_text().splitlines())
    }
    originals = {
        r["codepoint"]
        for p in read(root / "full/split.json")["splits"].values()
        for r in p
    }
    face = ft.Face(str(IPAMJ))
    for group, (partition, n, seed) in groups.items():
        pool = [
            cp
            for cp in sorted(table)
            if cp not in excluded
            and split(table[cp]) == partition
            and face.get_char_index(cp)
        ]
        random.Random(seed).shuffle(pool)
        rows = []
        skip = Counter()
        for cp in pool:
            gid = face.get_char_index(cp)
            name = face.get_glyph_name(gid).decode()
            if (
                not name.startswith("mj0")
                or name in names
                or face.get_name_index(name.encode()) != gid
            ):
                skip["alias"] += 1
                continue
            # Require a black, non-clipped image inside the em. No candidate
            # comparison or error threshold participates in cohort selection.
            bad = False
            for s in SIZES:
                outside = []
                set_origin(face, s)
                try:
                    ink = render(face, gid, s, outside)
                except ValueError:
                    bad = True
                    break
                if outside or not ink.any():
                    bad = True
                    break
            if bad:
                skip["clipped_or_empty"] += 1
                continue
            signature = sha256(ink).digest()
            if signature in seen:
                skip["identical_256"] += 1
                continue
            seen.add(signature)
            rows.append(
                {
                    "id": name,
                    "codepoint": cp,
                    "radical": table[cp],
                    "in_pair_pool": cp in originals,
                }
            )
            names.add(name)
            excluded.add(cp)
            if len(rows) == n:
                break
        if len(rows) != n:
            raise ValueError(f"insufficient fresh rows {group}: {len(rows)}")
        folder = root / "qa" / group
        folder.mkdir(parents=True, exist_ok=True)
        record = {
            "rows": rows,
            "sources": {str(IPAMJ): digest(IPAMJ)},
            "excluded": [digest(f) for f in files],
            "radicals": digest(radicals),
            "partition": partition,
            "seed": seed,
            "skipped": dict(skip),
        }
        path = folder / "manifest.json"
        if path.exists() and read(path) != record:
            raise ValueError("supplementary cohort is frozen")
        save_json(path, record)
        print(
            group,
            len(rows),
            "outside KAGE pool",
            sum(not r["in_pair_pool"] for r in rows),
            skip,
            flush=True,
        )
    if holdout:
        reserve_gj(root, seen)


def reserve_gj(root, seen):
    """Keep additional GJ outside the 2,709 and exclude identical renders."""
    previous = root / "gj/manifest.json"
    old = read(previous)
    if digest(ACGJM) != old["sources"][str(ACGJM)]:
        raise ValueError("changed GJ font")
    for start in range(0, len(old["rows"]), 128):
        control = Master(ACGJM, old["rows"][start : start + 128])
        seen.update(sha256(tile).digest() for tile in control.images(256))
    exclude = {r["id"] for r in old["rows"]}
    face = ft.Face(str(ACGJM))
    options = list(range(1, face.num_glyphs))
    random.Random(7333).shuffle(options)
    chosen = []
    skip = Counter()
    for gid in options:
        name = face.get_glyph_name(gid).decode()
        if (
            not name.startswith("gj")
            or name in exclude
            or face.get_name_index(name.encode()) != gid
        ):
            continue
        for s in SIZES:
            outside = []
            set_origin(face, s)
            try:
                ink = render(face, gid, s, outside)
            except ValueError:
                break
            if outside or not ink.any():
                break
        else:
            signature = sha256(ink).digest()
            if signature in seen:
                skip["identical_256"] += 1
                continue
            seen.add(signature)
            chosen.append({"id": name, "cursive": int(name[2:]) in RECORDED | VISUAL})
            if len(chosen) == 2048:
                break
            continue
        skip["clipped_or_empty"] += 1
    if len(chosen) != 2048:
        raise ValueError("incomplete additional GJ cohort")
    path = root / "qa/other_gj/manifest.json"
    record = {
        "rows": chosen,
        "sources": {str(ACGJM): digest(ACGJM)},
        "prior": digest(previous),
        "partition": "test",
        "seed": 7333,
        "skipped": dict(skip),
    }
    if path.exists() and read(path) != record:
        raise ValueError("GJ cohort is already frozen")
    path.parent.mkdir(parents=True, exist_ok=True)
    save_json(path, record)
    print("other_gj", len(chosen), skip, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--previous", type=Path, default=ROOT / "work/issue-133/lab")
    p.add_argument("--inverse", type=Path, default=ROOT / "work/issue-133/inverse")
    p.add_argument("--holdout", action="store_true")
    a = p.parse_args()
    reserve(a.root, a.previous, a.inverse, holdout=a.holdout)
