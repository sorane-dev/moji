"""Planning and ink prototypes for an explicitly spelled kana column.

Keep the original reading inventory and append a disjoint channel of forms.
Both views are computed on the same training tiles; an unlabelled tile never
acquires an inferred form. The only test-time information required is text.
"""

from argparse import ArgumentParser
from pathlib import Path
import json

import numpy as np
import torch

from column_bank import per_character, assign, describe, load
from column_clarity import features
from column_plan import marginals
from columns import open_split
from jibo_data import read
from modes import shrink
from spelling_data import load as spelling
from sources import ROOT, hash_of


def distinct(ink, labels, slots, total, count, means, lookup, pad):
    # Reproduce the clarity prior on annotated examples, excluding
    # the observed tile. Contrast a letter with both other readings and
    # other spellings of its own reading. Generic kana parents cannot
    # compete against their own children.
    k, j = np.nonzero(count)
    candidates = features(torch.from_numpy(means[k, j]))
    symbols = torch.from_numpy(lookup[k])
    codes = torch.from_numpy(k)
    margin = []
    separable = []
    for i in range(0, len(ink), 512):
        take = slice(i, i + 512)
        x = torch.from_numpy(ink[take])
        y = labels[take]
        curr = y, slots[take]
        peer = torch.from_numpy(
            ((total[curr] - ink[take]) / np.maximum(count[curr][:, None, None] - 1, 1)).astype(
                "float32"
            )
        )
        graph = features(x)
        self_score = (graph * features(peer)).sum(1)
        sims = graph @ candidates.T
        other = torch.from_numpy(lookup[y])[:, None] != symbols
        alt = torch.from_numpy(y)[:, None] != codes
        competitors = other | ((codes > pad) & alt)
        diff = self_score - sims.masked_fill(~competitors, -2.0).amax(1)
        margin.append(diff.numpy())
        separable.append(torch.sigmoid((diff - 0.012) * 26.0).numpy())

    def aggregate(vals):
        out = np.zeros_like(count, dtype="float32")
        np.add.at(out, (labels, slots), np.concatenate(vals))
        return out

    score = aggregate(separable)
    base = (score.sum(1) + 1.0) / (count.sum(1) + 2.0)
    avg = (score + 12 * base[:, None]) / (count + 12.0)
    bias = (avg - base[:, None]) / 0.102
    return np.where(count > 1, bias, 0.0).clip(-2.0, 2.0).astype("float32"), (
        aggregate(margin) / count.clip(1)
    ).astype("float32")


def build(root, seed):
    out = root / "linked-bank"
    out.mkdir(parents=True, exist_ok=True)
    book = root / "column-bank"
    info = read(book / "config.json")
    groups = read(root / "jibo/groups.json")
    classes = info["classes"]
    pad = len(classes)
    forms = groups["classes"]
    codes = np.array([0] + classes)
    sound = np.array([0] + [e["label"] for e in forms])
    assert np.array_equal(codes[sound[1:]], [ord(e["sound"]) for e in forms])
    parent = np.concatenate([np.arange(pad + 1), sound[1:]])
    size = len(parent)
    record = dict(
        seed=seed,
        base=info["bank"],
        source=hash_of(root / "jibo/groups.json"),
        pad=pad,
        size=size,
        classes=classes,
        forms=forms,
        splits={},
    )
    for split in ("train", "val", "test"):
        col = load(root, split)
        other = spelling(root, split)
        v = other["segment"]
        ok = v > 0
        assert np.array_equal(col["y"][ok], sound[v[ok]])
        x = open_split(root, split)
        assert np.array_equal(col["id"], x["id"])
        assert np.array_equal(v[other["tile"][other["tile"] >= 0]], other["v"][other["tile"] >= 0])
        pics = shrink(x["x"][ok])
        del x
        label = pad + v[ok]
        base = col["tags"]
        if split == "train":
            slots, partial, n = per_character(pics, label, seed, size - 1)
            with np.load(book / "bank.npz") as original:
                n[: pad + 1] = original["count"]
            partial[: pad + 1] = np.load(book / "total.npy")
            total = partial
            mean = (total / n[..., None, None].clip(1)).astype(np.float32)
            assert np.array_equal(n[pad + 1 :].sum(1), np.bincount(v, minlength=len(sound))[1:])
            counts = np.zeros((len(sound), n.shape[1]), np.int32)
            np.add.at(counts, (v[ok], base[ok, 1]), 1)
            print(
                "training shapes",
                int((n[pad + 1 :] > 0).sum()),
                "active",
                int((n[pad + 1 :].sum(1) > 0).sum()),
                flush=True,
            )
            cues, margin = distinct(pics, label, slots, total, n, mean, parent, pad)
            old = root / "column-clarity/estimates.npz"
            with np.load(old) as z:
                cues[: pad + 1] = z["score"]
                margin[: pad + 1] = z["margin"]
            record["clarity"] = hash_of(old)
            # Reuse all the measured transition tags of the original columns,
            # including the actual predecessor for each labelled tile.
            annotated = base[ok].copy()
            annotated[:, 1] = slots
            tags = np.concatenate([base, annotated])
            entry = np.r_[-1, base[:-1, 0]]
            letters = np.r_[col["y"], label]
            items = {"y": letters, "tags": tags}
            priors = marginals(items, size)
            layout = describe(mean, n, letters, tags, classes, entry=np.r_[entry, entry[ok]])
            bank = out / "bank.npz"
            np.savez_compressed(
                bank,
                avg=mean,
                count=n,
                features=layout,
                parent=parent,
                sound=sound,
                coarse=counts,
                priors=priors,
                bias=cues,
                margin=margin,
            )
            np.save(out / "total.npy", total)
            record["bank"] = hash_of(bank)
            record["total"] = hash_of(out / "total.npy")
        else:
            slots = assign(pics, label, mean, n)
        available = n[label].sum(1) > 0
        match = ok.copy()
        match[ok] = available
        keys = col["y"].copy()
        keys[match] = pad + v[match]
        tag = base.copy()
        tag[match, 1] = slots[available]
        assert np.array_equal(parent[keys], col["y"])
        assert np.all(n[keys, tag[:, 1]] > 0)
        file = out / f"{split}.npz"
        np.savez_compressed(file, y=keys, tags=tag, v=v, original=col["y"], before=base[:, 1])
        record["splits"][split] = dict(
            n=len(keys),
            tagged=int(ok.sum()),
            available=int(match.sum()),
            hash=hash_of(file),
            marks=hash_of(root / f"spelling/{split}.npz"),
            tiles=hash_of(book / f"{split}.npz"),
        )
        print(split, record["splits"][split], flush=True)
    (out / "config.json").write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n")


def linked(root, split):
    path = root / "linked-bank"
    cfg = read(path / "config.json")["splits"][split]
    src = path / f"{split}.npz"
    assert (
        hash_of(src) == cfg["hash"] and hash_of(root / f"column-bank/{split}.npz") == cfg["tiles"]
    )
    d = load(root, split)
    with np.load(src) as a:
        assert np.array_equal(a["original"], d["y"])
        return d | dict(a)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--seed", type=int, default=241790)
    build(**vars(p.parse_args()))
