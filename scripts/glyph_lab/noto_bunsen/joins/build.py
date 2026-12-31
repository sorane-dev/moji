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

FONT_SHA = "11f6d6e3a7c006cc10fd7bc6357613da6c22364447dcfca773cb953804f53bd0"


def build(folder, admin, out):
    check(sha(folder / "DATA/sweeps.tsv") == SWEEPS_SHA, "Unexpected 0.005 ledger")
    return patch(folder, admin, out, recipes(), "0.005", BASE_SHA, VERSION, FONT_SHA)


def patch(folder, admin, out, edits, base_version, base_sha, version, expected_sha):
    """Apply a pinned revision, then reopen both faces and check every glyph."""
    before, after = folder / FILENAME, out / FILENAME
    check(sha(before) == base_sha, f"Expected Study Sans {base_version}")
    check(sha(admin) == DIGESTS[ADMIN], "Expected the 20260818 administrative face")
    with TTFont(admin, lazy=True) as ref:
        names = identities(ref)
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
                font["head"].fontRevision = float(version)
                for record in font["name"].names:
                    if record.nameID in (3, 5):
                        text = record.toUnicode()
                        check(base_version in text, "Unexpected version record")
                        record.string = text.replace(base_version, version).encode(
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
    print(sha(after), "Study Sans", version, len(ids), "GJ corrections", flush=True)
    check(sha(after) == expected_sha, f"Unexpected {version} output")
    return edits
