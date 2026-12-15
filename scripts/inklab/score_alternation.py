"""Joint log likelihood of the unrevealed chains and one-anchor prediction.

A lock is a separate, explicitly conditional test. The corresponding true
label is never fed into the unconditional decoder. Repeated gaps refer to
the original transcription slots, including any unlabelled neighbours.
"""

from argparse import ArgumentParser
from pathlib import Path
import json

import numpy as np

from alternation import normalize, penalty, propagate, viterbi
from alternation_data import RANGES
from fit_alternation import forecasts, score
from jibo_data import read
from sources import ROOT, hash_of


def loss(p, y):
    return -np.log2(np.take_along_axis(p, y[..., None], -1)[..., 0].clip(1.0e-100, 1))


def anchored(base, w, anchor):
    return normalize(base * np.exp(w[..., None] * (anchor[..., None] == np.arange(base.shape[-1]))))


def evaluate(obs, cfg):
    x, y, prior, chains = obs
    n = len(y)
    curves = dict(
        gap=np.zeros(n, np.int32),
        prev=np.full(n, -1, np.int32),
        posterior=prior.copy(),
        joint=prior.argmax(1),
        forward=prior.copy(),
        backward=prior.copy(),
        same=np.zeros(n),
        beta=np.zeros(n),
        omitted=np.zeros(n),
        actual=np.zeros(n, bool),
        exact=np.zeros(n, bool),
        whole=np.zeros(n, bool),
    )
    for length, idx in chains.items():
        p = prior[idx]
        target = y[idx]
        d = np.diff(x["offset"][idx], axis=1)
        beta = penalty(d, p[:, :-1], p[:, 1:], cfg)
        z, same, q, f, g = propagate(p, beta, True)
        path = viterbi(p, beta)
        prev = idx[:, :-1]
        dst = idx[:, 1:]
        prev_y = target[:, :-1]
        next_y = target[:, 1:]
        # One observed choice on the left, or one on the right.
        p_next = anchored(g[:, 1:], beta, prev_y)
        p_back = anchored(f[:, :-1], beta, next_y)
        hit = next_y == prev_y
        # The chain rule gives the *exact* joint log probability since
        # conditioning on the preceding state cuts all earlier links.
        direct = loss(p, target).sum(1) + (z - (beta * hit).sum(1)) / np.log(2)
        via_f = loss(q[:, 0], target[:, 0]) + loss(p_next, next_y).sum(1)
        via_b = loss(q[:, -1], target[:, -1]) + loss(p_back, prev_y).sum(1)
        np.testing.assert_allclose(direct, via_f, atol=1.0e-8)
        np.testing.assert_allclose(direct, via_b, atol=1.0e-8)
        curves["prev"][dst] = prev
        curves["gap"][dst] = d
        curves["actual"][dst] = hit
        curves["beta"][dst] = beta
        curves["same"][dst] = same
        curves["posterior"][idx] = q
        curves["joint"][idx] = path
        curves["forward"][dst] = p_next
        curves["backward"][dst] = p_back
        curves["omitted"][dst] = loss(p_next, next_y)
        curves["omitted"][idx[:, 0]] = loss(q[:, 0], target[:, 0])
        curves["whole"][idx[:, 0]] = True
        curves["exact"][idx[:, 0]] = (path == target).all(1)
    return curves


def bootstrap(values, pg, volume, reps=3000):
    # Estimate variability over resampled pages in the *observed* books.
    # Repetitions from the same page share a bootstrap weight.
    rng = np.random.default_rng(1087611)
    totals = np.zeros((reps, values.shape[1] + 1))
    matrix = np.column_stack([values, np.ones(len(pg))])
    for k in np.unique(volume):
        ok = k == volume
        _, group = np.unique(pg[ok], return_inverse=True)
        n = group.max() + 1
        a = np.zeros((n, matrix.shape[1]))
        np.add.at(a, group, matrix[ok])
        for start in range(0, reps, 256):
            q = totals[start : start + 256]
            q += a[rng.integers(0, n, (len(q), n))].sum(1)
    diff = totals[:, :-1] / totals[:, -1:]
    return np.quantile(diff, [0.025, 0.975], axis=0).T


def report(obs, curve, books, baseline=None):
    x, y, p, chains = obs
    gap = curve["gap"]
    wh = curve["whole"]
    take = (gap > 0) | wh
    full = x["multi"] & ~x["reference"]
    assert not np.any(take & ~full)
    q = curve["posterior"]
    base = loss(p, y)
    joint = np.where(take, curve["omitted"], base)
    delta = base - joint
    node = loss(q, y)
    MAP = curve["joint"]
    right = np.flatnonzero(gap)
    prev = curve["prev"][right]
    assert np.array_equal(x["page"][prev], x["page"][right])

    def nodes(use):
        return dict(
            n=int(use.sum()),
            bits=float(joint[use].mean()),
            node_bits=float(node[use].mean()),
            joint_hit=float((MAP[use] == y[use]).mean()),
            node_hit=float((q[use].argmax(1) == y[use]).mean()),
            gain=float(delta[use].mean()),
            hits=int((q[use].argmax(1) == y[use]).sum()),
        )

    def match(sel, interval=False):
        a, b = prev[sel], right[sel]
        before, after = y[a], y[b]
        pn = curve["forward"][b]
        pb = curve["backward"][b]
        right_ok = pn.argmax(1) == after
        left_ok = pb.argmax(1) == before
        observed = before == after
        s = curve["same"][b]
        summary = dict(
            n=len(b),
            pages=len(np.unique(x["page"][b])),
            same=int(observed.sum()),
            estimate=float(s.mean()),
            symmetry_error=float(np.mean((s - observed) ** 2)),
            pair_ok=float(np.mean((MAP[a] == before) & (MAP[b] == after))),
            mode_same=float(np.mean(MAP[a] == MAP[b])),
            forward=float(np.mean(right_ok)),
            backward=float(np.mean(left_ok)),
            forward_bits=float(loss(pn, after).mean()),
            backward_bits=float(loss(pb, before).mean()),
            forward_hits=int(right_ok.sum()),
            backward_hits=int(left_ok.sum()),
        )
        if interval:
            m = dict(
                next_hit=right_ok.astype(float) - (p[b].argmax(1) == after),
                previous_hit=left_ok.astype(float) - (p[a].argmax(1) == before),
                next_bits=base[b] - loss(pn, after),
                previous_bits=base[a] - loss(pb, before),
            )
            v = np.stack(list(m.values()), axis=1)
            limits = bootstrap(v, x["page"][b], x["b"][b])
            summary["gains"] = {
                k: dict(mean=float(val.mean()), interval=ci.tolist())
                for (k, val), ci in zip(m.items(), limits, strict=True)
            }
        return summary

    groups = {}
    for lo, hi in RANGES:
        mask = (gap[right] >= lo) & (gap[right] <= hi)
        if mask.any():
            groups[lo] = match(mask, baseline is not None and lo <= 3)
    figures = dict(
        total=nodes(full),
        recurrent=nodes(take),
        chain_count=int(wh.sum()),
        whole=float(curve["exact"][wh].mean()),
        joint_saved=float(delta.sum()),
        by_gap=groups,
        sorted={},
    )
    if baseline is not None:
        m = np.column_stack(
            [
                delta,
                (q.argmax(1) == y).astype(float) - (p.argmax(1) == y),
                (MAP == y).astype(float) - (p.argmax(1) == y),
            ]
        )
        figures["intervals"] = dict(
            zip(
                ["joint", "node", "MAP"],
                bootstrap(m[full], x["page"][full], x["b"][full]).tolist(),
                strict=True,
            )
        )
    for k in np.unique(x["b"][full]):
        same = x["b"] == k
        item = figures["sorted"][books[k - 1]] = dict(total=nodes(full & same))
        pairmask = same[right] & (gap[right] == 2)
        if pairmask.any():
            item["at_two"] = match(pairmask)
    return figures


def run(root):
    home = root / "spelling"
    fit = read(home / "chain.json")
    for k, digest in fit["sources"].items():
        assert hash_of(home / k) == digest
    books = read(home / "config.json")["books"]
    for split in ["val", "test"]:
        doc = dict(
            chain=hash_of(home / "chain.json"),
            split=split,
            source=hash_of(home / f"{split}.npz"),
            forecast=hash_of(home / f"ensemble-{split}.npz"),
            cases={},
        )
        arrays = {}
        for mode, case in fit["cases"].items():
            obs = forecasts(root, split, mode, False)
            methods = doc["cases"][mode] = {}
            for key, cfg in case["fit"].items():
                chosen = key == case["selected"]
                c = evaluate(obs, cfg)
                vals = report(obs, c, books, True if chosen else None)
                methods[key] = vals
                check = score(obs, cfg)
                np.testing.assert_allclose(
                    check["micro"], vals["joint_saved"] / np.count_nonzero(c["gap"]), atol=1.0e-8
                )
                if chosen:
                    for k, r in c.items():
                        arrays[f"{mode}_{k}"] = r
                a = vals["total"]
                b = vals["by_gap"][2]
                print(
                    split,
                    mode,
                    key,
                    "full",
                    np.round([a["bits"], a["joint_hit"], a["node_hit"], a["gain"]], 6),
                    "gap2 predicted, right/left, pair",
                    np.round([b["estimate"], b["forward"], b["backward"], b["pair_ok"]], 4),
                    flush=True,
                )
        result = home / f"chain-{split}.npz"
        np.savez_compressed(result, **arrays)
        doc["posterior"] = hash_of(result)
        result.with_suffix(".json").write_text(json.dumps(doc, indent=1, allow_nan=False) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    run(**vars(p.parse_args()))
