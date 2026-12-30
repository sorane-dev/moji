"""Build the 0.006 trial and optionally append its changed GJ drawings to the site."""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

import freetype as ft
from bunsen_gothic.gothic_quality import render
from bunsen_gothic.proof_metrics import losses
from fontTools.ttLib import TTFont
from noto_parts import check, sha

from ..__main__ import archive
from ..harai.build import FILENAME
from ..harai.proof import write_revision
from ..plates import path, save
from ..static import EM
from . import ROOT, VERSION
from .build import BASE_SHA, FONT_SHA, build
from .checks import verify_masks


def warnings(admin, file, edits):
    """The old index still records 0.004. Refresh flags for each new drawing."""
    raw = ft.Face(str(admin))
    trial = ft.Face(str(file), index=1)
    result = {}
    for label, entry in edits.items():
        source = render(raw, raw.get_char_index(entry["cp"]), 256, pad=64)
        glyph = render(trial, entry["gid"], 256, pad=64)
        result[label] = sum(
            bit
            for bit, count in zip((4, 8, 16), losses(source, glyph), strict=True)
            if count
        )
    return result


def append_sheets(file, sheets, edits, flags):
    index = json.loads((sheets / "index.json").read_text(encoding="utf8"))
    check(
        index.get("haraiVersion") == "0.005" and index.get("harai"),
        "Missing 0.005 comparison",
    )
    cells = {cp: i for cp, vs, i, *_ in index["rows"] if not vs}
    rows = []
    with TTFont(file, fontNumber=1, lazy=True) as f:
        glyphs = f.getGlyphSet()
        items, size = list(edits.items()), index["size"]
        for start in range(0, len(items), size):
            paths = []
            for label, entry in items[start : start + size]:
                i = cells[entry["cp"]]
                name, _, method, previous = index["proofs"][i]
                check(
                    name == label
                    and index["methods"][method] == "gj-proof"
                    and not previous & 3
                    and not flags[label] & ~previous,
                    f"Unrecognised or regressed specimen {label}",
                )
                d, width = path(glyphs, f["glyf"], f.getGlyphName(entry["gid"]))
                check(width == EM and d.startswith("M"), f"Bad sheet cell {label}")
                paths.append(d)
                rows.append([i, entry["marks"], entry["note"], flags[label]])
            write_revision(sheets / f"j{start // size}.svg", paths)
    index.update(joinsVersion=VERSION, joins=rows)
    save(sheets, "index.json", index)


def run(folder, admin, parent, sheets=None):
    out = parent / ("BunsenStudySans-v" + VERSION)
    edits = build(folder, admin, out)
    file = out / FILENAME
    qa = verify_masks(folder / FILENAME, file, admin, edits)
    flags = warnings(admin, file, edits)
    shutil.copyfile(folder / "NOTICE.txt", out / "NOTICE.txt")
    with (out / "NOTICE.txt").open("a", encoding="utf8") as f:
        f.write(
            "\nStudy Sans 0.006. Corrected horizontal strokes and stem joins in the GJ face.\n"
            "See DATA/joins.tsv and DATA/redrawn.json for edits to Study Sans 0.005.\n"
        )
    if sheets is not None:
        append_sheets(file, sheets, edits, flags)
        return
    shutil.copyfile(ROOT / "README.txt", out / "README.txt")
    shutil.copyfile(folder / "OFL.txt", out / "OFL.txt")
    for name in ("UPSTREAM", "DATA"):
        shutil.copytree(folder / name, out / name)
    for name in ("joins.tsv", "redrawn.json"):
        shutil.copyfile(ROOT / name, out / "DATA" / name)
    qa.update(
        version=VERSION,
        base=BASE_SHA,
        sha256=FONT_SHA,
        admin=sha(admin),
        warnings_256={key: v for key, v in flags.items() if v},
    )
    (out / "QA.json").write_text(
        json.dumps(qa, indent=2, sort_keys=True) + "\n", encoding="utf8"
    )
    archive(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("folder", "admin", "parent"):
        parser.add_argument(arg, type=Path)
    parser.add_argument(
        "--sheets", type=Path, help="Add to 0.005 study sheets instead of packing a zip"
    )
    run(**vars(parser.parse_args()))
