"""Rebuild Japanese and Latin layout from the actual donors of each glyph."""

from __future__ import annotations

from collections import defaultdict
from unicodedata import category

from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from noto_parts import check

from ..static import EM, SCALE
from .sources import group, parse, rows


def subtables(font, tag):
    gpos = font["GPOS"].table
    indices = {
        tuple(s.Feature.LookupListIndex)
        for s in gpos.FeatureList.FeatureRecord
        if s.FeatureTag == tag
    }
    check(len(indices) == 1, "Ambiguous GPOS feature")
    (lookup,) = indices.pop()
    return gpos.LookupList.Lookup[lookup].SubTable


def adjusted(noto, donors, tag):
    """Project CJK single-position adjustments only onto unmodified full em slots."""
    result = {}
    for sub in subtables(noto, tag):
        for i, cid in enumerate(sub.Coverage.glyphs):
            name = donors.get(("cjk", cid))
            if name is None:
                continue
            v = sub.Value if sub.Format == 1 else sub.Value[i]
            position = tuple(
                round(SCALE * getattr(v, field, 0))
                for field in ("XPlacement", "YPlacement", "XAdvance", "YAdvance")
            )
            check(name not in result, f"Overlapping adjustments in {tag}")
            result[name] = position
    return result


def contextual(halves, vertical):
    # Same optical half-em classes as the original chws/vchw features.
    # Do not reduce an opening/closing pair surrounding an empty field.
    classes = defaultdict(list)
    for name, value in halves.items():
        offset = value[1] if vertical else -value[0]
        check(value[3 if vertical else 2] == -EM // 2, "Unexpected half-em advance")
        classes[offset].append(name)
    coverage = []
    for previous, left in sorted(classes.items()):
        for following, right in sorted(classes.items()):
            if previous == EM // 2 and following == 0:
                continue
            quarter = EM // 4 in (previous, following)
            delta = -EM // (4 if quarter else 2)
            value = f"<0 0 0 {delta}>" if vertical else f"<0 0 {delta} 0>"
            coverage.append(f"pos [{' '.join(left)}] [{' '.join(right)}] {value};")
    return coverage


def kern(font, donors):
    """Preserve exception precedence while pruning Noto Serif's class kerning."""
    names = {n: g for (kind, n), g in donors.items() if kind == "latin"}
    rules = []
    for sub in subtables(font, "kern"):
        check((sub.ValueFormat1, sub.ValueFormat2) == (4, 0), "Unexpected kern format")
        if sub.Format == 1:
            for first, pairs in zip(sub.Coverage.glyphs, sub.PairSet, strict=True):
                if first not in names:
                    continue
                for entry in pairs.PairValueRecord:
                    second = entry.SecondGlyph
                    if second in names:
                        value = round(entry.Value1.XAdvance * SCALE)
                        rules.append(f"pos {names[first]} {names[second]} {value};")
            continue
        # Keep exception pairs ahead of the complete class matrix. Expanding
        # zero-valued class pairs would allocate millions of dict entries.
        left, right = defaultdict(list), defaultdict(list)
        for n in sub.Coverage.glyphs:
            if n in names:
                left[sub.ClassDef1.classDefs.get(n, 0)].append(names[n])
        for n, g in names.items():
            right[sub.ClassDef2.classDefs.get(n, 0)].append(g)
        for i, first in sorted(left.items()):
            for j, second in sorted(right.items()):
                v = sub.Class1Record[i].Class2Record[j].Value1
                value = round(v.XAdvance * SCALE)
                if value:
                    rules.append(
                        f"pos [{' '.join(first)}] [{' '.join(second)}] {value};"
                    )
    return rules


def substitutions(font, plan, blocks):
    """Map Noto Serif substitutions onto the actual MJ input slots."""
    names = plan.western.copy()
    for cp, name in sorted(font.getBestCmap().items(), reverse=True):
        names[name] = plan.keys[cp,]
    for tag, steps in plan.widths.items():
        blocks[tag] = [f"sub {src} by {dst};" for src, dst in steps.items()]
    table = font["GSUB"].table
    for tag in (
        "ccmp",
        "liga",
        "case",
        "smcp",
        "c2sc",
        "subs",
        "sups",
        "onum",
        "lnum",
        "pnum",
        "tnum",
        "numr",
        "dnom",
        "zero",
        "ss03",
        "rtlm",
    ):
        indices = sorted(
            {
                i
                for feat in table.FeatureList.FeatureRecord
                if feat.FeatureTag == tag
                for i in feat.Feature.LookupListIndex
            }
        )
        rules = blocks.setdefault(tag, [])
        known = {rule.split(" by ")[0][4:] for rule in rules}
        for i in indices:
            lookup = table.LookupList.Lookup[i]
            if lookup.LookupType == 6 and tag == "ccmp":
                continue
            for sub in lookup.SubTable:
                if lookup.LookupType == 1:
                    pairs = [((src,), dst) for src, dst in sub.mapping.items()]
                else:
                    check(lookup.LookupType == 4, "Unexpected Latin substitution")
                    pairs = [
                        ((src, *lig.Component), lig.LigGlyph)
                        for src, group in sub.ligatures.items()
                        for lig in group
                    ]
                for inputs, dst in pairs:
                    src = " ".join(names[g] for g in inputs)
                    if src in known or src == plan.western[dst]:
                        continue
                    rules.append(f"sub {src} by {plan.western[dst]};")
                    known.add(src)


def anchors(latin, plan):
    """Transfer mark-to-base anchors, including the 11 spacing/combining aliases."""
    table = latin["GPOS"].table
    definitions = []
    positions = []
    donors = plan.donors
    mapped = {n: g for (kind, n), g in donors.items() if kind == "mark"}
    shifts = {}
    cmap = latin.getBestCmap()
    caps = {n for c, n in cmap.items() if chr(c).isupper()}
    glyf = latin["glyf"]
    for row in rows("symbols.tsv"):
        keys = group(row["keys"])
        if len(keys) == 1:
            continue
        for (cp,) in keys:
            if category(chr(cp)) != "Mn":
                continue
            mark = cmap[cp]
            mapped[mark] = plan.keys[cp,]
            a, b = glyf[mark], plan.glyphs[mapped[mark]]
            shifts[mark] = (
                ((b.xMin + b.xMax) / SCALE - a.xMin - a.xMax) / 2,
                ((b.yMin + b.yMax) / SCALE - a.yMin - a.yMax) / 2,
            )

    def anchor(point, x=0, y=0):
        check(point.Format == 1, "Unsupported anchor")
        return f"<anchor {round((point.XCoordinate + x) * SCALE)} {round((point.YCoordinate + y) * SCALE)}>"

    indices = {
        i
        for record in table.FeatureList.FeatureRecord
        if record.FeatureTag == "mark"
        for i in record.Feature.LookupListIndex
    }
    for i in sorted(indices):
        for j, ext in enumerate(table.LookupList.Lookup[i].SubTable):
            sub = getattr(ext, "ExtSubTable", ext)
            if sub.LookupType != 4:
                continue
            classes = {}
            for n, m in zip(
                sub.MarkCoverage.glyphs, sub.MarkArray.MarkRecord, strict=True
            ):
                if n not in mapped:
                    continue
                cls = classes.setdefault(m.Class, f"@accent_{i}_{j}_{m.Class}")
                definitions.append(
                    f"markClass {mapped[n]} {anchor(m.MarkAnchor, *shifts.get(n, ()))} {cls};"
                )
            for n, b in zip(
                sub.BaseCoverage.glyphs, sub.BaseArray.BaseRecord, strict=True
            ):
                name = donors.get(("latin", n))
                if not name:
                    continue
                targets = [
                    f"{anchor(a)} mark {classes[k]}"
                    for k, a in enumerate(b.BaseAnchor)
                    if a and k in classes
                ]
                if 3 in classes and not b.BaseAnchor[3]:
                    # Noto provides a stroke-through anchor on a few letters.
                    # Elsewhere centre the bar on the cap height or x-height.
                    height = (
                        latin["OS/2"].sCapHeight
                        if n in caps
                        else latin["OS/2"].sxHeight
                    )
                    mid = plan.horizontal[name][0] // 2
                    targets.append(
                        f"<anchor {mid} {round(height * SCALE / 2)}> mark {classes[3]}"
                    )
                if targets:
                    positions.append(f"pos base {name} {' '.join(targets)};")
    check(
        len(shifts) == 11 and len(definitions) == 257 and len(positions) == 2038,
        "Incomplete Noto Serif accent anchors",
    )
    return definitions, positions


def apply(font, plan, pairs, noto, latin):
    k = plan.keys
    definitions, marks = anchors(latin, plan)
    merged = {pair: k[cp,] for pair, cp in pairs.items()} | plan.voiced
    blocks = {
        "ccmp": [f"sub {k[a,]} {k[b,]} by {dst};" for (a, b), dst in merged.items()],
        "jp90": [
            f"sub {k[parse(r['cp'])]} by {k[parse(r['target'])]};"
            for r in rows("jp90.tsv")
        ],
        "vert": [f"sub {n} by {m};" for n, m in plan.vert.items()],
        "kern": kern(latin, plan.donors),
        "mark": marks,
    }
    substitutions(latin, plan, blocks)
    for tag in ("halt", "vhal", "palt", "vpal"):
        settings = adjusted(noto, plan.donors, tag)
        blocks[tag] = [
            f"pos {name} <{x} {y} {dx} {dy}>;"
            for name, (x, y, dx, dy) in settings.items()
        ]
        if tag in ("halt", "vhal"):
            blocks["vchw" if tag == "vhal" else "chws"] = contextual(
                settings, tag == "vhal"
            )
    lines = [
        f"languagesystem {script} dflt;"
        for script in ("DFLT", "cyrl", "grek", "hani", "kana", "latn")
    ]
    lines.extend(definitions)
    for tag, rules in blocks.items():
        check(rules, f"Empty feature: {tag}")
        lines.append(f"feature {tag} {{")
        if tag == "kern":
            lines.append("lookupflag IgnoreMarks;")
        if tag == "mark":
            lines.append("lookupflag IgnoreBaseGlyphs IgnoreLigatures;")
        lines.extend(rules)
        if tag == "vert":
            # The source kana marks have zero width and hang to the left of
            # the next cell. Shift by half an em and up one em in vertical text.
            for c in (0x3099, 0x309A):
                lines.append(f"pos {k[c,]} <{EM // 2} {EM} 0 {-EM}>;")
        lines.append(f"}} {tag};")
    addOpenTypeFeaturesFromString(font, "\n".join(lines))
    # An inferred GDEF would classify both U+00B4 and U+0301 as marks,
    # despite their different spacing behaviour. Let the shaper classify
    # each input by its Unicode properties before applying the lookup flag.
    del font["GDEF"]
    return {tag: len(items) for tag, items in blocks.items()}
