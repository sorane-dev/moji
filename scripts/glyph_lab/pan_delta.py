"""Certify a one-glyph revision before reusing unaffected inference batches.

The only incremental operation is transferring source-independent displacement
predictions between two proofs of the same glyph set. All final fonts go back
through the ordinary FreeType, layout, variant and packaging checks.
"""

import argparse
from pathlib import Path

from fontTools.ttLib import TTFont
from pan_direct import GID
from pan_family import normalized
from pan_full import TOTAL, WIDTH, cached, context, merge, run
from pan_guard import files
from pan_package import guard
from pan_plan import digest, read, store
from pan_shapes import chunk_read, chunk_write


def table(f, tag):
    if tag in ("GPOS", "GSUB"):
        # HarfBuzz repacking can change offsets. Compare a fresh, common encoding.
        return f[tag].compile(f)
    return normalized(tag, f.reader[tag])


def dictionary(font, tag, count=TOTAL):
    cff = font[tag].cff
    root = cff.topDictIndex[0]
    guard(
        len(cff.topDictIndex) == 1 and len(cff.GlobalSubrs) == 0 and len(root.FDArray) == 1,
        "cannot isolate shared subroutines",
    )
    fd = root.FDArray[0]
    guard(not hasattr(fd.Private, "Subrs"), "cannot isolate local subroutines")
    shared = {
        k: v
        for k, v in root.rawDict.items()
        if k not in {"charset", "CharStrings", "FDArray", "FDSelect", "VarStore"}
    }
    shared["font_dictionary"] = {k: v for k, v in fd.rawDict.items() if k != "Private"}
    shared["private"] = fd.Private.rawDict
    if hasattr(root, "FDSelect"):
        guard(list(root.FDSelect.gidArray) == [0] * count, "unexpected font dictionary")
    if tag == "CFF2":
        root.VarStore.compile()
        shared["variation_data"] = root.VarStore.data
    return shared, root.CharStrings


def one(old, new, tag):
    for p in [old, new]:
        info = read(p.with_suffix(".json"))
        guard(
            info["sha"] == digest(p)
            and info["count"] == TOTAL
            and not info["sample"]
            and info["variable"] == (tag == "CFF2")
            and info["style"] == "Mincho"
            and info["group"] == "MJ",
            "unverified font",
        )
    with TTFont(old, lazy=True) as a, TTFont(new, lazy=True) as b:
        names = a.getGlyphOrder()
        guard(names == b.getGlyphOrder() and len(names) == TOTAL, "glyph order changed")
        tags = set(a.reader.keys())
        guard(tags == set(b.reader.keys()), "table directory changed")
        for k in sorted(tags - {tag}):
            guard(table(a, k) == table(b, k), "unrelated table changed: " + k)
        attr, before = dictionary(a, tag)
        other, after = dictionary(b, tag)
        guard(other == attr, "shared CFF data changed")
        changed = [i for i, k in enumerate(names) if before[k].bytecode != after[k].bytecode]
        guard(changed == [GID], f"unexpected glyph edits {changed[:12]}")
    return dict(
        before=digest(old),
        after=digest(new),
        changed=changed,
        preserved=len(names) - len(changed),
        tables=sorted(tags - {tag}),
    )


def verify(previous, root, edition):
    old = files(previous / edition, "Mincho", "MJ")
    new = files(root / edition, "Mincho", "MJ")
    delta = {tag: one(a, b, tag) for tag, a, b in zip(("CFF ", "CFF2"), old, new, strict=True)}
    print(edition, {t: s["changed"] for t, s in delta.items()}, flush=True)
    store(root / "pan/evidence" / (edition + "-delta.json"), delta)
    return delta


def transfer(previous, root, delta):
    """Recompute the changed batch. Reuse other batches only if their complete
    regular and variable charstrings, verifier, model, and fields are identical.
    """
    first, prior, ids, _ = context(previous)
    folder, now, other, _ = context(root)
    guard(folder.resolve() != first.resolve(), "not independent editions")
    for k, tag in (("source", "CFF "), ("axis", "CFF2")):
        guard(prior[k] == delta[tag]["before"] and now[k] == delta[tag]["after"], "unrelated motion source")
    excepted = {"source", "axis", "input", "base_edits"}

    def stable(cfg):
        return {k: v for k, v in cfg.items() if k not in excepted}

    guard(
        stable(prior) == stable(now)
        and prior["base_edits"]["fixed"] == now["base_edits"]["fixed"]
        and ids == other
        and GID not in ids,
        "changed motion policy",
    )
    datasets = [read(p / "pan/refinement/export/pairs.json") for p in [previous, root]]
    for expected, d in zip([prior, now], datasets, strict=True):
        guard(d.pop("regular") == expected["source"], "different proof")
    guard(datasets[0] == datasets[1], "different model inputs")
    prev = read(first / "index.json")
    guard(prev["config"] == prior and str(GID) not in prev["changed"], "wrong edits")
    reused = []
    for start in range(0, TOTAL, WIDTH):
        if start <= GID < start + WIDTH:
            continue
        meta = cached(first, start, prior)
        path = first / f"{start:05}.json.gz"
        guard(meta and meta["sha"] == prev["files"].get(path.name, meta["sha"]), "bad prior block")
        original = chunk_read(path)
        guard(original["config"] == prior, "mismatched proposal")
        target = folder / path.name
        chunk_write(target, now, original["rows"])
        store(folder / f"{start:05}.json", dict(meta, config=now, sha=digest(target)))
        reused.append(start)
    run(root, 0, 1, 0, TOTAL)
    merge(root)
    after = read(folder / "index.json")
    for k in ("changed", "skipped", "summary"):
        guard(prev[k] == after[k], "unrelated change: " + k)
    store(
        root / "pan/evidence/transfer.json",
        dict(
            source=digest(first / "index.json"),
            after=digest(folder / "index.json"),
            proof=digest(root / "pan/evidence/kage-delta.json"),
            reused=reused,
            recomputed=GID // WIDTH * WIDTH,
        ),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("previous", type=Path)
    p.add_argument("root", type=Path)
    p.add_argument("edition", choices=["kage", "libre", "flow"])
    p.add_argument("--transfer", action="store_true")
    args = p.parse_args()
    result = verify(args.previous, args.root, args.edition)
    if args.transfer:
        guard(args.edition == "kage", "only the KAGE edition supplies motion inputs")
        transfer(args.previous, args.root, result)
