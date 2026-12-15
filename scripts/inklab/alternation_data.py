"""Recurrent kana in a single annotated column. Slots use the original
offset, so that gaps keep kanji and unannotated positions. Edges connect
successive *annotated* appearances, not every possible pair.
"""

from argparse import ArgumentParser
from pathlib import Path
from collections import Counter
import json

import numpy as np
from jibo_data import read
from spelling_data import RADIUS, load
from spelling_count import script
from sources import ROOT, hash_of

RANGES = [(1, 1), (2, 2), (3, 3), (4, 5), (6, 8), (9, 12), (13, 10**7)]


def links(page, col, offset, sound, eligible):
    order = np.lexsort((offset, col, page, sound))
    left = order[:-1]
    right = order[1:]
    use = (
        (page[left] == page[right])
        & (col[left] == col[right])
        & (sound[left] == sound[right])
        & eligible[left]
        & eligible[right]
    )
    a, b = left[use], right[use]
    gap = offset[b] - offset[a]
    if (gap < 1).any():
        raise ValueError("multiple labels at one location")
    return a, b, gap


def edges(x, with_refs=False):
    ok = x["multi"] if with_refs else x["multi"] & ~x["reference"]
    return links(x["page"], x["col"], x["offset"], x["text"][:, RADIUS], ok)


def segments(a, b):
    # First endpoint, second endpoint of the next edge in the same chain.
    if len(a) == 0:
        return []
    start = np.r_[0, 1 + np.flatnonzero(a[1:] != b[:-1])]
    return [np.r_[a[i], b[i:j]] for i, j in zip(start, np.r_[start[1:], len(a)], strict=True)]


def disjoint(a, b):
    # Deterministic maximal set without any repeated annotations.
    item = set()
    keep = []
    for j, (u, v) in enumerate(zip(a, b, strict=True)):
        if u in item or v in item:
            continue
        item.update([u, v])
        keep.append(j)
    return np.array(keep, int)


def shuffled(u, v, keys, trials, rng):
    # Conditional random pairing, retaining both margins of each group.
    # Groups with a constant match count contribute to *all* permutations.
    _, k, n = np.unique(np.stack(keys, 1), axis=0, return_inverse=True, return_counts=True)
    at = np.argsort(k, kind="stable")
    sample = np.zeros(trials, np.int32)
    expected = used = actual = 0
    for positions in np.split(at, n.cumsum()[:-1]):
        before = u[positions]
        after = v[positions]
        sz = len(positions)
        freq = np.bincount(after, minlength=int(max(before.max(), after.max())) + 1)
        expected += freq[before].sum() / sz
        if (
            sz == 1
            or np.all(before == before[0])
            or np.all(after == after[0])
            or not np.any(freq[before])
        ):
            sample += (before == after).sum()
            continue
        # Draw each permutation independently even when only two
        # exchanges are possible. Random ties have negligible probability.
        for i in range(0, trials, 128):
            draw = sample[i : i + 128]
            order = rng.random((len(draw), sz)).argsort(1)
            draw += (before[None] == after[order]).sum(1)
        used += sz
        actual += (before == after).sum()
    stat = int((u == v).sum())
    lo, hi = np.quantile(sample, [0.025, 0.975], method="inverted_cdf")
    return dict(
        cells=len(n),
        n=len(u),
        same=stat,
        exchangeable=used,
        matched=int(actual),
        variable_expected=round(expected - stat + actual, 4),
        expected=round(expected, 4),
        interval=[int(lo), int(hi)],
        lower_tail=float((1 + np.sum(sample <= stat)) / (1 + trials)),
    )


def conditional(x, a, b, gap, trials, rng):
    i = disjoint(a, b)
    a, b = a[i], b[i]
    text = x["text"]
    u, v = x["v"][a], x["v"][b]
    left, right = text[a, RADIUS - 1], text[b, RADIUS + 1]
    core = [x["b"][a], text[a, RADIUS]]
    mid = [text[a, RADIUS + j] for j in range(1, gap)]
    assert (text[a, RADIUS + gap] == text[b, RADIUS]).all()
    balance = dict(
        book=[],
        scripts=[script(left), script(right)],
        inside=mid,
        near=mid + [script(left), script(right)],
        exact=mid + [left, right],
    )
    return {key: shuffled(u, v, core + more, trials, rng) for key, more in balance.items()}


def describe(x, choices, books, trials, rng, prior=None):
    a, b, gap = edges(x)
    match = x["v"][a] == x["v"][b]
    local = choices[x["v"]]
    sound = x["text"][:, RADIUS]
    assert np.array_equal(x["b"][a], x["b"][b])
    assert np.array_equal(sound[a], sound[b])

    def count(pos):
        n = int(pos.sum())
        record = dict(n=n, same=int(match[pos].sum()))
        if not n:
            return record
        if prior:
            record["independent"] = {
                k: float((p[a[pos]] * p[b[pos]]).sum(-1).mean()) for k, p in prior.items()
            }
            record["argmax"] = {
                k: float((p[a[pos]].argmax(1) == p[b[pos]].argmax(1)).mean())
                for k, p in prior.items()
            }
        return record

    result = {}
    for lo, hi in RANGES:
        mask = (gap >= lo) & (gap <= hi)
        part = result[lo] = count(mask)
        part["pages"] = int(len(np.unique(x["page"][a[mask]])))
        part["volume"] = {
            books[k - 1]: count(mask & (x["b"][a] == k)) for k in np.unique(x["b"][a[mask]])
        }
        part["letters"] = {chr(k): count(mask & (sound[a] == k)) for k in np.unique(sound[a[mask]])}
        print(
            lo,
            part["n"],
            part["same"],
            round(part["same"] / part["n"], 4),
            {k: round(r, 3) for k, r in part.get("independent", {}).items()},
            flush=True,
        )
        if lo == hi:
            part["pairings"] = conditional(x, a[mask], b[mask], lo, trials, rng)
            part["contexts"] = Counter(
                "".join(chr(v) if v > 1 else "□" for v in seq)
                for seq in x["text"][a[mask], RADIUS : RADIUS + lo + 1]
            ).most_common(20)
            part["choices"] = Counter(
                a_char + b_char
                for a_char, b_char in zip(local[a[mask]], local[b[mask]], strict=True)
            ).most_common(40)
            for key, r in part["pairings"].items():
                print(
                    " ",
                    key,
                    r["same"],
                    r["n"],
                    round(r["expected"], 1),
                    r["interval"],
                    "variable n",
                    r["exchangeable"],
                    flush=True,
                )
    return result


def run(root, trials, seed):
    base = root / "spelling"
    group = read(base / "config.json")
    choices = np.array(["", *[r["char"] for r in read(base / "profiles.json")["forms"]]])
    rng = np.random.default_rng(seed)
    info = dict(trials=trials, seed=seed, splits={})
    for split in ("train", "val", "test"):
        print(split, flush=True)
        cfg = group["splits"][split]
        x = load(root, split)
        prior = {}
        fingerprints = dict(input=cfg["hash"])
        if split != "train":
            file = base / f"ensemble-{split}.npz"
            with np.load(file) as z:
                prior = {k: z["supported_" + k] for k in ("constant", "counts", "ensemble")}
            fingerprints["prior"] = hash_of(file)
        data = describe(x, choices, group["books"], trials, rng, prior)
        info["splits"][split] = dict(range=data, **fingerprints)
    file = base / "alternation-data.json"
    file.write_text(json.dumps(info, ensure_ascii=False, indent=1, allow_nan=False) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--trials", type=int, default=4095)
    p.add_argument("--seed", type=int, default=4071391)
    run(**vars(p.parse_args()))
