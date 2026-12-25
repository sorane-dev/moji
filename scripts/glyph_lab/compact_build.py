"""Build reversible Duo Compact OTCs from the two originals and v0.10.0."""

import argparse
from pathlib import Path

from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.tables.DefaultTable import DefaultTable

from compact_collection import combine
from fit_roster import PIN, require
from pan_plan import digest, reach, store

RELEASE = "0.11.0"
DATE = 3880915200  # fixed for reproducible sfnt headers


def raw(font, tag, blob):
    table = DefaultTable(tag)
    table.data = blob
    font[tag] = table


def rename(table, group, hinted):
    line = "Duo " if group == "MJ" else ""
    family = f"Bunsen Mincho {line}{group}"
    jp = "文選明朝 " + ("二面版 " if group == "MJ" else "") + group
    variant = "Screen" if hinted else "Compact"
    new = f"Bunsen Mincho {line}{variant} {group}"
    local = (
        "文選明朝 " + ("二面版 " if group == "MJ" else "") + ("画面版 " if hinted else "軽量版 ") + group
    )
    for n in table.names:
        value = n.toUnicode()
        value = value.replace("0.10.0", RELEASE).replace(family, new).replace(jp, local)
        value = value.replace(family.replace(" ", ""), new.replace(" ", ""))
        n.string = value.encode(n.getEncoding())
    return new


def build(ref, collection, group, root, out, hinted):
    idx = int(group == "GJ")
    with (
        TTFont(ref, recalcBBoxes=False, recalcTimestamp=False, lazy=True) as f,
        TTFont(collection, fontNumber=idx, lazy=True) as teacher,
    ):
        order = f.getGlyphOrder()
        num = f["maxp"].numGlyphs
        with (root / "boxes.tsv").open() as file:
            units, count, peak = map(int, file.readline().split())
        require(units == 2048 and count == num == teacher["maxp"].numGlyphs, "wrong glyphs")
        # Reuse the complete layout from each original at its original
        # scale, including the MJ vertical metrics. v0.10's cmap adds eight
        # registered sequences; its glyph IDs are the original IDs.
        expected = reach(teacher)
        name = teacher["name"]
        family = rename(name, group, hinted)
        f["name"] = name
        head = f["head"]
        head.modified = DATE
        head.fontRevision = 0.11
        f["OS/2"].achVendID = "MOJI"
        if idx:
            # The published GJ face changed .notdef and the two spaces.
            # Round half-up on the 2048 grid. No visible advance changes.
            for gid in (0, 1):
                a, b = f["hmtx"][order[gid]]
                width = teacher["hmtx"][teacher.getGlyphOrder()[gid]][0]
                f["hmtx"][order[gid]] = (int((width + 4) // 8), b)
        if not hinted:
            for tag in ("prep", "cvt ", "fpgm", "gasp"):
                if tag in f:
                    del f[tag]
            head.flags = 3
            head.indexToLocFormat = 1
            m = f["maxp"]
            m.maxZones = 1
            m.maxTwilightPoints = m.maxStorage = m.maxFunctionDefs = m.maxInstructionDefs = 0
            m.maxStackElements = m.maxSizeOfInstructions = 0
            for tag in ("glyf", "loca"):
                raw(f, tag, (root / tag).read_bytes())
        for tag in ("fvar", "STAT", "cmap"):
            raw(f, tag, teacher.reader[tag])
        # v0.10 uses post 3.0 and provides GID labels in sources.tsv.
        # Keep that arrangement; do not duplicate 70,000 names in post.
        raw(f, "post", b"\0\3\0\0" + f.reader["post"][4:32])
        raw(f, "gvar", (root / "gvar").read_bytes())
        if peak != 5461:
            # Map the learned positive-axis knee to the shared gvar tuple.
            f["fvar"] = teacher["fvar"]
            f["avar"] = avar = newTable("avar")
            avar.segments = {"wght": {-1.0: -1.0, 0.0: 0.0, 5461 / 16384: peak / 16384, 1.0: 1.0}}
        target = out / (family.replace(" ", "") + "-VF.ttf")
        f.save(target, reorderTables=False)
    with TTFont(target, lazy=True) as test:
        require(reach(test) == expected and test["maxp"].numGlyphs == num, "changed character coverage")
    print(target, target.stat().st_size, flush=True)
    return target


def make(fonts, root, out, hinted=False):
    out.mkdir(parents=True, exist_ok=True)
    files = []
    for key in ("duo.otc", "ipamjm.ttf", "acgjm.ttf"):
        require(digest(fonts / key) == PIN[key], f"wrong source {key}")
    for group, file in [("MJ", "ipamjm.ttf"), ("GJ", "acgjm.ttf")]:
        files.append(build(fonts / file, fonts / "duo.otc", group, root / group, out, hinted))
    variant = "Screen" if hinted else "Compact"
    dest = out / ("BunsenMincho-Duo-" + variant + "-VF.otc")
    rows = combine(files, dest)
    report = dict(bytes=dest.stat().st_size, sha256=digest(dest), faces=rows)
    store(dest.with_suffix(".json"), report)
    print(dest, report["bytes"], report["sha256"], flush=True)
    return dest


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("fonts", "root", "out"):
        p.add_argument(name, type=Path)
    p.add_argument("--hinted", action="store_true")
    make(**vars(p.parse_args()))
