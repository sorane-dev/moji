"""Append a sparse GJ revision to the study site or pack a standalone proof."""

from __future__ import annotations

import json
import shutil

import freetype as ft
from fontTools.ttLib import TTFont

from bunsen_gothic.gothic_quality import render
from bunsen_gothic.proof_metrics import losses
from noto_parts import check, sha

from ..__main__ import archive
from ..harai.build import FILENAME
from ..harai.proof import write_revision
from ..plates import path, save
from ..static import EM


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


def append_sheets(file, sheets, edits, flags, kind, version, *, pixels=None):
    index = json.loads((sheets / "index.json").read_text(encoding="utf8"))
    history = (
        ("harai", "0.005"),
        ("joins", "0.006"),
        ("contacts", "0.007"),
        ("spacing", "0.008"),
        ("strokes", "0.009"),
    )
    for previous, revision in history:
        if previous == kind:
            break
        check(
            index.get(previous + "Version") == revision and index.get(previous),
            f"Missing {revision} comparison",
        )
    # Spacing already occupies s*.svg. Never overwrite an earlier sheet.
    prefix = {
        "joins": "j",
        "contacts": "c",
        "spacing": "s",
        "strokes": "p",
        "contours": "v",
    }[kind]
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
                    and (kind != "joins" or not flags[label] & ~previous),
                    f"Unrecognised or regressed specimen {label}",
                )
                d, width = path(glyphs, f["glyf"], f.getGlyphName(entry["gid"]))
                check(width == EM and d.startswith("M"), f"Bad sheet cell {label}")
                paths.append(d)
                rows.append([i, entry["marks"], entry["note"], flags[label]])
                if kind in ("contacts", "contours"):
                    rows[-1].append(entry["priority"])
                elif kind in ("spacing", "strokes"):
                    rows[-1].append(entry["group"])
            write_revision(sheets / f"{prefix}{start // size}.svg", paths)
    index[kind + "Version"] = version
    index[kind] = rows
    if pixels is not None:
        index[kind + "Pixels"] = pixels
    save(sheets, "index.json", index)


def save_proof(folder, out, admin, qa, flags, root, names, version):
    shutil.copyfile(root / "README.txt", out / "README.txt")
    shutil.copyfile(folder / "OFL.txt", out / "OFL.txt")
    for name in ("UPSTREAM", "DATA"):
        shutil.copytree(folder / name, out / name)
    for name in names:
        shutil.copyfile(root / name, out / "DATA" / name)
    qa.update(
        version=version,
        base=sha(folder / FILENAME),
        sha256=sha(out / FILENAME),
        admin=sha(admin),
        warnings_256={key: v for key, v in flags.items() if v},
    )
    (out / "QA.json").write_text(
        json.dumps(qa, indent=2, sort_keys=True) + "\n", encoding="utf8"
    )
    archive(out)
