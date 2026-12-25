"""New disjoint images for supervision after the scale predictors are frozen."""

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
from prepare import RECORDED, ROOT, VISUAL, digest, split
from variant_data import intact, previous

GROUPS = {
    "cal_train": ("train", 8192, 133701),
    "cal_validation": ("validation", 768, 133703),
    "cal_test": ("test", 96, 133707),
    "cal_gj": ("test", 1024, 133709),
}


EVALUATION = {"view_test": ("test", 512, 865721), "view_gj": ("test", 512, 865727)}


def reserve(root, legacy, inverse, *, additional=False):
    used, bases, seen, excluded = previous(root, legacy, inverse)
    earlier = [
        ("ivs", IPAMJ),
        ("scale_gj", ACGJM),
        ("fresh_ivs", IPAMJ),
        ("fresh_gj", ACGJM),
    ]
    if additional:
        earlier.extend(
            (part, ACGJM if part.endswith("_gj") else IPAMJ) for part in GROUPS
        )
        earlier.extend([("confirm", IPAMJ), ("reserve512", IPAMJ)])
    for part, font in earlier:
        p = (
            (root if part in ("confirm", "reserve512") else root / "qa")
            / part
            / "manifest.json"
        )
        excluded.append(digest(p))
        rows = read(p)["rows"]
        used.update(r["id"] for r in rows)
        bases.update(r["codepoint"] for r in rows if "codepoint" in r)
        for i in range(0, len(rows), 128):
            seen.update(
                sha256(x).digest() for x in Master(font, rows[i : i + 128]).images(256)
            )
    table = inverse / "radicals.tsv"
    radicals = {
        int(c, 16): int(k)
        for c, k in (z.split() for z in table.read_text().splitlines())
    }
    for part, (group, count, seed) in (EVALUATION if additional else GROUPS).items():
        gj = part.endswith("_gj")
        font = ACGJM if gj else IPAMJ
        face = ft.Face(str(font))
        choices = (
            list(range(1, face.num_glyphs))
            if gj
            else [
                cp
                for cp in sorted(radicals)
                if cp not in bases
                and split(radicals[cp]) == group
                and face.get_char_index(cp)
            ]
        )
        random.Random(seed).shuffle(choices)
        skip = Counter()
        records = []
        for index in choices:
            gid = index if gj else face.get_char_index(index)
            name = face.get_glyph_name(gid).decode()
            if (
                not name.startswith("gj" if gj else "mj0")
                or name in used
                or face.get_name_index(name.encode()) != gid
            ):
                skip["alias_or_prior"] += 1
                continue
            mask = intact(face, gid)
            if not mask or mask in seen:
                skip["invalid_or_repeated"] += 1
                continue
            seen.add(mask)
            used.add(name)
            if gj:
                row = {"id": name, "cursive": int(name[2:]) in RECORDED | VISUAL}
            else:
                row = {"id": name, "codepoint": index, "radical": radicals[index]}
                bases.add(index)
            records.append(row)
            if len(records) == count:
                break
        print(part, len(records), dict(skip), flush=True)
        if len(records) != count and (not additional or not records):
            raise ValueError("insufficient new samples")
        doc = {
            "rows": records,
            "sources": {str(font): digest(font)},
            "excluded": excluded,
            "radicals": digest(table),
            "partition": group,
            "seed": seed,
            "rejected": dict(skip),
        }
        p = root / "qa" / part / "manifest.json"
        p.parent.mkdir(exist_ok=True, parents=True)
        if p.exists() and read(p) != doc:
            raise ValueError("changed confidence split")
        save_json(p, doc)
        excluded.append(digest(p))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument("--previous", type=Path, default=ROOT / "work/issue-133/lab")
    ap.add_argument("--inverse", type=Path, default=ROOT / "work/issue-133/inverse")
    ap.add_argument("--additional", action="store_true")
    a = ap.parse_args()
    reserve(a.root, a.previous, a.inverse, additional=a.additional)
