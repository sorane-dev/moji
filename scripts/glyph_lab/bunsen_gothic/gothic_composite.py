"""Replay paired component edits and certify all other saved outlines unchanged."""

from __future__ import annotations

import argparse
import json
import tempfile
from collections import Counter
from pathlib import Path

import cv2
from fontTools.ttLib import TTCollection, TTFont

if __package__:
    from . import gothic_collection as collection
    from . import gothic_inlay as inlay
    from . import gothic_parts as parts
    from . import gothic_splice as splice
    from .gothic_data import digest, save
    from .gothic_optical import targets
    from .gothic_part_bench import eligible
    from .gothic_quality import render
    from .gothic_screen import Enclosures, screen_ids
    from .gothic_sources import Sources
    from .gothic_sweep import faces
    from .gothic_train import TRANSFER
    from .rebuild_gothic import verify_regular
else:
    import gothic_collection as collection
    import gothic_inlay as inlay
    import gothic_parts as parts
    import gothic_splice as splice
    from gothic_data import digest, save
    from gothic_optical import targets
    from gothic_part_bench import eligible
    from gothic_quality import render
    from gothic_screen import Enclosures, screen_ids
    from gothic_sources import Sources
    from gothic_sweep import faces
    from gothic_train import TRANSFER
    from rebuild_gothic import verify_regular


def variations(font):
    """Compare compiled gvar records, including the shared tuple coordinates."""
    table = font["gvar"]
    data = font.reader["gvar"]
    if (
        table.gid_size != 2
        or table.version != 1
        or table.glyphCount != len(font.getGlyphOrder())
    ):
        raise ValueError("Expected a TrueType gvar table")
    offsets = table.decompileOffsets_(data[20:], table.flags & 1, table.glyphCount)
    start = table.offsetToGlyphVariationData
    shared = table.offsetToSharedTuples
    size = 2 * table.axisCount * table.sharedTupleCount
    return data[shared : shared + size], data[start:], offsets


def unchanged(before, after, changed):
    """The input is already verified. Link that result to the saved font."""
    order = before.getGlyphOrder()
    if (
        order != after.getGlyphOrder()
        or before["head"].unitsPerEm != after["head"].unitsPerEm
    ):
        raise ValueError("Changed GID order or scale")
    for tag in ("fvar", "avar", "HVAR", "cmap", "GSUB", "GPOS", "GDEF", "BASE"):
        if (tag in before) != (tag in after) or (
            tag in before and before.reader[tag] != after.reader[tag]
        ):
            raise ValueError(f"Changed shaping or variation table {tag}")
    a, x, xi = variations(before)
    b, y, yi = variations(after)
    if a != b:
        raise ValueError("Changed shared variation coordinates")
    g, h = before.reader["glyf"], after.reader["glyf"]
    ga, ha = before["loca"], after["loca"]
    for i, name in enumerate(order):
        if i in changed:
            old, new = before["glyf"][name], after["glyf"][name]
            height, top = before["vmtx"][name]
            width, _ = before["hmtx"][name]
            if after["hmtx"][name] != (width, new.xMin) or after["vmtx"][name] != (
                height,
                top + old.yMax - new.yMax,
            ):
                raise ValueError(f"Changed placement for {name}")
            continue
        if (
            g[ga[i] : ga[i + 1]] != h[ha[i] : ha[i + 1]]
            or x[xi[i] : xi[i + 1]] != y[yi[i] : yi[i + 1]]
            or before["hmtx"][name] != after["hmtx"][name]
            or before["vmtx"][name] != after["vmtx"][name]
        ):
            raise ValueError(f"Unexpected change to {name}")


def confirm(entry, other, gid):
    if (
        not parts.same_shape(entry.glyph, other.glyph)
        or entry.moves != other.moves
        or entry.metrics != other.metrics
    ):
        raise ValueError(f"Unexpected assembly or deltas for GID {gid}")


def inputs(args):
    report = json.loads((args.edits / "review.json").read_text())
    changes = json.loads((args.edits / "edits.json").read_text())
    key = inlay.version(args)
    if (
        report["version"] != key
        or changes["input"] != key["font"]
        or changes["index"] != 0
        or changes["subset"] != digest(args.edits / "corrected.ttf")
        or changes["placement"] != inlay.PLACEMENT
    ):
        raise ValueError("Mismatched component records")
    ids = changes["gids"]
    kept = [int(i) for i in report["records"] if i not in report["failed"]]
    if not ids or ids != sorted(set(ids)) or ids != kept:
        raise ValueError("Inconsistent selected components")
    return key, ids, report


def certify(args, path, key, ids, report):
    plan = Sources(args.proto).plan()
    if not set(ids) <= set(screen_ids(plan)):
        raise ValueError("Only generated MJ ideographs can be changed")
    # Recompute nearest matches from the training faces. Never take the
    # recorded component indices or match scores on trust.
    expected = {(r["gid"], r["side"]): r for r in parts.scan(args, ids)}
    masks = targets(args.regular, ids)
    guides = inlay.raw_guides(args, ids)
    original, old, base, mj = inlay.get_fonts(args.proto, args.font)
    actual = faces(str(path), 0)
    kinds = Counter()
    evidence = {}
    with (
        TTCollection(args.font, lazy=True) as before,
        TTCollection(path, lazy=True) as after,
        TTFont(args.edits / "corrected.ttf", lazy=True) as sub,
    ):
        if (
            len(before.fonts) != 2
            or len(after.fonts) != 2
            or len(sub.getGlyphOrder()) != len(ids) + 1
        ):
            raise ValueError("Wrong number of faces or repairs")
        unchanged(before[0], after[0], set(ids))
        if not collection.equivalent(before[1], after[1]):
            raise ValueError("Changed GJ face")
        for j, i in enumerate(ids, 1):
            item = report["records"][str(i)]
            match = item["match"]
            category = eligible(match)
            if (
                not category
                or match != expected.get((i, match["side"]))
                or item["margin"] not in inlay.MARGINS
            ):
                raise ValueError(f"Unconfirmed template at {i}")
            padded = render(original, i, pad=64)
            src = padded[64:-64, 64:-64]
            region, core = inlay.component_inputs(mj, i, match, src)
            target = masks.pop(i)
            donor = splice.entry(old, match["donor"])
            raw = guides.pop(i)
            offset = None
            if item.get("offset") is not None:
                if not args.align_donor:
                    raise ValueError("Unexpected translation")
                offset = inlay.donor_offset(donor, match, region, core, target, raw)
                if not offset or list(offset) != item["offset"]:
                    raise ValueError(f"Unconfirmed component translation at {i}")
            options = inlay.prepare(
                splice.entry(old, i),
                donor,
                match,
                region,
                core,
                target,
                item["margin"],
                offset,
            )
            if not options:
                raise ValueError(f"Invalid seam at {i}")
            confirm(options[0], splice.entry(sub, j), i)
            confirm(options[0], splice.entry(after[0], i), i)
            old_masks = {w: render(f, i) for w, f in base.items()}
            result, reason = inlay.inspect(
                options,
                base,
                old,
                i,
                Enclosures(padded, 290),
                src,
                region,
                core,
                target,
                raw,
                category == "variant",
                {},
                old_masks,
                actual,
                offset,
            )
            if reason or {**result, "match": match, "margin": item["margin"]} != item:
                raise ValueError(
                    f"Component replay failed at {i}: {reason or 'changed report'}"
                )
            kinds[category] += 1
            evidence[i] = item
    if key != inlay.version(args):
        raise ValueError("Changed assembly inputs")
    return {
        "input": key["font"],
        "output": digest(path),
        "edits": digest(args.edits / "edits.json"),
        "library": key,
        "rebuilt": len(plan),
        "unchanged": len(plan) - len(ids),
        "checked": len(ids),
        "kinds": dict(kinds),
        "redesigned_distance": sum(
            v["full_distance_area"] >= 128 for v in evidence.values()
        ),
        "records": evidence,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    inlay.common(p)
    p.add_argument("--edits", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True, help="Path for the new OTC")
    p.add_argument("--report", type=Path, required=True)
    p.add_argument(
        "--verify",
        action="store_true",
        help="Verify an existing output and recheck the underlying regular build",
    )
    p.add_argument("--model", type=Path, action="append")
    p.add_argument("--kana", type=Path)
    p.add_argument("--rescue", type=Path, action="append", default=[])
    p.add_argument("--transfer", type=Path, default=TRANSFER)
    p.add_argument("--device", choices=("flex", "wgpu"), default="flex")
    args = p.parse_args()
    cv2.setNumThreads(1)
    if args.out.resolve() == args.font.resolve() or args.report.resolve() in {
        args.out.resolve(),
        args.font.resolve(),
    }:
        p.error("Use separate input, output and report files")
    key, ids, report = inputs(args)
    if args.verify:
        if not args.model or not args.kana:
            p.error("Pass the regular build models and any rescue models")
        verify_regular(
            argparse.Namespace(**{**vars(args), "out": args.regular}), args.font
        )
        value = certify(args, args.out, key, ids, report)
        if json.loads(args.report.read_text()) != json.loads(json.dumps(value)):
            raise ValueError("Stored evidence differs from independent replay")
        print(
            value["rebuilt"],
            "verified from",
            args.out,
            "including",
            len(ids),
            "registered components",
            flush=True,
        )
        return
    if args.out.exists() or args.report.exists():
        p.error("Use a fresh pair of output files")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.out.parent) as temp:
        path = Path(temp) / "proof.otc"
        collection.assemble(
            argparse.Namespace(
                font=args.font, out=path, mj=args.edits, gj=None, gj_source=None
            ),
            components=ids,
        )
        value = certify(args, path, key, ids, report)
        save(args.report, value)
        path.replace(args.out)
    print(
        "verified components",
        value["kinds"],
        "new OTC",
        args.out,
        value["output"],
        flush=True,
    )


if __name__ == "__main__":
    main()
