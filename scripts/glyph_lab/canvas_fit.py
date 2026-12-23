"""Fit contour subdivisions against additional, explicitly measured canvas masks.

These are *not* zero-shot browser tests. The primary three Chromium images
are inputs. Every candidate must still preserve all thirteen unhinted
FreeType observations. No reference outlines enter the optimizer.
"""

import gzip
import json
import shutil
import subprocess
from pathlib import Path
from time import monotonic

import numpy as np
from browser_audit import SIZES, draw
from comparison import read
from continuum_data import SAMPLE, cohort
from dense_fit import BINARY, emit
from dense_study import DENSE, LABEL, freeze
from highres import ACGJM, IPAMJ
from polish import likeness
from precision import SIZE, pieces
from prepare import digest
from quality import metrics
from scale_collect import PANELS, necessary_pixels
from scale_data import teach

WIDTHS = (10.0, 6.0, 3.0, 1.5, 0.75)
BATCH = 384
LIMIT = 0.0004
GROUP = "canvas"


def chrome():
    path = shutil.which("google-chrome") or shutil.which("chromium")
    if not path:
        raise RuntimeError("Chrome required for this extra observation")
    return path


def outlines(root, part):
    method, token = freeze(root)
    prefix = method if part == SAMPLE else LABEL
    folder = root / "dense" / part
    doc = read(folder / f"{prefix}-moves.json")
    candidate = folder / f"{prefix}.json.gz"
    rows, teacher, order = cohort(root, part)
    if (
        doc["order"] != teacher.ids
        or doc["ordering"] != order
        or doc["paths"] != digest(candidate)
        or part != SAMPLE
        and doc["selection"] != token
    ):
        raise ValueError("wrong starting population")
    with gzip.open(candidate, "rt") as f:
        batch = json.load(f)
    return rows, teacher, batch


def raw_font(batch):
    if batch["side"] != SIZE or not batch["paths"]:
        raise ValueError("invalid high-resolution trace")
    return subprocess.check_output(
        [BINARY, "--upem", str(DENSE), "--no-simplify"],
        input=json.dumps(batch).encode(),
    )


def measure(batch, sizes=SIZES):
    return draw(raw_font(batch), len(batch["paths"]), sizes, chrome())


def images(teacher, part, sizes=SIZES):
    # Only this fixture touches a source font. The optimizer receives
    # unlabelled image tensors from here on.
    import io

    from browser_audit import START
    from fontTools.ttLib import TTFont, newTable
    from fontTools.ttLib.tables._c_m_a_p import CmapSubtable

    source = ACGJM if part.endswith("gj") else IPAMJ
    data = io.BytesIO()
    with TTFont(source, recalcTimestamp=False) as font:
        if any(
            font.getGlyphID(n) != gid
            for n, gid in zip(teacher.ids, teacher.gids, strict=True)
        ):
            raise ValueError("mismatched reference order")
        cmap = newTable("cmap")
        cmap.tableVersion = 0
        page = CmapSubtable.newSubtable(12)
        page.platformID = 3
        page.platEncID = 10
        page.language = 0
        page.cmap = {START + i: name for i, name in enumerate(teacher.ids)}
        cmap.tables = [page]
        font["cmap"] = cmap
        font.save(data)
    return draw(data.getvalue(), len(teacher.ids), sizes, chrome())


def grade(ref, actual, over):
    if set(ref) != set(actual) or set(actual) != set(over):
        raise ValueError("unaligned renderers")
    n = len(next(iter(actual.values())))
    flags = np.zeros((n, len(ref)), int)
    score = np.zeros(n)
    for k, s in enumerate(ref):
        a, b = ref[s], actual[s]
        if a.shape != b.shape or a.dtype != np.uint8 or b.dtype != np.uint8:
            raise ValueError("invalid mask comparison")
        for j in np.flatnonzero(((a >= 128) != (b >= 128)).any((1, 2))):
            m = metrics(a[j], b[j])
            flags[j, k] = m["changed"] + m["lost"] * 8
        for g in over[s]:
            flags[g - 1, k] += 1024
        score += likeness(a, b) / len(ref)
    return flags, score


def required(ref, trial, j):
    return [
        (s, y, x)
        for s in SIZES
        if metrics(ref[s][j], trial[s][j])["changed"]
        for y, x in necessary_pixels(ref[s][j], trial[s][j])
    ]


def options(path, where, widths=WIDTHS):
    return [pieces(path, SIZE, span, where) for span in widths]


def trial(root, part):
    start = monotonic()
    rows, teacher, base = outlines(root, part)
    observations = {s: teach(teacher, s) for s in PANELS}
    target, overflow = images(teacher, part)
    actual, over = measure(base)
    faults, quality = grade(target, actual, over)
    ft, _, bounds = emit(base, PANELS, DENSE, False)
    prior, _ = grade(observations, ft, bounds)
    n = len(rows)
    pos = np.flatnonzero((prior.sum(1) == 0) & (faults.sum(1) > 0))
    print(
        "prior",
        n,
        len(pos),
        faults.sum(0),
        round(quality.mean(), 6),
        overflow,
        round(monotonic() - start, 1),
        flush=True,
    )
    if not len(pos):
        return
    paths = [options(base["paths"][j], required(target, actual, j)) for j in pos]
    batch = {"side": SIZE, "paths": [p for v in paths for p in v]}
    ink, clip = measure(batch)
    chosen = np.repeat(pos, len(WIDTHS))
    errors, agreement = grade({s: a[chosen] for s, a in target.items()}, ink, clip)
    values = errors.sum(1).reshape(len(pos), -1)
    print(
        "potential",
        int((values.min(1) == 0).sum()),
        (values == 0).sum(0),
        round(monotonic() - start, 2),
        flush=True,
    )
    close = np.zeros(len(chosen), bool)
    changes = np.zeros(len(chosen), bool)
    for j in range(0, len(chosen), 36):
        sl = slice(j, j + 36)
        ids = chosen[sl]
        block = {"side": SIZE, "paths": batch["paths"][sl]}
        views, _, border = emit(block, PANELS, DENSE, False)
        flags, _ = grade({s: a[ids] for s, a in observations.items()}, views, border)
        changes[sl] = flags.sum(1) == 0
        close[sl] = likeness(observations[512][ids], views[512]) + LIMIT >= likeness(
            observations[512][ids], ft[512][ids]
        )
    for keep in (
        changes,
        changes & close,
        changes & close & (agreement >= quality[chosen]),
    ):
        ok = np.where(keep.reshape(values.shape), values, 1000)
        print(
            "achievable",
            int((ok.min(1) == 0).sum()),
            int((ok.min(1) < faults[pos].sum(1)).sum()),
            (ok == 0).sum(0),
            int(keep.sum()),
            round(monotonic() - start, 2),
            flush=True,
        )


if __name__ == "__main__":
    import sys

    trial(Path(sys.argv[1]), SAMPLE)
