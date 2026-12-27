"""Prepare disjoint Mincho/Gothic pairs and held-out IPAmj inputs for glyph_transfer."""

from __future__ import annotations

import argparse
import hashlib
import json
import unicodedata
from collections import Counter
from contextlib import ExitStack
from pathlib import Path

import cv2
import freetype as ft
import numpy as np

if __package__:
    from .audit_gothic import CASES, read_cases
    from .gothic_quality import ink, render, soft_iou
else:
    from audit_gothic import CASES, read_cases
    from gothic_quality import ink, render, soft_iou

PARTS = ("train", "valid", "test")
SHOWCASE = set(map(ord, "永国文選漢字明朝高橋渡辺崎龍"))
ROOT = Path("work/bunsen-gothic-proto")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def split(radical):
    if not 1 <= radical <= 214:
        raise ValueError(f"Bad radical {radical}")
    return {0: "test", 1: "valid"}.get(radical % 10, "train")


def kana_family(cp):
    # Keep katakana, small forms and the voiced forms of a syllable in the same split.
    if not (0x3041 <= cp <= 0x3096 or 0x30A1 <= cp <= 0x30FA):
        raise ValueError(f"Not a standard kana syllable U+{cp:04X}")
    base = ord(unicodedata.normalize("NFD", chr(cp))[0])
    if base >= 0x30A1:
        base -= 0x60
    return chr(base).translate(
        str.maketrans("ぁぃぅぇぉっゃゅょゎゕゖ", "あいうえおつやゆよわかけ")
    )


def normal(cp):
    return unicodedata.normalize("NFKC", chr(cp))


def deduplicate(seen, images):
    keys = [hashlib.sha256(mask).digest() for mask in images]
    if any(not ink(mask) for mask in images) or any(key in seen for key in keys):
        return False
    seen.update(keys)
    return True


def save(path, data):
    path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    )


def save_pairs(path, pairs, *, augmented=False):
    path.mkdir()
    with ExitStack() as files:
        streams = [
            files.enter_context((path / f"{key}.raw").open("xb"))
            for key in ("mj", "input", "target")
        ]
        rows = []
        for row, images in pairs:
            for stream, image in zip(streams, images, strict=True):
                if image.dtype != np.uint8 or image.shape != (256, 256):
                    raise ValueError("Bad training image")
                image.tofile(stream)
            rows.append(row)
    if not rows or (not augmented and len({r["cp"] for r in rows}) != len(rows)):
        raise ValueError(f"Missing or duplicate pairs in {path}")
    save(path / "rows.json", rows)
    print(path, len(rows), flush=True)
    return {
        "count": len(rows),
        "files": {p.name: digest(p) for p in sorted(path.iterdir())},
    }


def ipa_groups(rows, radicals, trained):
    # Replay the identity selection in train_ipaex_adapter.py before shuffling by radical.
    pool = [
        r
        for r in rows
        if r["tier"] == "tier1_ipaex_kanji" and r["seq"][0] not in SHOWCASE
    ]
    legacy = np.random.default_rng(42).choice(
        len(pool), min(1024, len(pool)), replace=False
    )
    used = {pool[i]["seq"][0] for i in legacy}
    hidden = {normal(cp) for cp in trained | used | SHOWCASE}
    groups = {k: [] for k in PARTS}
    for i in np.random.default_rng(1234).permutation(len(pool)):
        r = pool[i]
        (cp,) = r["seq"]
        group = split(radicals[cp])
        if group != "train" and normal(cp) in hidden:
            continue
        groups[group].append(
            {
                "cp": cp,
                "id": r["gid"],
                "target": r["exg_gid"],
                "radical": radicals[cp],
                "from_old": cp in used,
            }
        )
    groups["train"].sort(key=lambda r: not r["from_old"])
    return groups


def ipa_images(records, faces, seen):
    mj, exm, exg = faces
    for idx in np.random.default_rng(2468).permutation(len(records)):
        row = records[idx]
        cp = row["cp"]
        gid = exm.get_char_index(cp)
        if not gid or not row["target"] or row["target"] != exg.get_char_index(cp):
            raise ValueError(f"Mismatched IPAex pair U+{cp:04X}")
        images = render(mj, row["id"]), render(exm, gid), render(exg, row["target"])
        if deduplicate(seen, images):
            yield {**row, "io": round(soft_iou(*images[:2]), 6)}, images


def noto_face(path, style):
    face = ft.Face(str(path))
    if not face.family_name.startswith(f"Noto {style} CJK JP".encode()):
        raise ValueError(f"Expected Japanese Noto {style} face in {path}")
    if face.has_multiple_masters:
        axes = face.get_variation_info().axes
        if [a.tag for a in axes] != ["wght"] or not axes[0].minimum <= 400 <= axes[
            0
        ].maximum:
            raise ValueError("Expected a single Noto wght axis covering Regular")
        face.set_var_design_coords([400])
    elif face.style_name != b"Regular":
        raise ValueError("Use a variable or Regular face")
    return face


def noto_pool(rows, radicals, trained):
    # Only unambiguous Tier 2 single codepoints, never the IVS regression list or Tier 1 aliases.
    excluded = SHOWCASE | {r["seq"][0] for r in rows if r.get("seq")}
    for gid, _, _ in read_cases(CASES):
        excluded.update(s[0] for s in rows[gid].get("seqs", []) if s)
    blocked = {normal(cp) for cp in excluded}
    pool = {k: [] for k in PARTS}
    for r in rows:
        if r["tier"] != "tier2_ipamj_transfer_only":
            continue
        for seq in r.get("seqs", []):
            cp = seq[0]
            if (
                len(seq) != 1
                or cp not in radicals
                or normal(cp) in blocked
                or normal(cp) != chr(cp)
            ):
                continue
            name = split(radicals[cp])
            if name == "train" or cp not in trained:
                pool[name].append({"cp": cp, "id": r["gid"], "radical": radicals[cp]})
            break
    return pool


def noto_images(records, count, faces, seen):
    mj, serif, sans = faces
    n = 0
    for idx in np.random.default_rng(133).permutation(len(records)):
        row = records[idx]
        cp = row["cp"]
        a, b = serif.get_char_index(cp), sans.get_char_index(cp)
        if not a or not b:
            continue
        # hhea ascenders of the two Noto faces are different and include extra line spacing.
        # Use the same ideographic em box as the IPA inputs, including rounding at the baseline.
        images = (
            render(mj, row["id"]),
            render(serif, a, baseline=226),
            render(sans, b, baseline=226),
        )
        if not deduplicate(seen, images):
            continue
        yield {**row, "source": a, "target": b}, images
        n += 1
        if n == count:
            return
    raise ValueError(f"Only {n} of {count} eligible Noto pairs")


def prepare(args):
    sources = {
        "mj": args.proto / "sources/ipamj/ipamjm.ttf",
        "ipaexm": args.proto / "sources/ipaex/IPAexfont00401/ipaexm.ttf",
        "ipaexg": args.proto / "sources/ipaex/IPAexfont00401/ipaexg.ttf",
        "classes": args.proto / "classification.json",
        "radicals": args.radicals,
        "base": args.base_manifest,
        "regressions": CASES,
    }
    rows = json.loads(sources["classes"].read_text())["rows"]
    if any(r["gid"] != i for i, r in enumerate(rows)):
        raise ValueError("classification must be in MJ glyph order")
    radicals = {
        int(k, 16): int(r)
        for k, r in (line.split() for line in args.radicals.read_text().splitlines())
    }
    base = json.loads(args.base_manifest.read_text())["rows"]
    if not base or any(
        split(r["radical"]) != "train" or radicals[r["codepoint"]] != r["radical"]
        for r in base
    ):
        raise ValueError("Base manifest must list training radicals only")
    trained = {r["codepoint"] for r in base}
    groups = ipa_groups(rows, radicals, trained)
    counts = Counter()
    for name, group in groups.items():
        counts.update({normal(row["cp"]) for row in group})
    if any(n > 1 for n in counts.values()):
        raise ValueError("An IPA character occurs in multiple splits")
    faces = [ft.Face(str(sources[key])) for key in ("mj", "ipaexm", "ipaexg")]
    args.out.mkdir(parents=True)
    seen = set()
    sets = {
        name: save_pairs(args.out / name, ipa_images(group, faces, seen))
        for name, group in groups.items()
    }
    if args.noto:
        sources["serif"], sources["sans"] = args.noto
        noto = [
            faces[0],
            noto_face(args.noto[0], "Serif"),
            noto_face(args.noto[1], "Sans"),
        ]
        for name, group in noto_pool(rows, radicals, trained).items():
            tag = "noto-" + name
            n = args.noto_count if name == "train" else args.noto_eval
            sets[tag] = save_pairs(args.out / tag, noto_images(group, n, noto, seen))
    save(
        args.out / "manifest.json",
        {
            "size": 256,
            "freetype": ft.version(),
            "sources": {k: digest(p) for k, p in sources.items()},
            "sets": sets,
        },
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--proto", type=Path, default=ROOT)
    p.add_argument("--out", type=Path, required=True, help="New directory")
    p.add_argument("--radicals", type=Path, required=True)
    p.add_argument("--base-manifest", type=Path, required=True)
    p.add_argument("--noto", type=Path, nargs=2, metavar=("SERIF", "SANS"))
    p.add_argument("--noto-count", type=int, default=7777)
    p.add_argument("--noto-eval", type=int, default=512)
    args = p.parse_args()
    if args.noto_count < 1 or args.noto_eval < 1:
        p.error("Expected positive sample counts")
    cv2.setNumThreads(1)
    prepare(args)


if __name__ == "__main__":
    main()
