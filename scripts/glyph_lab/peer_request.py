"""Rank optional observations by their effect on the *compiled* outline.

Uncertain pixels can be harmless along a smooth edge. Estimate the impact
of flipping critical pixels, very small islands/holes and pairs of neighbours.
The unobserved reference never participates in ranking or revision.
"""

import numpy as np
from adaptive import tiny
from comparison import read
from confidence import IMPORTANCE, risk_features
from critical import sensitive, windows
from fusion_study import BUDGETS, STRATEGIES, options
from large_input import QUERY, SIDE
from large_input_fit import impose, solve
from metrics import save_json
from polish import BINARY
from precision import SIZE
from prepare import digest
from quality import metrics
from rescan_data import WIDTH, proposal
from scipy.special import expit
from single_precision import frozen, readout, render
from transfer_data import encode
from transfer_net import Peer, compute, plan
from voting import binarize

GROUP = "peer-request"
LABEL = "ask-peer"
LEVELS = (*BUDGETS, 2.0)
RANKS = (*STRATEGIES, "flip", "guarded", "relaxed", "product")
CUT = 4.0


def risks(z, gap):
    """One- and two-site alternatives, with exact connected-region scoring."""
    n, _s, _ = z.shape
    images = binarize(z)
    a = np.abs(z)
    idx = np.nonzero(a < 13.0)
    important = (
        sensitive(windows(images, idx)) | np.stack([tiny(v) for v in images])[idx]
    )
    hit = np.zeros_like(z, bool)
    hit[idx] = important
    mass = np.zeros((n, 3), np.float64)
    for i, frame in enumerate(images):

        def inspect(points, frame=frame, i=i):
            trial = frame.copy()
            p = tuple(zip(*points, strict=True))
            trial[p] = 255 - trial[p]
            change = metrics(trial, frame)
            if not change["changed"]:
                return
            magnitude = a[i][p].astype(float)
            spread = gap[i][p].astype(float)
            odds = np.array(
                [
                    expit(-magnitude).prod(),
                    expit(-magnitude / (1 + 0.45 * spread)).prod(),
                    expit(-0.65 * magnitude).prod(),
                ]
            )
            mass[i] += odds * (1.0 + IMPORTANCE * change["lost"])

        for y, x in zip(*np.where(hit[i]), strict=True):
            inspect([(y, x)])
        # A single threshold crossing may be harmless while two can open
        # a one-pixel gap together. Inspect each adjacent pair only once.
        sites = set(zip(*np.where((a[i] < CUT) & ~hit[i]), strict=True))
        for y, x in sorted(sites):
            for other in ((y, x + 1), (y + 1, x - 1), (y + 1, x), (y + 1, x + 1)):
                if other in sites:
                    inspect([(y, x), other])
    return mass


def observe(reader, fields, raw, *, logits=None):
    ordinary = []
    special = []
    targets = {SIDE: raw}
    for s in QUERY:
        z, heads = compute(fields, s, len(raw), reader.adapters[s], reader.policy[s])
        if logits is not None:
            logits[s]=z
        gap = np.zeros_like(z)
        scores = fields[f"z{s}"][:, 1:].T
        gap[tuple(fields[f"idx{s}"])] = np.std(
            [*scores, heads["residual"], heads["tune"]], 0
        )
        ordinary.append(risk_features(z, gap, s, QUERY))
        special.append(risks(z, gap))
        targets[s] = impose(fields[f"gray{s}"], z)
    scores = options(np.stack(ordinary, 1))
    a, b, c = np.stack(special, axis=1).transpose(2, 0, 1)
    scores.update(flip=a, guarded=b, relaxed=c, product=0.55 * a + 0.30 * b + 0.15 * c)
    return targets, scores


def evidence(batch, targets, scores, *, callback=None):
    masks, _, outside = render(batch, "mj", QUERY)
    if callback is not None:
        callback(masks)
    by_level = []
    for s in QUERY:
        errors = [
            metrics(x, y)["changed"] or i + 1 in outside[s]
            for i, (x, y) in enumerate(zip(targets[s], masks[s], strict=True))
        ]
        by_level.append(np.asarray(errors, float))
    # When a constraint was not satisfied by the output, the model
    # uncertainty alone is insufficient even at high confidence.
    unresolved = np.stack(by_level, axis=1)
    return {k: v + unresolved for k, v in scores.items()}


def config(root):
    return {
        "parent": plan(root)[1],
        "solver": digest(BINARY),
        "native": SIDE,
        "levels": list(QUERY),
        "width": WIDTH,
        "budgets": list(LEVELS),
        "strategies": list(RANKS),
        "cut": CUT,
        "validation": digest(root / "peer-image/validation/inputs/index.json"),
        "format": 1,
    }


def policy(root, *, create=None):
    dest = root / GROUP / "selection.json"
    cfg = config(root)
    if create is not None:
        if dest.exists():
            raise FileExistsError(dest)
        save_json(
            dest,
            {
                "inputs": cfg,
                "winner": min(RANKS, key=lambda k: create[k]["loss"]),
                "validation": create,
            },
        )
    m = read(dest)
    if (
        cfg != m["inputs"]
        or m["winner"] != min(RANKS, key=lambda k: m["validation"][k]["loss"])
        or set(m["validation"]) != set(RANKS)
    ):
        raise ValueError("changed optional acquisition")
    return m["winner"], digest(dest)


def process(root, raw, *, cached=None, workers=2, verbose=False, inspector=None):
    if (
        raw.ndim != 3
        or raw.shape[1:] != (SIDE, SIDE)
        or raw.dtype != np.uint8
        or not len(raw)
    ):
        raise ValueError("one native image per character is required")
    reader = Peer(root)
    method = frozen(root, "mj")

    def inputs():
        for j in range(0, len(raw), WIDTH):
            block = raw[j : j + WIDTH]
            trace = proposal(root, block, workers, method=method)
            yield j, trace, encode(reader, trace, block)

    pred = {s: [] for s in QUERY}
    all_scores = {k: [] for k in RANKS}
    paths = []
    edits = []
    for j, trace, fields in inputs() if cached is None else cached:
        count = len(trace["paths"])
        if j != len(paths) or count != min(len(raw) - j, WIDTH):
            raise ValueError("wrong input order")
        check=getattr(inspector,"compiled",None)
        logits={} if check is not None else None
        target, scores = observe(reader, fields, raw[j : j + count],logits=logits)
        if inspector is not None:
            inspector(trace, fields, target)
        batch, moves, _ = readout(trace, target, "mj", method)
        def verify(masks,check=check,logits=logits,fields=fields):
            check(masks,logits,fields)
        ranks = evidence(batch, target, scores,callback=verify if check is not None else None)
        paths.extend(batch["paths"])
        edits.extend(moves.tolist())
        for k, v in ranks.items():
            all_scores[k].append(v)
        for s in QUERY:
            pred[s].append(target[s])
        if verbose and (not j % 320 or len(paths) == len(raw)):
            print("optional", len(paths), len(raw), flush=True)
    if len(paths) != len(raw):
        raise ValueError("missing request shard")
    return (
        {"side": SIZE, "paths": paths},
        np.array(edits),
        {s: np.concatenate(v) for s, v in pred.items()},
        {k: np.concatenate(v) for k, v in all_scores.items()},
    )


def revise(original, goals, observed):
    """Resolve actual conflicts only, without looking up unrequested images."""
    n = len(observed)
    if n != len(original["paths"]) or set(goals) != set(QUERY):
        raise ValueError("invalid observation cohort")
    paths = list(original["paths"])
    cases = {}
    for j in range(0, n, WIDTH):
        sl = slice(j, j + WIDTH)
        piece = {"side": SIZE, "paths": paths[sl]}
        now, _, over = render(piece, "mj", QUERY)
        for i, tiles in enumerate(observed[sl]):
            if SIDE not in tiles or not set(tiles) <= {SIDE, *QUERY}:
                raise ValueError(
                    "missing original or unexpected supplemental measurement"
                )
            if any(
                s != SIDE and (i + 1 in over[s] or metrics(image, now[s][i])["changed"])
                for s, image in tiles.items()
            ):
                cases.setdefault(tuple(sorted(tiles)), []).append(i + j)
    changes = []
    for levels, ids in cases.items():
        for j in range(0, len(ids), WIDTH):
            which = ids[j : j + WIDTH]
            trace = {"side": SIZE, "paths": [paths[k] for k in which]}
            targets = {
                s: (
                    np.stack([observed[k][s] for k in which])
                    if s in levels
                    else goals[s][which]
                )
                for s in (*QUERY, SIDE)
            }
            fitted, _, _ = solve(
                trace, targets, levels, renderer=lambda p: render(p, "mj")
            )
            for i, path in zip(which, fitted["paths"], strict=True):
                if paths[i] != path:
                    changes.append(i)
                    paths[i] = path
    return {"side": SIZE, "paths": paths}, sorted(changes)
