#!/usr/bin/env python3
"""Render real MJ glyphs through the final font, including IVS and PUP regression cases."""

from __future__ import annotations

import argparse
import csv
import json
import zipfile
from pathlib import Path

import cv2
import freetype as ft
import uharfbuzz as hb
from fontTools.ttLib import TTFont

if __package__:
    from .gothic_quality import compare_components, components, ink, render, soft_iou
else:
    from gothic_quality import compare_components, components, ink, render, soft_iou

CASES = Path(__file__).with_name("regressions.tsv")


def read_cases(path):
    seen = set()
    with path.open(encoding="utf-8") as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            gid = int(row["gid"])
            if gid < 1 or gid in seen or not row["name"] or not row["codepoints"]:
                raise ValueError(f"Invalid or duplicate regression case {gid}")
            seen.add(gid)
            codes = [int(cp.removeprefix("U+"), 16) for cp in row["codepoints"].split()]
            if not codes or any(not 0 < cp <= 0x10FFFF for cp in codes):
                raise ValueError(f"Invalid codepoints for GID {gid}")
            yield gid, row["name"], codes
    if not seen:
        raise ValueError("Empty regression set")


def shape(font, codes):
    buf = hb.Buffer()
    buf.add_codepoints(codes)
    buf.guess_segment_properties()
    hb.shape(font, buf)
    return [glyph.codepoint for glyph in buf.glyph_infos]


def ipamj_face(path):
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as archive:
            names = [
                n for n in archive.namelist() if Path(n).name.lower() == "ipamjm.ttf"
            ]
            if len(names) != 1:
                raise ValueError("Expected exactly one ipamjm.ttf in the IPAmj archive")
            return ft.Face.from_bytes(archive.read(names[0]))
    return ft.Face(str(path))


def audit(path, ipamj, cases, *, static=False):
    src = ipamj_face(ipamj)
    actual = ft.Face(str(path), index=0)
    font = hb.Font(hb.Face(hb.Blob.from_file_path(str(path)), 0))
    records = []
    with TTFont(path, fontNumber=0, lazy=True) as tt:
        if static:
            axes = {"fvar", "gvar", "avar", "HVAR", "VVAR", "MVAR", "cvar", "STAT"}
            if axes.intersection(tt.keys()) or tt["OS/2"].usWeightClass != 400:
                raise ValueError("Expected a static Regular Gothic")
        else:
            actual.set_var_design_coords([400])
            font.set_variations({"wght": 400})
        order = tt.getGlyphOrder()
        if len(order) != src.num_glyphs:
            raise ValueError(
                "IPAmj and the Gothic MJ face must have the same glyph order"
            )
        for gid, name, codes in read_cases(cases):
            if (
                gid >= len(order)
                or order[gid] != name
                or src.get_glyph_name(gid).decode() != name
            ):
                raise ValueError(f"Glyph order mismatch for GID {gid}, expected {name}")
            mapped = shape(font, codes)
            ref, got = render(src, gid), render(actual, gid)
            if not ink(ref):
                raise ValueError(f"Blank reference GID {gid}")
            reasons = []
            if mapped != [gid]:
                reasons.append("wrong_mapping")
            if not ink(got):
                reasons.append("empty")
            for holes, key in ((False, "stroke_lost"), (True, "counter_lost")):
                if compare_components(
                    components(ref, holes), components(got, holes), holes
                ).lost:
                    reasons.append(key)
            records.append(
                {
                    "gid": gid,
                    "name": name,
                    "codepoints": codes,
                    "mapped": mapped,
                    "source_iou": round(soft_iou(ref, got), 6),
                    "ink_ratio": round(ink(got) / ink(ref), 6),
                    "reasons": reasons,
                }
            )
    return {
        "checked": len(records),
        "flagged": sum(bool(r["reasons"]) for r in records),
        "rows": records,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("font", type=Path)
    parser.add_argument(
        "--static", action="store_true", help="Require fixed Regular 400"
    )
    parser.add_argument(
        "--ipamj",
        type=Path,
        help="Original ipamjm.ttf or the zip supplied with the font",
    )
    parser.add_argument("--cases", type=Path, default=CASES)
    parser.add_argument("--report", type=Path)
    parser.add_argument(
        "--report-only",
        action="store_true",
        help="Measure a baseline without failing on findings",
    )
    args = parser.parse_args()
    cv2.setNumThreads(1)
    ipamj = args.ipamj or args.font.parent / "MJ/Original/ipamjm00601.zip"
    if (
        args.report
        and args.report.exists()
        and any(
            args.report.samefile(source) for source in (args.font, ipamj, args.cases)
        )
    ):
        parser.error("The report must not overwrite any input")
    result = audit(args.font, ipamj, args.cases, static=args.static)
    print(f"Checked {result['checked']} glyphs, {result['flagged']} require review")
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    return int(bool(result["flagged"]) and not args.report_only)


if __name__ == "__main__":
    raise SystemExit(main())
