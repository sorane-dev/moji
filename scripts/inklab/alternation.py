"""A small conditional random field on successive mentions of a reading.

The context network already sees its neighbours' transcriptions. Only the
*latent choice of allograph* recurs here. Split a column into disjoint chains
by sound, so that normalisation, marginals, locks, joint decoding and
conditional sampling are all exact. No repeated-form prohibition.
"""

import numpy as np

from alternation_data import edges, segments

BINS = (1, 2, 3, 5, 8, 12, 1_000_000)
DESIGNS = ("independent", "discourage", "near", "tiers", "flex", "flexible")


def normalize(p):
    scale = p.sum(-1, keepdims=True)
    if not (scale > 0).all() or (p < 0).any():
        raise ValueError("invalid distribution or constraints")
    return p / scale


def input_prob(choices, d, p):
    labels = choices.encode(d)
    return normalize(np.asarray(p, np.float64) * labels["valid"])


def features(distance, left, right, style):
    # Edge features are computed *before* clamping any observed labels.
    band = np.searchsorted(BINS, distance)
    x = np.eye(len(BINS), dtype=np.float64)[band]
    if style in ("near", "discourage", "independent"):
        return x[..., :2]
    if style == "tiers":
        return x
    if style not in ("flex", "flexible"):
        raise ValueError(style)
    overlap = (left * right).sum(-1)
    uncertainty = 1.0 - 0.5 * (left.max(-1) + right.max(-1))
    skew = np.abs(left - right).sum(-1)
    base = np.stack([overlap - 0.6, uncertainty - 0.25, skew - 0.22], -1) * 2
    if style == "flex":
        return np.concatenate([x[..., :3], base * (distance <= 2)[..., None]], axis=-1)
    return np.concatenate(
        [x, base * (distance <= 2)[..., None], base * (distance > 2)[..., None]], axis=-1
    )


def penalty(distance, left, right, config):
    return (features(distance, left, right, config["kind"]) @ np.asarray(config["coef"])).clip(
        -12, 12
    )


def propagate(unary, beta, decode=False):
    """Input shapes B,L,K and B,L-1. Compute log Z and node/pair marginals.

    A diagonal factor exp(beta) and 1 elsewhere lets us apply each
    transfer in O(K), even after freezing one or more positions.
    """
    p = np.asarray(unary, dtype=np.float64)
    if p.ndim != 3 or not np.isfinite(p).all() or (p < 0).any():
        raise ValueError("invalid unary factors")
    n, length, m = p.shape
    if (
        beta.shape != (n, length - 1)
        or not np.isfinite(beta).all()
        or np.max(abs(beta), initial=0) > 12
    ):
        raise ValueError("invalid edge factors")
    e = np.expm1(beta)
    log_z = np.zeros(n)
    f = np.empty_like(p)
    g = np.empty_like(p)
    for j in range(length):
        a = p[:, j]
        if j > 0:
            a = a * (1.0 + e[:, j - 1, None] * f[:, j - 1])
        z = a.sum(1)
        if np.any(z <= 0):
            raise ValueError("contradictory choices")
        f[:, j] = a / z[:, None]
        log_z += np.log(z)
    same = np.empty_like(beta, dtype=np.float64)
    for j in range(length - 1, -1, -1):
        back = 1.0 if j == length - 1 else 1.0 + e[:, j, None] * g[:, j + 1]
        g[:, j] = normalize(p[:, j] * back)
        if j:
            common = (f[:, j - 1] * g[:, j]).sum(1)
            same[:, j - 1] = (1.0 + e[:, j - 1]) * common / (1.0 + e[:, j - 1] * common)
    if not decode:
        return log_z, same
    posterior = f.copy()
    posterior[:, :-1] = normalize(f[:, :-1] * (1.0 + e[..., None] * g[:, 1:]))
    return log_z, same, posterior, f, g


def viterbi(p, beta):
    n, length, m = p.shape
    with np.errstate(divide="ignore"):
        logits = np.log(p)
    best = logits[:, 0]
    path = np.empty_like(p, np.int32)
    for j in range(1, length):
        cost = best[:, :, None] + np.eye(m)[None] * beta[:, j - 1, None, None]
        path[:, j] = cost.argmax(1)
        best = logits[:, j] + cost.max(1)
    out = np.empty((n, length), np.int64)
    out[:, -1] = best.argmax(1)
    for j in range(length - 1, 0, -1):
        out[:, j - 1] = path[np.arange(n), j, out[:, j]]
    return out


def sampled(f, beta, uniforms):
    """Backward sampling conditional on all locks, including future ones."""
    n, length, m = f.shape
    out = np.empty((n, length), np.int64)
    for j in range(length - 1, -1, -1):
        prob = f[:, j].copy()
        if j < length - 1:
            prob[np.arange(n), out[:, j + 1]] *= np.exp(beta[:, j])
            prob = normalize(prob)
        out[:, j] = np.minimum((uniforms[:, j, None] >= prob.cumsum(1)).sum(1), m - 1)
    return out


def solve(p, gaps, config, locks, mode="joint", rng=None):
    p = normalize(np.asarray(p, np.float64))
    gaps = np.asarray(gaps, np.int64)
    if p.ndim != 2 or len(gaps) + 1 != len(p) or (gaps < 1).any():
        raise ValueError("invalid chain")
    w = penalty(gaps, p[:-1], p[1:], config)
    x = p.copy()
    for idx, choice in locks.items():
        if not 0 <= idx < len(p) or not 0 <= choice < p.shape[1] or p[idx, choice] <= 0:
            raise ValueError("invalid anchor")
        x[idx] = 0.0
        x[idx, choice] = 1.0
    z, s, q, f, g = propagate(x[None], w[None], True)
    if mode == "joint":
        y = viterbi(x[None], w[None])[0]
    elif mode == "sample":
        y = sampled(f, w[None], rng.random((1, len(p))))[0]
    elif mode == "marginal":
        y = q[0].argmax(1)
    else:
        raise ValueError(mode)
    return y, q[0], s[0], w


def grouped(d):
    a, b, gap = edges(d)
    groups = {}
    for ids in segments(a, b):
        groups.setdefault(len(ids), []).append(ids)
    result = {k: np.stack(v) for k, v in groups.items()}
    nodes = np.concatenate([v.ravel() for v in result.values()])
    assert len(nodes) == len(np.unique(nodes))
    assert sum(v.shape[0] * (v.shape[1] - 1) for v in result.values()) == len(gap)
    return result


def revise(doc, config, mode="joint", rng=None):
    """Condition an existing dictionary of spelling choices in place."""
    out = list(doc["result"])
    lines = np.cumsum(np.asarray(list(doc["transcript"])) == "\n")
    bins = {}
    for entry in doc["positions"]:
        if len(entry["candidates"]) < 2:
            continue
        k = int(lines[entry["index"] - 1]), entry["sound"]
        bins.setdefault(k, []).append(entry)
    links = []
    for entries in bins.values():
        if len(entries) < 2:
            continue
        d = np.diff([r["index"] for r in entries])
        locks = {}
        for j, e in enumerate(entries):
            if e["locked"]:
                locks[j] = next(i for i, v in enumerate(e["candidates"]) if v["char"] == e["char"])
        p = np.array([[v["probability"] for v in e["candidates"]] for e in entries])
        y, q, same, beta = solve(p, d, config, locks, mode, rng)
        for j, e in enumerate(entries):
            if j:
                r = entries[j - 1]
                links.append(
                    dict(
                        left=r["index"],
                        right=e["index"],
                        sound=e["sound"],
                        gap=int(d[j - 1]),
                        coefficient=float(beta[j - 1]),
                        base_same=float(p[j - 1] @ p[j]),
                        same=float(same[j - 1]),
                    )
                )
            e["independent"] = e["best"]
            for k, t in enumerate(e["candidates"]):
                t["single"] = t["probability"]
                t["probability"] = float(q[j, k])
                t["rank"] = 1 + int((q[j] > q[j, k]).sum())
            e["best"] = e["candidates"][q[j].argmax()]["char"]
            e["char"] = e["candidates"][y[j]]["char"]
            out[e["index"] - 1] = e["char"]
    doc.update(result="".join(out), sequence=mode, links=links, chain=config)
    return doc
