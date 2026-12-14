"""Blind separation followed by a comparison against tagged strokes.

The scene has only one style. Never compare against a paired font here.
The fitting procedure transduces over the collection of unlabeled glyphs
as a whole. No stroke tags enter this stage, not even for anchor symbols.
"""

import argparse
import json
from pathlib import Path
from time import monotonic

import numpy as np

from joint_parts import Views
from layer_data import InkBook, BOOKS
from metrics import interval
from role_data import make_index
from routed_parts import build
from sources import ROOT, hash_of

TEMPERATURES = [0.079, 0.066, 0.053, 0.046, 0.036, 0.030, 0.024, 0.021, 0.019, 0.017]
BASE = ["flat", "role", "joint", "routed"]


def select(book, tag):
    path = book.folder
    rows = book.rows["train"]
    turns = np.array([q[0] == "⿱" for c, q, _ in rows])
    if tag == "flat":
        mask = np.broadcast_to(np.arange(128) < 64, (len(rows), 128, 128))
        mask = np.where(turns[:, None, None], mask.transpose(0, 2, 1), mask)
        left = np.logical_and(mask, book.input >= 128)
    else:
        labels, index, z, count = make_index(rows)
        s = Views(book, path, "ink", labels, z[:, 1:], count, 1.0, 0.68, "routed-parts")
        if tag in ["role", "joint"]:
            s.unary[s.kind == 3] = -1.0e5
            s.update(s.unary, 0.05)
        values = s.support if tag == "role" else s.compare
        for tau in TEMPERATURES:
            s.update(values(None), tau)
        s.save(rows, path / tag)
        table = np.memmap(
            s.base / "options.bin", dtype=np.uint8, mode="r", shape=(int(s.offset[-1]), 128, 16)
        )
        left = np.unpackbits(table[s.pick], axis=2).view(bool)
        left[turns] = left[turns].transpose(0, 2, 1)
        left &= book.input >= 128
        np.save(path / tag / "left.npy", np.packbits(left, axis=2))
    right = (book.input >= 128) & ~left
    mask = np.packbits(np.stack([left, right], 1), axis=3)
    np.save(path / (tag + "-prediction.npy"), mask)
    return mask


def ratings(guess, target):
    assert guess.shape == target.shape
    common = np.bitwise_count(guess & target).sum((-2, -1), dtype="int32")
    union = np.bitwise_count(guess | target).sum((-2, -1), dtype="int32")
    iou = common / np.maximum(1, union)
    return np.stack([iou.mean(1), iou.min(1), iou.min(1) >= 0.95, iou.min(1) < 0.75], 1)


def answers(book):
    path = book.folder / "answers.bin"
    assert hash_of(path) == book.config["answers"]
    ref = np.memmap(path, mode="r", dtype="uint8", shape=(len(book.index), 2, 128, 16))
    assert np.array_equal(ref[:, 0] | ref[:, 1], np.packbits(book.input >= 128, axis=2))
    return ref


def best_possible(book, ref):
    # Retrospective upper bounds for choosing one (non-overlapping) option.
    # The decision below MUST never be used to construct the dictionary.
    path = book.folder / "routed-parts/ink"
    with np.load(path / "choices.npz") as z:
        off = z["offset"]
        kind = z["method"]
    masks = np.memmap(path / "options.bin", mode="r", dtype="uint8", shape=(int(off[-1]), 128, 16))
    rows = book.rows["train"]
    results = []
    for start in range(0, len(rows), 128):
        stop = min(len(rows), start + 128)
        a = off[start]
        b = off[stop]
        group = np.repeat(np.arange(start, stop), np.diff(off[start : stop + 1]))
        turn = np.array([q[0] == "⿱" for c, q, _ in rows[start:stop]])[group - start]
        left = np.array(masks[a:b])
        left[turn] = np.packbits(np.unpackbits(left[turn], axis=2).transpose(0, 2, 1), axis=2)
        target = ref[group]
        ink = target[:, 0] | target[:, 1]
        guess = np.stack([left & ink, (~left) & ink], axis=1)
        v = ratings(guess, target)
        keep = []
        for include in (False, True):
            value = v[:, 0].copy()
            if not include:
                value[kind[a:b] == 3] = -2.0
            choices = off[start:stop] - a
            high = np.maximum.reduceat(value, choices)
            pick = np.minimum.reduceat(
                np.where(value == high[group - start], np.arange(len(value)), len(value)), choices
            )
            keep.append(v[pick])
        results.append(np.stack(keep, 1))
    return np.concatenate(results)


def summarize(book, methods, oracle=True):
    folder = book.folder
    rows = book.rows["train"]
    target = answers(book)
    pred = {m: np.load(folder / (m + "-prediction.npy"), mmap_mode="r") for m in methods}
    items = {k: ratings(v, target) for k, v in pred.items()}
    if oracle:
        possible = best_possible(book, target)
        items.update(best_straight=possible[:, 0], best_seam=possible[:, 1])
    both = np.bitwise_count(target[:, 0] & target[:, 1]).sum((1, 2))
    lr = np.array([q[0] == "⿰" for c, q, _ in rows])
    _, _, z, n = make_index(rows)
    single = n[z[:, 1:]].min(1) == 1
    groups = dict(
        all=np.ones(len(lr), bool),
        lr=lr,
        tb=~lr,
        overlap=both >= 7,
        apart=both == 0,
        tb_overlap=(~lr) & (both >= 7),
        single=single,
    )
    stats = {}
    names = ["mean_iou", "min_iou", "both95", "any_below75"]
    for k, marked in groups.items():
        if not marked.any():
            continue
        m = {}
        for name, v in items.items():
            mean = v[marked].mean(0)
            m[name] = dict(zip(names, np.round(mean, 6).tolist()))
        stats[k] = dict(n=int(marked.sum()), values=m)
        print(
            k,
            int(marked.sum()),
            " ".join(
                name + " " + str(round(v["mean_iou"], 4)) + "/" + str(round(v["both95"], 4))
                for name, v in m.items()
            ),
            flush=True,
        )
    for name, baseline in [
        ("joint", "role"),
        ("routed", "joint"),
        ("layer", "routed"),
        ("peel", "routed"),
    ]:
        if name in items and baseline in items:
            delta = items[name] - items[baseline]
            stats[name + "_minus_" + baseline] = {
                m: dict(mean=round(float(v.mean()), 6), ci=interval(v))
                for m, v in zip(names, delta.T)
            }
    stats["conditions"] = dict(
        style=folder.name,
        methods=methods,
        transductive=True,
        origin=hash_of(folder / "index.json"),
        weights={k: hash_of(folder / (k + "-prediction.npy")) for k in methods},
    )
    (folder / "metrics.json").write_text(json.dumps(stats, indent=1) + "\n")
    np.savez_compressed(folder / "values.npz", **items, shared=both, lr=lr, single=single)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--sets", nargs="+", choices=BOOKS, default=BOOKS)
    ap.add_argument("--methods", nargs="+", choices=[*BASE, "layer", "peel"], default=BASE)
    ap.add_argument("--step", choices=["propose", "fit", "score", "all"], default="all")
    a = ap.parse_args()
    t = monotonic()
    for name in a.sets:
        book = InkBook(a.root, name)
        if a.step in ["propose", "all"]:
            build(book.folder, "ink", bank=book)
        if a.step in ["fit", "all"]:
            for m in a.methods:
                if m in BASE:
                    select(book, m)
                print(name, m, round(monotonic() - t, 1), flush=True)
        if a.step in ["score", "all"]:
            summarize(book, a.methods)


if __name__ == "__main__":
    main()
