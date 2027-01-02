"""Whole-character controls on GJ proofs. A nearest match is not a verdict."""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict

from noto_parts import check

from ..mincho.quickproof.run import impression
from . import orientation, profiles

# Distances refer to independent whole-template readings. Do not treat
# similarity between two private-use figures as authority for unification.
RATIO = 800
LOW = 22_000


def bind(label, entry, order, recipe):
    return hashlib.sha256(
        json.dumps(
            [label, entry["sequence"], order, recipe],
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode()
    ).hexdigest()


def spaced(gap):
    return 6 <= gap <= 27


def classify(row, nearest):
    reasons = list(row["warnings"])
    best, other = nearest[:2]
    if best.char != row["id"]:
        reasons.append("confusion")
    elif best.score * 1000 >= RATIO * other.score:
        reasons.append("margin")
    if max(row["scores"]) > LOW:
        reasons.append("side")
    if not spaced(row["gap"]):
        reasons.append("spacing")
    row["nearest"] = best.char
    row["distance"] = best.score
    row["other"] = other.char
    row["alternative"] = other.score
    row["warnings"] = reasons
    if best.char == row["id"]:
        check(best.score == row["whole"], "Whole-glyph score mismatch")


def audit(entries, ref, rows, render):
    bank = orientation.Index.create(
        [(k, e["gid"]) for k, e in entries.items()], lambda gid: impression(ref, gid)
    )
    drawn = [r for r in rows if r["state"] == "drawn"]
    seen = defaultdict(list)
    tiles = []
    for row in drawn:
        image = render(row["id"])
        tiles.append(profiles.crop(image))
        seen[(image >= 112).tobytes()].append(row)
    for row, hits in zip(drawn, bank.search(tiles, limit=2), strict=True):
        classify(row, hits)
    for group in seen.values():
        if len(group) > 1:
            for row in group:
                row["warnings"].append("duplicate")
    for row in drawn:
        row["state"] = "flag" if row["warnings"] else "candidate"
