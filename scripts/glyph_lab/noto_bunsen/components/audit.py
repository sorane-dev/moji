"""Compare readings at identical, registered figure numbers."""

from collections import Counter
from dataclasses import dataclass

from noto_parts import check, sha

from .. import plates
from . import records


@dataclass
class Sample:
    forms: dict
    observations: dict
    meta: dict

    @classmethod
    def load(cls, path):
        meta = records.report(path, "recognize")
        check(meta["registry"], "Local glyph IDs cannot be compared across fonts")
        forms = records.trees(path / "structures.jsonl")
        data = {r["figure"]: r for r in plates.tsv(path / "observations.tsv")}
        check(
            len(data) == meta["examined"]
            and {k for k, r in data.items() if r["status"] == "read"} == forms.keys(),
            "Inconsistent observations",
        )
        return cls(forms, data, meta)


def status(a, b):
    if a is None and b is None:
        return "unclassified"
    if a is None or b is None:
        return "unresolved"
    if a.left != b.left:
        return "part"
    return "head" if a.head != b.head else "match"


def compare(args):
    target = Sample.load(args.reference)
    other = Sample.load(args.specimen)
    check(
        target.observations.keys() == other.observations.keys(),
        "Compare the same set of figure numbers",
    )
    header = [
        "figure",
        "sequence",
        "status",
        "expected",
        "observed",
        "reference_gid",
        "specimen_gid",
        "reference_status",
        "specimen_status",
    ]
    counts = Counter()
    rows = []
    for label, row in sorted(target.observations.items()):
        second = other.observations[label]
        check(row["sequence"] == second["sequence"], "Different input for " + label)
        a = target.forms.get(label)
        b = other.forms.get(label)
        state = status(a, b)
        if state == "unclassified" and (
            row["status"] != "unclassified" or second["status"] != "unclassified"
        ):
            state = "unresolved"
        counts[state] += 1
        if state != "unclassified":
            rows.append(
                [
                    label,
                    row["sequence"],
                    state,
                    a.describe() if a else "",
                    b.describe() if b else "",
                    row["gid"],
                    second["gid"],
                    row["status"],
                    second["status"],
                ]
            )
    differences = [row for row in rows if row[2] != "match"]
    with records.destination(args.dest, "compare") as (out, meta):
        records.table(out / "compared.tsv", header, rows)
        records.table(out / "differences.tsv", header, differences)
        meta.update(
            reference=sha(args.reference / "summary.json"),
            specimen=sha(args.specimen / "summary.json"),
            reference_font=target.meta["font"],
            specimen_font=other.meta["font"],
            examined=sum(counts.values()),
            counts=dict(counts),
            algorithms_equal=target.meta["algorithms"] == other.meta["algorithms"],
        )
    print("Compared", sum(counts.values()), "figures", dict(counts))
    return int(args.strict and (bool(differences) or not counts["match"]))
