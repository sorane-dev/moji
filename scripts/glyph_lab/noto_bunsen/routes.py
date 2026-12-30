"""Approved subset of the four-way alias matches from noto_ivs.py.

An input sequence and its source are always within the same Unicode base.
Approval is style-specific. The layout engine only sees the destination keys.
"""

from __future__ import annotations

import csv
from pathlib import Path

from noto_parts import check, sha, unicode_map

from .repertoire import decode

TABLE_SHA = "e0cb8310b2bbc4d4538821be399a9e03f044ecd18963f495bb1e6bb3afc1b516"


def select(style, noto, target, registered):
    path = Path(__file__).with_name("aliases.tsv")
    check(sha(path) == TABLE_SHA, "Unexpected list of approved variants")
    variants = unicode_map(noto)
    choices = {}
    with path.open(encoding="utf8", newline="") as fp:
        for row in csv.DictReader(fp, delimiter="\t"):
            cid = row[style]
            if cid == "-":
                continue
            cp = decode(row["base"])
            key = cp, decode(row["mj_vs"])
            alt = cp, decode(row["aj_vs"])
            check(
                registered[key] == row["MJ"]
                and variants[alt] == cid
                and key not in choices,
                "Invalid IVS mapping",
            )
            choices[key] = cid
    approved = {target[k]: cid for k, cid in choices.items()}
    check(len(approved) == len(set(choices.values())) == len(choices), "Not one-to-one")
    cmap = noto.getBestCmap()
    for cp, _ in choices:
        check(approved.get(target[cp,]) == cmap[cp], f"Conflicting default U+{cp:04X}")
    return choices
