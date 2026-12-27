"""Apply verified replacement subsets without a second round of outline optimization."""

from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path

from fontTools.ttLib import TTCollection, TTFont

if __package__:
    from .gothic_data import digest
else:
    from gothic_data import digest


def equivalent(a, b):
    if (
        a.getGlyphOrder() != b.getGlyphOrder()
        or a["head"].unitsPerEm != b["head"].unitsPerEm
    ):
        return False
    for tag in (
        "glyf",
        "loca",
        "hmtx",
        "vmtx",
        "hhea",
        "vhea",
        "fvar",
        "avar",
        "gvar",
        "HVAR",
    ):
        if (tag in a) != (tag in b) or (tag in a and a.reader[tag] != b.reader[tag]):
            return False
    return True


def apply_edits(font, folder, index, source, *, components=(), separated=()):
    record = json.loads((folder / "edits.json").read_text())
    path = folder / "corrected.ttf"
    if (
        record["index"] != index
        or digest(source) != record["input"]
        or digest(path) != record["subset"]
    ):
        raise ValueError("Corrections are for a different input or face")
    gids = record["gids"]
    placement = record.get("placement", "fixed-bounds")
    # Only the respective verifiers can pass an exact list for a change
    # in contour count. Keep plain fixed-origin corrections one-to-one.
    if components and separated:
        raise ValueError("Cannot combine structural correction kinds")
    if placement == "verified-separation":
        if index != 0 or not separated or tuple(gids) != tuple(separated):
            raise ValueError("Reconstruct the verified separation subset first")
    elif placement == "verified-component":
        if index != 0 or not components or tuple(gids) != tuple(components):
            raise ValueError("Reconstruct the verified component subset first")
    elif components or separated or placement not in {"fixed-bounds", "fixed-origin"}:
        raise ValueError("Unknown correction placement rule")
    if (
        len(gids) != len(set(gids))
        or not gids
        or min(gids) < 1
        or max(gids) >= len(font.getGlyphOrder())
    ):
        raise ValueError("Bad edit GIDs")
    with TTFont(path, lazy=True) as sub:
        if (
            len(sub.getGlyphOrder()) != len(gids) + 1
            or font["head"].unitsPerEm != sub["head"].unitsPerEm
        ):
            raise ValueError("Incorrect correction subset")
        for j, i in enumerate(gids, 1):
            source_name = sub.getGlyphName(j)
            name = font.getGlyphName(i)
            before = font["glyf"][name]
            after = sub["glyf"][source_name]
            if separated and after.numberOfContours != before.numberOfContours + 1:
                raise ValueError(f"Expected exactly one new contour at GID {i}")
            if placement != "fixed-bounds":
                realign(
                    font,
                    index,
                    name,
                    before,
                    after,
                    sub["hmtx"][source_name],
                    component=bool(components or separated),
                )
            elif (
                font["hmtx"][name] != sub["hmtx"][source_name]
                or before.yMax != after.yMax
                or before.xMin != after.xMin
            ):
                raise ValueError(f"Changed placement at GID {i}")
            moves = sub["gvar"].variations[source_name]
            if not moves or any(
                len(v.coordinates) != len(after.coordinates) + 4 for v in moves
            ):
                raise ValueError(f"Invalid deltas at GID {i}")
            font["glyf"][name] = after
            font["gvar"].variations[name] = moves


def realign(font, index, name, before, after, metrics, *, component=False):
    """Keep both glyph origins when straightening changes a generated MJ bbox."""
    width, left = font["hmtx"][name]
    if (
        index != 0
        or not name.startswith("mj")
        or font["head"].unitsPerEm != 2048
        or before.numberOfContours <= 0
        or after.numberOfContours <= 0
        or (not component and before.numberOfContours != after.numberOfContours)
        or before.xMin != left
        or metrics != (width, after.xMin)
        or any(
            abs(getattr(before, k) - getattr(after, k)) > 48
            for k in ("xMin", "xMax", "yMin", "yMax")
        )
    ):
        raise ValueError(f"Unexpected placement for {name}")
    height, top = font["vmtx"][name]
    font["vmtx"][name] = height, top + before.yMax - after.yMax
    font["hmtx"][name] = metrics


def label_qa(font, index):
    """Use a distinct installable family so a proof cannot shadow the user's release."""
    suffix = "GJ" if index else ""
    prefix = "BunsenGothicQA" + suffix
    ps = {record.postscriptNameID for record in font["fvar"].instances} - {65535}
    for item in font["name"].names:
        code = item.nameID
        if code not in {1, 3, 4, 5, 6, 16, 21, 25} and code not in ps:
            continue
        ja = item.langID == 1041 and item.platformID == 3
        family = "文選ゴシック QA" if ja else "Bunsen Gothic QA"
        if index:
            family += " GJ面" if ja else " GJ"
        val = {
            1: family,
            3: f"QA;MOJI;{prefix}-Regular",
            4: family + " Regular",
            5: item.toUnicode().removesuffix("; QA") + "; QA",
            6: prefix + "-Regular",
            16: family,
            21: family,
            25: prefix,
        }.get(code)
        if code in ps:
            part = item.toUnicode().rsplit("-", 1)[-1]
            val = f"{prefix}-{part}"
        item.string = val.encode(item.getEncoding())


def assemble(args, *, components=(), separated=()):
    if args.out.resolve() in {p.resolve() for p in (args.font, args.gj_source) if p}:
        raise ValueError("Use a separate output path")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with TTCollection(args.font, lazy=True) as col:
        if len(col.fonts) != 2:
            raise ValueError("Expected MJ and GJ faces")
        for idx, (font, edits) in enumerate(
            zip(col.fonts, (args.mj, args.gj), strict=True)
        ):
            font.recalcTimestamp = False
            if edits:
                source = args.font
                if idx == 1 and args.gj_source:
                    source = args.gj_source
                    with TTFont(source, fontNumber=idx, lazy=True) as donor:
                        if not equivalent(font, donor):
                            raise ValueError("Different original GJ face")
                apply_edits(
                    font,
                    edits,
                    idx,
                    source,
                    components=components if idx == 0 else (),
                    separated=separated if idx == 0 else (),
                )
            label_qa(font, idx)
        with tempfile.TemporaryDirectory(dir=args.out.parent) as temp:
            dest = Path(temp) / "candidate.otc"
            col.save(dest, shareTables=False)
            with TTCollection(dest, lazy=True) as check:
                for i, font in enumerate(col.fonts):
                    if check[i].getGlyphOrder() != font.getGlyphOrder():
                        raise ValueError(
                            "Collection GID order changed during serialization"
                        )
            dest.replace(args.out)
    print(args.out, args.out.stat().st_size, digest(args.out), flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("font", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--mj", type=Path, help="MJ correction directory")
    p.add_argument("--gj", type=Path, help="GJ correction directory")
    p.add_argument(
        "--gj-source",
        type=Path,
        help="If the same unmodified GJ face was checked separately",
    )
    assemble(p.parse_args())


if __name__ == "__main__":
    main()
