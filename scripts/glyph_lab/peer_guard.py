"""Detect critical disagreements missed by a narrow uncertainty band.

Treat the aligned CFF and quadratic probe as two independent ways to
resample each source. The extra risk applies only outside the sites
rescored by the learned low-resolution model. Recheck each potential
threshold flip against the actual connected regions of the prediction.
"""

import numpy as np
from adaptive import tiny
from comparison import read
from critical import sensitive, windows
from large_input import QUERY
from metrics import save_json
from peer_request import policy as previous
from peer_request import process
from peer_retry import policy as refine
from prepare import digest
from quality import metrics
from rescan import TOLERANCE, quadratics
from single_precision import render

GROUP = "peer-guard"
LABEL = "ask-guard"
WEIGHTS = (0.02, 0.003, 0.08, 0.25, 0.0)


def outside(target, idx, cubic, quadratic):
    high = target >= 128
    if cubic.shape != high.shape or quadratic.shape != high.shape or cubic.ndim != 3:
        raise ValueError("wrong mask shapes")
    a, b = (cubic >= 128) != high, (quadratic >= 128) != high
    different = a | b
    different[tuple(idx)] = False
    sites = np.nonzero(different)
    votes = np.zeros(len(target), float)
    if not len(sites[0]):
        return votes
    important = sensitive(windows(target, sites))
    # Include singleton and two-pixel components with unstable overlap.
    for j in np.unique(sites[0]):
        group = sites[0] == j
        important[group] |= tiny(target[j])[sites[1][group], sites[2][group]]
    for k in np.flatnonzero(important):
        point = tuple(q[k] for q in sites)
        i, y, x = point
        alt = target[i].copy()
        alt[y, x] = 255 - alt[y, x]
        change = metrics(alt, target[i])
        if change["changed"]:
            votes[i] += float(int(a[point]) + int(b[point])) * (1 + 8 * change["lost"])
    return votes


class Guard:
    def __init__(self):
        self.chunks = []

    def __call__(self, trace, fields, target):
        cubic = render(trace, "mj", QUERY)[0]
        quad = quadratics(trace, QUERY)
        self.chunks.append(
            np.column_stack(
                [
                    outside(target[s], fields[f"idx{s}"], cubic[s], quad[s])
                    for s in QUERY
                ]
            )
        )

    def evidence(self):
        return np.concatenate(self.chunks)


def config(root):
    return {
        "base": refine(root),
        "tolerance": TOLERANCE,
        "weights": list(WEIGHTS),
        "version": 1,
        "query": list(QUERY),
        "order": previous(root)[0],
    }


def policy(root, *, create=None):
    target = root / GROUP / "selection.json"
    spec = config(root)
    if create is not None:
        target.parent.mkdir(exist_ok=True)
        if target.exists():
            raise FileExistsError(target)
        save_json(
            target,
            {
                "config": spec,
                "winner": LABEL,
                "table": create,
                "weight": min(create, key=lambda v: v["loss"])["weight"],
            },
        )
    d = read(target)
    if (
        d["config"] != spec
        or [v["weight"] for v in d["table"]] != list(WEIGHTS)
        or d["weight"] != min(d["table"], key=lambda v: v["loss"])["weight"]
    ):
        raise ValueError("stale supplemental request plan")
    return d["weight"], digest(target)


def inputs(root, raw):
    strength, _ = policy(root)
    inspector = Guard()
    batch, moves, predicted, actions = process(root, raw, inspector=inspector)
    scores = actions[previous(root)[0]] + strength * inspector.evidence()
    return batch, moves, predicted, scores
