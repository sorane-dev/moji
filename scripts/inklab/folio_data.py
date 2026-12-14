"""Book-conditioned transfer. A prompt is 16 matched labels, one crop
each, from reserved pages of each unseen volume. The targets have other
transcription labels and are on other pages. They are never network inputs.

Holdout label sets were chosen by *counts only* from these 7+7 books, not
examples, style scores, or recognition rates. Book is deliberately not a
synonym for author, scribe, cutter or printing date.
"""

import argparse
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
import numpy as np

from archive import PAGE, U, records, gather, dataset
from sources import ROOT, hash_of

SUPPORT = "けせほれかきつとなひめらもやよる"
QUERY = "あいくこさしすそたちてにのはふへまりをん"
assert len(set(QUERY + SUPPORT)) == 36 and len(SUPPORT) == 16
ORDER4 = [1, 4, 7, 15, 2, 6, 9, 13, 0, 3, 5, 8, 10, 11, 12, 14]


def read(file):
    return json.loads(file.read_text())


def folder(root):
    return root / "folio"


def alphabet(root):
    return read(root / "modes/config.json")["classes"]


def training_set(root):
    data = dataset(root, classes=alphabet(root))
    assert data["key"] == read(root / "modes/config.json")["split"]
    return data


def ids(text, codes):
    return np.asarray([codes.index(ord(c)) + 1 for c in text])


def letters(y, codes):
    return "".join(chr(codes[i - 1]) for i in y)


def permutation(values, seed):
    return np.random.default_rng(seed).permutation(values)


def prepare(root, split, seed):
    base = folder(root)
    base.mkdir(parents=True, exist_ok=True)
    db, shards, rows, bpos, sets = records(root)
    codes = alphabet(root)
    lut = np.zeros(0x110000, dtype=np.int32)
    lut[codes] = np.arange(len(codes)) + 1
    y = lut[rows[:, U]]
    initial = sets[split]
    keep = initial[y[initial] != 0]
    shelves = {}
    unscored = {}
    pool = []
    supports = []
    log = []
    sy = ids(SUPPORT, codes)
    order = ids(QUERY, codes)
    books = []
    for k in np.unique(bpos[keep]):
        name = db["books"][k - 1]
        assert name in db[split] and name not in db["train"]
        at = keep[bpos[keep] == k]
        if len(at) < 1024:
            unscored[name] = len(at)
            continue
        pages = np.unique(rows[at, PAGE])
        chunk = permutation(pages, int(k) + 3296)[: max(4, len(pages) // 5)]
        refs = np.isin(rows[at, PAGE], chunk)
        reserved = at[refs]

        # One secondary drawing of the same reference set for a repeatability
        # check. Do not feed it to the generator or use it to tune styles.
        def pick_ref(t):
            idx = reserved[y[reserved] == t]
            return permutation(idx, seed + int(k) * 3200 + int(t))[:2]

        sheet = np.stack([pick_ref(t) for t in sy], 1)
        assert sheet.shape == (2, 16)
        supports.append(sheet)
        choices = {}
        for c in np.unique(y[at[~refs]]):
            idx = at[~refs & (y[at] == c)]
            choices[c] = permutation(idx, seed + 395767 + int(k) * 3200 + int(c))
        assert min(len(choices[t]) for t in order) >= 8
        shelves[len(books)] = choices
        pool.append([i for i in choices if codes[i - 1] >= 0x4E00 and len(choices[i]) >= 4])
        log.append(
            dict(
                name=name,
                available=len(at),
                pages=len(pages),
                reserve=len(chunk),
                ref_pool=len(reserved),
                possible_kanji=len(pool[-1]),
            )
        )
        books.append(name)
    assert len(books) == 7
    refs = np.stack(supports, 0)
    # Keep repetitions aligned across books and methods. Characters from
    # the same book may recur across the 21 kanji contrasts. Do not interpret
    # the pairs or the repeated drawings as independent units.
    key = []

    def add(section, group, vocab, repeat, index):
        common = permutation(np.arange(len(vocab) * repeat), seed + 44628 + int(index))
        for s in group:
            for j, t in enumerate(vocab):
                for u in range(repeat):
                    r = int(shelves[s][t][u])
                    key.append(
                        (section, index, s, t, u, seed + index * 4000 + common[j * repeat + u], r)
                    )

    add(0, range(7), order, 8, 0)
    compatible = []
    for j, (a, b) in enumerate(combinations(range(7), 2), 1):
        valid = sorted(set(pool[a]) & set(pool[b]))
        chars = permutation(valid, seed + 12098 + j)[:8]
        assert len(chars) == 8
        compatible.append(
            dict(books=[books[a], books[b]], eligible=len(valid), chars=letters(chars, codes))
        )
        add(1, [a, b], chars, 4, j)
    kind, pair, book, labels, rep, seeds, query = np.array(key, dtype=np.int64).T
    assert not set(rows[query, PAGE]) & set(rows[refs, PAGE].ravel())
    assert not set(labels) & set(sy) and not set(query) & set(refs.ravel())
    assert np.array_equal(y[query], labels)
    assert (y[refs] == sy).all()
    assert len(query) == 7 * 8 * 20 + 21 * 2 * 8 * 4

    def materialize(v):
        return gather(root, False, shards, v.ravel()).reshape(*v.shape, 64, 64)

    x = materialize(refs)
    truth = materialize(query)

    def stamps(arr):
        return {sha256(a.tobytes()).digest() for a in arr.reshape(-1, 64, 64)}

    if stamps(x) & stamps(truth):
        raise ValueError("duplicated support and query crops")
    common = dict(kind=kind, pair=pair, book=book, y=labels, rep=rep, seeds=seeds)
    # Use positional indices only, no absolute page/book keys or target
    # images. The book column is just a row index in the reference sheet.
    prefix = base / split
    np.savez_compressed(prefix.with_suffix(".npz"), **common, sy=sy, x=x[:, 0], order=ORDER4)
    np.savez_compressed(
        base / (split + "-answers.npz"),
        ink=truth,
        extra=x[:, 1],
        reference=refs,
        idx=query,
        page=rows[query, PAGE],
        rpage=rows[refs, PAGE],
    )
    names = {"question": prefix.with_suffix(".npz"), "answer": base / (split + "-answers.npz")}
    meta = dict(
        books=books,
        groups=log,
        excluded_below_1024=unscored,
        support=SUPPORT,
        kana=QUERY,
        split=split,
        pairs=compatible,
        unique_queries=len(np.unique(query)),
        queries=len(query),
        pages=len(np.unique(rows[query, PAGE])),
        seed=seed,
        hashes={k: hash_of(f) for k, f in names.items()},
    )
    prefix.with_suffix(".json").write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n")
    print(
        split,
        len(books),
        len(query),
        "unique",
        meta["unique_queries"],
        "pages",
        meta["pages"],
        "excluded",
        unscored,
        "kanji",
        len(set(labels[kind == 1])),
        flush=True,
    )


def load(root, split, answers=False):
    base = folder(root)
    fn = base / (split + ".npz")
    cfg = read(base / (split + ".json"))
    assert hash_of(fn) == cfg["hashes"]["question"]
    with np.load(fn) as z:
        data = dict(z)
    if answers:
        other = base / (split + "-answers.npz")
        assert hash_of(other) == cfg["hashes"]["answer"]
        with np.load(other) as z:
            data.update(z)
    return data, cfg


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--seed", type=int, default=74729)
    a = ap.parse_args()
    for split in ["val", "test"]:
        prepare(a.root, split, a.seed)
