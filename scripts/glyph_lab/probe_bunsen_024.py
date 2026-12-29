"""Replay the planning experiments in docs/bunsen-1.0 against the published OTCs.

The temporary fonts still have the release names. Never install or ship them.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import NamedTuple

import uharfbuzz as hb
from bunsen_gothic.classify_ipamj import build_reach
from bunsen_gothic.gothic_gate import codepoints, harfbuzz
from bunsen_mincho import patch_gvar
from compact_collection import combine
from duo_ivs import EXPECTED
from duo_otc import digest, require
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables.DefaultTable import DefaultTable
from fontTools.ttLib.tables.otTables import Ligature
from fontTools.varLib.models import supportScalar
from mincho_quality import check_blends

ROOT = Path(__file__).resolve().parents[2]
NOTES = ROOT / "docs/bunsen-1.0"
GOTHIC = "eacd9f46f532ee546203b1d563ff599556cc8f042ad96f6fe712ca22d4051dfe"
MINCHO = "44a0e06dc0b02a438f6e99f4cde570077ae7595e9b36e75d079ddcaf3cd28e0b"
VAR_TABLES = {"HVAR", "STAT", "avar", "fvar", "gvar"}
KANA, PUP = (0x31F7, 0x309A), (0x100242,)


def rows(name):
    with (NOTES / name).open(encoding="utf-8", newline="") as fp:
        return list(csv.DictReader(fp, delimiter="\t"))


def shape(font, seq, vertical):
    buf = hb.Buffer()
    buf.add_codepoints(list(seq))
    buf.guess_segment_properties()
    buf.language = "ja"
    if vertical:
        buf.direction = "ttb"
    hb.shape(font, buf)
    return [
        (g.codepoint, p.x_advance, p.y_advance, p.x_offset, p.y_offset)
        for g, p in zip(buf.glyph_infos, buf.glyph_positions, strict=True)
    ]


def trial(source, target, tag, modify):
    """Read each serialized face back. Return only paths under the caller's temp dir."""
    parts = []
    for i in (0, 1):
        part = target.with_suffix(f".{i}.ttf")
        with TTFont(
            source, fontNumber=i, lazy=True, recalcTimestamp=False, recalcBBoxes=False
        ) as f:
            modify(f, i)
            f.save(part)
        parts.append(part)
    combine(parts, target)
    for i in (0, 1):
        with (
            TTFont(source, fontNumber=i, lazy=True) as a,
            TTFont(target, fontNumber=i, lazy=True) as b,
        ):
            changed = {
                k
                for k in a.reader.keys() & b.reader.keys()
                if a.reader[k] != b.reader[k]
            }
            require(not b.reader.keys() - a.reader.keys(), "Unexpected new tables")
            removed = a.reader.keys() - b.reader.keys()
            if tag == "metadata":
                require(
                    not removed and changed == {"name", "head"},
                    f"Unexpected preview changes on face {i}: {changed}",
                )
            elif tag == "name":
                require(
                    removed == VAR_TABLES & a.reader.keys(),
                    "Incorrect VF table removal",
                )
                require(
                    changed == {"name", "head"}, f"Unexpected static changes {changed}"
                )
                require(b["OS/2"].usWeightClass == 400, "Not Regular")
            else:
                require(
                    not removed and changed - {"head"} == ({tag} if i == 0 else set()),
                    f"Unexpected changes on face {i}: {changed}",
                )
    print(target.name, target.stat().st_size, digest(target), flush=True)
    return target


def regular(font, _index):
    for tag in VAR_TABLES.intersection(font.keys()):
        del font[tag]
    names = font["name"]
    names.names = [n for n in names.names if n.nameID < 256 and n.nameID != 25]


def add_ivs(font, index):
    if index:
        return
    reach = build_reach(font)
    (table,) = (t for t in font["cmap"].tables if t.format == 14)
    for (cp, selector), label in EXPECTED.items():
        name = label.lower()
        default = reach[cp,] == font.getGlyphID(name)
        entries = table.uvsDict.setdefault(selector, [])
        entries.append((cp, None if default else name))
        entries.sort()


def vertical(font, index):
    if index:
        return
    # Lookup order and glyph IDs are specific to the pinned inputs.
    vert, ccmp = [
        lookup.SubTable[0] for lookup in font["GSUB"].table.LookupList.Lookup[:2]
    ]
    name = font.getGlyphName
    require(vert.mapping[name(1857)] == name(1905), "Unexpected vertical lookup")
    vert.mapping[name(1860)] = name(1908)
    require(name(1905) not in ccmp.ligatures, "Unexpected existing ligature")
    lig = Ligature()
    lig.Component, lig.CompCount, lig.LigGlyph = [name(1894)], 2, name(1908)
    ccmp.ligatures[name(1905)] = [lig]


def check_layout(before, after, index, allowed, added, *, redrawn=()):
    with (
        TTFont(before, fontNumber=index, lazy=True) as a,
        TTFont(after, fontNumber=index, lazy=True) as b,
    ):
        old, new = build_reach(a), build_reach(b)
        require(
            old.items() <= new.items() and new.keys() - old.keys() == added,
            "Wrong cmap",
        )
        count = a["maxp"].numGlyphs
    base, test = harfbuzz(before, index), harfbuzz(after, index)
    for key in (
        "get_glyph_h_advance",
        "get_glyph_v_advance",
        "get_glyph_v_origin",
        "get_glyph_extents",
    ):
        x, y = getattr(base, key), getattr(test, key)
        exempt = set(redrawn) if key == "get_glyph_extents" else set()
        require(
            all(g in exempt or x(g) == y(g) for g in range(count)),
            f"{key} changed at 400",
        )
    extra = {}
    if index == 0:
        require(
            shape(test, KANA, True) == [(1908, 0, -2048, -1024, -1802)],
            "Unexpected vertical kana",
        )
        data = json.loads(
            (ROOT / "data/backward-compat-pup.json").read_text(encoding="utf-8")
        )
        extra = {
            codepoints(r["ucs1"] + " " + r["ucs2"]): codepoints(r["pup"])
            for r in data["combining_pup"]
        }
        require(len(extra) == 202, "Unexpected combining PUP count")
    for v in (False, True):
        diffs = {
            s
            for s in old.keys() | extra.keys()
            if shape(base, s, v) != shape(test, s, v)
        }
        require(
            diffs == (allowed if v else set()), f"Unexpected placement changes {diffs}"
        )
        for seq, pup in extra.items():
            require(shape(test, seq, v) == shape(test, pup, v), f"PUP mismatch {seq}")
        for seq in added:
            require(
                [p[0] for p in shape(test, seq, v)] == [new[seq]], f"IVS mismatch {seq}"
            )
    print(
        after.name,
        index,
        count,
        "glyphs,",
        len(new),
        "inputs,",
        len(extra),
        "combining pairs OK",
    )
    return new


class Delta(NamedTuple):
    record: int
    point: int
    old: tuple[int, int]
    new: tuple[int, int]


def crossing(font, gid, row):
    """Evaluate two quadratics from their common endpoint, before FT rounding."""
    name = font.getGlyphName(gid)
    glyph = font["glyf"][name]
    a, b = int(row["curve_a"]), int(row["curve_b"])
    require(
        b == a + 2 and [x & 1 for x in glyph.flags[a - 1 : b + 2]] == [1, 0, 1, 0, 1],
        "Wrong curves",
    )
    loc = {"wght": int(row["cross_blend"]) / 65536}
    terms = [
        (supportScalar(loc, v.axes), v.coordinates)
        for v in font["gvar"].variations[name]
    ]

    def point(i, axis):
        return glyph.coordinates[i][axis] + sum(
            k * deltas[i][axis] for k, deltas in terms
        )

    def curve(i, end, u):
        require(0 < u < 1, "Expected an interior intersection")
        return [
            (1 - u) ** 2 * point(a + 1, d)
            + 2 * u * (1 - u) * point(i, d)
            + u**2 * point(end, d)
            for d in (0, 1)
        ]

    return math.dist(curve(a, a - 1, float(row["s"])), curve(b, b + 1, float(row["t"])))


def motion(source, folder, checker, workers):
    edits = {}
    with TTFont(source, fontNumber=0, lazy=True) as original:
        for r in rows("mincho-motion-trial.tsv"):
            gid = int(r["gid"])
            require(r["face"] == "MJ" and gid not in edits, "Unexpected trial address")
            require(
                crossing(original, gid, r) < 1e-8, f"Intersection not reproduced {gid}"
            )
            old = int(r["old_x"]), int(r["old_y"])
            new = int(r["trial_x"]), int(r["trial_y"])
            edits[gid] = [Delta(int(r["record"]), int(r["point"]), old, new)]
        require(len(edits) == 9, "Missing trial edits")
        raw = patch_gvar(original, edits)

    def apply(font, index):
        if index == 0:
            font["gvar"] = DefaultTable("gvar")
            font["gvar"].data = raw

    target = trial(source, folder / "motion.otc", "gvar", apply)
    require(
        digest(target)
        == "b35c4ad9473fc4bea59388756abc1f655fd452eedd1081db80f76ede5e65015c",
        "Trial changed",
    )
    if checker is None:
        print(
            "Nine intersections reproduced. Supply --audit to run the FreeType sweeps."
        )
        return
    positions = 0
    for i, face in enumerate(("MJ", "GJ")):
        cases = {
            int(r["gid"]): r for r in rows("mincho-fractions.tsv") if r["face"] == face
        }
        require(len(cases) == (100, 10)[i], f"Wrong sample count on {face}")
        positions += sum(int(r["ft_positions"]) for r in cases.values())
        result = subprocess.check_output(
            [checker, source, str(i), "--blend", *map(str, sorted(cases))],
            text=True,
            env={**os.environ, "OMP_NUM_THREADS": str(workers)},
        )
        for r in csv.DictReader(result.splitlines(), delimiter="\t"):
            case = cases.pop(int(r["gid"]))
            actual = (r["samples"], r["first"], r["new_hits"], r["winding"])
            require(
                actual == ("131073", case["first_blend"], case["ft_positions"], "0"),
                str(case),
            )
        require(not cases, "Missing audit rows")
    print(f"v0.24.0: 110 glyphs, {positions} positions with new contacts")
    print("Trial normalized sweep", check_blends(target, 0, edits, checker, workers))


def build_trials(gothic, mincho, folder, checker=None, workers=4):
    """Return the combined, unrenamed trials in a temporary working directory."""
    require(
        digest(gothic) == GOTHIC and digest(mincho) == MINCHO,
        "Expected the two v0.24.0 OTCs",
    )
    fixed = trial(gothic, folder / "regular.otc", "name", regular)
    mapped = trial(fixed, folder / "ivs.otc", "cmap", add_ivs)
    g = trial(mapped, folder / "gothic.otc", "GSUB", vertical)
    motion(mincho, folder, checker, workers)
    m = trial(folder / "motion.otc", folder / "mincho.otc", "GSUB", vertical)
    require(
        digest(g) == "c325d6308369a43de3b04b9bce9a4872f8857717cc633eb9dfd481d85a123ee4"
        and digest(m)
        == "17814f19a6f7fe34fd535d576d985ae3ae949294543c57b1f387df1f5160503a",
        "Combined trials changed",
    )
    return g, m


def check_pair(gothic, mincho, g, m):
    mj = check_layout(gothic, g, 0, {KANA, PUP}, set(EXPECTED))
    check_layout(gothic, g, 1, set(), set())
    require(check_layout(mincho, m, 0, {KANA}, set()) == mj, "MJ coverage differs")
    check_layout(mincho, m, 1, set(), set())
    variable = harfbuzz(m)
    for weight in range(300, 701):
        variable.set_variations({"wght": weight})
        for v in (False, True):
            require(
                shape(variable, KANA, v) == shape(variable, PUP, v),
                f"Kana mismatch at {weight}",
            )
    return mj


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "published", type=Path, help="Parent of the two extracted v0.24.0 packages"
    )
    parser.add_argument("--audit", type=Path, help="Compiled compact_audit executable")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("--workers must be positive")
    if args.audit:
        args.audit = args.audit.resolve()
        if not args.audit.is_file():
            parser.error("Cannot find the compiled compact_audit executable")
    gothic = args.published / "BunsenGothic-v0.24.0/BunsenGothic-VF.otc"
    mincho = args.published / "BunsenMincho-v0.24.0/BunsenMincho-VF.otc"
    with TemporaryDirectory() as tmp:
        g, m = build_trials(gothic, mincho, Path(tmp), args.audit, args.workers)
        check_pair(gothic, mincho, g, m)


if __name__ == "__main__":
    main()
