"""Audit actual regional donor contours against the Japanese face in the same TTC."""

from __future__ import annotations

import csv
from collections import Counter
from functools import lru_cache

from noto_parts import check, original, rings, sha

from ..repertoire import sequence
from . import regional, sources


def canonical(contour):
    """Keep Bézier control points and remove only the start point and translation."""
    start = contour[0][1][0]
    current = start
    segments = []
    for command, points in contour[1:-1]:
        if command == "lineTo" and current == points[-1]:
            continue
        segments.append((current, *points))
        current = points[-1]
    if current != start:
        segments.append((current, start))
    check(segments, "Empty CFF contour")
    first = min(segments)
    # When a vertex recurs, choose the least of its cyclic spellings.
    ordered = min(
        segments[i:] + segments[:i] for i, item in enumerate(segments) if item == first
    )
    x, y = ordered[0][0]
    return (
        tuple(tuple((u - x, v - y) for u, v in segment) for segment in ordered),
        (x, y),
    )


def comparison(donor, jp, whole):
    """Can JP supply the same drawing with at most one translation of all contours?"""
    if whole and len(donor) != len(jp):
        return "different"
    reference = Counter(map(canonical, jp))
    selected = list(map(canonical, donor))
    anchor, (x, y) = selected[0]
    offsets = {(x - u, y - v) for shape, (u, v) in reference if shape == anchor}
    for dx, dy in sorted(offsets, key=lambda z: z != (0, 0)):
        shifted = Counter((shape, (u - dx, v - dy)) for shape, (u, v) in selected)
        if shifted <= reference:
            return "translated" if dx or dy else "identical"
    return "different"


def choices(data):
    for name in ("regional.tsv", "parts-006.tsv"):
        with (data / name).open(encoding="utf8", newline="") as fp:
            for row in csv.DictReader(fp, delimiter="\t"):
                if row["region"] not in regional.REGIONS[1:]:
                    continue
                yield row


def survey(catalog, data, output):
    @lru_cache(maxsize=2048)
    def paths(version, cid):
        return rings(catalog[version][1][cid])

    fields = [
        "keys",
        "slot",
        "version",
        "region",
        "donor",
        "unicode",
        "cid",
        "jp_cid",
        "same_cid_in",
        "rings",
        "compared_with_jp",
    ]
    counts = Counter()
    distinct = set()
    chinese = set()
    with output.open("w", encoding="utf8", newline="") as fp:
        writer = csv.writer(fp, delimiter="\t", lineterminator="\n")
        writer.writerow(fields)
        for row in choices(data):
            region, version, cid = row["region"], row["version"], row["cid"]
            maps, _ = catalog[version]
            ch = row["donor"] if "donor" in row else chr(int(row["source"], 16))
            cp = ord(ch)
            regional.resolve(maps, ch, region, cid)
            jp = maps["JP"][cp]
            shared = [r for r in regional.REGIONS if r in maps and maps[r][cp] == cid]
            glyph = paths(version, cid)
            indices = row.get("rings", "*")
            whole = indices == "*"
            selected = glyph if whole else [glyph[int(i)] for i in indices.split(",")]
            status = comparison(selected, paths(version, jp), whole)
            counts[status] += 1
            if region in ("SC", "TC", "HK"):
                chinese.add(row["keys"])
                if status == "different":
                    distinct.add(row["keys"])
            writer.writerow(
                [
                    " | ".join(map(sequence, sources.group(row["keys"]))),
                    row.get("slot", "whole"),
                    version,
                    region,
                    ch,
                    sequence((cp,)),
                    cid,
                    jp,
                    ",".join(shared),
                    indices,
                    status,
                ]
            )
    return {
        "by_contour_match": dict(sorted(counts.items())),
        "sc_tc_hk_drawings": len(chinese),
        "sc_tc_hk_different_from_jp": len(distinct),
        "sha256": sha(output),
    }


def write(text, folder, output):
    data = text.parent / "DATA"
    with original(folder, "Serif") as current, regional.previous(folder) as old:
        catalog = {
            regional.CURRENT: (
                regional.mappings(current, folder / sources.CJK),
                current.getGlyphSet(),
            ),
            regional.EARLIER: (
                regional.mappings(
                    old, folder / regional.EARLIER_FILE, regional.REGIONS[:4]
                ),
                old.getGlyphSet(),
            ),
        }
        return survey(catalog, data, output)
