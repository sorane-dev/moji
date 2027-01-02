"""Audit component search on unseen left families, including failed cuts.

IDS is a proxy for the right *name*. A CJK compatibility character, a
regional variant or an ambiguous IDS can disagree without a bad outline.
Keep strict scalar results, alias diagnostics and individual local slots.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

import freetype as ft
from fontTools.ttLib import TTFont
from noto_parts import HASHES, check, sha

from ..mincho.quickproof.run import impression
from . import (
    boundaries,
    identify,
    orientation,
    profiles,
    records,
    repeated,
    search,
    trial,
)
from .search import Search

DEVELOPMENT = "木亻口氵"


@dataclass(frozen=True)
class Case:
    char: str
    gid: int
    left: str
    label: str
    new: bool


def population(path, table, groups):
    """Limit selection to the population used by trial.run, before splitting."""
    rows = []
    seen = set()
    for char, pairs in trial.labels(path):
        if len(pairs) != 1 or char not in table:
            continue
        left, label = next(iter(pairs))
        if left in DEVELOPMENT and label in table and char != label:
            seen.add(label)
        if left in groups:
            rows.append((char, table[char], left, label))
    check(len({r[0] for r in rows}) == len(rows), "Duplicate benchmark case")
    missing = set(groups) - {r[2] for r in rows}
    check(
        not missing,
        f"Unknown IDS left groups {sorted(missing)}. Use 訁 or 釒 for 言 or 金.",
    )
    return [Case(*r, r[-1] not in seen) for r in rows]


def baseline(cases, native, render):
    index = profiles.Index.create(native, render)
    samples = {}
    for i, case in enumerate(cases):
        tile = trial.isolated(render(case.gid))
        if tile is not None:
            samples[i] = tile
    return dict(zip(samples, index.search(list(samples.values())), strict=True))


def counts(rows):
    result = Counter()
    for r in rows:
        result["total"] += 1
        if r["status"] == "no_template":
            result["no_template"] += 1
            continue
        result["eligible"] += 1
        result["previous_cut"] += bool(r["old"])
        result["previous_match"] += int(r["old"] == r["reference"])
        result["previous_accept"] += r["old_accepted"]
        result["previous_error"] += int(
            r["old_accepted"] and r["old"] != r["reference"]
        )
        result["native_match"] += int(r["jp"] == r["reference"])
        result["alternate"] += r["alternate"]
        result["cut"] += bool(r["best"])
        result["match"] += int(r["best"] == r["reference"])
        result["second_match"] += int(r["second"] == r["reference"])
        result["additional_alias"] += r["additional_alias"]
        result["accepted"] += int(r["status"] == "suggest")
        result["wrong_accept"] += int(
            r["status"] == "suggest" and r["best"] != r["reference"]
        )
        result["held"] += int(r["status"] != "suggest")
        if r["old"]:
            result["gain"] += int(
                r["old"] != r["reference"] and r["best"] == r["reference"]
            )
            result["loss"] += int(
                r["old"] == r["reference"] and r["best"] != r["reference"]
            )
    return dict(result)


def old_ok(old):
    return int(
        bool(
            old
            and len(old) > 1
            and old[0].score <= identify.FIT
            and profiles.ratio(old[0].score, old[1].score) <= identify.MARGIN
        )
    )


def explain(c, old, current, jp, aliases, default):
    row = {
        "char": c.char,
        "gid": c.gid,
        "left": c.left,
        "reference": c.label,
        "unseen_right": int(c.new),
        "old": old[0].char if old else "",
        "old_gid": old[0].gid if old else "",
        "old_accepted": old_ok(old),
        "jp": jp.best.char if jp else "",
        "jp_gid": jp.best.gid if jp else "",
        "status": "no_template"
        if c.label not in default or c.char == c.label
        else "no_boundary",
        "best": "",
        "template_gid": "",
        "source": "",
        "aliases": "",
        "alternate": 0,
        "additional_alias": 0,
        "distance": "",
        "second": "",
        "second_gid": "",
        "second_distance": "",
        "ratio": "",
        "anchor_gid": "",
        "boundary_error": "",
        "deviation": "",
        "touches": "",
    }
    if current:
        a, b = current.best, current.other
        access = aliases[a.gid]
        row.update(
            status="suggest" if current.accepted else "hold",
            best=a.char,
            template_gid=a.gid,
            source=",".join(tag for ch, tag in access if ch == a.char),
            aliases=" ".join(f"{ch}/{tag}" for ch, tag in access),
            alternate=int(default.get(a.char) != a.gid),
            additional_alias=int(
                c.label != a.char and any(ch == c.label for ch, _ in access)
            ),
            distance=a.score,
            second=b.char,
            second_gid=b.gid,
            second_distance=b.score,
            ratio=profiles.ratio(a.score, b.score),
            anchor_gid=current.side.anchor,
            boundary_error=current.side.error,
            deviation=current.side.deviation,
            touches=current.side.contact,
        )
    return row


def measure(font, ids, groups, *, soft=False, prefer_unified=False):
    check(sha(font) == HASHES["Serif"], "Use the pinned Noto Serif CJK Regular TTC")
    face = ft.Face(str(font))

    def render(gid):
        return impression(face, gid)

    with TTFont(font, fontNumber=0, lazy=True) as f:
        native = identify.alphabet(f)
        extended, aliases = orientation.expand(
            native, f, font, prefer_unified=prefer_unified
        )
    table = dict(native)
    all_cases = population(ids, table, groups)
    cases = [c for c in all_cases if c.label in table and c.char != c.label]
    check(cases, "No eligible IDS examples")
    print(
        "Eligible",
        len(cases),
        "without template",
        len(all_cases) - len(cases),
        flush=True,
    )
    before = baseline(cases, native, render)
    searcher = Search(native, extended, render, soft=soft)
    print(
        "Native",
        len(native),
        "extended",
        len(extended),
        "anchors",
        len(searcher.pool.gids),
        flush=True,
    )
    compared = {}
    requests = [c.gid for c in cases]
    for i, (c, (result, local)) in enumerate(
        zip(cases, searcher.predict(requests, compare=True), strict=True)
    ):
        compared[c.char] = explain(c, before.get(i), result, local, aliases, table)
    rows = [
        compared.get(c.char) or explain(c, None, None, None, aliases, table)
        for c in all_cases
    ]
    return rows, {
        "templates": len(extended),
        "native": len(native),
        "gids": len(aliases),
        "anchors": len(searcher.pool.gids),
    }


def run(args):
    soft = getattr(args, "soft", False)
    prefer_unified = getattr(args, "prefer_unified", False)
    with records.destination(args.dest, "benchmark") as (out, meta):
        rows, config = measure(
            args.font,
            args.ids,
            args.groups,
            soft=soft,
            prefer_unified=prefer_unified,
        )
        by = defaultdict(list)
        for r in rows:
            by[r["left"]].append(r)
        active = [r for r in rows if r["status"] != "no_template"]
        blocks = {
            "all": rows,
            "same_cases": [r for r in active if r["old"]],
            "formerly_unresolved": [r for r in active if not r["old"]],
            "unseen_right": [r for r in active if r["unseen_right"]],
            **by,
        }
        scores = {name: counts(items) for name, items in blocks.items()}
        records.table(
            out / "comparison.tsv", list(rows[0]), (list(r.values()) for r in rows)
        )
        methods = (boundaries, identify, orientation, profiles, repeated, search, trial)
        meta.update(
            font=sha(args.font),
            ids=sha(args.ids),
            groups=args.groups,
            development=DEVELOPMENT,
            soft=soft,
            prefer_unified=prefer_unified,
            limits={
                "margin": orientation.SOFT_MARGIN if soft else orientation.MARGIN,
                "distance": orientation.SOFT_LIMIT if soft else orientation.LIMIT,
            },
            counts=scores,
            **config,
            algorithms={m.__name__: sha(Path(m.__file__)) for m in methods},
            script=sha(Path(__file__)),
        )
    print("All", scores["all"])
    print("Same cases", scores["same_cases"])
