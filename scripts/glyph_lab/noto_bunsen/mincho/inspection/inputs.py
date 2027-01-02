"""Read the native Unicode mappings and the input paths of OpenType substitutions.

The key of a comparison row is a sequence of Unicode scalars, plus an optional
feature path. Neither the sorting of a font's glyphs nor its internal names
can identify the same character in a different font.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from fontTools.ttLib import TTFont

from ...repertoire import aliases, mapping

# Stable front-end addresses. Keep GID zero valid and reserve -1 for a missing
# specimen. Column 4 contains the separate Add Character reference only.
FACES = ("ipa", "km", "kg", "kx", "om", "og", "on", "ac")
COLUMN = (0, 1, 1, 1, 2, 2, 2, 3)
NAMES = (
    "IPAmj",
    "KAGE MJ",
    "KAGE GJ",
    "KAGE EX",
    "OFL MJ",
    "OFL GJ",
    "OFL NS",
    "追加明朝",
)


def token(face, gid):
    return FACES.index(face) * 65536 + gid


def address(slot):
    return "" if slot < 0 else f"{NAMES[slot >> 16]}:{slot & 65535}"


def substitutions(font):
    if "GSUB" not in font:
        return
    table = font["GSUB"].table
    # Some scripts and languages share a lookup. One rule should appear only
    # once per feature. Contextual substitutions cannot be reduced to pairs.
    pairs = {
        (record.FeatureTag, i)
        for record in table.FeatureList.FeatureRecord
        for i in record.Feature.LookupListIndex
    }
    for tag, i in sorted(pairs):
        for sub in table.LookupList.Lookup[i].SubTable:
            sub = getattr(sub, "ExtSubTable", sub)
            if hasattr(sub, "mapping"):
                for source, output in sub.mapping.items():
                    if isinstance(output, str):
                        yield tag, (source,), output
            elif hasattr(sub, "alternates"):
                for source, options in sub.alternates.items():
                    for n, output in enumerate(options, 1):
                        yield tag if n == 1 else f"{tag}.{n}", (source,), output
            elif hasattr(sub, "ligatures"):
                for source, ligatures in sub.ligatures.items():
                    for lig in ligatures:
                        yield tag, (source, *lig.Component), lig.LigGlyph


@dataclass
class Inventory:
    face: str
    names: list[str]
    codes: dict[tuple[int, ...], int]
    features: dict = field(default_factory=dict)
    outputs: dict = field(default_factory=dict)
    unreachable: dict = field(default_factory=dict)
    raw: list = field(default_factory=list)
    full_em: set[int] = field(default_factory=set)

    def slot(self, gid):
        return token(self.face, gid)

    @classmethod
    def read(cls, face, path, member):
        with TTFont(path, fontNumber=member, lazy=True) as font:
            keys = mapping(font)
            ids = font.getReverseGlyphMap()
            names = font.getGlyphOrder()
            rules = list(substitutions(font))
            full_em = set()
            if face in ("ipa", "om"):
                em = font["head"].unitsPerEm
                full_em = {
                    ids[n] for n, (w, _) in font["hmtx"].metrics.items() if w == em
                }
        book = cls(face, names, {k: ids[n] for k, n in keys.items()})
        book.full_em = full_em
        book.add_rules(ids, rules)
        return book

    def add_rules(self, ids, rules):
        self.raw = [
            (tag, tuple(ids[n] for n in inputs), ids[v]) for tag, inputs, v in rules
        ]
        paths = {}
        for gid, seqs in aliases(self.codes).items():
            # Combine marks with their nonspacing input, even if the same
            # design also has a spacing alias. Prefer a public scalar over
            # private-use aliases when there is no variation selector.
            paths[gid] = (min(seqs, key=priority), "")
        # A direct input always wins. Walk composition chains such as
        # ccmp -> vert and hwid -> zero without making reverse substitutions.
        while True:
            found = {}
            for tag, inputs, dest in self.raw:
                if dest in paths or not all(i in paths for i in inputs):
                    continue
                key = route(paths, inputs, tag)
                if dest not in found or key < found[dest]:
                    found[dest] = key
            if not found:
                break
            paths.update(found)
        outputs = defaultdict(set)
        unavailable = defaultdict(list)
        for tag, inputs, dest in self.raw:
            outputs[dest].add(tag)
            if not all(i in paths for i in inputs):
                unavailable[dest].append((tag, inputs))
                continue
            key = route(paths, inputs, tag)
            options = self.features.setdefault(key, [])
            if dest not in options:
                options.append(dest)
        self.outputs = dict(outputs)
        self.unreachable = dict(unavailable)


def priority(key):
    """For multi-codepoint aliases use a short, public representative."""
    cp = key[0]
    return cp >= 0xF0000, len(key), not (0x0300 <= cp <= 0x036F), key


def route(paths, inputs, tag):
    codes = tuple(cp for gid in inputs for cp in paths[gid][0])
    steps = [paths[i][1] for i in inputs if paths[i][1]]
    return codes, "+".join((*steps, tag))


def aligned(books):
    """Emit all actual inputs, followed by the remaining native slots.

    A face can be secondary for a scalar, e.g. U+0020 in the GJ face. An
    alternate row keeps that GID reachable without inventing a new scalar.
    """
    rows = {}
    seen = set()
    for key in FACES:
        if key not in books:
            continue
        book = books[key]
        column = COLUMN[FACES.index(key)]

        def add(signature, gid, col=column, current=book):
            # Each font chooses independently. Keep the primary selector
            # when a supplementary face happens to cover the same input.
            columns = rows.setdefault(signature, [[], [], [], []])
            slot = current.slot(gid)
            if slot not in columns[col]:
                columns[col].append(slot)
            seen.add(slot)

        for sequence, gid in book.codes.items():
            if key == "ac" and sequence in ((32,), (160,)):
                continue
            add((sequence, ""), gid)
        for signature, destinations in book.features.items():
            for gid in destinations:
                add(signature, gid)
    for (key, tag), columns in sorted(rows.items()):
        for variant in range(max(map(len, columns))):
            values = [
                col[variant if variant < len(col) else 0] if col else -1
                for col in columns
            ]
            if not any(slot >= 0 for slot in values[:3]):
                continue
            yield key, tag, variant, values
    # GID zero has a well-defined purpose across fonts. All other orphans
    # stay separate, even when two unrelated fonts use the same number.
    for key in FACES:
        if key not in books or key == "ac":
            continue
        book = books[key]
        col = COLUMN[FACES.index(key)]
        for gid in range(len(book.names)):
            slot = book.slot(gid)
            if slot in seen:
                continue
            values = [-1] * 4
            values[col] = slot
            yield (), "gid", 0, values
