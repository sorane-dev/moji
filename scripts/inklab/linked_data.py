"""Fixed columns for three separate spelling conditions.

1. An explicit Unicode string with annotated forms where available.
2. Change one character to another form with the same reading.
3. Predict unmarked forms from a transcription and a profile constructed
   on other pages. Here even the locations of verified labels are hidden.

No original letter shapes, neighbours' ink, advances, or contact labels
go to any synthesis routine. This is the existing column cohort; intervention
and downstream spelling are new analyses on these same books.
"""

from argparse import ArgumentParser
import json
from pathlib import Path

import numpy as np

from column_eval import cohort
from column_bank import load as load_columns
from jibo_data import read
from sources import ROOT, hash_of
from spelling_engine import engine
from spelling_data import load as annotated, context


def base(root):
    return root / "linked-data"


def candidates(bank):
    pad = bank["pad"]
    classes = bank["classes"]
    forms = bank["forms"]
    lookup = np.zeros((pad + 1, len(forms) + 1), bool)
    names = [""]
    for v, row in enumerate(forms, 1):
        label = row["label"]
        assert ord(row["sound"]) == classes[label - 1]
        names.append(row["char"])
        lookup[label, v] = True
    return lookup, names


def infer(root, bank, query, x, books):
    # Work within the supplied short text. Longer corpus context outside
    # each row is withheld, even when the spelling table has that context.
    law = engine(root)
    assert [r["char"] for r in law.forms] == [r["char"] for r in bank["forms"]]
    codes = np.asarray([0] + bank["classes"])
    text = codes[query]
    spans = text.shape[1]
    use = law.a.lookup[text] > 0
    i, j = np.nonzero(use)
    codes = context(text.ravel(), i * spans + j, j, np.full(len(i), spans))
    hist = np.zeros((int(x["b"].max()) + 1, len(law.forms) + 1), np.int64)
    ref = x["reference"]
    np.add.at(hist, (x["b"][ref], x["v"][ref]), 1)
    v = np.zeros_like(query, dtype=np.int64)
    control = np.zeros_like(v)
    for book in np.unique(books):
        loc = np.flatnonzero(books[i] == book)
        if not len(loc):
            continue
        labels, _, local, _, score = law.profile(codes[loc], hist[book])
        opts = law.a.choices[labels]
        v[i[loc], j[loc]] = opts[np.arange(len(loc)), score.argmax(1)]
        control[i[loc], j[loc]] = opts[np.arange(len(loc)), local.argmax(1)]
    assert np.array_equal(v > 0, use)
    return v, control


def alternate(v, y, eligible, counts, seed):
    switch = v.copy()
    move = np.full(len(v), -1, np.int32)
    for j, (current, line) in enumerate(zip(v, y, strict=True)):
        rng = np.random.default_rng(int(seed[j]) + 7017382)
        good = np.flatnonzero((current > 0) & (eligible[line].sum(1) >= 2))
        # Prefer the interior where two seams are at stake.
        inner = good[(good > 0) & (good < len(current) - 1)]
        if len(good):
            k = rng.choice(inner if len(inner) else good)
            ids = np.flatnonzero(eligible[line[k]])
            ids = ids[ids != current[k]]
            mass = np.sqrt(counts[ids])
            next_form = rng.choice(ids, p=mass / mass.sum())
            move[j] = k
            switch[j, k] = next_form
    assert np.array_equal((move >= 0).astype(int), (switch != v).sum(1))
    return switch, move


def material(root, bank, split, n, seed):
    x = annotated(root, split)
    data = load_columns(root, split)
    pos, y, ids, books = cohort(root, split, n)
    assert len(np.unique(pos)) == pos.size
    pages = ids[:, 0, 0]
    eligible, names = candidates(bank)
    support_pages = np.unique(x["page"][x["reference"]])
    away = ~np.isin(pages, support_pages)
    v = x["segment"][pos]
    assert eligible[y[v > 0], v[v > 0]].all()
    with np.load(root / "linked-bank/bank.npz") as f:
        freq = np.r_[0, f["count"][bank["pad"] + 1 :].sum(1)]
    active = eligible & (freq > 0)[None, :]
    inferred, common = infer(root, bank, y, x, books)
    seeds = np.arange(len(pos)) + seed + 70_000 * n
    choices, changed = alternate(v, y, active, freq, seeds)
    assert eligible[y[choices > 0], choices[choices > 0]].all()
    for k in (inferred, common):
        assert eligible[y[k > 0], k[k > 0]].all()
    multi = (v > 0) & (eligible[y].sum(2) > 1)
    assert np.all(freq[v[multi]] > 0)
    # Questions and keys saved separately. Deliberately do not store
    # information about which row belongs to which test book in questions.
    folder = base(root)
    folder.mkdir(exist_ok=True)
    file = folder / f"{split}-{n}.npz"
    answer = folder / (file.stem + "-answers.npz")
    np.savez_compressed(
        file, y=y, v=v, alt=choices, move=changed, seeds=seeds, inferred=inferred, common=common
    )
    np.savez_compressed(
        answer,
        book=books,
        pos=pos,
        id=ids,
        multi=multi,
        away=away,
        links=data["links"][pos[:, :-1]],
    )
    info = dict(
        n=n,
        split=split,
        bank=bank["bank"],
        seed=seed,
        rows=len(y),
        pages=len(np.unique(pages)),
        forms=int((v > 0).sum()),
        multi=int(multi.sum()),
        active=int((changed >= 0).sum()),
        changed_inner=int(((changed > 0) & (changed + 1 < n)).sum()),
        eligible_auto=int(away.sum()),
        support=int((multi & away[:, None]).sum()),
        query=hash_of(file),
        answer=hash_of(answer),
        profile=hash_of(root / "spelling/profiles.json"),
        annotation=hash_of(root / f"spelling/{split}.npz"),
    )
    file.with_suffix(".json").write_text(json.dumps(info, indent=1) + "\n")
    print(split, n, {k: v for k, v in info.items() if isinstance(v, int)}, flush=True)


def load(root, split, n, answers=False):
    path = base(root) / f"{split}-{n}.npz"
    cfg = read(path.with_suffix(".json"))
    assert cfg["query"] == hash_of(path)
    with np.load(path) as z:
        data = dict(z)
    if answers:
        goal = path.with_name(path.stem + "-answers.npz")
        assert cfg["answer"] == hash_of(goal)
        with np.load(goal) as z:
            data.update(z)
    return data, cfg


def build(root, seed):
    bank = read(root / "linked-bank/config.json")
    for split in ["val", "test"]:
        for n in [4, 8]:
            material(root, bank, split, n, seed)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--seed", type=int, default=188108)
    build(**vars(p.parse_args()))
