"""Reserve non-default MJ variation glyphs and a final disjoint GJ comparison.

The default Unicode character may have appeared in an older test partition.
Use a single variant per base, and neither the variant nor its base can be
in the training radical groups. The default is an evaluation distractor only.
"""

import argparse
import random
from collections import Counter
from hashlib import sha256
from pathlib import Path

import freetype as ft
from comparison import read
from fidelity import Master
from fontTools.ttLib import TTFont
from highres import ACGJM, IPAMJ
from metrics import save_json
from outline import set_origin
from prepare import RECORDED, ROOT, VISUAL, digest, render, split
from quality import SIZES
from reserve_mj import used_files


def intact(face, gid):
    for s in SIZES:
        outside = []
        set_origin(face, s)
        try:
            ink = render(face, gid, s, outside)
        except ValueError:
            return None
        if outside or not ink.any():
            return None
    return sha256(ink).digest()


def previous(root, legacy, inverse):
    files = used_files(root, legacy, inverse)
    files += [
        root / "qa" / key / "manifest.json"
        for key in ("novel", "supplement", "other_mj", "other_gj")
    ]
    files += [legacy / "mj/train/manifest.json", root / "gj/manifest.json"]
    ids = set()
    cp = set()
    seen = set()
    for file in files:
        doc = read(file)
        for block in [doc["rows"]] if "rows" in doc else doc["splits"].values():
            ids.update(r["id"] for r in block if "id" in r)
            cp.update(r["codepoint"] for r in block if "codepoint" in r)
        for font in (IPAMJ, ACGJM):
            if str(font) not in doc.get("sources", {}) or "rows" not in doc:
                continue
            for i in range(0, len(doc["rows"]), 128):
                masks = Master(font, doc["rows"][i : i + 128]).images(256)
                seen.update(sha256(mask).digest() for mask in masks)
    return ids, cp, seen, [digest(file) for file in files]


def collect(root, legacy, inverse, fresh=False):
    ids, cp, seen, excluded = previous(root, legacy, inverse)
    reserved = set()
    if fresh:
        for where, font in (
            ("qa/ivs", IPAMJ),
            ("qa/scale_gj", ACGJM),
            ("confirm", IPAMJ),
        ):
            path = root / where / "manifest.json"
            rows = read(path)["rows"]
            excluded.append(digest(path))
            if where == "qa/ivs":
                reserved.update(r["codepoint"] for r in rows)
            ids.update(r["id"] for r in rows)
            cp.update(r["codepoint"] for r in rows if "codepoint" in r)
            for i in range(0, len(rows), 128):
                seen.update(
                    sha256(tile).digest()
                    for tile in Master(font, rows[i : i + 128]).images(256)
                )
    training = read(root / "train/manifest.json")["rows"]
    train_cp = {r["codepoint"] for r in training}
    table = inverse / "radicals.tsv"
    radicals = {
        int(c, 16): int(r)
        for c, r in (line.split() for line in table.read_text().splitlines())
    }
    with TTFont(IPAMJ) as font:
        variation = next(table for table in font["cmap"].tables if table.format == 14)
        items = [
            (base, selector, name)
            for selector, group in variation.uvsDict.items()
            for base, name in group
            if name and base in radicals and split(radicals[base]) == "test"
        ]
    sets = (
        (("fresh_ivs", IPAMJ, 96, 46161), ("fresh_gj", ACGJM, 1024, 46163))
        if fresh
        else (("ivs", IPAMJ, 1024, 19961), ("scale_gj", ACGJM, 1536, 19963))
    )
    for part, path, limit, seed in sets:
        face = ft.Face(str(path))
        choices = items if path == IPAMJ else list(range(1, face.num_glyphs))
        random.Random(seed).shuffle(choices)
        skip = Counter()
        bases = reserved.copy()
        rows = []
        for item in choices:
            if path == IPAMJ:
                base, selector, name = item
                gid = face.get_name_index(name.encode())
                default = face.get_char_index(base)
                if (
                    not gid
                    or gid == default
                    or not default
                    or name in ids
                    or base in bases
                ):
                    continue
                if base in train_cp:
                    raise ValueError("training base in variation test")
                control = intact(face, default)
                meta = {
                    "id": name,
                    "codepoint": base,
                    "selector": selector,
                    "radical": radicals[base],
                    "default": face.get_glyph_name(default).decode(),
                    "prior_base": base in cp,
                }
            else:
                gid = item
                name = face.get_glyph_name(gid).decode()
                if not name.startswith("gj") or name in ids:
                    continue
                meta = {"id": name, "cursive": int(name[2:]) in RECORDED | VISUAL}
            raster = intact(face, gid)
            if raster is None:
                skip["missing"] += 1
                continue
            if raster in seen:
                skip["identical_256"] += 1
                continue
            if path == IPAMJ:
                if not control or control == raster:
                    skip["indistinguishable_or_missing_default"] += 1
                    continue
                bases.add(base)
            ids.add(name)
            seen.add(raster)
            rows.append(meta)
            if len(rows) == limit:
                break
        print(
            part,
            len(rows),
            dict(skip),
            sum(r.get("prior_base", False) for r in rows),
            flush=True,
        )
        if len(rows) != limit:
            raise ValueError("insufficient test population")
        payload = {
            "rows": rows,
            "sources": {str(path): digest(path)},
            "excluded": excluded,
            "partition": "test",
            "seed": seed,
            "skipped": dict(skip),
            "radicals": digest(table),
        }
        dest = root / "qa" / part / "manifest.json"
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists() and read(dest) != payload:
            raise ValueError("changed variant populations")
        save_json(dest, payload)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--fresh", action="store_true")
    p.add_argument("--previous", type=Path, default=ROOT / "work/issue-133/lab")
    p.add_argument("--inverse", type=Path, default=ROOT / "work/issue-133/inverse")
    a = p.parse_args()
    collect(a.root, a.previous, a.inverse, a.fresh)
