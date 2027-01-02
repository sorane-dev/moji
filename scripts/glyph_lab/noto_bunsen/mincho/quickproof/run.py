"""Compare complete builds, or reproduce just a selection at 400 from source."""

from __future__ import annotations

import csv
from collections import Counter
from contextlib import ExitStack
from dataclasses import asdict, dataclass

import freetype as ft
import numpy as np
from bunsen_gothic.gothic_quality import render
from fontTools.ttLib import TTFont
from noto_parts import check, sha

from ... import figure_checks as checks
from ... import plates, supplements
from ...repertoire import mapping, sequence
from ...static import EM, ORIGIN
from .. import regional
from ..inspection import changes
from . import draft, scope


@dataclass
class Face:
    font: TTFont
    face: ft.Face
    slots: list


def collection(stack, path, entries, members, before=None):
    result = {}
    for index, member in enumerate(("MJ", "GJ")):
        if member not in members:
            continue
        font = stack.enter_context(TTFont(path, fontNumber=index, lazy=True))
        check(
            font["head"].unitsPerEm == EM and font["vhea"].ascent == EM // 2,
            "Expected Bunsen Mincho OFL Regular",
        )
        codes = changes.stable(before[member].font, font) if before else mapping(font)
        by_name = font.getReverseGlyphMap()
        for entry in entries.values():
            if entry.member == member:
                key = entry.item.codes
                check(
                    key in codes and by_name[codes[key]] == entry.gid,
                    "Reassigned figure " + entry.item.figure,
                )
        result[member] = Face(
            font, ft.Face(str(path), index=index), list(changes.slots(font))
        )
    return result


def full_diff(before, after, entries):
    by_slot = {(entry.member, entry.gid): k for k, entry in entries.items()}
    edits, other = {}, []
    compared = 0
    for member, current in after.items():
        old = before[member]
        count, altered = changes.compare(old.slots, current.slots)
        compared += count["compared"]
        for gid, fields in altered:
            label = by_slot.get((member, gid))
            if label:
                edits[label] = fields
            else:
                other.append((member, gid, fields))
        other.extend(
            (member, i, "added") for i in range(len(old.slots), len(current.slots))
        )
    return edits, other, compared


def proposal_diff(before, proposal, entries):
    edits = {}
    built = set()
    for label, entry in entries.items():
        key = entry.item.codes
        if entry.member != "MJ" or key not in proposal.gids:
            continue
        previous = before["MJ"].slots[entry.gid]
        _, delta = changes.compare([previous], [proposal.slot(key)])
        if delta:
            edits[label] = delta[0][1]
        built.add(label)
    check(
        len(built) == len(proposal.plan.glyphs),
        "Each rebuilt ideograph must map to exactly one MJ number",
    )
    return edits, built


def impression(face, gid, size=160):
    return render(
        face,
        gid,
        size,
        pad=round(size / 40),
        baseline=round(size * ORIGIN / EM) + round(size / 40),
    )


def verify(proposal, entries, built, actual):
    """A proof has no public cmap. Verify each independent figure in the OTC."""
    for label in sorted(built):
        entry = entries[label]
        key = entry.item.codes
        face = actual[entry.member]
        a = proposal.slot(key)
        b = face.slots[entry.gid]
        check(a == b, f"{label} draft differs from OTC: {changes.compare([a], [b])[1]}")
        check(
            np.array_equal(
                impression(proposal.face, proposal.gids[key]),
                impression(face.face, entry.gid),
            ),
            "Rendering mismatch " + label,
        )


class References:
    def __init__(self, ipa, admin=None):
        self.mj = checks.Sample(ipa, 0, 400)
        check(self.mj.digest == plates.IPA, "Expected IPAmj 006.01")
        self.gj = None
        if admin:
            check(
                sha(admin) == supplements.DIGESTS[supplements.ADMIN],
                "Unexpected GJ reference",
            )
            self.gj = ft.Face(str(admin))
            with TTFont(admin, lazy=True) as font:
                cmap = font.getBestCmap()
                self.ids = {
                    label.upper(): font.getGlyphID(cmap[cp])
                    for cp, label in plates.identities(font).items()
                }

    def target(self, entry):
        if entry.member == "MJ":
            gid, route = checks.resolve(entry.item, self.mj.names, self.mj.lookup)
            check(route == "post", "No unambiguous IPAmj figure " + entry.item.figure)
            return self.mj.face, gid
        check(self.gj is not None, "Supply --admin for proofing GJ figures")
        return self.gj, self.ids[entry.item.figure]


@dataclass(frozen=True)
class Row:
    figure: str
    sequence: str
    ofl_gid: int
    ref_gid: int
    component: str
    expected: str
    probe: str
    mode: str
    group: str
    tables: str
    priority: str
    reference: str
    old: str
    new: str
    ref_value: str
    old_value: str
    new_value: str
    before_signature: str
    after_signature: str
    method: str
    source: str


def observe(item, image):
    if not image.any():
        return "blank", ""
    value, result = checks.measure(item, image)
    return result, value


def specimens(entries, requested, edits, before, after, proposal, built, references):
    subjects = requested | edits.keys() | built
    groups = scope.variants(entries, set(edits))
    related = {
        label: sequence(entries[label].item.codes[:1])
        for group in groups
        for label in group
    }
    for label in sorted(subjects | related.keys()):
        entry = entries[label]
        item, gid = entry.item, entry.gid
        key = item.codes
        old = before[entry.member]
        ref = references.target(entry)
        earlier = old.face, gid
        route = source = ""
        if proposal and label in built:
            later = proposal.face, proposal.gids[key]
            slot = proposal.slot(key)
            route, source = proposal.origin(key)
            mode = "draft"
        elif proposal:
            # Only for an unbuilt variant beside a rebuilt relative. Never count
            # a carry-over as a measured result for this iteration.
            later, slot, mode = earlier, old.slots[gid], "control"
        else:
            current = after[entry.member]
            later, slot, mode = (current.face, gid), current.slots[gid], "otc"
        a, va = observe(item, impression(*ref))
        b, vb = observe(item, impression(*earlier))
        c, vc = (
            ("control", "") if mode == "control" else observe(item, impression(*later))
        )
        queue = scope.priority(
            b,
            c,
            a,
            changed=label in edits,
            outside=bool(requested) and label not in requested,
            sibling=label in related,
            control=mode == "control",
        )
        row = Row(
            label,
            sequence(item.codes),
            gid,
            ref[1],
            item.component,
            item.expected,
            item.probe,
            mode,
            related.get(label, ""),
            edits.get(label, ""),
            queue,
            a,
            b,
            c,
            va,
            vb,
            vc,
            draft.signature(old.slots[gid]),
            "" if mode == "control" else draft.signature(slot),
            route,
            source,
        )
        yield row, (ref, earlier, later)


def table(path, records, fields):
    with path.open("w", encoding="utf8", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(fields)
        w.writerows(records)


def process(args, out, report, render_sheet):
    forms = checks.forms()
    entries = scope.registry(args.registry, forms)
    requested = scope.select(entries, args.figure, args.component)
    cv = {"MJ"} if args.inputs and not args.verify else {"MJ", "GJ"}
    with ExitStack() as stack:
        old = collection(stack, args.before, entries, cv)
        actual = args.after or args.verify
        current = collection(stack, actual, entries, cv, old) if actual else None
        built, proposal = set(), None
        other = []
        if args.inputs:
            check(
                all(entries[k].member == "MJ" for k in requested),
                "Drafts cover MJ ideographs only",
            )
            keys = [entries[k].item.codes for k in requested]
            proposal = draft.prepare(args.inputs, keys, args.module, args.index)
            if proposal.complete_index:
                regional.write_index(out / "drawings.tsv", proposal.plan.drawings)
            edits, built = proposal_diff(old, proposal, entries)
            compared = len(built)
            report["adjustments"] = proposal.adjustments
            if current:
                verify(proposal, entries, built, current)
                all_edits, other, count = full_diff(old, current, entries)
                check(
                    edits == {k: v for k, v in all_edits.items() if k in built},
                    "Different edits in draft and compiled fonts",
                )
                report["verified"] = len(built)
                report["otc_compared"] = count
                report["not_rebuilt"] = sorted(all_edits.keys() - built)
        else:
            edits, other, compared = full_diff(old, current, entries)
        report.update(
            requested=len(requested),
            rebuilt=len(built),
            compared=compared,
            changed=len(edits),
            unmapped=len(other),
        )
        table(out / "other.tsv", other, ["face", "gid", "tables"])
        references = References(args.ipa, args.admin)
        samples = list(
            specimens(
                entries, requested, edits, old, current, proposal, built, references
            )
        )
        rows = [row for row, _ in samples]
        report["queues"] = dict(Counter(row.priority for row in rows))
        report["before_changed"] = dict(Counter(row.old for row in rows if row.tables))
        report["after_changed"] = dict(Counter(row.new for row in rows if row.tables))
        report["after"] = dict(
            Counter(row.new for row in rows if row.mode != "control")
        )
        report["variants"] = len({row.group for row in rows if row.group})
        report["variant_figures"] = sum(bool(row.group) for row in rows)
        table(
            out / "proof.tsv",
            (asdict(row).values() for row in rows),
            Row.__annotations__,
        )
        render_sheet(out, report, samples, args.show_all)
