#!/usr/bin/env python3
"""Find weight inversions in mixed volumes and hold the affected KAGE roots.

Do not equate proof GIDs, reference GIDs, Unicode scalar values or CFF names.
Follow cmap and non-default UVS aliases, fail on missing or ambiguous joins.
Pass the output to all three runs of finish_plan.py --hold before rebuilding.
"""

import argparse
from collections import defaultdict
from hashlib import file_digest
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from fontTools.ttLib import TTFont

from finish_plan import glyphs, read, require, save

SETS = {"mj": ("Ipamj", "ipamjm.ttf"), "gj": ("Acgjm", "acgjm.ttf")}
STYLES = ("book-light", "book", "book-medium")


def checksum(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def sequences(font):
    normal = font.getBestCmap()
    result = {(cp, None): font.getGlyphID(name) for cp, name in normal.items()}
    for table in font["cmap"].tables:
        if table.format == 14:
            for vs, rows in table.uvsDict.items():
                for cp, name in rows:
                    key = (cp, vs)
                    gid = font.getGlyphID(name or normal[cp])
                    require(
                        result.setdefault(key, gid) == gid,
                        "conflicting variation sequence",
                    )
    return result


def find(reference, actual, names, flagged):
    seen = defaultdict(set)
    for key, gid in actual.items():
        if gid in flagged:
            require(key in reference, "unrecognized base or variation sequence")
            seen[gid].add(reference[key])
    result = {}
    for gid in flagged:
        allowed = seen[gid]
        require(len(allowed) == 1, f"missing or ambiguous glyph {gid}")
        (source,) = allowed
        require(source in names, f"missing source {source}")
        result[gid] = names[source]
    for key, src in reference.items():
        if src in names and names[src] in result.values():
            require(result.get(actual.get(key)) == names[src], "inconsistent aliases")
    return result


def issues(stock, mixed):
    require(
        stock["metadata"] | {"family": None} == mixed["metadata"] | {"family": None},
        "incompatible volumes",
    )
    require(stock["freetype"] == mixed["freetype"], "different FreeType versions")
    require(len(stock["checks"]) > 0, "no sizes")
    bad = {}
    for a, b in zip(stock["checks"], mixed["checks"], strict=True):
        require(a["ppem"] == b["ppem"], "unmatched size")
        require(not a["reversed"] and not a["weightLoss"], "base triplet is not safe")
        ties = {v["gid"] for v in a["outliers"]}
        require(
            a["tested"] == b["tested"] and a["empty"] == b["empty"], "coverage changed"
        )
        require(
            b["equal"] + b["reversed"] == len(b["outliers"]),
            "incomplete order diagnostic",
        )
        for row in b["outliers"]:
            gid = row["gid"]
            light, regular, medium = row["ink"]
            if (
                light > regular
                or regular > medium
                or min(row["ink"]) == 0
                or gid not in ties
            ):
                bad.setdefault(gid, []).append([b["ppem"], *row["ink"]])
    return bad


def hold(root, archives, out, combined=False):
    directory = "combined" if combined else "proof"
    styles = (
        tuple(t.replace("book", "book-combined") for t in STYLES)
        if combined
        else STYLES
    )
    suffix = "BookCombined" if combined else "Book"
    audit = root / "audit"
    files = root / "fonts"
    before = audit / "next" / "current"
    hashes = read(before / "quality_drawing.json")["references"]
    held = set()
    logs = {}
    for dest, (src, member) in SETS.items():
        for fmt in ("ttf", "otf"):
            label = f"{dest.upper()}.{fmt}"
            base = read(root / "order" / "next" / f"stock-{label}.json")
            trial = read(root / "order" / directory / f"book-{label}.json")
            for path, report, weights in [
                (directory, trial, styles),
                ("next", base, ("light", "current", "medium")),
            ]:
                verified = [
                    read(audit / (path + "-" + fmt) / k / "quality_drawing.json")
                    for k in weights
                ]
                require(
                    all(v["references"] == hashes for v in verified), "reference drift"
                )
                require(
                    report["sha256"] == [v["compiled"][dest] for v in verified],
                    "wrong volume in order test",
                )
            faults = issues(base, trial)
            logs[label] = []
            if not faults:
                continue
            archive = archives[dest]
            require(checksum(archive) == hashes[dest], "wrong source archive")
            with ZipFile(archive) as z:
                (entry,) = [k for k in z.namelist() if Path(k).name == member]
                with TTFont(BytesIO(z.read(entry))) as f:
                    ref = sequences(f)
            names = {v["gid"]: v["name"] for v in glyphs(before) if v["source"] == src}
            proof = files / directory / f"BunsenMincho-{suffix}-{label}"
            require(checksum(proof) == trial["sha256"][1], "wrong regular volume")
            with TTFont(proof) as f:
                keys = find(ref, sequences(f), names, faults)
            held.update(keys.values())
            for gid, name in keys.items():
                logs[label].append({"gid": gid, "name": name, "samples": faults[gid]})
    require(not out.exists(), "refusing to replace a family check")
    save(out, {"names": sorted(held), "conflicts": logs})
    print("family hold", sorted(held))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "ipamj", "acgjm", "out"):
        parser.add_argument(name, type=Path)
    parser.add_argument(
        "--combined",
        action="store_true",
        help="Check joint terminal and enclosure trials in combined/",
    )
    args = parser.parse_args()
    hold(args.root, {"mj": args.ipamj, "gj": args.acgjm}, args.out, args.combined)
