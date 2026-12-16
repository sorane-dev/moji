#!/usr/bin/env python3
"""Build a portable read-only proof book from verified local trial fonts.

Only the KAGE trial outlines are drawn. The reference font, its rasters,
and the generated font files never enter the exported book.
"""

import argparse
import base64
import gzip
import json
import logging
import re
from collections import Counter
from hashlib import sha256
from pathlib import Path

from definition_draft import Review, digest, one
from finish_plan import require
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont

STYLES = (
    "regular",
    "light",
    "medium",
    "book",
    "book-light",
    "book-medium",
    "wide",
    "gothic",
)
ASSETS = Path(__file__).with_name("review_sheet")


def number(n):
    return str(int(n)) if n == int(n) else str(n)


def volume(file, tiles, signature):
    require(sha256(file.read_bytes()).hexdigest() == signature, "wrong trial volume")
    with TTFont(file) as face:
        cmap = face.getBestCmap()
        require(set(cmap) == {0xE000, *tiles}, "unexpected tile set")
        gs = face.getGlyphSet()
        paths = {}
        for cp, name in cmap.items():
            pen = SVGPathPen(gs, ntos=number)
            gs[name].draw(pen)
            path = pen.getCommands()
            require(
                path and re.fullmatch(r"[MmLlHhVvQqTtCcSsZz0-9eE.+, -]+", path),
                "invalid SVG path",
            )
            paths[cp] = path
        return {
            "em": face["head"].unitsPerEm,
            "asc": face["hhea"].ascent,
            "paths": paths,
        }


def pack(data):
    # A separate stream per glyph keeps opening a large proof book cheap.
    raw = json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode()
    return base64.b64encode(gzip.compress(raw, 6, mtime=0)).decode()


def candidate(review, row, trial):
    figure = row["figure"]
    tile = trial["tile"]
    _, _, _, _ = review.proof(figure, tile)
    matches = [
        i for i in review.checks["items"] if i["figure"] == figure and i["tile"] == tile
    ]
    proof = trial["proof"]
    required = not proof["regressions"] and bool(proof["improvements"])
    require(len(matches) == int(required), "missing or unexpected grid report")
    extra = {}
    if matches:
        extra = one(matches)
        require(
            all(extra[k] == trial[k] for k in ("edit", "candidate", "tile"))
            and all(extra[k] == row[k] for k in ("original", "name", "status"))
            and extra["grids"] == len(review.checks["grids"]),
            "wrong independent check",
        )
    verdict = extra.get("result", "blocked" if proof["regressions"] else "equal")
    draft = None
    if verdict == "stable":
        if any(k[0] in ("regular", "gothic") for k in extra["stable"]):
            draft = review.draft(figure, tile)
        else:
            verdict = "limited"
    return {**trial, "assessment": verdict, "independent": extra, "draft": draft}


def packet(review, row, folder):
    name = row["name"]
    figure = row["figure"]
    require(re.fullmatch(r"GJ[0-9]{6}", figure), "invalid catalog identifier")
    proposals = [candidate(review, row, p) for p in row["proposals"]]
    tiles = [p["tile"] for p in proposals]
    require(
        len(tiles) == len(set(tiles)) == row["native"], "duplicate or missing trials"
    )
    fonts = {}
    for label in STYLES:
        for fmt in ("ttf", "otf"):
            filename = digest(name) + f"-{label}.{fmt}"
            fonts[label + "/" + fmt] = volume(
                folder / filename, tiles, row["proof_files"][filename]
            )
    require(len(fonts) == len(row["proof_files"]), "unexpected volume count")
    return {**row, "proposals": proposals, "fonts": fonts}


def build(args):
    logging.getLogger("fontTools.ttLib.tables._h_e_a_d").setLevel(logging.ERROR)
    review = Review(
        args.catalog.read_bytes(), args.report.read_bytes(), args.checks.read_bytes()
    )
    rows = review.report["rows"]
    require(len(rows) == len({r["figure"] for r in rows}), "duplicate roots")
    checks = review.checks
    origins = None
    locations = {}
    if args.originals:
        from proof_origins import pages

        origins, locations = pages(review.src, *args.originals)
    counts = Counter()
    cases = {}
    brief = {}
    for row in rows:
        if not row["proposals"]:
            continue
        data = packet(review, row, args.proofs_dir)
        glyph = row["figure"]
        if locations:
            data["origin"] = locations[glyph]
        cases[glyph] = pack(data)
        results = [[p["tile"], p["assessment"]] for p in data["proposals"]]
        brief[glyph] = results
        counts.update(r for _, r in results)
    require(cases, "no trial volumes")
    require(
        sum(counts.values()) == review.report["summary"]["native"], "unaccounted trial"
    )
    require(
        len(checks["items"])
        == sum(counts[k] for k in ("stable", "limited", "regression", "sensitive")),
        "extra trial",
    )
    meta = {
        "phase": review.report["phase"],
        "origins": origins,
        "catalog": review.report["source"],
        "report": checks["report"],
        "reference": review.report["reference"],
        "checks": review.checksum,
        "freetype": checks["freetype"],
        "grids": checks["grids"],
        "summary": review.report["summary"],
        "eligible": sum(r["eligible"] for r in rows),
        "totals": counts,
        "index": brief,
    }
    payload = (
        "const sheets = "
        + json.dumps(
            {"meta": meta, "cases": cases}, ensure_ascii=True, separators=(",", ":")
        ).replace("<", "\\u003c")
        + ";"
    )
    result = args.out
    result.mkdir(exist_ok=True, parents=True)
    (result / "proofs.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=1) + "\n"
    )
    if args.data_only:
        (result / "data.js").write_text(payload + "\n")
    else:
        export(result, payload, args.site)
    print("figures", len(brief), "attempts", dict(counts), "payload", len(payload))


def export(output, payload, site=None):
    script = (ASSETS / "book.js").read_text()
    style = (ASSETS / "book.css").read_text()
    markup = (ASSETS / "book.html").read_text()
    require(
        "</script" not in script.lower() and "</style" not in style.lower(),
        "invalid templates",
    )
    solo = markup.replace("<!-- CSS -->", "<style>" + style + "</style>").replace(
        "<!-- JS -->", "<script>" + payload + "\n" + script + "</script>"
    )
    (output / "proofs.html").write_text(solo)
    if site:
        site.mkdir(exist_ok=True, parents=True)
        (site / "book.js").write_text(script)
        (site / "book.css").write_text(style)
        (site / "data.js").write_text(payload + "\n")
        web = markup.replace(
            "<!-- CSS -->", '<link rel="stylesheet" href="book.css">'
        ).replace(
            "<!-- JS -->",
            '<script src="data.js"></script><script src="book.js"></script>',
        )
        (site / "index.html").write_text(web)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("catalog", "report", "checks", "proofs_dir", "out"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--site", type=Path)
    parser.add_argument(
        "--originals",
        type=Path,
        nargs=2,
        metavar=("REPERTOIRE_PDF", "ACGJM_ZIP"),
        help="Check catalog page numbers and provisional codepoints with pdftotext",
    )
    parser.add_argument("--data-only", action="store_true")
    build(parser.parse_args())
