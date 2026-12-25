"""Encode exact repeats as one-component composites within a single face.

A match requires the entire glyf record, the entire gvar record and the
two metric pairs to be identical. Each target refers directly to a simple
glyph at an earlier index, offset (0,0), with its own phantom points.
"""

from struct import pack, unpack_from

import numpy as np
from fit_roster import require


def share(tables, metrics):
    n = len(metrics)
    shape, loc, variation = (tables[t] for t in ["glyf", "loca", "gvar"])
    # The compact encoder always emits long offsets and a global peak table.
    require(unpack_from(">HH", variation, 12) == (n, 1), "not the compact gvar layout")
    start = unpack_from(">I", variation, 16)[0]
    require(start == 26 + (n + 1) * 4, "unexpected variation header")
    before = np.frombuffer(loc, ">u4")
    var = np.frombuffer(variation, ">u4", n + 1, 20)
    for a, limit in [(before, len(shape)), (var, len(variation) - start)]:
        require(
            len(a) == n + 1 and a[0] == 0 and a[-1] == limit and (a[1:] >= a[:-1]).all(), "invalid offsets"
        )
    seen = {}
    saved = 0
    pairs = []
    glyf = bytearray()
    gvar = bytearray()
    offsets = [(0, 0)]
    for i, measure in enumerate(metrics):
        g = shape[before[i] : before[i + 1]]
        v = variation[start + int(var[i]) : start + int(var[i + 1])]
        if i and g:
            require(unpack_from(">h", g)[0] > 0, "expected only simple glyphs")
            ref = seen.setdefault((g, v, measure), i)
            if ref != i and len(g) + len(v) > 16:
                pairs.append((i, ref))
                saved += len(g) + len(v) - 16
                g = b"\xff\xff" + g[2:10] + pack(">HHbb", 2, ref, 0, 0)
                v = b""
        glyf.extend(g)
        gvar.extend(v)
        offsets.append((len(glyf), len(gvar)))
    offsets = np.array(offsets, dtype=">u4")
    result = dict(
        glyf=bytes(glyf),
        loca=offsets[:, 0].tobytes(),
        gvar=variation[:20] + offsets[:, 1].tobytes() + variation[20 + 4 * (n + 1) : start] + bytes(gvar),
    )
    require(sum(map(len, tables.values())) - sum(map(len, result.values())) == saved, "bad byte count")
    return result, dict(saved=saved, pairs=pairs)


def deduplicate(f, order, bounds, tables):
    matrices = f["hmtx"].metrics, f["vmtx"].metrics
    data, report = share(tables, [(matrices[0][key], matrices[1][key]) for key in order])
    if report["pairs"]:
        alias = [i for i, _ in report["pairs"]]
        mp = f["maxp"]
        mp.maxCompositePoints = int(bounds[alias, 5].max())
        mp.maxCompositeContours = int(bounds[alias, 4].max())
        mp.maxComponentElements = mp.maxComponentDepth = 1
    return data, report


def verify_aliases(file):
    """Check the assembled variable composite and its simple donor at every integer wght."""
    import ctypes as c

    import freetype as ft
    from pan_plan import digest, read

    meta = read(file.with_suffix(".json"))
    require(meta["sha256"] == digest(file), "wrong collection")
    flags = ft.FT_LOAD_NO_HINTING | ft.FT_LOAD_NO_BITMAP

    def load(face, gid):
        face.load_glyph(gid, flags)
        slot = face.glyph
        path = slot.outline._FT_Outline
        m = slot.metrics._FT_Glyph_Metrics
        return (
            c.string_at(path.points, c.sizeof(ft.FT_Vector) * path.n_points),
            c.string_at(path.tags, path.n_points),
            c.string_at(path.contours, c.sizeof(c.c_short) * path.n_contours),
            c.string_at(c.addressof(m), c.sizeof(m)),
        )

    total = 0
    for i, group in enumerate(("MJ", "GJ", "EX")):
        pairs = meta["aliases"][group]["pairs"]
        if not pairs:
            continue
        f = ft.Face(str(file), index=i)
        f.set_pixel_sizes(0, f.units_per_EM)
        for weight in range(300, 701):
            f.set_var_design_coords([weight])
            for gid, donor in pairs:
                require(load(f, gid) == load(f, donor), f"{group} {gid} alias mismatch at {weight}")
                total += 1
    return total
