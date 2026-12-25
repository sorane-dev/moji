"""Serve the actual Unicode fonts in browser-sized WOFF2 pieces.

Keep every selector with its base and perform layout closure with HarfBuzz.
Verify the character programs, offsets, instances and both shaping directions
against the original OTF after compression. No extra private-use mapping.
"""

import argparse
import subprocess
from collections import defaultdict
from itertools import groupby
from pathlib import Path
from tempfile import TemporaryDirectory

import uharfbuzz as hb
from fontTools.ttLib import TTFont

from pan_layout import shape
from pan_notice import specimen
from pan_package import guard
from pan_plan import GROUPS, digest, reach, read, store
from pan_publish import WEIGHTS, identity
from pan_web import face_bytes

LIMIT = 64 << 20
SPAN = 2800


def jis_band(cp):
    if cp < 0x3400 or 0xFF00 <= cp <= 0xFFEF:
        return 0
    if 0x4E00 <= cp <= 0x9FFF:
        try:
            encoded = chr(cp).encode("euc_jp")
        except UnicodeEncodeError:
            return 2
        if len(encoded) == 2:
            if 0xB0 <= encoded[0] <= 0xCF:
                return 0
            if 0xD0 <= encoded[0] <= 0xF4:
                return 1
    return 2


def blocks(codes, group):
    if group == "GJ":
        yield sorted(codes)
        return
    groups = defaultdict(list)
    for cp in sorted(codes):
        groups[jis_band(cp) if group == "MJ" else 2].append(cp)
    for q in sorted(groups):
        group_codes = groups[q]
        if q < 2:
            yield group_codes
        else:
            for start in range(0, len(group_codes), SPAN):
                yield group_codes[start : start + SPAN]


def ranges(codes):
    for _, group in groupby(enumerate(codes), key=lambda q: q[1] - q[0]):
        span = [cp for _, cp in group]
        low, high = span[0], span[-1]
        yield f"U+{low:04X}" if low == high else f"U+{low:04X}-{high:04X}"


def split(font, codes):
    inp = hb.SubsetInput()
    flags = hb.SubsetFlags
    inp.flags = (
        flags.NOTDEF_OUTLINE
        | flags.NAME_LEGACY
        | flags.NO_PRUNE_UNICODE_RANGES
        | flags.CFF_IDENTITY_CHARSET
        | flags.NO_BIDI_CLOSURE
    )
    for s in (inp.name_id_set, inp.name_lang_id_set, inp.layout_feature_tag_set, inp.layout_script_tag_set):
        s.clear()
        s.invert()
    for cp in codes:
        inp.unicode_set.add(cp)
    inp.unicode_set.add_range(0xFE00, 0xFE0F)
    inp.unicode_set.add_range(0xE0100, 0xE01EF)
    plan = hb.SubsetPlan(font, inp)
    blob = plan.execute().blob.data
    return blob, dict(plan.new_to_old_glyph_mapping)


def validate(path, original, shaper, remap, expected, variable):
    tag = "CFF2" if variable else "CFF "
    with TTFont(path, lazy=True) as face:
        guard(face["name"].getDebugName(1) == original["name"].getDebugName(1), "renamed webfont")
        guard(face["head"].unitsPerEm == original["head"].unitsPerEm, "changed webfont units")
        actual = reach(face)
        guard({k: remap[v] for k, v in actual.items()} == expected, "altered UVS or scalar map")
        guard(len(remap) == face["maxp"].numGlyphs and remap[0] == 0, "dropped glyph")
        if variable:
            guard([r.coordinates["wght"] for r in face["fvar"].instances] == list(WEIGHTS), "lost instance")
        before, after = [f[tag].cff.topDictIndex[0] for f in (original, face)]
        if variable:
            for item in (before, after):
                item.VarStore.compile()
            guard(before.VarStore.data == after.VarStore.data, "changed interpolation regions")
        for j, i in remap.items():
            a, b = original.getGlyphName(i), face.getGlyphName(j)
            guard(before.CharStrings[a].bytecode == after.CharStrings[b].bytecode, f"changed program {i}")
            for table in ("hmtx", "vmtx", "VORG"):
                guard(original[table][a] == face[table][b], f"altered {table} placement {i}")
    f = face_bytes(path)
    stream = f._filebodys[0]
    guard(len(stream) < LIMIT and path.stat().st_size < LIMIT, "oversized webfont")
    web = hb.Font(hb.Face(stream))
    for seq in expected:
        for ttb in (False, True):
            old = shape(shaper, list(seq), ttb)
            new = [remap[i] for i in shape(web, list(seq), ttb)]
            guard(old == new, f"shaping mismatch {seq} {ttb} {old} {new}")
    return len(stream)


def export(pub, dest, pack, style, group, variable):
    suffix = "-VF" if variable else ""
    name = identity(style, group)["stem"] + suffix
    src = pub / style / (name + ".otf")
    folder = dest / style
    folder.mkdir(exist_ok=True, parents=True)
    shaper = hb.Font(hb.Face(hb.Blob.from_file_path(str(src))))
    ledger = []
    ids = set()
    with TTFont(src, lazy=True) as original, TemporaryDirectory(dir=folder) as tmp:
        all_keys = defaultdict(dict)
        for seq, gid in reach(original).items():
            all_keys[seq[0]][seq] = gid
        for j, codes in enumerate(blocks(all_keys, group)):
            slug = name if group == "GJ" else f"{name}-{j:02}"
            path = folder / (slug + ".woff2")
            if group == "GJ":
                binary = src
                remap = {i: i for i in range(len(original.getGlyphOrder()))}
            else:
                raw, remap = split(shaper.face, codes)
                binary = Path(tmp) / (slug + ".otf")
                binary.write_bytes(raw)
            part = Path(tmp) / path.name
            subprocess.run(
                [pack, "to-woff2", "--input", binary, "--out", part, "--quality", "7", "--verify", "true"],
                capture_output=True,
                check=True,
            )
            expected = {k: v for cp in codes for k, v in all_keys[cp].items()}
            expanded = validate(part, original, shaper, remap, expected, variable)
            part.replace(path)
            ids.update(remap.values())
            ledger.append(
                {
                    "file": path.name,
                    "sha256": digest(path),
                    "size": path.stat().st_size,
                    "expanded": expanded,
                    "keys": len(expected),
                    "ranges": list(ranges(codes)),
                    "first": codes[0],
                }
            )
            print(path.name, len(expected), path.stat().st_size, "raw", expanded, flush=True)
        guard(ids == set(range(len(original.getGlyphOrder()))), "incomplete webfont")
        guard(sum(e["keys"] for e in ledger) == len(reach(original)), "duplicate or missing coverage")
    store(folder / (name + ".json"), {"source": digest(src), "slots": len(ids), "pieces": ledger})


def css(dest, style):
    folder = dest / style
    generic = "serif" if style == "Mincho" else "sans-serif"
    key = "bunsen-" + style.lower() + "-pancjk"
    lines = ["/* Bunsen Pan-CJK. SIL Open Font License 1.1. See NOTICE.txt and OFL.txt. */"]
    root = []
    classes = []
    for variant in ("", "-VF"):
        stack = []
        for group in ("MJ", "EX", "GJ"):
            face = identity(style, group)
            descriptor = read(folder / (face["stem"] + variant + ".json"))
            family = face["family"] + (" VF" if variant else "")
            stack.append("'" + family + "'")
            for entry in descriptor["pieces"]:
                guard(digest(folder / entry["file"]) == entry["sha256"], "modified webfont")
                lines.extend(
                    [
                        "@font-face {",
                        f"  font-family: '{family}';",
                        "  src: url('./" + entry["file"] + "') format('woff2');",
                        "  font-weight: " + ("300 700" if variant else "400") + ";",
                        "  font-style: normal;",
                        "  font-display: swap;",
                        "  unicode-range: " + ", ".join(entry["ranges"]) + ";",
                        "}",
                    ]
                )
        selector = key + variant.lower()
        root.append("  --font-" + selector + ": " + ", ".join(stack + [generic]) + ";")
        classes.append("." + selector + " { font-family: var(--font-" + selector + "); }")
    lines.extend([":root {", *root, "}", *classes])
    (folder / "specimen.html").write_text(specimen(style), encoding="utf-8")
    (folder / (key + ".css")).write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("pub", type=Path)
    p.add_argument("dest", type=Path)
    p.add_argument("pack", type=Path)
    p.add_argument("style", choices=["Mincho", "Gothic"])
    p.add_argument("--group", choices=GROUPS)
    a = p.parse_args()
    for g in (a.group,) if a.group else GROUPS:
        for vf in (True, False):
            export(a.pub, a.dest, a.pack, a.style, g, vf)
    if not a.group:
        css(a.dest, a.style)
