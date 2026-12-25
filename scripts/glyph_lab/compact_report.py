"""Summarize the uncompressed Duo releases. Fail closed on glyph loss or QA regressions."""

import argparse
import ctypes
import hashlib
import struct
from pathlib import Path

import freetype as ft
import numpy as np
from fontTools.ttLib import TTFont

from compact_choose import WEIGHTS, measurements
from compact_collection import inspect
from fit_compact import COMPACT
from fit_roster import SPACES, require
from pan_plan import digest, reach, read, store

VARIANTS = ("Compact", "Screen")
GROUPS = ("MJ", "GJ")
ORIGINALS = ("ipamjm.ttf", "acgjm.ttf")


def points(file, face):
    font = ft.Face(str(file), index=face)
    bits = hashlib.sha256()
    counts = [0, 0]
    for gid in range(font.num_glyphs):
        font.load_glyph(gid, ft.FT_LOAD_NO_SCALE | ft.FT_LOAD_NO_HINTING | ft.FT_LOAD_NO_BITMAP)
        o = font.glyph._FT_GlyphSlot.contents.outline
        counts[0] += o.n_points
        counts[1] += o.n_contours
        bits.update(struct.pack("<II", o.n_points, o.n_contours))
        bits.update(ctypes.string_at(o.points, o.n_points * ctypes.sizeof(ft.FT_Vector)))
        bits.update(ctypes.string_at(o.contours, o.n_contours * ctypes.sizeof(ctypes.c_short)))
        bits.update(ctypes.string_at(o.tags, o.n_points))
    return dict(
        points=counts[0],
        contours=counts[1],
        mean_points=counts[0] / font.num_glyphs,
        mean_contours=counts[1] / font.num_glyphs,
        outline_digest=bits.hexdigest(),
    )


def parameters(path, index=0, *, aliases=()):
    with TTFont(path, lazy=True, fontNumber=index) as f:
        seqs = reach(f)
        data = dict(
            file=path.name,
            face=index,
            bytes=path.stat().st_size,
            sha256=digest(path),
            family=f["name"].getDebugName(1),
            version=f["name"].getDebugName(5),
            glyphs=f["maxp"].numGlyphs,
            sequences=len(seqs),
            ivs=sum(len(k) > 1 for k in seqs),
            units=f["head"].unitsPerEm,
            weight=f["OS/2"].usWeightClass,
            axes={a.axisTag: [a.minValue, a.defaultValue, a.maxValue] for a in f["fvar"].axes}
            if "fvar" in f
            else {},
            tables={t: r.length for t, r in f.reader.tables.items()},
        )
        if "glyf" in f:
            glyf = f.reader["glyf"]
            count = 0
            expected = dict(aliases)
            offsets = f["loca"].locations
            for gid, (pos, end) in enumerate(zip(offsets, offsets[1:])):
                if pos == end:
                    continue
                (n,) = struct.unpack_from(">h", glyf, pos)
                if gid in expected:
                    ref = expected.pop(gid)
                    require(
                        n == -1
                        and end - pos == 16
                        and 0 < ref < gid
                        and struct.unpack_from(">HHbb", glyf, pos + 10) == (2, ref, 0, 0)
                        and struct.unpack_from(">h", glyf, offsets[ref])[0] > 0,
                        "invalid glyph alias",
                    )
                    continue
                require(n > 0, "unexpected composite or zero contours")
                count += struct.unpack_from(">H", glyf, pos + 10 + 2 * n)[0]
            require(not expected, "missing glyph alias")
            data["instruction_bytes"] = count
        data.update(points(path, index))
        return data


def axes(path, active):
    a = np.loadtxt(path, skiprows=1)
    require(np.array_equal(a[:, 0], np.arange(len(active))), "missing axis measurements")
    require(np.array_equal((a[:, 11] > 0) & (a[:, 0] > 0), active), "wrong audit population")
    require(not a[:, 4:10].any(), "new crossing, winding change, changed metrics or area loss")
    require(np.all(np.diff(a[active, 10:], axis=1) > 0), "stalled named weight")
    return dict(
        glyphs=len(a),
        visible=int(active.sum()),
        weights=[300, 700],
        step=1,
        default_contacts=int(np.count_nonzero(a[:, 3])),
        additional_contacts=0,
        winding_changes=0,
        metric_changes=0,
        area_reversals=0,
        named_weight_stalls=0,
    )


def rasters(folder, variant, group, active):
    hinted = variant == "Screen"
    sizes = (12, 14, 16, 20, 24, 32, 48) if hinted else (16, 24, 48, 128)
    ids = np.flatnonzero(active)
    results = []
    for px in sizes:
        data = measurements(folder / f"{variant}-{group}-{px}-{int(hinted)}.bin")[:, active]
        require(not data["blank"].any(), "lost visible image")
        score = data["iou"].astype(float) / 65534
        require(score.max() <= 1.0, "missing raster")
        weights = []
        for j, w in enumerate(WEIGHTS):
            v = score[j, :, 0]
            eq = int(np.count_nonzero(data[j]["same"] & 2))
            if w == 400 and not hinted and px == 128:
                require(eq == len(ids), "default raster differs")
            ink = data["ink"][j]
            weights.append(
                dict(
                    wght=w,
                    mean_vs_v010=v.mean(),
                    p01_vs_v010=np.percentile(v, 1),
                    min_vs_v010=v.min(),
                    worst_gid=int(ids[v.argmin()]),
                    mean_vs_source=score[j, :, 1].mean(),
                    v010_vs_source=score[j, :, 2].mean(),
                    identical_to_source=eq,
                    ink_vs_v010=ink[:, 0].sum() / ink[:, 1].sum(),
                    counter_differences_vs_v010=int(
                        np.count_nonzero(data["holes"][j, :, 0] != data["holes"][j, :, 1])
                    ),
                )
            )
        ink = data["ink"][:, :, 0].astype(float)
        drops = np.any(ink[1:] < ink[:-1] * 0.98, axis=0)
        results.append(
            dict(px=px, visible=len(ids), blank=0, ink_drop_over_2pct=int(drops.sum()), weights=weights)
        )
    return results


def summarize(fonts, work, output):
    bundle = work / "bundle"
    quality = work / "quality"
    results = dict(freetype=ft.version(), groups={}, variants={})
    for name in ORIGINALS + ("duo.otc",):
        require(digest(fonts / name) == COMPACT[name], "unexpected font " + name)
    for v in VARIANTS:
        file = bundle / f"BunsenMincho-Duo-{v}-VF.otc"
        token = digest(file)
        require(
            token == COMPACT[v.lower() + ".otc"] and file.stat().st_size <= 128_000_000, "wrong collection"
        )
        layout = read(quality / f"{v}-layout.json")
        pango = read(quality / f"Pango-{v}/layout.json")
        require(
            layout["font"] == token == pango["font"] and pango["gj_per_weight"] == 9420, "mismatched proof"
        )
        results["variants"][v] = dict(
            bytes=file.stat().st_size,
            sha256=token,
            faces=inspect(file),
            reduction=1 - file.stat().st_size / (fonts / "duo.otc").stat().st_size,
        )
    for i, g in enumerate(GROUPS):
        original = parameters(fonts / ORIGINALS[i])
        previous = parameters(fonts / "duo.otc", i)
        active = np.ones(previous["glyphs"], dtype=bool)
        active[[0, *SPACES[i]]] = False
        row = dict(source=original, previous=previous, axis=axes(work / f"health/{g}-1-1.tsv", active))
        gvar = set()
        for v in VARIANTS:
            file = bundle / f"BunsenMincho-Duo-{v}-VF.otc"
            shape = parameters(file, i)
            require(
                shape["outline_digest"] == original["outline_digest"], "altered points, flags or contours"
            )
            require(shape["axes"] == previous["axes"] == {"wght": [300, 400, 700]}, "weight range")
            with TTFont(file, fontNumber=i, lazy=True) as tested:
                gvar.add(hashlib.sha256(tested.reader["gvar"]).hexdigest())
            row[v] = dict(parameters=shape, rasters=rasters(quality, v, g, active))
        require(len(gvar) == 1, "screen deltas changed")
        results["groups"][g] = row
        print(g, row["axis"], flush=True)
    store(output, results)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("fonts", "work", "output"):
        p.add_argument(name, type=Path)
    summarize(**vars(p.parse_args()))
