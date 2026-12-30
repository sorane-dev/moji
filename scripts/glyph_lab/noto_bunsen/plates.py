"""Typeset comparison sheets from the two completed collections and two originals.

An SVG is a page of 48 specimens. Each row shows the original, Study Serif and
Study Sans. When an IPA default differs, the last cell is the native mapping.
No reference contour, advance or glyph ID feeds back into either Study font.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

from noto_parts import ROOT, check, sha

from .repertoire import decode, mapping, read_pairs
from .static import EM, VERSION
from .supplements import ADMIN, DIGESTS, identities

IPA = "a3e84f495f3c388db7a1473bf1985c1c076d0c814100f10a027ca6853eb1e8cb"
STUDY = {
    "Serif": "62c60c82e15de5111c20d39d16f3922ecda3e5bac0da6bffd2419adf33079e9e",
    "Sans": "d2b8cda92d7c64d4403dc261fce02a7b05da2bb8c0f0680c3b42f998f30060c6",
}
SIZE = 48
# The first page can be viewed without downloading the complete search index.
PICKS = (
    "GJ000632",
    "MJ090002",
    "GJ000683",
    "MJ090014",
    "GJ000541",
    "MJ090003",
    "GJ000565",
    "GJ000587",
    "GJ000590",
    "GJ000674",
    "GJ000678",
    "GJ000830",
    "GJ001931",
)


def tsv(path):
    with path.open(encoding="utf8", newline="") as f:
        yield from csv.DictReader(f, delimiter="\t")


def reference(ip, ac):
    """Resolve the project's PUP and default-glyph choices by name, never by GID."""
    raw = mapping(ip)
    figures = raw.copy()
    pups = (ROOT / "data/backward-compat-pup.json").read_bytes()
    ledger = json.loads(pups)
    for group, field in [("mj_pup", "mj"), ("combining_pup", "ipamj_post_name")]:
        for row in ledger[group]:
            key = (decode(row["pup"]),)
            check(key not in figures, "Overlapping private assignment")
            figures[key] = row[field].lower()
    # RC 1.0.0-rc.1 MJ/sources.tsv, joined to the RC's actual cmap/UVS.
    for row in tsv(Path(__file__).with_name("references.tsv")):
        key = tuple(map(decode, row["sequence"].split()))
        check(figures.get(key, "-") == row["native"], "Unexpected IPA default")
        figures[key] = row["figure"]
    check(len(figures) == 76474, "Incomplete MJ reference")
    check(not set(figures.values()) - set(ip.getGlyphOrder()), "Unknown IPA name")
    names = identities(ac)
    gj = {(cp,): n.lower() for cp, n in names.items()}
    check(figures.keys().isdisjoint(gj), "Conflicting source for the same key")
    return figures | gj, raw | gj, read_pairs(pups)


def studies(folder):
    data = {}
    for style, digest in STUDY.items():
        path = folder / f"BunsenStudy{style}-Regular.otc"
        check(sha(path) == digest, f"Unexpected Study {style}")
        by_gid = {
            (row["face"], int(row["gid"])): row["method"]
            for row in tsv(folder / f"DATA/{style}.tsv")
        }
        both = {}
        for index, face in enumerate(("MJ", "GJ")):
            font = TTFont(path, fontNumber=index, lazy=True)
            for key, name in mapping(font).items():
                # Use MJ for shared spaces and the Sans combining PUP aliases.
                both.setdefault(key, (by_gid[face, font.getGlyphID(name)], name))
            data[style, face] = font
        data[style] = both
    return data


def gj_flags(folder):
    flags = {}
    for row in tsv(folder / "DATA/Sans-GJ.tsv"):
        kind = {"other": 0, "recorded": 1, "visual": 2}[row["sample"]]
        for bit, field in enumerate(("ink_lost", "counter_lost", "counter_merged"), 2):
            if int(row[field]):
                kind |= 1 << bit
        flags[row["id"]] = kind
    check(
        len(flags) == 9420 and sum(bool(v & 3) for v in flags.values()) == 161,
        "Incomplete GJ audit",
    )
    check(sum(v >= 4 for v in flags.values()) == 93, "GJ audit changed")
    return flags


def catalog(folder, ip, ac):
    study = studies(folder)
    figures, raw, pairs = reference(ip, ac)
    check(
        figures.keys() == study["Serif"].keys() == study["Sans"].keys(),
        "Proof and study repertoire disagree",
    )
    flags = gj_flags(folder)
    methods, ids, labels, rows = {}, {}, [], []
    priority = {name: i for i, name in enumerate(PICKS)}

    def order(k):
        name = figures[k].upper()
        return priority.get(name, len(PICKS)), flags.get(name, 0) == 0, k

    for key in sorted(figures, key=order):
        cp, *selector = key
        ref = figures[key]
        label = ref.upper()
        native = raw.get(key)
        alt = native if native != ref else None
        serif, s = study["Serif"][key]
        sans, g = study["Sans"][key]
        proof = (ref, s, g, alt)
        if proof not in ids:
            ids[proof] = len(ids)
            method = [methods.setdefault(m, len(methods)) for m in [serif, sans]]
            labels.append([label, *method, flags.get(label, 0)])
        # Last field: omitted = native, 1 = PUP, 2 = missing VS, string = other default.
        row = [cp, selector[0] if selector else 0, ids[proof]]
        if alt:
            row.append(alt.upper())
        elif native is None:
            row.append(2 if selector else 1)
        rows.append(row)
    cases = Counter(r[3] if isinstance(r[3], int) else 3 for r in rows if len(r) > 3)
    check(cases == {1: 10411, 2: 8, 3: 122}, f"Unexpected mapping types {cases}")
    check([r[0] for r in labels[: len(PICKS)]] == list(PICKS), "Opening specimens")
    index = {
        "version": VERSION,
        "size": SIZE,
        "methods": list(methods),
        "rows": sorted(rows),
        "proofs": labels,
        "pairs": [[*seq, cp] for seq, cp in pairs.items()],
    }
    return index, list(ids), study


def path(glyphs, glyf, name):
    """Keep a common em and baseline. Center the advance, not the ink bounds."""
    glyph = glyphs[name]
    pen = SVGPathPen(glyphs)
    # TTGlyphSet draws simple glyphs at their left side bearing. In fontTools
    # 4.69.1 Glyph.draw sends composite components to the pen before applying
    # that top-level offset. Apply it once to the assembled glyph (e.g. U+22397).
    outline = glyf[name]
    shift = glyph.lsb - outline.xMin if outline.isComposite() else 0
    glyph.draw(TransformPen(pen, (1, 0, 0, 1, shift, 0)) if shift else pen)
    return pen.getCommands(), glyph.width


def page(proofs, fonts):
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="512" height="{128 * len(proofs)}" viewBox="0 0 {4 * EM} {EM * len(proofs)}">'
    ]
    for i, (ref, serif, sans, alt) in enumerate(proofs):
        face = "GJ" if ref.startswith("gj") else "MJ"
        lines.append(f'<g id="r{i}" transform="translate(0 {i * EM})">')
        for col, name in enumerate([ref, serif, sans, alt]):
            if name is None:
                continue
            glyphs, glyf, scale, origin = fonts[face, col % 3]
            d, width = path(glyphs, glyf, name)
            # Outside transform positions the specimen on the sheet. Inside
            # transform fixes the em and is also used by the individual viewer.
            x = (EM - scale * width) / 2
            lines.append(
                f'<g transform="translate({col * EM} 0)"><path transform="translate({x:g} {origin}) scale({scale} -{scale})" d="{d}"/></g>'
            )
        lines.append("</g>")
    return "\n".join([*lines, "</svg>", ""])


def save(out, name, obj):
    (out / name).write_text(
        json.dumps(obj, separators=(",", ":")) + "\n", encoding="utf8"
    )


def build(folder, ipa, admin, out):
    check(sha(ipa) == IPA and sha(admin) == DIGESTS[ADMIN], "Unexpected originals")
    ip, ac = TTFont(ipa, lazy=True), TTFont(admin, lazy=True)
    index, proofs, study = catalog(folder, ip, ac)
    print(len(index["rows"]), "inputs,", len(proofs), "specimens", flush=True)
    fonts = {}
    for face, src in [("MJ", ip), ("GJ", ac)]:
        for col, f in enumerate([src, study["Serif", face], study["Sans", face]]):
            scale = EM // f["head"].unitsPerEm
            check(scale * f["head"].unitsPerEm == EM, "Unexpected em")
            fonts[face, col] = (
                f.getGlyphSet(),
                f["glyf"],
                scale,
                scale * f["hhea"].ascent,
            )
    out.mkdir(parents=True, exist_ok=True)
    save(out, "index.json", index)
    save(
        out,
        "first.json",
        {
            **index,
            "rows": sorted(
                [r for r in index["rows"] if r[2] < len(PICKS)], key=lambda r: r[2]
            ),
            "proofs": index["proofs"][: len(PICKS)],
            "pairs": [],
        },
    )
    for i in range(0, len(proofs), SIZE):
        svg = page(proofs[i : i + SIZE], fonts)
        (out / f"{i // SIZE}.svg").write_text(svg, encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ["folder", "ipa", "admin", "out"]:
        parser.add_argument(arg, type=Path)
    a = parser.parse_args()
    build(a.folder, a.ipa, a.admin, a.out)
