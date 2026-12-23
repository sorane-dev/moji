"""Choose additional glyph-size pairs solely from the original 256px images.

'request' and 'complete' expose the same two phases as the offline benchmark.
The former takes no auxiliary observations. The latter rejects unsolicited
reference planes, so scoring data cannot accidentally become a feature.
"""

import csv
from pathlib import Path

import numpy as np
from comparison import read
from critical import sensitive, windows
from metrics import components
from pin_study import correct
from quality import holes
from repair import render_candidates
from scale_sensors import Sensors
from scale_study import config
from voting import LEVELS, binarize, fit_signs

# k scales the log-odds. Values smaller than one admit uncertainty farther
# away from 50%. A strict overlap failure can occur in a one- or two-pixel
# region even if a single flip leaves all component counts unchanged.
POLICIES = {
    "local": (1.0, False),
    "tiny": (1.0, True),
    "narrow": (1.50, True),
    "broad": (0.65, True),
}
BUDGETS = (0.10, 0.25, 0.50, 1.0)


def frozen(root):
    plan = read(root / "adaptive/selection.json")
    if (
        plan["base"] != config(root, "scale1")
        or plan["winner"] not in POLICIES
        or plan["calibration"] != list(POLICIES[plan["winner"]])
    ):
        raise ValueError("changed adaptive policy")
    return plan["winner"]


def tiny(tile):
    """Pixels for which a single flip could break mutual majority overlap."""
    fg = components(tile)[0]
    bg = holes(tile)

    def small(labels, limit):
        counts = np.bincount(labels.ravel())
        return (labels > 0) & (counts[labels] <= limit)

    keep = small(fg, 2) | small(bg, 2)
    # Adding one pixel can also halve the self overlap of a singleton.
    from scipy.ndimage import binary_dilation

    return (
        keep
        | binary_dilation(small(fg, 1), structure=np.ones((3, 3), bool))
        | binary_dilation(small(bg, 1))
    )


def risk(logits, policies):
    """Return one array per policy, each of shape (glyphs, small sizes)."""
    if set(logits) != set(LEVELS) or not set(policies) <= set(POLICIES):
        raise ValueError("unrecognized risk inputs")
    n = len(logits[LEVELS[0]])
    out = {p: np.zeros((n, len(LEVELS)), np.float64) for p in policies}
    for k, s in enumerate(LEVELS):
        if logits[s].shape != (n, s, s) or not np.isfinite(logits[s]).all():
            raise ValueError("invalid confidence maps")
        for j in range(0, n, 96):
            span = slice(j, j + 96)
            level = logits[s][span]
            tiles = binarize(level)
            idx = np.nonzero(np.abs(level) < 10)
            values = np.abs(level[idx]).astype(float)
            unsafe = sensitive(windows(tiles, idx))
            augmented = unsafe
            if any(POLICIES[p][1] for p in policies):
                augmented = unsafe | np.stack([tiny(m) for m in tiles])[idx]
            for policy in policies:
                kappa, strict = POLICIES[policy]
                prob = np.logaddexp(0, -values * kappa)
                danger = augmented if strict else unsafe
                cost = prob * np.where(danger, 1.0, 0.001)
                out[policy][span, k] = np.bincount(
                    idx[0], weights=cost, minlength=len(tiles)
                )
    return out


def ranking(scores):
    if scores.ndim != 2 or scores.shape[1] < 1 or not np.isfinite(scores).all():
        raise ValueError("expected a finite score per request")
    ranks = np.empty(scores.size, dtype=np.int32)
    order = np.argsort(-scores.ravel(), kind="stable")
    ranks[order] = np.arange(scores.size)
    return ranks.reshape(scores.shape)


def schedule(ranks, count):
    if (
        ranks.ndim != 2
        or ranks.shape[1] != len(LEVELS)
        or count < 0
        or count > ranks.size
    ):
        raise ValueError("request budget out of range")
    return {s: np.flatnonzero(ranks[:, j] < count) for j, s in enumerate(LEVELS)}


def ranking_csv(path, names, ranks, scores, limit=None, levels=LEVELS):
    if (
        len(names) != len(ranks)
        or scores.shape != ranks.shape
        or ranks.shape[1] != len(levels)
    ):
        raise ValueError("wrong number of request identifiers")
    with Path(path).open("w", encoding="utf-8", newline="") as handle:
        tab = csv.writer(handle)
        tab.writerow(["request", "glyph", "size", "uncertainty"])
        for rank, flat in enumerate(np.argsort(ranks.ravel())[:limit], 1):
            i, j = np.unravel_index(flat, ranks.shape)
            tab.writerow([rank, names[i], levels[j], f"{scores[i, j]:.9g}"])


def mix(raw, logits, requested, observations):
    if (
        set(requested) != set(LEVELS)
        or set(observations) != set(LEVELS)
        or set(logits) != set(LEVELS)
    ):
        raise ValueError("incomplete view schedule")
    if raw.dtype != np.uint8 or raw.shape[1:] != (256, 256) or not len(raw):
        raise ValueError("expected at least one aligned 256 px image")
    planes = {256: raw}
    for s in LEVELS:
        pred = binarize(logits[s])
        ids = requested[s]
        tiles = observations[s]
        if (
            pred.shape != (len(raw), s, s)
            or tiles.shape != (len(ids), s, s)
            or tiles.dtype != np.uint8
            or not np.issubdtype(ids.dtype, np.integer)
            or ids.ndim != 1
            or np.any(ids < 0)
            or np.any(ids >= len(raw))
            or len(np.unique(ids)) != len(ids)
        ):
            raise ValueError("wrong or unsolicited observations")
        pred[ids] = tiles
        planes[s] = pred
    return planes


def completed(paths, side, planes, previous=None):
    """Only refit when the evidence has changed. No reference metrics here."""
    n = len(planes[256])
    if previous is None:
        change = np.ones(n, bool)
        result = [""] * n
        codes = np.zeros(n, np.int32)
    else:
        prior, old, codes = previous
        result = list(old["paths"])
        codes = codes.copy()
        if old["side"] != side or not np.array_equal(prior[256], planes[256]):
            raise ValueError("changed the native raster")
        change = np.logical_or.reduce(
            [np.any(prior[s] != planes[s], axis=(1, 2)) for s in LEVELS]
        )
    idx = np.flatnonzero(change)
    if len(idx):
        part = {s: v[idx] for s, v in planes.items()}
        inputs = [[p[i] for i in idx] for p in paths]
        estimate, edits = fit_signs(inputs, side, part)
        batch, codes[idx] = correct(estimate, part, edits)
        for j, i in enumerate(idx):
            result[i] = batch["paths"][j]
    return {"side": side, "paths": result}, codes


def request(root, raw):
    winner = frozen(root)
    paths, side, tiles, _ = render_candidates(root, raw)
    logits = Sensors(root).infer(raw, LEVELS, tiles)
    scores = risk(logits, [winner])[winner]
    return ranking(scores), scores, (raw, logits, paths, side)


def complete(state, requested, observations):
    raw, logits, paths, side = state
    return completed(paths, side, mix(raw, logits, requested, observations))
