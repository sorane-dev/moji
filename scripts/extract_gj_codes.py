#!/usr/bin/env python3
"""Extract GJ figure names and provisional codepoints from the two official PDFs."""

import argparse
import csv
from pathlib import Path
import re
import subprocess
import sys
from zipfile import BadZipFile, ZipFile


GJ_NAME = r"(?<![A-Z0-9])GJ[0-9]{6}(?![0-9])"
ENCODING_ROW = r"\b(U\+[0-9A-F]{6})[ \t]*(GJ[0-9]{6})(?![0-9])"


def pdf_pages(document):
    result = subprocess.run(
        ["pdftotext", "-enc", "UTF-8", "-layout", "-", "-"],
        input=document,
        stdout=subprocess.PIPE,
        check=True,
    )
    return enumerate(result.stdout.decode("utf-8").split("\f"), start=1)


def extract_codes(repertoire_pdf, font_archive):
    repertoire = {}
    for page, text in pdf_pages(repertoire_pdf.read_bytes()):
        for name in re.findall(GJ_NAME, text):
            if name in repertoire:
                raise ValueError(f"duplicate figure name in repertoire: {name}")
            repertoire[name] = page

    with ZipFile(font_archive) as archive:
        [member] = [name for name in archive.namelist() if name.endswith("/characters-map.pdf")]
        encoding_pdf = archive.read(member)

    encoding = {}
    codepoints = set()
    for page, text in pdf_pages(encoding_pdf):
        for code, name in re.findall(ENCODING_ROW, text):
            if name in encoding or code in codepoints:
                raise ValueError(f"duplicate figure name or code in encoding map: {name} {code}")
            if not 0x100000 <= int(code[2:], 16) <= 0x10FFFD:
                raise ValueError(f"code outside Plane 16 private use: {name} {code}")
            encoding[name] = (code, page)
            codepoints.add(code)

    if not repertoire:
        raise ValueError("no GJ figure names found in the repertoire")
    if repertoire.keys() != encoding.keys():
        missing = sorted(repertoire.keys() - encoding.keys())
        extra = sorted(encoding.keys() - repertoire.keys())
        raise ValueError(f"PDF figure names differ: missing {missing[:10]}, extra {extra[:10]}")

    for name in sorted(repertoire):
        code, encoding_page = encoding[name]
        yield name, code, repertoire[name], encoding_page


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("originals", type=Path, help="directory created by fetch_sources.py")
    args = parser.parse_args()
    rows = list(extract_codes(
        args.originals / "gj-repertoire" / "character-specification.pdf",
        args.originals / "gj-reference-font" / "acgjm-20260818.zip",
    ))
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(("figure_name", "provisional_codepoint", "repertoire_pdf_page", "encoding_pdf_page"))
    writer.writerows(rows)


if __name__ == "__main__":
    try:
        main()
    except (BadZipFile, OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"extract_gj_codes: {error}")
