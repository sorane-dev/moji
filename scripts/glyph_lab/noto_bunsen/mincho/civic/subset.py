"""Local, document-specific conversion from OFF5 to conventional static TrueType."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import shutil
import unicodedata
from pathlib import Path

import uharfbuzz as hb
from fontTools.ttLib import TTFont
from fontTools.ttLib.beyond64k import lower_tables
from noto_parts import check, sha

from ...__main__ import archive
from ...components import records
from ..inspection.catalog import askey
from . import OFF, REGISTRY, STEM, TOTAL, name
from .verify import DIRECTIONS, shape, shaper

FILE = STEM + "-Document-Regular.ttf"
LEGAL = ("NOTICE.txt", "OFL.txt", "LICENSES")


def configure(sub):
    p = sub.add_parser(
        "subset", help="Make a local document subset in conventional TTF format"
    )
    p.add_argument("package", type=Path, help="the unpacked Civic pilot package")
    p.add_argument("dest", type=Path)
    p.add_argument(
        "--text-file",
        type=Path,
        help="local UTF-8 text with the original variation selectors",
    )
    p.add_argument(
        "--figures",
        nargs="+",
        default=[],
        help="MJ/GJ identifiers, including leading zeros",
    )
    p.set_defaults(run=run)


def inputs(text, identifiers, entries):
    pieces = [s for line in text.splitlines() for s in line.split("\t") if s]
    for k in identifiers:
        check(k in entries, "Unknown figure name " + k)
        pieces.append("".join(map(chr, askey(entries[k]["sequence"]))))
    check(pieces, "Empty document")
    return pieces


def key(font, a, b):
    return (
        font.get_variation_glyph(a, b) if b is not None else font.get_nominal_glyph(a)
    )


def codes(font, pieces):
    """Require an encoded route for each input and each variation selector."""
    keys = {}
    values = set()
    for part in pieces:
        for form in (
            part,
            unicodedata.normalize("NFC", part),
            unicodedata.normalize("NFD", part),
        ):
            values.update(map(ord, form))
        prev = None
        for cp in map(ord, part):
            if 0xFE00 <= cp <= 0xFE0F or 0xE0100 <= cp <= 0xE01EF:
                check(prev is not None, "Unexpected variation selector")
                seq = (prev, cp)
                prev = None
            else:
                seq = (cp, None)
                prev = cp
            gid = key(font, *seq)
            check(
                gid,
                "Unmapped input "
                + " ".join(f"U+{i:04X}" for i in seq if i is not None),
            )
            keys[seq] = gid
    return values, keys


def convert(source, values, path):
    cfg = hb.SubsetInput()
    for cp in sorted(values):
        cfg.unicode_set.add(cp)
    for table in (cfg.layout_feature_tag_set, cfg.name_id_set, cfg.name_lang_id_set):
        table.clear()
        table.invert()
    cfg.flags |= hb.SubsetFlags.NOTDEF_OUTLINE
    plan = hb.SubsetPlan(source.face, cfg)
    mapping = dict(plan.old_to_new_glyph_mapping)
    check(
        0 < len(mapping) <= 65535,
        "This document exceeds the size of a conventional font",
    )
    face = plan.execute()
    check(face and face.glyph_count == len(mapping), "Cannot create this subset")
    fingerprint = hashlib.sha256(face.blob.data).hexdigest()
    with TTFont(io.BytesIO(face.blob.data), recalcTimestamp=False) as result:
        if "GLYF" in result:
            lower_tables(result)
        name(result, edition="Document", identity=fingerprint)
        result.save(path)
    return mapping


def compare(path, before, after, keys, gids, parts):
    with TTFont(path, lazy=True, checkChecksums=2) as font:
        for tag in font.reader.tables:
            font.reader[tag]
        check(
            {"glyf", "loca", "maxp", "vmtx", "hmtx"} <= set(font.keys())
            and not {"GLYF", "LOCA", "MAXP", "VMTX", "HMTX"} & set(font.keys())
            and font["OS/2"].fsType == 0
            and font["OS/2"].usWeightClass == 400
            and len(font.getGlyphOrder()) == len(gids) == after.face.glyph_count,
            "Unexpected TTF subset structure",
        )
        for tag in ("GSUB", "GPOS"):
            check(
                tag not in font or font[tag].table.Version <= 0x10001,
                "OFF5 layout table remains",
            )
    for seq, gid in keys.items():
        check(key(after, *seq) == gids[gid], "Changed cmap in document")
    for part in parts:
        for direction in DIRECTIONS:
            seq = tuple(map(ord, part))
            old = shape(before, seq, direction)
            check(
                old and all(r[0] in gids and r[0] != 0 for r in old),
                "Missing source glyph",
            )
            new = shape(after, seq, direction)
            check(
                tuple((gids[r[0]], *r[1:]) for r in old) == new,
                "Different document shaping",
            )


def run(args):
    package = args.package
    src = package / OFF
    registry = package / "DATA" / REGISTRY
    qa = json.loads((package / "QA.json").read_text(encoding="utf8"))
    check(
        sha(src) == qa["fonts"][OFF]["sha256"]
        and qa["verified"]
        and qa["registry"] == sha(registry),
        "Expected verified Civic package",
    )
    with registry.open(encoding="utf8", newline="") as stream:
        entries = {r["id"]: r for r in csv.DictReader(stream, delimiter="\t")}
    text = args.text_file.read_text(encoding="utf-8-sig") if args.text_file else ""
    pieces = inputs(text, args.figures, entries)
    source = shaper(src)
    check(source.face.glyph_count == TOTAL, "Expected the single Civic face")
    values, keys = codes(source, pieces)
    for k in args.figures:
        r = entries[k]
        seq = askey(r["sequence"])
        check(
            keys[seq if len(seq) == 2 else (*seq, None)] == int(r["off5_gid"]),
            "Wrong figure " + k,
        )
    with records.destination(args.dest, "civic-subset") as (tmp, meta):
        out = tmp / (STEM + "-Document")
        out.mkdir()
        path = out / FILE
        gids = convert(source, values, path)
        compare(path, source, shaper(path), keys, gids, pieces)
        for item in LEGAL:
            if item == "LICENSES":
                shutil.copytree(package / item, out / item)
            else:
                shutil.copyfile(package / item, out / item)
        meta.update(
            source=sha(src),
            glyphs=len(gids),
            sha256=sha(path),
            harfbuzz=hb.version_string(),
            inputs=len(keys),
            shaping_comparisons=2 * len(pieces),
            verified=True,
        )
        records.dump(out / "QA.json", meta)
        (out / "README.txt").write_text(
            f"""文選明朝 OFL 自治体試作　文書用サブセット　Regular 400
{FILE}
OFF 第5版試作のうち指定の入力列に必要な {len(gids):,} グリフを通常形式の TrueType に収録しました。
同じ文字図形名には同じ入力列を使い、異体字セレクターを保持してください。
元のテキストは同梱していません。収録文字の集合から内容を推測できる場合があります。
文書ごとに必要な文字が異なるので、フォントを埋め込むか、出力環境を分けて検証してください。
ライセンスは SIL Open Font License 1.1 です。OFL.txt と NOTICE.txt を参照してください。
""",
            encoding="utf8",
        )
        archive(out)
    print(args.dest / out.name / FILE)
