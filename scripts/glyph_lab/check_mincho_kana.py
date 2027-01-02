"""Audit MJIH aliases and voiced kana against the serialized OFL pilot.

A historical post name can be unencoded even while its drawing and the
voiced variant are reachable via an earlier name. This is a read-only audit.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import uharfbuzz as hb
from fontTools.ttLib import TTFont
from noto_bunsen import plates
from noto_bunsen.components import records
from noto_bunsen.mincho import build, coverage
from noto_bunsen.mincho.civic import OFF, REGISTRY, TTC
from noto_bunsen.mincho.civic.merge import drawing
from noto_bunsen.mincho.civic.verify import DIRECTIONS, shape, shaper
from noto_bunsen.repertoire import decode, sequence
from noto_bunsen.supplements import HENTAIGANA
from noto_parts import check, sha

TABLE = "mj-hentaigana/MJIH00201-xlsx.zip"
IPA = "ipamj-reference-font/ipamjm00601.zip"
MARKS = (0x3099, 0x309A)


def names(refs):
    archive = refs / TABLE
    check(sha(archive) == coverage.PUBLIC[TABLE], "Wrong MJIH publication")
    with ZipFile(archive) as z:
        rows = list(coverage.worksheet(BytesIO(z.read("MJIH00201.xlsx")), "AEN"))
    primary = {r["A"]: decode(r["E"]) for r in rows if r.get("E")}
    merged = {
        r["A"]: r["N"].removesuffix("へ統合")
        for r in rows
        if r.get("N", "").endswith("へ統合")
    }
    check(
        len(primary) == 286
        and set(primary.values()) == set(HENTAIGANA)
        and len(merged) == 13
        and primary.keys().isdisjoint(merged)
        and set(merged.values()) <= primary.keys(),
        "Unexpected MJIH names",
    )
    return primary, merged


def historical(ipa, primary, merged):
    """Require an explicit merge in MJIH and matching outlines and advances."""
    cmap = ipa.getBestCmap()
    direct = set(cmap.values())
    gids = ipa.getReverseGlyphMap()
    rows = []
    for label, cp in sorted(primary.items()):
        nominal = cmap[cp]
        post = label.lower()
        if nominal == post:
            continue
        check(
            post not in direct and merged.get(nominal.upper()) == label,
            "Unexplained IPAmj alias " + label,
        )
        for suffix in ("", "_3099", "_309a"):
            expected, actual = post + suffix, nominal + suffix
            if suffix and expected not in gids:
                continue
            check(
                expected in gids
                and actual in gids
                and drawing(ipa, gids[expected]) == drawing(ipa, gids[actual]),
                "Different IPAmj alias drawings " + expected,
            )
            text = (cp, int(suffix[1:], 16)) if suffix else (cp,)
            rows.append(
                (label, sequence(text), expected, gids[expected], actual, gids[actual])
            )
    return rows


def routes(fonts, primary, slots, known):
    counts = Counter()
    logs = []
    for label, cp in sorted(primary.items()):
        slot = slots[label]
        check(
            slot["sequence"] == sequence((cp,)) and slot["gid"] == slot["off5_gid"],
            "Wrong kana slot " + label,
        )
        for mark in (None, *MARKS):
            text = (cp, mark) if mark else (cp,)
            name = sequence(text)
            for direction in DIRECTIONS:
                ipa, base, civic, off = [shape(f, text, direction) for f in fonts]
                check(
                    base == civic == off
                    and len(ipa) == len(base)
                    and len(ipa) in ({1, 2} if mark else {1})
                    and all(t[0] for t in (*ipa, *base)),
                    f"Different kana shaping: {name} {direction}",
                )
                if not mark:
                    check(base[0][0] == int(slot["gid"]), "Unexpected kana GID " + name)
                if name in known:
                    check(
                        [t[0] for t in ipa] == [known[name]], "Unexpected alias " + name
                    )
                if mark and len(ipa) == 1:
                    counts[direction, mark] += 1
                logs.append(
                    (
                        label,
                        name,
                        direction,
                        *(
                            " ".join(str(t[0]) for t in run)
                            for run in (ipa, base, civic, off)
                        ),
                    )
                )
    return logs, counts


def run(args):
    primary, merged = names(args.refs)
    with ZipFile(args.refs / IPA) as z:
        raw = z.read("ipamjm.ttf")
    check(hashlib.sha256(raw).hexdigest() == plates.IPA, "Expected IPAmj 006.01")
    with TTFont(BytesIO(raw), lazy=True) as ipa:
        aliases = historical(ipa, primary, merged)
    check(
        len(aliases) == 8 and sum(" " not in r[1] for r in aliases) == 5,
        "Missing IPAmj aliases",
    )
    package = args.civic
    qa = json.loads((package / "QA.json").read_text(encoding="utf8"))
    registry = package / "DATA" / REGISTRY
    base = args.base / build.FONT
    check(
        qa["verified"]
        and sha(base) == qa["base"]
        and sha(registry) == qa["registry"]
        and all(sha(package / f) == qa["fonts"][f]["sha256"] for f in (TTC, OFF)),
        "Mismatched base, registry or pilot",
    )
    with registry.open(encoding="utf8", newline="") as stream:
        rows = [
            r
            for r in csv.DictReader(stream, delimiter="\t")
            if r["id"].startswith("MJ09")
        ]
    slots = {r["id"]: r for r in rows}
    check(
        len(rows) == len(slots) and slots.keys() == primary.keys(),
        "Wrong kana inventory",
    )
    fonts = [
        hb.Font(hb.Face(raw)),
        shaper(base),
        shaper(package / TTC),
        shaper(package / OFF),
    ]
    logs, counts = routes(fonts, primary, slots, {r[1]: r[5] for r in aliases})
    expected = {
        (d, k): n for d in DIRECTIONS for k, n in zip(MARKS, (141, 36), strict=True)
    }
    check(counts == expected and len(logs) == 1716, "Changed kana composition counts")
    with records.destination(args.output, "kana") as (out, meta):
        records.table(
            out / "aliases.tsv",
            ("figure", "input", "post", "post_gid", "native_post", "native_gid"),
            aliases,
        )
        records.table(
            out / "routes.tsv",
            ("figure", "input", "direction", "IPAmj", "OFL", "Civic", "OFF5"),
            logs,
        )
        meta.update(
            identity=qa["revision"],
            ipamj=plates.IPA,
            publication=coverage.PUBLIC[TABLE],
            harfbuzz=hb.version_string(),
            figures=len(slots),
            comparisons=len(logs),
            compositions={
                d: {sequence((k,)): counts[d, k] for k in MARKS} for d in DIRECTIONS
            },
            matched_aliases=len(aliases),
        )
    print(
        "MJIH",
        len(primary),
        "alias pairs",
        len(aliases),
        "shaping comparisons",
        len(logs),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "refs", type=Path, help="inspection reference cache with IPAmj and MJIH"
    )
    parser.add_argument("base", type=Path, help="unpacked Bunsen Mincho OFL package")
    parser.add_argument("civic", type=Path, help="unpacked Civic package")
    parser.add_argument("output", type=Path, help="new report directory")
    run(parser.parse_args())
