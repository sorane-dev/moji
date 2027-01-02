"""An optional portable proof using both WOFF faces from a verified package."""

from __future__ import annotations

import argparse
import base64
import csv
import html
import json
import re
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

from fontTools.pens.recordingPen import replayRecording
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont
from noto_parts import ADDITIONS, PARTS, check, original, rings, sha, unicode_map

from ..repertoire import FACES, decode, mapping
from . import VERSION, build, regional, sources


def font_data(otc, index, cache):
    """Preserve the complete glyph order, metrics, outlines and layout.

    Use WOFF 1 for both faces. The enlarged MJ face exceeds the 30 MiB
    decoded size accepted by some WOFF2 decoders, even with compact hmtx.
    Read the raw tables lazily to avoid reserialising either glyf or layout.
    """
    path = cache / f"{sha(otc)}-{FACES[index]}-web.woff"
    if not path.exists():
        with (
            TemporaryDirectory(dir=cache) as tmp,
            TTFont(otc, fontNumber=index, recalcTimestamp=False, lazy=True) as src,
        ):
            src.flavor = "woff"
            buf = Path(tmp) / "font.woff"
            src.save(buf)
            buf.replace(path)
    with (
        TTFont(otc, fontNumber=index, lazy=True) as src,
        TTFont(path, lazy=True) as web,
    ):
        check(web.flavor == "woff", "Expected WOFF")
        check(src.reader.tables.keys() == web.reader.tables.keys(), "Wrong WOFF tables")
        for tag in src.reader.tables:
            a, b = src.reader[tag], web.reader[tag]
            if tag == "head":
                # checkSumAdjustment is recalculated outside a collection.
                a, b = a[:8] + a[12:], b[:8] + b[12:]
            check(a == b, f"WOFF changed {tag}")
    return path


def rows(path):
    with path.open(encoding="utf8", newline="") as fp:
        yield from csv.DictReader(fp, delimiter="\t")


def comparison(row, maps, overrides):
    """Compare the selected release with the current local form and JP."""
    cp = int(row["source"], 16)
    ch, region, version = chr(cp), row["region"], row["version"]
    pair = [[ch, None, "jp"]]
    if version == regional.EARLIER:
        cid = maps[region][cp]
        if cid != maps["JP"][cp]:
            local = f"{ch} {region} {cid}"
            overrides[local] = (regional.CURRENT, cid)
            pair.append([local, None, "current"])
    source = " ".join((ch, region, row["cid"]))
    if version == regional.EARLIER:
        source += regional.EARLIER_MARK
    overrides[source] = (version, row["cid"])
    pair.append([source, None, "region"])
    return pair


def japanese_donors(recipes, overrides, maps):
    """Compare a component with the Japanese default in the same release."""
    japanese = {}
    for drawing in recipes.values():
        for donor, *_ in drawing:
            if donor not in overrides or donor in japanese:
                continue
            version, cid = overrides[donor]
            ch = donor[0]
            default = maps[version][ord(ch)]
            if default == cid:
                continue
            key = f"{ch} JP {default}"
            if version == regional.EARLIER:
                key += regional.EARLIER_MARK
            overrides[key] = (version, default)
            japanese[donor] = key
    return japanese


def components(root, folder):
    """Show whole original CFF contours; never substitute a related MJ code point."""
    recipes = {"湮\U000e0103": [["湮", [0, 1, 2], -8, 0], ["垔", None, "x"]]}
    for filename in ("parts-004.tsv", "parts.tsv"):
        for r in rows(root / "DATA" / filename):
            recipes[r["cp"]] = [
                [
                    r[key],
                    list(map(int, r[f"rings{i}"].split(","))),
                    int(r[f"x{i}"]),
                    int(r[f"y{i}"]),
                ]
                for i, key in enumerate(("first", "second"))
            ]
    for r in rows(root / "DATA/fitted.tsv"):
        parts = [[r["whole"], None, r["axis"]]]
        parts.insert(
            int(r["donor_side"]),
            [
                r["donor"],
                list(map(int, r["rings"].split(","))),
                int(r["dx"]),
                int(r["dy"]),
            ],
        )
        recipes[r["cp"]] = parts
    for c, pair in ADDITIONS.items():
        recipes[c] = [
            ["的*" if label == "的" else label, idx, dx, 0]
            if label != "丗"
            else [label, idx, "x"]
            for label, (idx, dx) in zip(pair, PARTS["Serif"][c], strict=True)
        ]
    overrides = {}
    for keys, parts in regional.recipes(rows(root / "DATA/parts-006.tsv")):
        drawing = []
        for row in parts:
            source = " ".join((row["donor"], row["region"], row["cid"]))
            if row["version"] == regional.EARLIER:
                source += regional.EARLIER_MARK
            overrides[source] = (row["version"], row["cid"])
            sel = row["rings"]
            selection = None if sel == "*" else list(map(int, sel.split(",")))
            if row["axis"] != "-":
                drawing.append([source, selection, row["axis"]])
            else:
                drawing.append([source, selection, int(row["x"]), int(row["y"])])
        for k in sources.group(keys):
            if k[0] < 0xF0000:
                recipes["".join(map(chr, k))] = drawing
    comparisons = {}
    paths = {}
    with original(folder, "Serif") as font, regional.previous(folder) as earlier:
        glyphs, cmap = font.getGlyphSet(), font.getBestCmap()
        files = {regional.CURRENT: glyphs, regional.EARLIER: earlier.getGlyphSet()}
        maps = regional.mappings(font, folder / "NotoSerifCJK-Regular.ttc")
        for row in rows(root / "DATA/regional.tsv"):
            if row["version"] != regional.EARLIER and row["region"] not in (
                "SC",
                "TC",
                "HK",
                "KR",
            ):
                continue
            pair = comparison(row, maps, overrides)
            for k in sources.group(row["keys"]):
                comparisons["".join(map(chr, k))] = pair
        japanese = japanese_donors(
            recipes,
            overrides,
            {regional.CURRENT: cmap, regional.EARLIER: earlier.getBestCmap()},
        )
        references = [(name, None) for name in sorted(set(japanese.values()))]
        for pair in (*recipes.values(), *comparisons.values(), references):
            for donor, selected, *_ in pair:
                if donor not in paths:
                    if donor in overrides:
                        version, cid = overrides[donor]
                        contours = rings(files[version][cid])
                    else:
                        contours = rings(glyphs[cmap[ord(donor[0])]])
                    if donor == "的*":
                        contours[0] = rings(
                            glyphs[unicode_map(font)[ord("的"), 0xE0101]]
                        )[0]
                    paths[donor] = []
                    for ops in contours:
                        pen = SVGPathPen(None)
                        replayRecording(ops, pen)
                        paths[donor].append(pen.getCommands())
                if selected is not None:
                    check(
                        0 <= min(selected) <= max(selected) < len(paths[donor]),
                        "Wrong contour range",
                    )
    return {
        "recipes": recipes,
        "paths": paths,
        "comparisons": comparisons,
        "japanese": japanese,
    }


def read_inventory(path, catalog=None):
    table = {}
    names = set()
    inputs = set()
    slots = set()
    other_assignments = {}
    replacements = []
    for row in rows(path):
        identifier = row["id"]
        check(
            re.fullmatch(r"(?:MJ|GJ)[0-9]{6}", identifier) and identifier not in names,
            "Invalid administrative ID",
        )
        names.add(identifier)
        primary = row["sequence"]
        aliases = row.get("other_inputs", "")
        choices = [primary] + (aliases.split(" | ") if aliases else [])
        for seq in choices:
            choice = identifier[:2], seq
            check(choice not in inputs, "Duplicate administrative input")
            inputs.add(choice)
            points = tuple(map(decode, seq.split()))
            check(
                1 <= len(points) <= 2
                and all(
                    0 <= c <= 0x10FFFF and not 0xD800 <= c <= 0xDFFF for c in points
                )
                and not (
                    0xFE00 <= points[0] <= 0xFE0F or 0xE0100 <= points[0] <= 0xE01EF
                )
                and (
                    len(points) == 1
                    or 0xFE00 <= points[1] <= 0xFE0F
                    or 0xE0100 <= points[1] <= 0xE01EF
                )
                and seq == " ".join(f"U+{c:04X}" for c in points),
                "Invalid administrative sequence",
            )
        gid = row["gid"]
        check(gid.isdecimal() and 0 < int(gid) < 65536, "Unexpected glyph ID")
        slot = identifier[:2], int(gid)
        check(slot not in slots, "Duplicate administrative slot")
        slots.add(slot)
        sources.verify_sources([(row["method"], identifier)], slot[0])
        if row.get("method_004") == "base":
            replacements.append(identifier)
        table[identifier[:2], primary] = (int(gid), row["method"], identifier)
        for alias in choices[1:]:
            other_assignments[identifier[:2], alias] = (int(gid), identifier)
    check(len(names) == 68549, "Missing administrative IDs")
    if catalog is not None:
        catalog.update(
            other_assignments=other_assignments,
            replacements=replacements,
            covered=len(table),
        )
    return table


def index(root, otc, inventory=None, pixels=None):
    """Keep each alias linked to its glyph but label individual IVS records."""
    catalog = {}
    identifiers = read_inventory(inventory, catalog) if inventory else {}
    aliases = catalog.pop("other_assignments", {})
    var = {r["sequence"]: r["registry_id"] for r in rows(root / "DATA/variations.tsv")}
    by_pup = {p: k for k, p in sources.read_tables().items()}
    tables = {}
    glyphs = []
    for i, tag in enumerate(FACES):
        with TTFont(otc, fontNumber=i, lazy=True) as f:
            tables[tag] = {k: f.getGlyphID(n) for k, n in mapping(f).items()}
    for r in rows(root / "DATA/Serif.tsv"):
        gid, method, source = int(r["gid"]), r["method"], r["source"]
        keys = []
        for s in r["keys"].split(" | "):
            k = tuple(decode(t) for t in s.split())
            check(tables[r["face"]].pop(k) == gid, f"Wrong review slot for {s}")
            if r["face"] == "GJ" and method == "space":
                continue
            if len(k) > 1:
                label = var.pop(s)
            elif method == "gj-original":
                label = source
            else:
                label = ""
            assignment = identifiers.pop((r["face"], s), None)
            # An alternate input can have its own registry label. Check its
            # destination without replacing that label with the primary ID.
            alias = aliases.pop((r["face"], s), None)
            if alias:
                check(alias[0] == gid, f"Alias mismatch for {alias[1]}")
            if assignment:
                actual, origin, name = assignment
                check(
                    (actual, origin) == (gid, method) and label in ("", name),
                    f"Inventory mismatch for {name}",
                )
                label = name
            keys.append(["".join(map(chr, k)), label])
            if len(k) == 1 and k[0] in by_pup:
                keys.insert(0, ["".join(map(chr, by_pup.pop(k[0]))), "ccmp"])
        if keys:
            glyphs.append([gid, method, source, keys])
    check(
        not (identifiers or aliases or var or by_pup or any(tables.values())),
        "Incomplete glyph index",
    )
    extra = set()
    for r in rows(root / "DATA/unencoded.tsv"):
        if not r["purpose"].startswith("ccmp "):
            continue
        k = tuple(decode(v) for v in r["purpose"].split()[1:])
        check(r["face"] == "MJ" and k not in extra, "Wrong kana composition")
        extra.add(k)
        glyphs.append(
            [int(r["gid"]), r["method"], r["source"], [["".join(map(chr, k)), "ccmp"]]]
        )
    check(extra == set(sources.VOICED), "Incomplete voiced kana")
    review = []
    if pixels:
        path = pixels / "pixel-review.tsv"
        info = json.loads((pixels / "pixel-review.json").read_text(encoding="utf8"))
        check(
            info["proof"] == sha(otc) and info["review_sha256"] == sha(path),
            "Pixel review belongs to another collection",
        )
        by_pair = {}
        for r in rows(path):
            ids = (int(r["gid_a"]), int(r["gid_b"]))
            by_pair.setdefault(ids, set()).add(int(r["px"]))
        review = [[a, b, sorted(px)] for (a, b), px in by_pair.items()]
    return {"glyphs": glyphs, "review": review, **catalog}


def generate(root, dest, cache, folder=None, inventory=None, pixels=None):
    for line in (root / "SHA256SUMS.txt").read_text(encoding="utf8").splitlines():
        digest, name = line.split("  ", 1)
        path = root / name
        check(
            path.resolve().is_relative_to(root.resolve()) and sha(path) == digest,
            f"Changed {name}",
        )
    qa = json.loads((root / "QA.json").read_text(encoding="utf8"))
    check(qa["version"] == VERSION, "Wrong study version")
    otc = root / build.FONT
    check(sha(otc) == qa["sha256"], "Wrong collection")
    cache.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(max_workers=2) as pool:
        faces = {
            tag: pool.submit(font_data, otc, i, cache) for i, tag in enumerate(FACES)
        }
        data = index(root, otc, inventory, pixels)
        if folder:
            details = components(root, folder)
            targets = {
                text
                for _, method, source, keys in data["glyphs"]
                if sources.reassembled(method, source)
                for text, _ in keys
                if ord(text[0]) < 0xF0000
            }
            check(details["recipes"].keys() == targets, "Incomplete component plates")
            data.update(details)
        font_files = {tag: future.result() for tag, future in faces.items()}
    text = (sources.HERE / "review.html").read_text(encoding="utf8")
    notices = []
    for path in sorted(root.rglob("*.txt")):
        if path.name not in ("README.txt", "SHA256SUMS.txt"):
            notices.append(
                path.relative_to(root).as_posix()
                + "\n\n"
                + path.read_text(encoding="utf8")
            )
    substitutions = {
        "INPUT_IDS": "MJ 番号" if inventory else "異体字列の MJ 番号",
        "ID_SCOPE": "行政事務標準文字の MJ・GJ 番号と JB1908"
        if inventory
        else "収録した IVS の MJ・JB 番号と GJ 番号",
        "VERSION": VERSION,
        "TITLE": build.names(0)[1]["ja"],
        "SCALARS": f"{qa['distinct_scalars']:,}",
        "VARIANTS": f"{qa['faces']['MJ']['variations']:,}",
        "NOTICES": html.escape("\n\n".join(notices)),
        "INDEX": json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace(
            "<", "\\u003c"
        ),
    }
    for tag, font in font_files.items():
        substitutions[tag] = base64.b64encode(font.read_bytes()).decode("ascii")
    for tag, value in substitutions.items():
        token = "@@" + tag + "@@"
        check(token in text, f"Unused parameter {tag}")
        text = text.replace(token, value)
    check("@@" not in text, "Missing HTML data")
    dest.parent.mkdir(exist_ok=True, parents=True)
    with dest.open("x", encoding="utf8") as fp:
        fp.write(text)
    print(dest, sha(dest), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="verified directory")
    parser.add_argument("dest", type=Path, help="output .html")
    parser.add_argument("--cache", type=Path, help="optional WOFF cache")
    parser.add_argument(
        "--noto",
        type=Path,
        help="include coloured component plates from the pinned CJK cache",
    )
    parser.add_argument(
        "--inventory",
        type=Path,
        help="checked coverage TSV, enables all available MJ numbers",
    )
    parser.add_argument(
        "--pixels",
        type=Path,
        help="optional pixel-review directory from the screen audit",
    )
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        generate(
            args.root,
            args.dest,
            args.cache or Path(tmp),
            args.noto,
            args.inventory,
            args.pixels,
        )


if __name__ == "__main__":
    main()
