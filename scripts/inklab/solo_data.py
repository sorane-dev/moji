"""Learn from the change between a component in context and its independent form.

The candidate bank is built from compatible CFF fragments of OTHER letters.
Even for training it never consults the whole-glyph fallback of the library.
Neither a test character image nor the outline of a test compound enters here.
"""

from argparse import ArgumentParser
from collections import defaultdict
import json
from pathlib import Path
from time import monotonic

import numpy as np

from cut_geometry import prepare
from ids_tree import SLOTS
from loop_model import Lexicon
from loop_press import support
from pieces_data import STYLES
from sources import ROOT, hash_of
from tree_data import Corpus
from tree_ridge import Vocabulary

LIMIT = 12
REVISION = 1


def stats(mask):
    # Optical box plus two normalized ink profiles. Based exclusively on
    # the observed fragment, or on a synthetic guide at prediction time.
    x = np.asarray(mask, dtype=np.float32) / 255.0
    mass = x.sum().clip(1e-4)
    lower, upper, stats = [], [], []
    for axis in (0, 1):
        row = x.sum(axis=axis) / mass
        cdf = row.cumsum(dtype=float)
        edges = np.arange(129)
        lo, hi = np.interp([0.006, 0.994], np.r_[0, cdf], edges)
        lower.append(lo)
        upper.append(hi)
        loc = np.arange(128) + 0.5
        center = row @ loc
        width = np.sqrt(row @ (loc - center) ** 2)
        stats.extend([(center - 64.0) / 32.0, width / 16.0 - 1.0])
        stats.extend(row.reshape(16, 8).sum(-1) * 8 - 0.5)
    stats.extend([np.log(mass / 1400.0).clip(-4, 3)])
    for q in [x, x.T]:
        for step in (1, 3, 6, 12):
            stats.append(2 * np.minimum(q[:, step:], q[:, :-step]).sum() / mass - 1)
    return np.array(lower + upper, np.float32), np.array(stats, np.float32)


def drafts(book, reg, c, exclude=-1):
    # No reg.known, no corpus alpha, no label embedding.
    ranked = []
    for role in reg.peers.get(c, ()):
        if exclude in reg.groups[role]:
            continue
        assert role[-1] == c and len(role) == 3
        for key in book.keys.get(book.index[role], [])[:6]:
            sample = book.get(key)
            merit = support(sample) + 0.47 * np.log1p(sample.count)
            ranked.append((merit, key, role))
    for merit, key, role in sorted(ranked, reverse=True)[:LIMIT]:
        item = book.get(key)
        assert item.examples and c not in item.examples
        yield merit, item, role


def analyze(item, template, slot, merit, style):
    bounds, v = stats(item["img"])
    fact = template.facts
    m = np.r_[
        np.eye(len(SLOTS))[slot],
        [
            float(style),
            np.log1p(template.count) / 3,
            np.log1p(fact["support"]) / 3,
            fact["probability"],
            fact["confidence"],
            fact["complete"],
            fact["consensus"],
            fact["quality"],
            fact["deviation"],
            fact["uncertainty"],
            merit / 5,
            np.log1p(len(item["x"])) / 4 - 1.0,
            np.log1p(len(template.ends)) / 2 - 1.0,
            min(2.0, abs(float(item["area"])) / (item["img"].sum() / 255.0 + 0.1)),
        ],
        (bounds[:2] - 32) / 32.0,
        (bounds[2:] - 96) / 32.0,
        v,
    ].astype(np.float32)
    assert np.all(np.isfinite(m))
    return bounds, m


def guide(root, corpus, split):
    if split == "train":
        from loop_prior import open_guess

        images, ids = open_guess(root, "inverse")
        return ids, images[ids], hash_of(root / "loop-data/inverse.json")
    folder = root / ("tree-" + split)
    if not (folder / "inverse.json").exists():
        folder = root / ("solo-inverse-" + split)
    record = json.loads((folder / "inverse.json").read_text())
    assert hash_of(folder / "inverse.npz") == record["sha"]
    assert record["signature"][0] == hash_of(root / "tree/model.safetensors")
    ids = np.array(record["indices"])
    for i, plan in zip(ids, record["plans"], strict=True):
        assert plan["policy"] == "inverse" and plan["recipe"] == corpus.rows[split][i][0]
    with np.load(folder / "inverse.npz") as t:
        return ids, t["raw"], record["sha"]


def make(root, style, subset):
    t = monotonic()
    corpus = Corpus(root)
    reg = Vocabulary(corpus.rows["train"])
    book = Lexicon(root, style)
    cut = STYLES.index(style)
    folder = root / "solo-data" / style
    folder.mkdir(parents=True, exist_ok=True)
    for split in subset:
        ids, hints, stamp = guide(root, corpus, split)
        shapes = []
        info = []
        arrays = defaultdict(list)
        features = []
        partial = []
        for j, i in enumerate(ids):
            c, formula, _ = corpus.rows[split][i]
            mask = hints[j, cut]
            rect, optic = stats(mask)
            features.append(np.r_[(rect - np.array([12, 12, 116, 116])) / 24, optic])
            n = len(info)
            for merit, template, role in drafts(book, reg, c, int(i) if split == "train" else -1):
                item = prepare(template.paths(template.center))
                assert item["img"].any() and np.array_equal(item["on"], template.anchor)
                slot = SLOTS.index(role[:2])
                box, context = analyze(item, template, slot, merit, cut)
                m = len(item["x"])
                info.append((j, i, template.group, m, slot))
                shapes.append(context)
                for k in ("x", "adj", "geo", "view", "base"):
                    arrays[k].append(item[k])
                arrays["box"].append(box)
            if len(info) == n:
                partial.append(c)
            if j and j % 600 == 0:
                print(style, split, j, len(info), round(monotonic() - t, 1), flush=True)
        values = {k: np.concatenate(v) if k != "box" else np.stack(v) for k, v in arrays.items()}
        values["geo"] = values["geo"].astype(np.float16)
        values["adj"] = values["adj"].astype(np.int32)
        values["hint"] = hints[:, cut]
        values["summary"] = np.array(features, dtype=np.float32)
        values["count"] = np.array(info, dtype=np.int32)
        values["local"] = np.array(shapes, dtype=np.float32)
        values["ids"] = ids
        values["chars"] = "".join(corpus.rows[split][i][0] for i in ids)
        file = folder / (split + ".npz")
        np.savez(file, **values)
        result = dict(
            version=REVISION,
            style=style,
            split=split,
            corpus=corpus.version,
            lexicon=book.stamp,
            guide=stamp,
            missing=partial,
            count=len(ids),
            drawings=len(info),
            sha=hash_of(file),
        )
        file.with_suffix(".json").write_text(
            json.dumps(result, indent=1, ensure_ascii=False) + "\n"
        )
        print(
            style,
            split,
            len(ids),
            len(info),
            len(values["x"]),
            len(partial),
            round(monotonic() - t, 1),
            flush=True,
        )


def load(root, style, part, book=None):
    folder = root / "solo-data" / style
    file = folder / (part + ".npz")
    note = json.loads(file.with_suffix(".json").read_text())
    assert note["version"] == REVISION and note["style"] == style and note["split"] == part
    assert note["sha"] == hash_of(file)
    if book is not None:
        assert note["lexicon"] == book.stamp
    with np.load(file) as f:
        return dict(f), note


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--style", choices=STYLES, required=True)
    p.add_argument(
        "--split", choices=["val", "train", "test"], nargs="+", default=["val", "test", "train"]
    )
    a = p.parse_args()
    make(a.root, a.style, a.split)
