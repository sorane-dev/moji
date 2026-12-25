"""Check every scalar, IVS, SVS and vertical GSUB through the text shaper."""

import argparse
from collections import Counter
from pathlib import Path
from time import monotonic

import uharfbuzz as hb
from fontTools.ttLib import TTFont
from pan_plan import GROUPS, SIZES, digest, reach, read, sources, store, vertical


def shape(font, seq, ttb=False):
    buf = hb.Buffer()
    buf.add_codepoints(seq)
    buf.guess_segment_properties()
    buf.direction = "ttb" if ttb else "ltr"
    buf.language = "ja"
    hb.shape(font, buf, {"vert": ttb})
    return [g.codepoint for g in buf.glyph_infos]


def layout(root, path):
    start = monotonic()
    record = read(path.with_suffix(".json"))
    if record["sample"] or digest(path) != record["sha"]:
        raise ValueError("unexpected file")
    group = record["group"]
    index = GROUPS.index(group)
    style = record["style"]
    base = sources(root)[style]
    with TTFont(base, fontNumber=index, lazy=True) as prior, TTFont(path, lazy=True) as new:
        seqs = reach(prior)
        vert = vertical(prior)
        if seqs != reach(new) or vert != vertical(new):
            raise ValueError("missing table entries")
    new = hb.Font(hb.Face(path.read_bytes()))
    old = hb.Font(hb.Face(base.read_bytes(), index))
    if new.face.glyph_count != SIZES[index] or new.face.upem != 16384:
        raise ValueError("unusable font")
    counts = Counter()
    unresolved = []
    changed = []
    examples = []
    for key, gid in seqs.items():
        lookup = new.get_nominal_glyph(*key) if len(key) == 1 else new.get_variation_glyph(*key)
        if lookup != gid:
            raise ValueError(("cmap", key, lookup, gid))
        q = list(key)
        category = "scalar" if len(key) == 1 else "IVS" if key[1] >= 0xE0100 else "SVS"
        counts[category] += 1
        for vertical_mode in (False, True):
            target = vert.get(gid, gid) if vertical_mode else gid
            aft = shape(new, q, vertical_mode)
            if aft != [target]:
                prev = shape(old, q, vertical_mode)
                info = [q, target, aft, prev, vertical_mode]
                if prev != aft:
                    changed.append(info)
                if len(key) > 1 or not all(aft):
                    unresolved.append(info)
                if len(examples) < 10:
                    examples.append(info)
                counts["normalized_or_substituted"] += 1
            else:
                counts["exact_vertical" if vertical_mode else "exact_horizontal"] += 1
    doc = dict(
        sha256=record["sha"],
        ref=digest(base),
        version=hb.version_string(),
        counts=dict(counts),
        targets=len(set(seqs.values())),
        vert=len(vert),
        unresolved=unresolved,
        changed=changed,
        examples=examples,
    )
    print(
        path.name,
        dict(counts),
        "different",
        len(changed),
        "unresolved",
        len(unresolved),
        round(monotonic() - start, 1),
        flush=True,
    )
    store(path.with_suffix(".layout.json"), doc)
    if changed or unresolved:
        raise ValueError(str((changed or unresolved)[:4]))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("files", type=Path, nargs="+")
    a = p.parse_args()
    for f in a.files:
        layout(a.root, f)
