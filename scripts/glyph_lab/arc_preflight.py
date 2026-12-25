"""Use the decoded font as feedback to the outline search.

Checking the swept quadratics in design space does not account for
rounding in the rasterizer. Audit the provisional *OTC*, then try all
available alternatives for any problem glyph in a small temporary font.
Re-solve the byte budget with unsafe options removed. Final QA still
reads every glyph of the shipped OTC at every integer weight.
"""

from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from arc_batch import HEADER
from arc_build import PEAK, UPM, variation_map
from arc_recipe import run
from compact_build import DATE, raw
from fit_roster import require
from fontTools.fontBuilder import FontBuilder


def failures(path, gids, rows):
    a = np.loadtxt(path, skiprows=1, ndmin=2)
    require(
        a.shape == (len(gids), 15) and np.array_equal(a[:, 0], rows) and np.isfinite(a).all(),
        "incomplete trial audit",
    )
    # Use the original GID even when the temporary font contains several
    # candidates for a single character. GID zero is the .notdef box.
    active = (np.asarray(gids) > 0) & (a[:, 1] > 0)
    stalled = active & (np.diff(a[:, 10:], axis=1) <= 0).any(axis=1)
    return (a[:, 3:10] != 0).any(axis=1) | stalled


def swept(source, mid, path, tools, n, margin):
    run(tools / "arc_sweep", source, mid, path, margin)
    flags = np.loadtxt(path, dtype=int, skiprows=1, ndmin=2, usecols=(0, 1))
    require(np.array_equal(flags[:, 0], np.arange(n)), "incomplete interval check")
    return flags[:, 1] != 0


def check(file, idx, tools, path, mask, master, margin):
    ids = np.flatnonzero(mask)
    if not ids.size:
        return ids
    uncertain = swept(
        master / "source.bgv", master / "mid.keep", path.with_suffix(".sweep"), tools, len(mask), margin
    )
    flags = path.with_suffix(".mask")
    np.asarray(mask, dtype="u1").tofile(flags)
    run(tools / "compact_audit", file, idx, 1, 1, path, flags)
    return np.union1d(ids[failures(path, ids, ids)], np.flatnonzero(uncertain))


def probe_font(folder, style, n):
    """The audit loads by index. Only outlines, axis and bearings matter."""
    fb = FontBuilder(UPM)
    f = fb.font
    f.recalcBBoxes = False
    order = [".notdef"] + [f"g{i}" for i in range(1, n)]
    fb.setupGlyphOrder(order)
    fb.setupNameTable(dict(familyName="Trial", styleName="Regular"))
    fb.setupCharacterMap({})
    fb.setupFvar([("wght", 300, 400, 700, "Weight")], [])
    variation_map(f, PEAK[style])
    fb.setupPost(keepGlyphNames=False)
    box = np.loadtxt(folder / "boxes.tsv", dtype=int, skiprows=1, ndmin=2)
    require(box.shape == (n, 6), "incomplete trial bounds")
    fb.setupHead(
        unitsPerEm=UPM,
        flags=3,
        indexToLocFormat=1,
        created=DATE,
        modified=DATE,
        xMin=int(box[:, 0].min()),
        yMin=int(box[:, 1].min()),
        xMax=int(box[:, 2].max()),
        yMax=int(box[:, 3].max()),
    )
    fb.setupHorizontalMetrics({key: (UPM, int(row[0])) for key, row in zip(order, box, strict=True)})
    fb.setupHorizontalHeader(ascent=3605, descent=-491, advanceWidthMax=UPM)
    mp = f["maxp"]
    mp.numGlyphs = n
    mp.maxContours = int(box[:, 4].max())
    mp.maxPoints = int(box[:, 5].max())
    for t in ("glyf", "loca", "gvar"):
        raw(f, t, (folder / t).read_bytes())
    f.save(folder / "trial.ttf", reorderTables=False)


def evaluate(folder, style, pool, indices, gids, tools, margin, packing):
    n = len(gids)
    records = [None] * n
    for j in np.unique(indices):
        b = pool.banks[j]
        with (b.directory / "source.bgv").open("rb") as f:
            for i in np.flatnonzero(indices == j):
                row = pool.index[j, gids[i]]
                require(row >= 0 and b.gid[row] == gids[i], "bad trial index")
                f.seek(b.offset[row])
                records[i] = f.read(b.offset[row + 1] - b.offset[row])
    source = folder / "source.bgv"
    with source.open("wb") as f:
        f.write(HEADER.pack(b"BGV1", UPM, n))
        f.writelines(records)
    mid = folder / "mid.keep"
    pool.keep[indices, gids].tofile(mid)
    protected = folder / "protected.bgv"
    peak = PEAK[style]
    run(tools / "arc_guard", source, mid, peak, margin, protected, folder / "guard.tsv")
    guard = np.loadtxt(folder / "guard.tsv", dtype=int, skiprows=1, ndmin=2)
    require(np.array_equal(guard[:, 0], np.arange(n)), "missing trial guards")
    run(tools / "arc_order", protected, mid, peak, packing, source, folder / "order.tsv")
    run(tools / "compact_sfnt", source, folder, peak, 0, mid)
    probe_font(folder, style, n)
    path = folder / "trial.tsv"
    run(tools / "compact_audit", folder / "trial.ttf", 0, 1, 1, path)
    uncertain = swept(source, mid, folder / "trial.sweep", tools, n, margin)
    return (guard[:, 1] < 0) | failures(path, gids, np.arange(n)) | uncertain


def eliminate(style, pool, ids, bank, tools, qa, margin, packing):
    """Discard failed choices and other demonstrably unsafe trials."""
    indices, columns = np.nonzero(np.isfinite(pool.error[:, ids]))
    gids = ids[columns]
    # A failure in the complete collection takes precedence over a
    # passing isolated trial (e.g. a composite versus a simple glyph).
    invalid = indices == bank[gids]
    with TemporaryDirectory(dir=qa) as name:
        for start in range(0, len(gids), 65535):
            s = slice(start, start + 65535)
            invalid[s] |= evaluate(Path(name), style, pool, indices[s], gids[s], tools, margin, packing)
    require(np.array_equal(np.unique(gids[invalid]), ids), "failed to exclude an unsafe option")
    return list(zip(indices[invalid].tolist(), gids[invalid].tolist(), strict=True))
