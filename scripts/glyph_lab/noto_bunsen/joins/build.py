"""Patch only the reviewed GJ outlines. Do not derive outlines from reference masks."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

from bunsen_gothic.proof_metrics import verify_geometry
from bunsen_gothic.static_proof import outline
from compact_collection import combine
from fontTools.ttLib import TTFont
from noto_parts import check, sha

from ..harai.build import FILENAME
from ..harai.verify import FONT_SHA as BASE_SHA
from ..harai.verify import LEDGER_SHA as SWEEPS_SHA
from ..harai.verify import verify_face
from ..plates import tsv
from ..static import replace
from ..supplements import ADMIN, DIGESTS, identities
from . import VERSION, recipes, trim

FONT_SHA = "f68c6258c76d1598f07a173752cbb440ac9bcea5cb413cc044e9b182dd396ccf"


def build(folder, admin, out):
    before, after = folder / FILENAME, out / FILENAME
    check(sha(before) == BASE_SHA, "Expected Study Sans 0.005")
    check(sha(folder / "DATA/sweeps.tsv") == SWEEPS_SHA, "Unexpected 0.005 ledger")
    check(sha(admin) == DIGESTS[ADMIN], "Expected the 20260818 administrative face")
    with TTFont(admin, lazy=True) as ref:
        names = identities(ref)
    edits = recipes()
    sources = {
        int(row["gid"]): row
        for row in tsv(folder / "DATA/base-0.004.tsv")
        if row["face"] == "GJ"
    }
    out.mkdir(exist_ok=False, parents=True)
    with TemporaryDirectory(dir=out) as tmp:
        files = []
        for index, face in enumerate(("MJ", "GJ")):
            with TTFont(before, fontNumber=index, recalcTimestamp=False) as font:
                if face == "GJ":
                    cmap = font.getBestCmap()
                    for label, entry in edits.items():
                        cp = entry["cp"]
                        name = cmap[cp]
                        gid = font.getGlyphID(name)
                        check(
                            names[cp] == label
                            and sources[gid]["method"] == "gj-proof"
                            and sources[gid]["keys"] == f"U+{cp:X}",
                            f"Wrong glyph for {label}",
                        )
                        entry["gid"] = gid
                        g = font["glyf"][name]
                        check(g.numberOfContours > 0, "Expected simple GJ glyph")
                        if entry["drawing"]:
                            q = outline(g, entry["drawing"])
                        else:
                            q = trim(g, entry["ends"])
                        verify_geometry(q)
                        replace(font, name, q)
                font["head"].fontRevision = float(VERSION)
                for record in font["name"].names:
                    if record.nameID in (3, 5):
                        text = record.toUnicode()
                        check("0.005" in text, "Expected a 0.005 version record")
                        record.string = text.replace("0.005", VERSION).encode(
                            record.getEncoding()
                        )
                files.append(Path(tmp) / (face + ".ttf"))
                font.save(files[-1])
        combine(files, after)

    ids = {row["gid"] for row in edits.values()}
    check(len(ids) == len(edits), "Repeated GID")
    for index, changes in enumerate((set(), ids)):
        opts = {"fontNumber": index, "lazy": True, "checkChecksums": 2}
        with TTFont(before, **opts) as a, TTFont(after, **opts) as b:
            verify_face(a, b, changes)
    print(sha(after), "Study Sans", VERSION, len(ids), "GJ corrections", flush=True)
    check(sha(after) == FONT_SHA, "Unexpected 0.006 output")
    return edits
