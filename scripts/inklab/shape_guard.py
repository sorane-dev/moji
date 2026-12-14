"""Audit the *written* font at more than one size, independently of fit.

The only reference used to choose an edit fraction is the unedited training
outline after degree elevation and conversion to an integer CFF grid.
"""

from pathlib import Path
import numpy as np
from fontTools.ttLib import TTFont
import pathops

from cubic import draw
from metrics import topology
from print_data import Face
from structure import rings


def vector(paths):
    path = pathops.Path()
    draw(paths, path.getPen(), True, True)
    loops = rings(path)
    n = sum(r[0] for r in loops)
    return n, len(loops) - n


def fingerprint(form, p):
    counts = []
    for n in [128, 256]:
        x = form.ink(np.rint(p / 0.128) * 0.128, n)
        counts.extend(topology(x >= 128))
    counts.extend(vector(form.write(p)))
    return tuple(counts)


def stable(form, p):
    try:
        ref = fingerprint(form, form.x)
    except pathops.PathOpsError:
        return form.x, 0.0
    for k in range(16, 0, -1):
        fraction = k / 16.0
        candidate = form.x + (p - form.x) * fraction
        # Early exit on small-size raster failures before running Skia.
        try:
            if fingerprint(form, candidate) == ref:
                return candidate, fraction
        except pathops.PathOpsError:
            continue
    return form.x, 0.0


def counts(filename, sequence, sizes):
    from structure import outline

    out = {}
    with TTFont(filename, lazy=True) as f:
        glyphs = f.getGlyphSet()
        mapping = f.getBestCmap()
        features = np.stack(
            [outline(glyphs, mapping[ord(c)], f["head"].unitsPerEm) for c in sequence]
        )
        out["vector"] = features[:, :2]
        out["substantial"] = features[:, 2:4]
    for n in sizes:
        a = Face(Path(filename), n)
        out[str(n)] = np.stack([topology(a.draw(c) >= 128) for c in sequence])
    return out
