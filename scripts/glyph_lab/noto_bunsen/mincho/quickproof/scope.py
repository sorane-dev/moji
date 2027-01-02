"""Map each proof to a stable public figure before comparing any outlines."""

from __future__ import annotations

import csv
import hashlib
import re
from collections import defaultdict
from dataclasses import dataclass

from noto_parts import check

from ... import figure_checks as checks
from ... import plates
from ...repertoire import sequence
from ..inspection.catalog import askey

# Sorted public ID, primary input and OFL core slot in coverage.inventory.
# Method and provenance may change. Never accept a registry from a different
# slot layout, or reassign a public ID to a different selector by accident.
REGISTRY = "df3324a341bfc71324418a385620be2fbe4c46d6461e1776042ade244231b201"


@dataclass(frozen=True)
class Entry:
    item: checks.Form
    gid: int

    @property
    def member(self):
        return self.item.figure[:2]


def registry(path, forms):
    entries = {}
    lines = []
    for row in plates.tsv(path):
        label = row["id"]
        code = askey(row["sequence"])
        item = forms.get(label) or checks.Form(label, code, "", "")
        check(
            label not in entries and item.codes == code,
            "Inconsistent registry " + label,
        )
        gid = int(row["gid"])
        entries[label] = Entry(item, gid)
        lines.append(f"{label}\t{sequence(code)}\t{gid}\n")
    check(forms.keys() <= entries.keys(), "Checklist refers to an unknown figure")
    identity = hashlib.sha256("".join(sorted(lines)).encode()).hexdigest()
    check(identity == REGISTRY, "Expected the Regular MJ/GJ character registry")
    return entries


def figure_list(path):
    """Use just the figure column of a parts scan or exported review TSV.

    A previous GID or mark is never a selection or an approval. The new
    registry will independently resolve the public ID and its input.
    """
    result = set()
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.DictReader(stream, delimiter="\t")
        columns = [s for s in rows.fieldnames or [] if s in {"figure", "番号"}]
        check(len(columns) == 1, "Expected one figure or 番号 column")
        for row in rows:
            figure = row.get(columns[0]) or ""
            check(
                re.fullmatch(r"(MJ|GJ)[0-9]{6}", figure) and None not in row,
                f"Invalid figure at row {rows.line_num} of {path}",
            )
            result.add(figure)
    check(result, "Empty proof selection")
    return sorted(result)


def select(entries, figures, components):
    selected = set(figures)
    unknown = selected - entries.keys()
    check(not unknown, f"Unknown figures {sorted(unknown)}")
    for component in set(components):
        group = {
            label
            for label, entry in entries.items()
            if component and component in entry.item.component.split("・")
        }
        check(group, f"No checklist entries for component {component!r}")
        selected.update(group)
    return selected


def variants(entries, changed):
    """Use the base only to put siblings together. Keep a row for every IVS."""
    groups = defaultdict(list)
    for label, entry in entries.items():
        groups[entry.member, entry.item.codes[0]].append(label)
    return [
        sorted(group)
        for group in groups.values()
        if len(group) > 1 and not changed.isdisjoint(group)
    ]


def priority(old, new, reference, *, changed, outside, sibling, control):
    """These are review queues, never automated accept/reject decisions."""
    if control:
        return "control"
    if outside and changed:
        return "spill"
    if new in {
        "missing",
        "conflict",
        "blank",
        "check",
        "uncertain",
    } or reference not in {"match", "visual"}:
        return "inspect"
    if changed and old == "match" and new == "match":
        return "other"
    if new == "visual":
        return "manual"
    if sibling:
        return "variant"
    return "repeat" if changed else "steady"
