"""Anchor 13-grid reconstruction to the native 512 px scan.

The global objective only sees the supplied rasters. The retry procedure
always checks the compiled font, using more local control points when an
edge must keep contradictory signs at adjacent scales.
"""

from time import monotonic

import numpy as np
from cross_size import GRID
from display_fit import retry as display
from large_input_fit import BLOCK, initial
from lattice_study import retry as discrete
from polish import error, evaluate, likeness, update
from precision import SIZE, model, retry
from quality import SIZES
from scale_collect import AUX, PANELS, correct

# Scale the small-grid terms down to keep long high-resolution stems dominant.
MIX = {512: 1.0, 256: 0.9, 192: 0.7, 128: 0.5, 96: 0.4, 64: 0.35, 48: 0.3, 24: 0.25}
LEVELS = tuple(MIX)
RECIPES = ("native", "coupled", "balanced")
ROUNDS = 4


def check(data):
    if set(data) != set(PANELS):
        raise ValueError("need the thirteen input grids")
    n = len(data[512])
    if not n or any(
        a.shape != (n, s, s) or a.dtype != np.uint8 for s, a in data.items()
    ):
        raise ValueError("inconsistent control images")
    return n


def seed(root, high, workers=2):
    paths = []
    p = model(root)
    for i in range(0, len(high), BLOCK):
        result = initial(high[i : i + BLOCK], p, workers)
        paths.extend(result["paths"])
    return {"paths": paths, "side": SIZE}


def fit_fields(batch, observed, recipe):
    if recipe == "native":
        return batch
    if recipe not in RECIPES:
        raise ValueError("unknown anchor recipe")
    out = []
    for i in range(0, len(batch["paths"]), BLOCK):
        sl = slice(i, i + BLOCK)
        source = {s: observed[s][sl] for s in MIX}
        trial = {"paths": list(batch["paths"][sl]), "side": SIZE}
        saved = list(trial["paths"])
        best = np.full(len(saved), -np.inf)
        for turn in range(ROUNDS + 1):
            raster, _, over = evaluate(trial, GRID, LEVELS)
            likenesses = {s: likeness(source[s], raster[s]) for s in MIX}
            grade = np.stack([(s / 512) ** 1.3 * v for s, v in likenesses.items()]).sum(
                0
            )
            for sizes in over.values():
                for g in sizes:
                    grade[g - 1] = -np.inf
            if not turn:
                native = likenesses[512].copy()
            for j in np.flatnonzero(
                (grade > best) & (likenesses[512] >= native - 0.000075)
            ):
                best[j] = grade[j]
                saved[j] = trial["paths"][j]
            if turn == ROUNDS:
                break
            fields = {}
            for s, w in MIX.items():
                v = error(source[s], raster[s])
                if recipe == "balanced":
                    # Smaller grids help identify a straight stem or a corner
                    # through a different raster phase. Bound leverage of noise.
                    v = np.clip(v, -0.055, 0.055)
                    w = (512 / s) ** 0.42
                fields[s] = (w, v)
            trial = update(
                trial,
                GRID,
                fields,
                damping=0.085,
                limit=0.105,
                step=0.75,
                smoothing=0.12,
                iterations=15,
            )
        out.extend(saved)
    return {"side": SIZE, "paths": out}


def recover(root, raw, observed, recipe, *, screen=True, verbose=False):
    n = check(observed)
    if raw["side"] != SIZE or len(raw["paths"]) != n:
        raise ValueError("misaligned outline seed")
    start = monotonic()
    incoming = fit_fields(raw, observed, recipe)
    if verbose:
        print(recipe, "anchor", n, round(monotonic() - start, 2), flush=True)
    req = {s: np.arange(n) for s in AUX}
    initial_view = {s: observed[s] for s in SIZES}
    batch, codes, problem = correct(
        incoming, initial_view, req, {s: observed[s] for s in AUX}
    )
    if verbose:
        print(
            recipe,
            "fit",
            n,
            int((problem > 0).sum()),
            round(monotonic() - start, 2),
            flush=True,
        )

    def fetch(i):
        return {s: value[i : i + 1] for s, value in observed.items()}

    trial, events = retry(root, batch, incoming, np.flatnonzero(problem), fetch)
    for i, action in events.items():
        if action != "unresolved":
            codes[i] = 1000
    trial, extra, details = discrete(root, trial, incoming, events, fetch, "lattice13")
    for i, action in extra.items():
        if action != "unresolved":
            codes[i] = 2000
    alerts = {}
    if screen:
        trial, alerts = display(trial, incoming, fetch)
        for i, event in alerts.items():
            if event["kind"] != "unresolved":
                codes[i] = 4000
    report = {
        "initial_retries": events,
        "lattice": extra,
        "details": details,
        "display": alerts,
        "correction": codes.tolist(),
    }
    return trial, report
