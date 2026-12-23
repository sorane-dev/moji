"""Exhaustively compare character mapping and shaping, including vertical GSUB."""

import argparse
import subprocess
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

import uharfbuzz as hb
from fontTools.ttLib import TTFont

from check_duo_otc import layout
from compact_collection import inspect
from fit_roster import PIN, require
from pan_plan import digest, reach, store, vertical

GRID = 16384
WEIGHTS = (300, 400, 473, 500, 600, 700)
NAMES = ("MJ", "GJ", "EX")


def widths(group, seq, old, active, ttb):
    if [g[0] for g in old] != [g[0] for g in active]:
        raise ValueError(f"shaping mismatch {group} {seq} {ttb} {old} {active}")
    peak = 0
    for a, b in zip(old, active, strict=True):
        delta = tuple(v - u for u, v in zip(a[1:], b[1:], strict=True))
        if not any(delta):
            continue
        if group == "GJ":
            # The v0.10 vertical origin was 14418/16384, and space was
            # 4588/16384 wide. Nearest units on the original 2048 grid.
            if ttb and delta == (0, 0, -2 if a[0] == 1 else 0, 2):
                peak = max(peak, 2)
                continue
            if not ttb and a[0] == 1 and delta == (4, 0, 0, 0):
                peak = max(peak, 4)
                continue
        raise ValueError(f"position mismatch {group} {seq} {ttb} {a} {b} {delta}")
    return peak


def font(path, idx):
    f = hb.Font(hb.Face(hb.Blob.from_file_path(str(path)), idx))
    f.scale = GRID, GRID
    return f


def check_one(path, idx, original, seg, root, ots):
    group = NAMES[idx]
    with TTFont(path, fontNumber=idx, lazy=True) as f, TTFont(original, fontNumber=idx, lazy=True) as old:
        seqs = reach(f)
        require(seqs == reach(old) and vertical(f) == vertical(old), f"{group} mappings changed")
        n = f["maxp"].numGlyphs
        require(old["maxp"].numGlyphs == n, "lost GID")
        fv = f["fvar"]
        (axis,) = fv.axes
        require(
            (axis.axisTag, axis.minValue, axis.defaultValue, axis.maxValue) == ("wght", 300, 400, 700),
            "axis",
        )
        require([i.coordinates["wght"] for i in fv.instances] == [300, 400, 500, 600, 700], "instances")
        names = f["name"]
        family = names.getDebugName(1)
        license_text = names.getDebugName(13)
        require(
            "IPA Font License" in license_text
            if group == "MJ"
            else "SIL Open Font License" in license_text,
            "missing license",
        )
        require(f["head"].unitsPerEm == 2048 and "gvar" in f and "glyf" in f, "wrong quadratic format")
        require(f["head"].flags & 2, "uncontrolled LSB")
        metrics = {tag: rec.length for tag, rec in f.reader.tables.items()}
        hinted = "fpgm" in f
        require(hinted == ("prep" in f) == ("cvt " in f), "partial hint tables")
        if hinted:
            source = root / ("ipamjm.ttf" if group == "MJ" else "acgjm.ttf")
            require(digest(source) == PIN[source.name], "unexpected source")
            with TTFont(source, lazy=True) as src:
                for tag in ("glyf", "loca", "fpgm", "prep", "cvt ", "gasp"):
                    require(f.reader[tag] == src.reader[tag], "altered hints " + tag)
    with TemporaryDirectory() as temp:
        output = Path(temp) / "font.ttf"
        component = next(p for p in path.parent.glob("*.ttf") if digest(p) == seg["sha256"])
        result = subprocess.run(
            [str(ots), str(component), str(output)], text=True, capture_output=True, check=True
        )
        with TTFont(output, lazy=True) as clean:
            require(all(k in clean for k in ("gvar", "avar", "STAT", "fvar")), "dropped axes after OTS")
            require(reach(clean) == seqs, "lost mapping after OTS")
    shaper, ref = font(path, idx), font(original, idx)
    counts = Counter()
    for w in WEIGHTS:
        shaper.set_variations({"wght": w})
        ref.set_variations({"wght": w})
        for ttb in (False, True):
            for seq in seqs:
                before = layout(ref, seq, ttb)
                now = layout(shaper, seq, ttb)
                diff = widths(group, seq, before, now, ttb)
                counts[str(diff)] += 1
        print(group, w, dict(counts), flush=True)
    return dict(
        name=family,
        group=group,
        glyphs=n,
        sequences=len(seqs),
        ivs=sum(len(k) > 1 for k in seqs),
        weights=WEIGHTS,
        positions=counts,
        bytes=metrics,
        screen=hinted,
        ots=(result.stdout + result.stderr).strip(),
        sha256=seg["sha256"],
    )


def verify(root, path, ots, output):
    old = root / "duo.otc"
    require(digest(old) == PIN["duo.otc"], "wrong reference")
    require(path.stat().st_size <= 128_000_000, "collection size")
    contents = inspect(path)
    require(len(contents) == 2, "expected an independent two-face collection")
    report = [check_one(path, i, old, s, root, ots) for i, s in enumerate(contents)]
    store(output, dict(font=digest(path), hb=hb.version_string(), layout_grid=GRID, faces=report))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "path", "ots", "output"):
        p.add_argument(name, type=Path)
    verify(**vars(p.parse_args()))
