"""Name isolated right components, retaining competing readings and abstentions."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from fontTools.ttLib import TTFont
from noto_parts import HASHES, check, sha

from .. import figure_checks as fc
from .. import figure_right, geometry, plates
from ..mincho.quickproof.run import impression
from . import (
    boundaries,
    deconstructor,
    forms,
    library,
    named,
    orientation,
    profiles,
    recognizer,
    records,
)
from .named import Named, ideograph

# Limits on this 160 ppem study. Scores and margins are not probabilities.
MARGIN = 800
FIT = 350000
CUT = 220


def alphabet(font):
    return [
        (chr(cp), font.getGlyphID(key))
        for cp, key in sorted(font.getBestCmap().items())
        if ideograph(chr(cp))
    ]


def dictionary(rows):
    """One label per local slot. Keep alternates as separate search templates."""
    entries = {}
    for r in rows:
        if not r["gid"] or not r["sequence"]:
            continue
        char = chr(int(r["sequence"].split()[0].removeprefix("U+"), 16))
        if ideograph(char):
            entries[int(r["gid"])] = char
    return [(c, gid) for gid, c in entries.items()]


def vectors(bank):
    parts = {}
    for label, layout in bank.layouts.items():
        if layout.split:
            parts[label] = deconstructor.glyph(layout.pieces[1].placed(bank.vectors))
    if not parts:
        return
    face = geometry.tiny_face(parts.values())
    for j, label in enumerate(parts, 1):
        yield label, boundaries.Split("contours", impression(face, j))


def isolate(info, bank):
    """When possible, use the exact right-side vectors instead of an estimate."""
    wanted = set(info)
    if bank:
        for label, part in vectors(bank):
            wanted.remove(label)
            yield label, part
    yield from boundaries.infer(info, wanted)


@dataclass
class Reading:
    part: boundaries.Split
    hits: tuple[profiles.Match, ...]
    angular: bool = False

    @property
    def first(self):
        return self.hits[0]

    @property
    def score(self):
        return self.first.score + (30 if self.angular else 720) * self.part.penalty

    @property
    def ratio(self):
        return (
            profiles.ratio(self.first.score, self.hits[1].score)
            if len(self.hits) > 1
            else 1000
        )

    def reason(self, others):
        if self.part.penalty > CUT:
            return "boundary"
        if self.first.score > (orientation.LIMIT if self.angular else FIT):
            return "distance"
        if self.angular and (
            len(self.hits) < 2 or not orientation.accepted(self.first, self.hits[1])
        ):
            return "margin"
        if not self.angular and self.ratio > MARGIN:
            return "margin"
        if any(
            r.first.char != self.first.char
            and r.score - self.score <= (4500 if self.angular else 30000)
            for r in others
        ):
            return "alternative"
        return ""

    def named(self, shape):
        top = forms.observe(self.first.char, self.part.right)
        return Named(shape, self.first.char, top)


def rank(index, splits, *, direction=True):
    options = defaultdict(list)
    tiles = [profiles.crop(v.right) for _, v in splits]
    angular = isinstance(index, orientation.Index)
    ranking = (
        index.search(tiles) if angular else index.search(tiles, direction=direction)
    )
    for (label, side), hits in zip(splits, ranking, strict=True):
        options[label].append(Reading(side, hits, angular))
    for trials in options.values():
        trials.sort(key=lambda r: (r.score, r.part.contact, r.first.gid, r.part.anchor))
    return options


FIELDS = (
    "figure",
    "sequence",
    "gid",
    "part",
    "head",
    "status",
    "reason",
    "right",
    "top",
    "second",
    "ratio",
    "distance",
    "template_gid",
    "second_gid",
    "second_distance",
    "method",
    "anchor",
    "deviation",
    "contact",
    "alternatives",
    "also",
)


def decision(k, item, shape, trials):
    row = {
        "figure": k,
        "sequence": item["sequence"],
        "gid": item["gid"],
        "part": shape.left,
        "head": shape.head,
        "status": "hold",
        "reason": "unsplit",
    }
    if not trials:
        return row, None
    first, *other = trials
    part = first.part
    goal = first.named(shape)
    reason = first.reason(other)
    if not reason and goal.right in forms.FORMS and not goal.top:
        reason = "form"
    row.update(
        reason=reason,
        status="hold" if reason else "suggest",
        right=goal.right,
        top=goal.top or "",
        second=first.hits[1].char if len(first.hits) > 1 else "",
        ratio=first.ratio,
        distance=first.first.score,
        template_gid=first.first.gid,
        second_gid=first.hits[1].gid if len(first.hits) > 1 else "",
        second_distance=first.hits[1].score if len(first.hits) > 1 else "",
        method=part.method,
        anchor=part.anchor,
        deviation=part.deviation,
        contact=part.contact,
        alternatives="".join(m.char for m in first.hits[:5]),
    )
    return row, None if reason else {"id": k, "tree": goal.tree()}


def collisions(readings):
    """Never give different registered figures the same drawing instruction."""
    groups = defaultdict(list)
    for row in readings:
        if row["sequence"] and row.get("right"):
            tree = (row["part"], row["head"], row["right"], row["top"])
            groups[tree].append(row)
    collisions = set()
    for group in groups.values():
        if len(group) > 1:
            for row in group:
                collisions.add(row["figure"])
                row["also"] = " ".join(r["figure"] for r in group if r is not row)
                if row["status"] == "suggest":
                    row.update(status="hold", reason="variant")
    return collisions


def write(out, rows, shapes, options):
    readings = []
    proposals = []
    for k, shape in shapes.items():
        row, goal = decision(k, rows[k], shape, options.get(k, []))
        readings.append(row)
        if goal:
            proposals.append(goal)
    blocked = collisions(readings)
    proposals = [row for row in proposals if row["id"] not in blocked]
    records.table(
        out / "matches.tsv", FIELDS, ([r.get(f, "") for f in FIELDS] for r in readings)
    )
    records.lines(out / "suggested.jsonl", proposals)
    records.table(
        out / "cuts.tsv",
        [
            "figure",
            "rank",
            "method",
            "anchor",
            "deviation",
            "contact",
            "right",
            "second",
            "distance",
            "total",
        ],
        (
            [
                k,
                i,
                r.part.method,
                r.part.anchor,
                r.part.deviation,
                r.part.contact,
                r.first.char,
                r.hits[1].char if len(r.hits) > 1 else "",
                r.first.score,
                r.score,
            ]
            for k in shapes
            for i, r in enumerate(options.get(k, []), 1)
        ),
    )
    return readings


def identify(args):
    meta = records.report(args.readings, "recognize")
    sample = fc.Sample(args.font, meta["member"], meta["weight"])
    check(sample.digest == meta["font"], "Expected the same input as recognize")
    check(
        not meta["selection"],
        "Run recognize on a full face to supply comparison templates",
    )
    shapes = records.trees(args.readings / "structures.jsonl")
    rows = {r["figure"]: r for r in plates.tsv(args.readings / "read.tsv")}
    check(shapes and shapes.keys() == rows.keys(), "Empty or incomplete readings")
    bank = library.Bank.load(args.library) if args.library else None
    if bank:
        check(
            bank.meta["input"] == sha(args.readings / "summary.json")
            and bank.meta["font"] == sample.digest
            and shapes.keys() == bank.layouts.keys(),
            "Use the library made from these exact readings",
        )
    with records.destination(args.dest, "identify") as (out, result):

        def render(gid):
            return impression(sample.face, gid)

        soft = args.matcher == "soft"
        angular = args.matcher in ("angular", "soft")
        engine = orientation if angular else profiles
        with TTFont(args.font, fontNumber=meta["member"], lazy=True) as f:
            entries = (
                dictionary(plates.tsv(args.readings / "observations.tsv"))
                if meta["registry"]
                else alphabet(f)
            )
            extended = (
                angular
                and sample.digest == HASHES["Serif"]
                and meta["member"] == 0
                and not meta["registry"]
            )
            if extended:
                entries, _ = orientation.expand(
                    entries, f, args.font, prefer_unified=soft
                )
        info = {}
        for k, shape in shapes.items():
            image = render(int(rows[k]["gid"]))
            seen = recognizer.read(image)
            check(seen and seen.shape == shape, "Left reading changed for " + k)
            info[k] = image, seen
        splits = list(isolate(info, bank))
        index = (
            orientation.Index.create(entries, render, soft=soft)
            if angular
            else engine.Index.create(entries, render)
        )
        options = rank(index, splits)
        readings = write(out, rows, shapes, options)
        counts = Counter(r["reason"] or r["status"] for r in readings)
        modules = (profiles, boundaries, recognizer, named, forms, figure_right) + (
            (orientation,) if angular else ()
        )
        result.update(
            font=sample.digest,
            library=sha(args.library / "summary.json") if bank else None,
            readings=sha(args.readings / "summary.json"),
            registry=meta["registry"],
            examined=len(shapes),
            templates=len(entries),
            partitions=len(splits),
            counts=dict(counts),
            methods=dict(Counter(r.get("method", "none") for r in readings)),
            matcher=args.matcher,
            regional=extended,
            limits={
                "margin": orientation.MARGIN if angular else MARGIN,
                "distance": orientation.LIMIT if angular else FIT,
                "boundary": CUT,
            },
            algorithms={
                **{m.__name__: sha(Path(m.__file__)) for m in modules},
                __name__: sha(Path(__file__)),
            },
        )
    print(
        "Compared",
        len(shapes),
        "right sides with",
        len(entries),
        "templates",
        dict(counts),
    )
