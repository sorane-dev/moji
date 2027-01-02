"""Identity and provenance boundary for GJ proofs and local review sheets."""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

from fontTools.ttLib import TTFont
from noto_parts import HASHES, check, sha

from .. import supplements
from ..mincho import regional
from . import font, gj_eval, gj_marks, gj_patch, records

FIELDS = ("figure", "sequence", "signature", "decision", "memo")
DECISIONS = ("採用", "要修正", "原字維持", "保留")


def signature(row, glyph):
    """A changed input, part, instruction or resulting outline requires a new vote."""
    obj = [
        "gj-refine/1",
        HASHES["Serif"],
        supplements.DIGESTS[supplements.ADMIN],
        row["id"],
        row["seq"],
        row["axis"],
        row["recipe"],
        row.get("post"),
        hashlib.sha256(glyph.compile(None)).hexdigest(),
    ]
    if "patch" in row:
        obj.append(row["patch"])
    return hashlib.sha256(
        json.dumps(
            obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")
        ).encode()
    ).hexdigest()


def catalog(noto, path):
    check(sha(path) == HASHES["Serif"], "Expected Noto Serif CJK Regular 2.003 TTC")
    return {regional.CURRENT: (regional.mappings(noto, path), noto.getGlyphSet())}


def read(folder, entries, stage="gj-refine"):
    meta = records.report(folder, stage)
    check(
        meta["font"] == HASHES["Serif"]
        and meta["reference"] == supplements.DIGESTS[supplements.ADMIN]
        and {"figures.jsonl", font.PROOF} <= meta["files"].keys(),
        "Missing or wrong proof source",
    )
    with (folder / "figures.jsonl").open(encoding="utf8") as f:
        rows = [json.loads(line) for line in f]
    found = {}
    with TTFont(folder / font.PROOF, lazy=True) as face:
        labels = face.getGlyphOrder()
        paths = face.getBestCmap()
        order = [".notdef"]
        for r in rows:
            label = r["id"]
            e = entries.get(label)
            check(
                label not in found
                and e
                and e["gid"] == r["gid"]
                and e["sequence"] == r["seq"],
                "Invalid GJ identity " + label,
            )
            found[label] = r
            if "recipe" not in r:
                check(
                    "proof_gid" not in r and r["state"] not in ("candidate", "flag"),
                    "Missing recipe " + label,
                )
                continue
            check(
                e["sample"] == "other"
                and r["state"] == ("flag" if r["warnings"] else "candidate")
                and r["proof_gid"] == len(order)
                and labels[len(order)] == paths[e["inputs"][0][0]] == label,
                "Mismatched proof " + label,
            )
            order.append(label)
            expected = (
                gj_eval.bind(label, e, r["axis"], r["recipe"])
                if stage == "gj-compose"
                else signature(r, face["glyf"][label])
            )
            check(r["signature"] == expected, "Stale GJ signature " + label)
        check(
            order == labels
            and len(paths) == meta["drawn"] == len(order) - 1
            and len(found) == meta["total"]
            and list(found) == sorted(found),
            "Incomplete or unsorted GJ proof",
        )
    return found


def replay(r, entry, source, tip, stored):
    """Recreate one reviewed glyph without using the reference contours."""
    label = r["id"]
    glyph, gap = gj_patch.draw(r, entry, source)
    if r.get("post"):
        glyph = gj_marks.splice(glyph, r["post"], tip)
    check(
        gap == r["gap"]
        and signature(r, glyph) == r["signature"]
        and glyph.compile(None) == stored["glyf"][label].compile(None),
        "Changed GJ replay " + label,
    )
    return glyph


def decisions(path, rows):
    if not path:
        return {}
    result = {}
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, delimiter="\t")
        check(reader.fieldnames == list(FIELDS), "Expected GJ decision TSV")
        for d in reader:
            k = d["figure"]
            r = rows.get(k)
            check(
                r
                and k not in result
                and "recipe" in r
                and None not in d
                and d["memo"] is not None
                and (d["sequence"], d["signature"]) == (r["seq"], r["signature"]),
                f"Duplicate, missing or stale decision at row {reader.line_num}: {k}",
            )
            check(
                d["decision"] in DECISIONS
                and (
                    d["decision"] != "採用"
                    or (
                        r["state"] == "candidate"
                        and not r["warnings"]
                        and r["nearest"] == k
                    )
                ),
                f"Cannot approve this GJ proof: {k}",
            )
            result[k] = d
    return result
