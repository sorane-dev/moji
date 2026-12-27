"""Trace both faces of Bunsen Gothic to the existing published source ledgers."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from zipfile import ZipFile

from fontTools.ttLib import TTFont

if __package__:
    from .gothic_release import COUNTS, digest, read, require
else:
    from gothic_release import COUNTS, digest, read, require

GOTHIC = "BunsenGothic-v0.22.0"
GOTHIC_SHA = "7142930117d80d65cc10b421aa2a317690b7fa2799d8bcdea051d6fa1aeddaab"
KAGE = "BunsenKAGEGothic-v0.14.0"
KAGE_SHA = "fbb208ca18faee24dd9d110c9c33562dfb5bd5d222eea3595c9e122865bca1e6"


def previous(archive, folder):
    """Read only the known notice, license and original font files."""
    require(digest(archive) == GOTHIC_SHA, "Expected the published Gothic v0.22.0 ZIP")
    with ZipFile(archive) as z:
        for name in z.namelist():
            path = Path(name).relative_to(GOTHIC)
            if (
                not path.parts
                or path.parts[0] not in ("MJ", "GJ")
                or name.endswith("/")
            ):
                continue
            require(
                ".." not in path.parts and not path.is_absolute(),
                "Invalid previous archive",
            )
            target = folder / path
            target.parent.mkdir(exist_ok=True, parents=True)
            with target.open("xb") as stream:
                stream.write(z.read(name))


def tsv(path, header, rows):
    with path.open("w", encoding="utf-8", newline="") as sink:
        writer = csv.writer(sink, delimiter="\t", lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


def codes(font):
    result = [[] for _ in range(font["maxp"].numGlyphs)]
    for cp, n in sorted(font.getBestCmap().items()):
        result[font.getGlyphID(n)].append(f"U+{cp:04X}")
    return [" | ".join(row) for row in result]


def gj_ledger(archive, font, out):
    require(
        digest(archive) == KAGE_SHA, "Expected the published KAGE Gothic v0.14.0 ZIP"
    )
    with ZipFile(archive) as z:
        with TTFont(
            io.BytesIO(z.read(KAGE + "/BunsenKAGEGothic-VF.otc")),
            fontNumber=1,
            lazy=True,
        ) as old:
            require(
                old.getGlyphOrder() == font.getGlyphOrder()
                and old.reader["cmap"] == font.reader["cmap"],
                "Unrelated GJ glyph order or mapping",
            )
        rows = list(
            csv.reader(
                io.StringIO(z.read(KAGE + "/sources.tsv").decode()), delimiter="\t"
            )
        )
        pup = json.loads(z.read(KAGE + "/DATA/backward-compat-pup.json"))[
            "combining_pup"
        ]
    labels = codes(font)
    header = rows.pop(0)
    require(
        header
        == [
            "face",
            "gid",
            "sequences",
            "vertical_for_gid",
            "gj_name",
            "source",
            "key_or_gid",
        ],
        "Bad GJ ledger",
    )
    records = [r for r in rows if r[0] == "GJ"]
    require(len(pup) == 202 and len(records) == 9422, "Unexpected GJ counts")
    for row in sorted(pup, key=lambda r: int(r["pup"].removeprefix("U+"), 16)):
        gid = len(records)
        records.append(
            [
                "GJ",
                str(gid),
                row["pup"],
                "",
                "",
                "BunsenKAGEGothic-0.14.0-MJ",
                row["ucs1"] + " " + row["ucs2"],
            ]
        )
    require(len(records) == len(labels) == COUNTS[1], "Missing GJ records")
    for i, row in enumerate(records):
        require(row[1] == str(i) and row[2] == labels[i], f"Unmatched GJ ledger at {i}")
    tsv(out, header, records)


def edit_sets(directories):
    """Track only the accepted GIDs of each layer, including rare rollbacks."""
    result = {}
    for d in directories:
        r = read(d / "edits.json")
        require(
            d.name not in result
            and d.name.isascii()
            and d.name.replace("-", "").isalnum(),
            "Duplicate or ambiguous layer",
        )
        require(r["subset"] == digest(d / "corrected.ttf"), "Changed edit data")
        ids = r["gids"]
        require(
            r["index"] == 0
            and ids
            and len(ids) == len(set(ids))
            and 0 < min(ids) <= max(ids) < COUNTS[0],
            "Invalid MJ glyph set",
        )
        result[d.name] = set(ids)
    return result


def mj_ledger(path, font, regular, parts, layers):
    with path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    require(len(rows) == COUNTS[0], "Incomplete MJ ledger")
    records = read(regular / "regular-report.json")
    require(
        len(records) == 49574 and all(r["passed"] for r in records.values()),
        "Incomplete regular fit",
    )
    labels = codes(font)
    header = (
        "gid",
        "name",
        "tier_v022",
        "codes",
        "regular",
        "layers",
        "mj_donor_gid",
        "donor_part",
        "donor_offset",
    )

    def content():
        for i, row in enumerate(rows):
            n = font.getGlyphName(i)
            require(str(i) == row["gid"] and n == row["name"], "Unexpected MJ order")
            source = records.get(str(i))
            method = source["params"]["image"] if source else "previous"
            steps = " ".join(k for k, ids in layers.items() if i in ids)
            part = parts.get(str(i), {})
            match = part.get("match", {})
            shift = ",".join(map(str, part.get("offset") or []))
            yield [
                i,
                n,
                row["tier"],
                labels[i],
                method,
                steps,
                match.get("donor", ""),
                match.get("side", ""),
                shift,
            ]

    tsv(path, header, content())
