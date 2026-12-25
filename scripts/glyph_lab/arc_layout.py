"""Check the actual OTC and the three reversible TTF members."""

import argparse
import subprocess
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

import uharfbuzz as hb
from arc_build import COUNTS, GROUPS, LIMIT, PEAK, SOURCE, UPM, title
from check_duo_otc import layout
from compact_collection import inspect
from compact_layout import WEIGHTS, font
from fit_roster import require
from fontTools.ttLib import TTFont
from pan_plan import digest, reach, store, vertical


def verify_shaping(f, ref, seqs):
    tally = Counter()
    worst = []
    for w in WEIGHTS:
        f.set_variations({"wght": w})
        ref.set_variations({"wght": w})
        for ttb in (False, True):
            for seq in seqs:
                a, b = layout(f, seq, ttb), layout(ref, seq, ttb)
                if len(a) != len(b) or any(i[0] != j[0] for i, j in zip(a, b)):
                    raise ValueError(f"changed GIDs for {seq} at {w}, vertical={ttb}: {a} vs {b}")
                peak = max((abs(x - y) for i, j in zip(a, b) for x, y in zip(i[1:], j[1:])), default=0)
                tally[peak] += 1
                if peak > 4 and len(worst) < 4:
                    worst.append([seq, w, ttb, a, b])
    require(not worst, f"position difference above one 4096-em unit {worst}")
    return dict(sorted(tally.items()))


def clean(ots, path, component, idx, seqs):
    with TemporaryDirectory() as tmp:
        data = []
        for original, args in ((component, []), (path, [str(idx)])):
            dest = Path(tmp) / "result.ttf"
            proc = subprocess.run(
                [str(ots), str(original), str(dest), *args], capture_output=True, text=True
            )
            require(
                proc.returncode == 0, f"OTS {original} {args}: {proc.stderr[:1000]} {proc.stdout[:1000]}"
            )
            with TTFont(dest, lazy=True) as f:
                require(
                    all(s in f for s in ("glyf", "gvar", "avar", "fvar", "STAT")),
                    "sanitizer dropped variations",
                )
                require(reach(f) == seqs, "sanitizer dropped sequences")
            data.append((proc.stdout + proc.stderr).strip())
            dest.unlink()
    return data


def verify_face(path, old, style, idx, seg, ots):
    tag = GROUPS[idx]
    with TTFont(old, fontNumber=idx, lazy=True) as ref, TTFont(path, fontNumber=idx, lazy=True) as f:
        seqs = reach(ref)
        vert = vertical(ref)
        require(seqs == reach(f) and vertical(f) == vert, "different mappings")
        for t in ("cmap", "GSUB", "fvar", "STAT"):
            require((t in f) == (t in ref) and (t not in f or f.reader[t] == ref.reader[t]), "changed " + t)
        require(("GPOS" in ref) == ("GPOS" in f), "missing positioning")
        n = f["maxp"].numGlyphs
        require(ref["maxp"].numGlyphs == n == COUNTS[idx], "GID count")
        require(f["head"].unitsPerEm == UPM and f["head"].flags & 2, "grid")
        require(not any(t in f for t in ("CFF2", "prep", "fpgm", "cvt ")), "unintended hints or cubic data")
        require(f["name"].getDebugName(1) == title(style, tag), "name")
        require("SIL Open Font License" in f["name"].getDebugName(13), "missing license")
        require(f["avar"].segments["wght"][5461 / 16384] == PEAK[style] / 16384, "wrong avar")
        (axis,) = f["fvar"].axes
        require(
            (axis.axisTag, axis.minValue, axis.defaultValue, axis.maxValue) == ("wght", 300, 400, 700),
            "axis",
        )
        require(
            [s.coordinates["wght"] for s in f["fvar"].instances] == [300, 400, 500, 600, 700], "instances"
        )
        advances = {}
        for t in ("hmtx", "vmtx"):

            def values(font):
                matrix = font[t].metrics
                return [matrix[name][0] for name in font.getGlyphOrder()]

            deltas = Counter((4 * x - y) for x, y in zip(values(f), values(ref), strict=True))
            require(all(-2 <= x <= 2 for x in deltas), "incorrect advances")
            advances[t] = dict(sorted(deltas.items()))
        lengths = {k: e.length for k, e in f.reader.tables.items()}
    filename = title(style, tag).replace(" ", "") + "-VF.ttf"
    part = path.parent / filename
    require(digest(part) == seg["sha256"], "non-reversible split")
    ots_result = clean(ots, path, part, idx, seqs)
    positions = verify_shaping(font(path, idx), font(old, idx), seqs)
    print(style, tag, n, len(seqs), positions, flush=True)
    return dict(
        group=tag,
        glyphs=n,
        sequences=len(seqs),
        variationSequences=sum(len(k) > 1 for k in seqs),
        vertical=len(vert),
        sha256=seg["sha256"],
        bytes=lengths,
        advances=advances,
        ots=ots_result,
        shaping=positions,
    )


def verify(path, old, style, ots, output):
    require(digest(old) == SOURCE[style] and path.stat().st_size <= LIMIT, "source or size")
    parts = inspect(path)
    require(len(parts) == 3, "expected three faces")
    rows = [verify_face(path, old, style, i, parts[i], ots) for i in range(3)]
    store(
        output,
        dict(
            file=path.name,
            style=style,
            bytes=path.stat().st_size,
            sha256=digest(path),
            source=SOURCE[style],
            harfbuzz=hb.version_string(),
            weights=WEIGHTS,
            faces=rows,
        ),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("path", "old", "style", "ots", "output"):
        p.add_argument(arg, type=str if arg == "style" else Path)
    verify(**vars(p.parse_args()))
