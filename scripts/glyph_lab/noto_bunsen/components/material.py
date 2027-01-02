"""Bind a named plan to MJ inputs. Exclude those inputs in every source face."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass

from fontTools.ttLib import TTFont
from noto_parts import HASHES, check, sha

from .. import plates
from ..mincho import regional
from ..mincho.inspection.catalog import askey
from ..mincho.quickproof import scope
from ..repertoire import mapping
from . import deconstructor as dc
from . import forms, library, records
from .named import Named, ideograph


def select(path, registry, selection=None):
    plans = records.trees(path, model=Named)
    if selection:
        pick = scope.figure_list(selection)
        check(
            set(pick) <= plans.keys(), "No accepted reading for some selected figures"
        )
        plans = {k: plans[k] for k in pick}
    check(plans, "No named targets")
    check(
        len(set(plans.values())) == len(plans),
        "Different figures require distinct instructions",
    )
    for k, goal in plans.items():
        check(
            goal.right not in forms.FORMS or goal.top,
            "Missing distinguishing form for " + k,
        )
    known = scope.registry(registry, {})
    check(
        all(
            k in known and k.startswith("MJ") and not k.startswith("MJ09")
            for k in plans
        ),
        "Unknown primary MJ figure",
    )
    entries = {}
    used = set()
    for row in plates.tsv(registry):
        k = row["id"]
        if k not in plans:
            continue
        inputs = [
            askey(r) for r in [row["sequence"]] + row["other_inputs"].split(" | ") if r
        ]
        check(
            all(1 <= len(r) <= 2 for r in inputs)
            and len(set(inputs)) == len(inputs)
            and used.isdisjoint(inputs),
            "Repeated target input",
        )
        used.update(inputs)
        entries[k] = {
            "sequence": row["sequence"],
            "gid": known[k].gid,
            "inputs": inputs,
        }
    return {k: plans[k] for k in sorted(plans)}, entries


def inventory(path, entries):
    """CIDs share a drawing in the pinned collection. Drop every alias of a target."""
    check(sha(path) == HASHES["Serif"], "Need the pinned Noto Serif CJK Regular TTC")
    bases = {seq[0] for entry in entries.values() for seq in entry["inputs"]}
    names = {}
    excluded = set()
    for member, tag in enumerate(regional.REGIONS):
        with TTFont(path, fontNumber=member, lazy=True) as font:
            ids = font.getReverseGlyphMap()
            for seq, name in sorted(mapping(font).items()):
                gid = ids[name]
                if seq[0] in bases:
                    excluded.add(gid)
                char = chr(seq[0])
                if len(seq) == 1 and ideograph(char):
                    names.setdefault(gid, (char, tag, name))
    return {k: names[k] for k in sorted(names.keys() - excluded)}, sorted(excluded)


@dataclass(frozen=True)
class Donor:
    side: str
    part: str
    form: str
    gid: int
    source: tuple[str, str, str]
    slots: tuple[int, ...]
    digest: str
    distance: int = 0
    ratio: int = 0

    def record(self):
        return asdict(self)

    @classmethod
    def parse(cls, r):
        return cls(**(r | {"source": tuple(r["source"]), "slots": tuple(r["slots"])}))

    def paths(self, font, names):
        check(names.get(self.gid) == self.source, "Excluded or unresolved donor")
        check(self.side in ("left", "right"), "Unknown donor side")
        paths = list(dc.contours(library.outline(font, self.gid, "noto")))
        check(
            self.slots
            and tuple(sorted(set(self.slots))) == self.slots
            and 0 <= self.slots[0]
            and self.slots[-1] < len(paths)
            and len(self.slots) < len(paths),
            "Invalid contour subset",
        )
        keep = [paths[j] for j in self.slots]
        check(dc.digest(keep) == self.digest, "Wrong source contours")
        return keep


def load(args):
    folder = args.bank
    meta = records.report(folder, "harvest")
    check(meta["registry"] == sha(args.registry), "Use the same registry as harvest")
    plans, entries = select(folder / "targets.jsonl", args.registry)
    names, excluded = inventory(args.font, entries)
    check(excluded == meta["excluded"], "Changed source exclusions")
    with (folder / "parts.jsonl").open(encoding="utf8") as stream:
        donors = [Donor.parse(r) for r in map(json.loads, stream)]
    check(
        len(plans) == meta["targets"]
        and len(donors) == meta["donors"]
        and len(set(donors)) == len(donors),
        "Incomplete component selection",
    )
    with TTFont(args.font, fontNumber=0, lazy=True) as font:
        pieces = {d: d.paths(font, names) for d in donors}
    return plans, entries, pieces
