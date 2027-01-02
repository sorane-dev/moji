"""Build selected MJ ideographs through the release recipes without a full OTC.

The generated face is temporary. Never assign a temporary GID to another font.
A previous drawing index is a hint only. Each recipe must still yield the exact
key in the current manifest. A moved recipe forces a fresh lookup.
"""

from __future__ import annotations

import csv
import hashlib
import struct
from dataclasses import dataclass

from bunsen_gothic.proof_metrics import verify_geometry
from noto_parts import check

from ... import geometry
from ...repertoire import sequence
from ...static import EM, ORIGIN
from .. import finishing, regional, sources

CUSTOM = {"detail", "name"}


def read_index(path):
    result = {}
    if path:
        with path.open(encoding="utf8", newline="") as stream:
            for row in csv.DictReader(stream, delimiter="\t"):
                key = row["region"], sources.parse(row["source"])
                check(
                    key not in result and key[0] in CUSTOM and row["module"],
                    f"Invalid drawing index entry {key}",
                )
                result[key] = row["module"]
    return result


def requested(rows, wanted):
    return {
        (row["region"], key)
        for dest, key, row in rows
        if row["region"] in CUSTOM and not wanted.isdisjoint(dest)
    }


def resolve(noto, catalog, rows, wanted, modules, previous):
    """Run entire requested generators, even for changes outside the focus."""
    targets = requested(rows, wanted)
    lookup = {}
    only = None
    if targets <= previous.keys():
        only = modules | {previous[key] for key in targets}
    forms = regional.collect(regional.drawings(noto, catalog, only), lookup)
    if only is not None and not targets <= forms.keys():
        lookup.clear()
        forms = regional.collect(regional.drawings(noto, catalog), lookup)
        only = None
    unknown = modules - set(lookup.values())
    check(not unknown, f"No active drawings for modules {sorted(unknown)}")
    extra = {key for key, module in lookup.items() if module in modules}
    # An old index must not silently narrow a module-only proof after
    # recipes move or disappear. Prove moved keys explicitly by MJ number.
    old = {key for key, owner in previous.items() if owner in modules}
    missing = old - extra
    check(
        not missing,
        f"Drawing left the requested module: {sorted(missing)[:3]}. Select the affected figures explicitly.",
    )
    keys = extra | targets
    missing = keys - forms.keys()
    check(not missing, f"Missing drawings {sorted(missing)[:3]}")
    selected = []
    for dest, key, row in rows:
        if (row["region"], key) in extra:
            wanted.update(dest)
        if not wanted.isdisjoint(dest):
            selected.append((dest, key, row))
    unassigned = extra - {(r["region"], k) for _, k, r in selected}
    check(not unassigned, f"Drawing without an assignment: {sorted(unassigned)[:3]}")
    return selected, {key: forms[key] for key in keys}, lookup, only is None


def normalize(plan):
    """Match geometry.normalize for simple full-em ideographs only."""
    repairs = 0
    for name, glyph in plan.glyphs.items():
        check(glyph.numberOfContours > 0, f"Blank or composite draft {name}")
        try:
            verify_geometry(glyph)
        except ValueError as exc:
            glyph, _ = geometry.repair(glyph, "winding" in str(exc))
            repairs += 1
            plan.glyphs[name] = glyph
            plan.horizontal[name] = (EM, glyph.xMin)
            plan.vertical[name] = (EM, ORIGIN - glyph.yMax)
    return repairs


def payload(glyph, horizontal, vertical):
    return glyph.compile(None), horizontal, vertical


def signature(slot):
    data, h, v = slot
    return hashlib.sha256(struct.pack(">HhHh", *h, *v) + data).hexdigest()


@dataclass
class Draft:
    plan: sources.Plan
    face: object
    gids: dict
    complete_index: bool
    adjustments: dict

    def slot(self, key):
        p = self.plan
        name = p.keys[key]
        return payload(p.glyphs[name], p.horizontal[name], p.vertical[name])

    def origin(self, key):
        p = self.plan
        name = p.keys[key]
        route, label = p.origins[name]
        if name in p.shifts:
            dx, dy = p.shifts[name]
            label += f" / shift({dx},{dy})"
        return route, label


def prepare(folder, keys, modules, index=None):
    """Use the pinned donor faces. Skip unrelated glyphs and layout tables."""
    check(keys or modules, "Choose an MJ figure, component or drawing module")
    plan = sources.Plan()
    wanted = set(keys)
    with (
        sources.inputs(folder) as (noto, _),
        regional.catalog(noto, folder / sources.CJK) as catalog,
    ):
        rows = list(sources.regional_rows())
        direct, forms, plan.drawings, complete = resolve(
            noto, catalog, rows, wanted, set(modules), read_index(index)
        )
        sources.ideographs(plan, noto, wanted=wanted)
        sources.regional_glyphs(plan, catalog, forms, direct, wanted=wanted)
        omitted = wanted - plan.keys.keys()
        check(
            not omitted,
            "No MJ ideograph recipe for "
            + ", ".join(sequence(code) for code in sorted(omitted)[:5]),
        )
        repairs = normalize(plan)
        adjustments = finishing.finish(plan, noto, partial=True)
        adjustments["repairs"] = repairs
    for glyph in plan.glyphs.values():
        verify_geometry(glyph)
    face = geometry.tiny_face(plan.glyphs.values())
    gids = {name: i for i, name in enumerate(plan.glyphs, start=1)}
    return Draft(
        plan, face, {k: gids[n] for k, n in plan.keys.items()}, complete, adjustments
    )
