"""New glyphs for evaluating a corrected raster integral.

Most untested IVSes left in IPAmj share a codepoint with earlier test
material. The variation glyph, name and 256px raster must all be new.
"""

import argparse
import random
from hashlib import sha256
from pathlib import Path

import freetype as ft
from comparison import read
from fidelity import Master
from fontTools.ttLib import TTFont
from highres import ACGJM, IPAMJ
from metrics import save_json
from prepare import RECORDED, ROOT, VISUAL, digest, split
from variant_data import intact, previous

CASES = {"integral_ivs": (128, 33471), "integral_gj": (256, 33475)}


def reserve(root, legacy, inverse):
    used, bases, seen, prior = previous(root, legacy, inverse)
    for name in (
        "qa/ivs",
        "qa/scale_gj",
        "qa/fresh_ivs",
        "qa/fresh_gj",
        "qa/cal_train",
        "qa/cal_validation",
        "qa/cal_test",
        "qa/cal_gj",
        "qa/view_test",
        "qa/view_gj",
        "confirm",
        "reserve512",
    ):
        p = root / name / "manifest.json"
        prior.append(digest(p))
        rows = read(p)["rows"]
        used.update(r["id"] for r in rows)
        bases.update(r["codepoint"] for r in rows if "codepoint" in r)
        for i in range(0, len(rows), 128):
            t = Master(ACGJM if name.endswith("_gj") else IPAMJ, rows[i : i + 128])
            seen.update(sha256(x).digest() for x in t.images(256))
    table = inverse / "radicals.tsv"
    rad = {
        int(c, 16): int(k)
        for c, k in (s.split() for s in table.read_text().splitlines())
    }
    with TTFont(IPAMJ) as font:
        uvs = next(t for t in font["cmap"].tables if t.format == 14)
        options = [
            (cp, vs, name)
            for vs, pairs in uvs.uvsDict.items()
            for cp, name in pairs
            if name and name not in used and cp in rad and split(rad[cp]) == "test"
        ]
    for part, (n, seed) in CASES.items():
        gj = part.endswith("_gj")
        font = ACGJM if gj else IPAMJ
        face = ft.Face(str(font))
        candidates = list(range(1, face.num_glyphs)) if gj else options.copy()
        random.Random(seed).shuffle(candidates)
        group = set()
        rows = []
        for v in candidates:
            if gj:
                gid = v
                name = face.get_glyph_name(gid).decode()
                if not name.startswith("gj"):
                    continue
                row = {"id": name, "cursive": int(name[2:]) in RECORDED | VISUAL}
            else:
                cp, vs, name = v
                default = face.get_char_index(cp)
                gid = face.get_name_index(name.encode())
                if not default or not gid or default == gid or cp in group:
                    continue
                row = {
                    "id": name,
                    "codepoint": cp,
                    "selector": vs,
                    "radical": rad[cp],
                    "default": face.get_glyph_name(default).decode(),
                    "tested_base": cp in bases,
                }
            if name in used or face.get_name_index(name.encode()) != gid:
                continue
            key = intact(face, gid)
            if not key or key in seen:
                continue
            used.add(name)
            seen.add(key)
            if not gj:
                group.add(cp)
            rows.append(row)
            if len(rows) == n:
                break
        if len(rows) != n:
            raise ValueError(f"only {len(rows)} new glyphs in {part}")
        doc = {
            "rows": rows,
            "sources": {str(font): digest(font)},
            "seed": seed,
            "excluded": prior,
            "radicals": digest(table),
            "used_test_bases": sum(r.get("tested_base", False) for r in rows),
        }
        p = root / "qa" / part / "manifest.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        if p.exists() and read(p) != doc:
            raise ValueError("changed evaluation population")
        save_json(p, doc)
        prior.append(digest(p))
        print(part, len(rows), "repeat bases", doc["used_test_bases"], flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument("--previous", type=Path, default=ROOT / "work/issue-133/lab")
    ap.add_argument("--inverse", type=Path, default=ROOT / "work/issue-133/inverse")
    a = ap.parse_args()
    reserve(a.root, a.previous, a.inverse)
