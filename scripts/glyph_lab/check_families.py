"""Audit the renamed OTCs, including all cmap/UVS sequences and named instances."""

import argparse
import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.sax.saxutils import escape

from fontTools.ttLib import TTFont

from arc_layout import clean
from bunsen_families import EDITIONS, STYLES, verify
from check_duo_otc import layout
from compact_collection import inspect
from compact_layout import WEIGHTS, font
from duo_otc import require
from pan_plan import reach


def check(source, target, edition, ots, seen):
    report = verify(source, target, edition)
    with TemporaryDirectory() as d:
        parts = Path(d)
        inspect(target, parts)
        for i, row in enumerate(report["faces"]):
            with TTFont(target, fontNumber=i, lazy=True) as f:
                seqs = reach(f)
                for key in ("family", "japanese"):
                    require(row[key] not in seen, f"duplicate family {row[key]}")
                    seen.add(row[key])
                for inst in f["fvar"].instances:
                    name = f["name"].getDebugName(inst.postscriptNameID)
                    require(
                        name and name not in seen and len(name) <= 63,
                        "invalid PostScript identity",
                    )
                    seen.add(name)
            component = parts / str(i)
            names = (
                subprocess.check_output(
                    ["fc-scan", "--format", "%{family}\n", str(component)],
                    encoding="utf-8",
                )
                .splitlines()[0]
                .split(",")
            )
            require({row["family"], row["japanese"]} <= set(names), "fontconfig family")
            clean(ots, target, component, i, seqs)
            a, b = font(source, i), font(target, i)
            for w in WEIGHTS:
                a.set_variations({"wght": w})
                b.set_variations({"wght": w})
                for vertical in (False, True):
                    for seq in seqs:
                        if layout(a, seq, vertical) != layout(b, seq, vertical):
                            raise ValueError(
                                f"changed shaping {target.name} {i} {seq} {w} {vertical}"
                            )
            row.update(
                sequences=len(seqs),
                uvs=sum(len(seq) > 1 for seq in seqs),
                shapingChecks=len(seqs) * len(WEIGHTS) * 2,
                ots=True,
                fontconfig=True,
            )
            print(row["family"], row["shapingChecks"], "OK", flush=True)
    return report


def check_selection(originals, fonts, reports):
    """Select by both family names and all styles with the predecessors still present."""
    with TemporaryDirectory() as tmp:
        d = Path(tmp)
        for e in EDITIONS:
            (d / e.source).symlink_to((originals / e.source).resolve())
            (d / e.filename).symlink_to((fonts / e.filename).resolve())
        config = d / "fonts.conf"
        path = escape(tmp)
        config.write_text(
            f"<fontconfig><dir>{path}</dir><cachedir>{path}/cache</cachedir></fontconfig>"
        )
        env = {
            **os.environ,
            "FONTCONFIG_FILE": str(config),
            "XDG_CACHE_HOME": str(d / "cache"),
        }
        for e, report in zip(EDITIONS, reports, strict=True):
            for index, row in enumerate(report["faces"]):
                n = 0
                for family in [row["family"], row["japanese"]]:
                    for style in STYLES:
                        query = f"{family}:style={style}"
                        result = subprocess.check_output(
                            ["fc-match", "-f", "%{file}\\t%{index}\\t%{style}", query],
                            env=env,
                            encoding="utf8",
                        )
                        file, face_id, styles = result.split("\t")
                        require(
                            Path(file).name == e.filename
                            and (int(face_id) & 0xFFFF) == index
                            and style in styles.split(","),
                            f"wrong selection for {query}: {result}",
                        )
                        n += 1
                row["selectionChecks"] = n


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "originals", type=Path, help="four original OTCs with their release filenames"
    )
    parser.add_argument("fonts", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--ots", default="ots-sanitize")
    args = parser.parse_args()
    seen = set()
    items = [
        check(args.originals / e.source, args.fonts / e.filename, e, args.ots, seen)
        for e in EDITIONS
    ]
    check_selection(args.originals, args.fonts, items)
    args.report.write_text(
        json.dumps(
            {"weights": WEIGHTS, "collections": items}, ensure_ascii=False, indent=2
        )
        + "\n",
        encoding="utf8",
    )
