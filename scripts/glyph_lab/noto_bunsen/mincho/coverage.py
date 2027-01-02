"""Read-only comparison of Bunsen Mincho OFL with published character lists.

This optional audit runs after the collection has been built. It reads only
character identifiers and mapping fields from the publications. Neither
their fonts nor their drawings are inputs to the builder.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import subprocess
from collections import Counter, defaultdict
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

from fontTools.ttLib import TTFont
from noto_parts import check, sha

from ..compare import RC_SHA, compare
from ..repertoire import (
    FACES,
    fingerprint,
    mapping,
    read_ivs,
    sequence,
)
from ..repertoire import aliases as group_aliases
from ..supplements import HENTAIGANA
from . import VERSION, build, donor_report, qa, regional, screen, sources

PUBLIC = {
    "gj-repertoire/character-specification.pdf": "a164903c805d6d34c36c33c0c2dcdf2806a5ea7587b9f0c7e32672ef04c9f427",
    "mj-list/mji.00602.xlsx": "f79075bf006b66c5e57a6df60503c5a01679cabbcea2f124eb3758593cf6fd3f",
    "mj-hentaigana/MJIH00201-xlsx.zip": "d4fbeb012d1519a5fd7256084587e7163fe4f89b1a9b789145cbbe1a548b9262",
}
EMPTY = {"hint", "space"}


def worksheet(path, columns):
    """Read selected columns of the two pinned XLSX files, excluding headers."""
    with ZipFile(path) as book:
        with book.open("xl/sharedStrings.xml") as shared:
            strings = [
                "".join(x.itertext()) for x in ElementTree.parse(shared).getroot()
            ]
        with book.open("xl/worksheets/sheet1.xml") as sheet:
            for _, row in ElementTree.iterparse(sheet, events=("end",)):
                if not row.tag.endswith("}row"):
                    continue
                data = {}
                for cell in row:
                    column = cell.get("r").rstrip("0123456789")
                    if column not in columns:
                        continue
                    v = cell.findtext("{*}v")
                    if v:
                        data[column] = strings[int(v)] if cell.get("t") == "s" else v
                if row.get("r") != "1":
                    yield data
                row.clear()


def primary(row, ivd):
    # Do not count a default character as covering all of its distinct
    # references. Prefer a registered IVS, then SVS, then a plain scalar.
    if row["C"] in ivd:
        return ivd[row["C"]]
    encoded = (row.get("F") or row.get("G") or row["E"]).split(";")[0]
    return tuple(int(s, 16) for s in encoded.removeprefix("U+").split("_"))


def publications(directory, ivd_path):
    for name, digest in PUBLIC.items():
        check(sha(directory / name) == digest, f"Unexpected character list {name}")
    pdf, xlsx, kana = (directory / name for name in PUBLIC)
    text = subprocess.run(
        ["pdftotext", "-enc", "UTF-8", "-layout", str(pdf), "-"],
        check=True,
        capture_output=True,
        encoding="utf8",
    ).stdout
    registry = set(re.findall(r"MJ[0-9]{6}", text))
    gj = set(re.findall(r"GJ[0-9]{6}", text))
    check((len(registry), len(gj)) == (59129, 9420), "Incomplete public registry")
    sequences = defaultdict(list)
    for key, label in read_ivs(ivd_path).items():
        if label.startswith("MJ"):
            sequences[label].append(key)
    ivd = {name: min(keys) for name, keys in sequences.items()}
    aliases = {name: sorted(keys) for name, keys in sequences.items() if len(keys) > 1}
    check(set(aliases) == {"MJ059399", "MJ059400"}, "Unexpected duplicate MJ numbers")
    check(len(ivd) == 11390, "Wrong MJ variation assignments")
    main = {
        r["C"]: (primary(r, ivd), r.get("L"))
        for r in worksheet(xlsx, set("CEFGL"))
        if r.get("C") in registry
    }
    with ZipFile(kana) as z:
        src = BytesIO(z.read("MJIH00201.xlsx"))
        variants = {
            r["A"]: (int(r["E"].removeprefix("U+"), 16),)
            for r in worksheet(src, {"A", "E"})
            if r.get("A") in registry
        }
    check(
        len(main) == 58843
        and len(variants) == 286
        and main.keys() | variants.keys() == registry,
        "MJ set mismatch",
    )
    check(set(variants.values()) == {(cp,) for cp in HENTAIGANA}, "Wrong kana IDs")
    return main, variants, gj, aliases


def records(font):
    with (font.parent / "DATA/Serif.tsv").open(encoding="utf8", newline="") as fp:
        yield from csv.DictReader(fp, delimiter="\t")


def verify_ledger(font, rows):
    """Check each assignment and alias against both faces of the serialized OTC."""
    for idx, face in enumerate(FACES):
        selected = [r for r in rows if r["face"] == face]
        sources.verify_sources(((r["method"], r["source"]) for r in selected), face)
        with TTFont(font, fontNumber=idx, lazy=True) as f:
            mp = mapping(f)
            expected = build.MJ_HASH if face == "MJ" else build.GJ_HASH
            check(fingerprint(mp) == expected, f"Unexpected {face} repertoire")
            actual = {
                f.getGlyphID(n): " | ".join(map(sequence, keys))
                for n, keys in group_aliases(mp).items()
            }
            check(
                len(selected) == len(actual)
                and {int(r["gid"]): r["keys"] for r in selected} == actual,
                f"Unexpected {face} ledger",
            )
    check(all(r["face"] in FACES for r in rows), "Unexpected ledger face")


def regions(row):
    """Explicit regional sources for a drawing, without double counting components."""
    if row["method"].startswith("region-"):
        return {row["method"].removeprefix("region-")}
    if row["method"].endswith("-006") or row["method"] == "detail":
        # Source selectors (e.g. E0101) address the Japanese variation cmap.
        return {
            item if item in regional.REGIONS else "JP"
            for item in re.findall(
                r" (JP|KR|HK|SC|TC|[0-9A-F]+) cid[0-9]+", row["source"]
            )
        }
    return set()


def regional_counts(font):
    parts = [
        r
        for r in records(font)
        if r["method"].startswith("parts-") and r["method"].endswith("-006")
    ]
    direct = Counter(
        r["method"].removeprefix("region-")
        for r in records(font)
        if r["method"].startswith("region-")
    )
    earlier = Counter(
        r["method"].removeprefix("region-")
        for r in records(font)
        if r["method"].startswith("region-") and regional.EARLIER_MARK in r["source"]
    )
    chinese = {"SC", "TC", "HK"}
    edited = Counter(
        region
        for r in records(font)
        if r["method"] == "detail"
        for region in regions(r) & chinese
    )
    uses = [regions(row) & chinese for row in parts]
    check(all(regions(row) for row in parts), "Unknown composition region")
    count = Counter(tag for group in uses for tag in group)
    return {
        "edited_whole": dict(sorted(edited.items())),
        "whole": dict(sorted(direct.items())),
        "whole_1_001": dict(sorted(earlier.items())),
        "parts_1_001": sum(regional.EARLIER_MARK in r["source"] for r in parts),
        "part_by_region": dict(sorted(count.items())),
        "part_unique_sc_tc_hk": sum(bool(tags) for tags in uses),
        "any_sc_tc_hk": sum(direct[k] + edited[k] for k in chinese)
        + sum(bool(tags) for tags in uses),
    }


def check_aliases(mp, aliases):
    for name, keys in aliases.items():
        # An absent selector must not be counted through a different base.
        check(
            len({mp.get(key) for key in keys}) == 1, f"Inconsistent aliases for {name}"
        )


def by_input(keys):
    """Partition by the base character, distinguishing scalar and variation input.

    With registry data the same input can occur in several published fields.
    The caller passes only the chosen primary sequence, once per ID.
    """
    counts = dict.fromkeys(
        (
            "bmp_scalar",
            "supplementary_scalar",
            "bmp_variation",
            "supplementary_variation",
        ),
        0,
    )
    for key in keys:
        plane = "bmp" if key[0] < 0x10000 else "supplementary"
        kind = "scalar" if len(key) == 1 else "variation"
        counts[f"{plane}_{kind}"] += 1
    return counts


def tally(font, public):
    main, kana, gj, aliases = public
    rows = list(records(font))
    verify_ledger(font, rows)
    ids = {
        r["source"] for r in rows if r["face"] == "GJ" and r["method"] == "gj-original"
    }
    check(ids == gj, "Incorrect GJ numbers")
    with TTFont(font, fontNumber=0, lazy=True) as f:
        mp = mapping(f)
        check_aliases(mp, aliases)
        coded = {f.getGlyphID(g) for g in mp.values()}
        mj = {int(r["gid"]): r["method"] for r in rows if r["face"] == "MJ"}
        check(mj.keys() == coded, "Ledger and font disagree")
        selected = {
            name: f.getGlyphID(mp[k]) for name, (k, _) in main.items() if k in mp
        }
        check(
            len(set(selected.values())) == len(selected),
            "Two registry numbers share a glyph",
        )
        check(
            kana.keys() and all(k in mp for k in kana.values()),
            "Missing historical kana",
        )
        policies = {}
        for category, total in (("常用漢字", 2136), ("人名用漢字", 863)):
            group = {name for name, (_, label) in main.items() if label == category}
            check(
                len(group) == total and selected.keys() >= group, f"Missing {category}"
            )
            policies[category] = len(group)
        count = Counter(mj.values())
        check(selected.keys() == main.keys(), "Missing MJ numbers")
        check(not count["kage"], "Unresolved legacy drawings")
        # Spaces, controls and fillers also exist in the added Noto slots.
        # Use the actual outlines, even when a blank is an alias.
        visible = sum(
            bool(f["glyf"][name].numberOfContours) for name in set(mp.values())
        )
        registered = by_input(main[name][0] for name in selected)
        all_registered = by_input(key for key, _ in main.values())
        check(
            registered["bmp_scalar"] == all_registered["bmp_scalar"],
            "Missing primary BMP inputs",
        )
        missing = {k: total - registered[k] for k, total in all_registered.items()}
        check(
            sum(missing.values()) + len(selected) == len(main),
            "Incorrect primary input total",
        )
        return {
            "sha256": sha(font),
            "MJ_encoded_glyphs": len(coded),
            "MJ_scalars": sum(len(k) == 1 for k in mp),
            "MJ_pup_scalars": sum(
                len(k) == 1 and 0xF0000 <= k[0] <= 0x10FFFD for k in mp
            ),
            "MJ_kanji_scalars": sum(len(k) == 1 and qa.kanji(k[0]) for k in mp),
            "MJ_variations": sum(len(k) == 2 for k in mp),
            "MJ_by_input": by_input(mp),
            "MJ_main_by_primary_input": {
                "covered": registered,
                "missing": missing,
                "total": all_registered,
            },
            "MJ_visible": visible,
            "MJ_noto": visible,
            "MJ_reassembled": sum(
                sources.reassembled(r["method"], r["source"])
                for r in rows
                if r["face"] == "MJ"
            ),
            "MJ_individual_drawings": sum(
                count[tag] for tag in ("name", "manual", "detail")
            ),
            "MJ_three_parts": count["parts-triple-006"],
            "MJ_four_parts": count["parts-quad-006"],
            "MJ_five_parts": count["parts-five-006"],
            "MJ_six_parts": count["parts-six-006"],
            "MJ_kage": count["kage"],
            "MJ_methods": dict(sorted(count.items())),
            "GJ": len(ids),
            "administrative": {
                "mj_main": len(selected),
                "mj_kana": len(kana),
                "gj": len(ids),
                "covered": len(selected) + len(kana) + len(ids),
                "total": len(main) + len(kana) + len(gj),
            },
            "mj_policy_00602": policies,
        }


def slots(font):
    for index, face in enumerate(FACES):
        with TTFont(font, fontNumber=index, lazy=True) as f:
            for key, glyph in mapping(f).items():
                yield (face, key), f.getGlyphID(glyph)


def study_comparison(study, font, public):
    """Measure replacements in the stable MJ GID slots of the verified 004."""
    old = study / screen.STUDY
    check(
        sha(old) == screen.STUDY_SHA
        and sha(study / "DATA/Serif.tsv") == screen.LEDGER_SHA,
        "Wrong 004 study",
    )
    main, kana, gj, _ = public
    before_rows = list(records(old))
    before = {int(r["gid"]): r["method"] for r in before_rows if r["face"] == "MJ"}
    check(
        {
            r["source"]
            for r in before_rows
            if r["face"] == "GJ" and r["method"] == "gj-original"
        }
        == gj,
        "Wrong 004 GJ repertoire",
    )
    after = {int(r["gid"]): r for r in records(font) if r["face"] == "MJ"}
    with (
        TTFont(old, fontNumber=0, lazy=True) as a,
        TTFont(font, fontNumber=0, lazy=True) as b,
    ):
        x, y = mapping(a), mapping(b)
        check(
            x.keys() <= y.keys()
            and all(a.getGlyphID(g) == b.getGlyphID(y[k]) for k, g in x.items()),
            "004 glyph ordering changed",
        )
        registered = {a.getGlyphID(x[k]) for k, _ in main.values()}
        registered.update(a.getGlyphID(x[k]) for k in kana.values())
        check(len(registered) == len(main) + len(kana), "Wrong 004 MJ registry")
    check(before.keys() <= after.keys(), "004 output slot mismatch")
    visible = {i for i, r in after.items() if i in before and r["method"] not in EMPTY}
    inherited = {i for i in visible if before[i] == "base"}
    fallback = {i for i in visible if after[i]["method"] == "kage"}
    check(len(inherited) == 36593 and fallback <= inherited, "Wrong KAGE ancestry")
    changed = inherited - fallback
    # The font also carries non-administrative punctuation, Latin, etc.
    # Their source changes count only in the whole-font comparison.
    administrative = inherited & registered
    check(
        len(administrative) == 34928 and fallback <= administrative,
        "Wrong 004 administrative ancestry",
    )
    methods = Counter(after[i]["method"] for i in changed)
    chinese = sum(bool(regions(after[i]) & {"SC", "TC", "HK"}) for i in changed)
    return before, {
        "sha256": screen.STUDY_SHA,
        "KAGE_visible": len(inherited),
        "KAGE_remaining": len(fallback),
        "KAGE_replaced": len(changed),
        "administrative": {
            "covered_without_KAGE": len(registered) + len(gj) - len(administrative),
            "KAGE_visible": len(administrative),
            "KAGE_replaced": len(changed & administrative),
            "KAGE_remaining": len(fallback),
        },
        "non_administrative_KAGE_replaced": len(changed - registered),
        "replaced_with_sc_tc_hk": chinese,
        "by_method": dict(sorted(methods.items())),
    }


def inventory(font, public, path, before=None):
    """One record per administrative ID, with one primary input and actual file GIDs."""
    main, kana, gj, _ = public
    full = dict(slots(font))
    ledger = {(r["face"], int(r["gid"])): r for r in records(font)}
    primary_keys = {name: k for name, (k, _) in main.items()} | kana
    for (face, key), gid in full.items():
        if face == "GJ" and (row := ledger[face, gid])["source"] in gj:
            primary_keys[row["source"]] = key
    check(len(primary_keys) == 68549, "Incomplete inventory")
    table = []
    for name, key in sorted(primary_keys.items()):
        face = name[:2]
        gid = full[face, key]
        row = ledger[face, gid]
        fields = [
            name,
            sequence(key),
            gid,
            row["method"],
            row["source"],
            ",".join(sorted(regions(row))),
        ]
        if before is not None:
            fields.append(before[gid] if face == "MJ" else "gj-original")
        # Keep alternative Unicode sequences and private-use mappings attached
        # to this one ID. They must never increase the administrative count.
        aliases = row["keys"].split(" | ")
        aliases.remove(sequence(key))
        fields.append(" | ".join(aliases))
        table.append(fields)
    check(len({(r[0][:2], r[2]) for r in table}) == 68549, "Duplicate registry slot")
    with path.open("w", newline="", encoding="utf8") as fp:
        writer = csv.writer(fp, delimiter="\t", lineterminator="\n")
        writer.writerow(
            [
                "id",
                "sequence",
                "gid",
                "method",
                "source",
                "regional_sources",
            ]
            + (["method_004"] if before is not None else [])
            + ["other_inputs"]
        )
        writer.writerows(table)


def assess(font, ivd, reference_dir, rc=None, inventory_path=None, study=None):
    public = publications(reference_dir, ivd)
    stats = tally(font, public)
    check(
        stats["administrative"]["covered"] == stats["administrative"]["total"] == 68549,
        "Unexpected administrative coverage",
    )
    check(
        stats["MJ_by_input"]["bmp_scalar"] == 29088, "Incomplete BMP scalar repertoire"
    )
    output = {
        "version": VERSION,
        "public_sources": PUBLIC,
        "OFL": stats,
        "cjk_sources": regional_counts(font),
    }
    if rc is not None:
        check(sha(rc) == RC_SHA, "Expected Bunsen Mincho 1.0.0-rc.1")
        output["rc_mapping"] = compare(rc, font, "Serif", append_only=True)[0]
    before = None
    if study is not None:
        before, output["study_004"] = study_comparison(study, font, public)
        base = output["study_004"]["administrative"]
        check(
            base["covered_without_KAGE"] + base["KAGE_replaced"]
            == stats["administrative"]["covered"],
            "Administrative replacement count mismatch",
        )
        check(
            output["study_004"]["KAGE_remaining"] == stats["MJ_kage"],
            "KAGE audit mismatch",
        )
    if inventory_path is not None:
        inventory(font, public, inventory_path, before)
        output["inventory_sha256"] = sha(inventory_path)
    return output


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "dist", type=Path, help="parent of the unzipped collection directory"
    )
    ap.add_argument("font_cache", type=Path)
    ap.add_argument("lists", type=Path, help="fetch_sources.py output directory")
    ap.add_argument(
        "--rc", type=Path, help="optional 1.0.0-rc.1 OTC with its GJ ledger"
    )
    ap.add_argument(
        "--study",
        type=Path,
        help="optional verified 004 directory, for attribution changes",
    )
    ap.add_argument("--output", type=Path)
    ap.add_argument(
        "--inventory", type=Path, help="optional per-ID TSV for the review page"
    )
    ap.add_argument(
        "--donors",
        type=Path,
        help="compare selected CFF contours with Noto JP in the same release",
    )
    args = ap.parse_args()
    font = args.dist / build.PACKAGE / build.FONT
    summary = assess(
        font,
        args.font_cache / "IVD_Sequences.txt",
        args.lists,
        args.rc,
        args.inventory,
        args.study,
    )
    if args.donors:
        report = donor_report.write(font, args.font_cache, args.donors)
        check(
            report["sc_tc_hk_drawings"] == summary["cjk_sources"]["any_sc_tc_hk"],
            "Regional manifest and ledger disagree",
        )
        summary["regional_contours"] = report
    payload = json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.write_text(payload, encoding="utf8")
    else:
        print(payload, end="")


if __name__ == "__main__":
    main()
