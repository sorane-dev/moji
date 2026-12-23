"""Complete the registered Moji_Joho subset with the existing MJ glyphs."""

from pan_package import guard
from pan_plan import digest, reach
from pan_registry import IVD_SHA

EXPECTED = {
    (0x7CA4, 0xE0103): "MJ058288",
    (0x805A, 0xE0102): "MJ020851",
    (0x805A, 0xE0104): "MJ058367",
    (0x20509, 0xE0103): "MJ057273",
    (0x23AA3, 0xE0100): "MJ038918",
    (0x23AA3, 0xE0101): "MJ057925",
    (0x26BE7, 0xE0100): "MJ046446",
    (0x26BE7, 0xE0101): "MJ046463",
}


def extra(font):
    """Resolve the approved eight IVSes by glyph name in the original TTF."""
    return {seq: font.getGlyphID(label.lower()) for seq, label in EXPECTED.items()}


def complete(font, registry, dest):
    guard(digest(registry) == IVD_SHA, "unverified IVD data")
    original = reach(font)
    names = {}
    for line in registry.read_text(encoding="utf-8").splitlines():
        text = line.split("#", 1)[0].strip()
        if not text:
            continue
        codes, collection, name = [t.strip() for t in text.split(";")]
        if collection != "Moji_Joho":
            continue
        seq = tuple(int(cp, 16) for cp in codes.split())
        guard(seq not in names and len(seq) == 2 and (seq[0],) in original, "invalid registration")
        names[seq] = name
    guard(
        len(names) == 11392 and {k: v for k, v in names.items() if k not in original} == EXPECTED,
        "unexpected Moji_Joho delta",
    )
    (table,) = [t for t in font["cmap"].tables if t.format == 14]
    for (cp, vs), name in EXPECTED.items():
        pairs = table.uvsDict.setdefault(vs, [])
        pairs.append((cp, name.lower()))
        pairs.sort(key=lambda p: p[0])
    mapping = reach(font)
    guard(original | extra(font) == mapping, "existing mapping changed")
    with dest.open("w", encoding="utf-8") as f:
        f.write("sequence\tname\tgid\tadded\n")
        for (cp, vs), name in sorted(names.items()):
            gid = mapping[(cp, vs)]
            guard(font.getGlyphName(gid).upper() == name, "mismatched MJ identifier")
            f.write(f"U+{cp:04X} U+{vs:04X}\t{name}\t{gid}\t{int((cp, vs) in EXPECTED)}\n")
    return {
        "collection": "Moji_Joho",
        "registered": len(names),
        "added": len(EXPECTED),
        "registry": IVD_SHA,
        "mapping": digest(dest),
    }
