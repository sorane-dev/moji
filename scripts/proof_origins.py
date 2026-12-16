"""Bind catalog links to both official PDFs. Does not export the PDFs or glyphs."""

import json
import re
import subprocess
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from definition_draft import one
from finish_plan import require


def extract(path, first, last):
    args = ["pdftotext", "-f", str(first), "-l", str(last), "-layout", str(path), "-"]
    pages = subprocess.check_output(args).decode("utf-8").split("\f")
    require(last - first < len(pages), "incomplete page extraction")
    return dict(enumerate(pages, first))


def pages(catalog, pdf, archive):
    data = Path(__file__).resolve().parents[1] / "data" / "sources.json"
    sources = {s["id"]: s for s in json.loads(data.read_bytes())["sources"]}
    docs = []
    for key, path in (("gj-repertoire", pdf), ("gj-reference-font", archive)):
        info = sources[key]
        notice = info["artifacts"][0]
        require(
            sha256(path.read_bytes()).hexdigest() == notice["sha256"],
            "mismatched reference document",
        )
        require(
            notice["url"].startswith("https://www.digital.go.jp/"), "unexpected source"
        )
        docs.append(
            {
                "id": key,
                "url": notice["url"],
                "version": info["version"],
                "sha": notice["sha256"],
            }
        )
    rows = catalog["items"]

    def scan(file, kind):
        visits = [r[kind + "_pdf_page"] for r in rows]
        return extract(file, min(visits), max(visits))

    originals = scan(pdf, "repertoire")
    with TemporaryDirectory() as tmp, ZipFile(archive) as z:
        name = one(k for k in z.namelist() if k.split("/")[-1] == "characters-map.pdf")
        file = Path(tmp) / "mapping.pdf"
        file.write_bytes(z.read(name))
        encodings = scan(file, "encoding")
    positions = {}
    for row in rows:
        key = row["figure_name"]
        require(
            re.fullmatch(r"GJ[0-9]{6}", key) and key not in positions,
            "invalid or duplicate figure",
        )
        cp = row["provisional_codepoint_hex"]
        char = chr(int(cp.removeprefix("U+"), 16))
        p = row["repertoire_pdf_page"]
        q = row["encoding_pdf_page"]
        first = originals[p]
        second = encodings[q]
        require(
            first.count(key) == 1 and key + char in "".join(first.split()),
            "wrong repertoire page or glyph " + key,
        )
        require(
            second.count(key) == 1 and cp + key + char in "".join(second.split()),
            "wrong mapping page or code " + key,
        )
        order = re.findall(r"GJ[0-9]{6}", first)
        # The 2026-03-24 edition has four entries per line. Use a row and
        # column hint only on full pages with continuous ordinals.
        serials = [int(s[2:]) for s in order]
        item = {"page": p, "mapPage": q, "code": cp}
        if len(order) == 132 and serials == list(range(serials[0], serials[0] + 132)):
            i = order.index(key)
            item.update(row=i // 4 + 1, column=i % 4 + 1)
        positions[key] = item
    return {"docs": docs, "verified": len(positions)}, positions
