"""Render a named component independently, preserving its donor commands."""

from argparse import ArgumentParser
from pathlib import Path
from time import monotonic

import numpy as np

from cut_motion import outline_info
from elastic_curves import render
from loop_model import Lexicon
from pieces_data import STYLES
from role_notice import notices
from score_loops import freeze, save
from solo_model import read
from solo_tasks import Examples
from sources import ROOT, hash_of
from tree_data import Corpus

METHODS = ("stretch", "box", "blind", "expand", "vote")


def quantize(base):
    return np.rint(base / 0.128) * 0.128


def overlap(tiles):
    f = np.asarray(tiles, np.float32).reshape(len(tiles), -1) / 255.0
    gram = f @ f.T
    norm = np.diag(gram)
    return 2 * gram / (norm[:, None] + norm[None, :]).clip(0.001)


def pick(book, c, hint, candidates, simple=False):
    """Identify the most trustworthy context without any external recognizer.

    A vote needs both shape agreement across donors and a sharp prediction.
    Confidence and multiplicity enter as bounded priors. The blind ranking
    has no access to the image guide, even for selecting a template.
    """
    if not candidates:
        raise ValueError("no example of this part")
    records = []
    images = []
    for row in candidates:
        p = book.get(int(row["group"]))
        role = book.meta["entries"][p.token]
        assert role[2] == c and c not in p.examples
        pa = p.paths(row["end"])
        assert len(pa) == len(p.ends) and row["end"].shape == p.center.shape
        records.append(
            dict(
                group=p.group,
                examples=p.examples,
                count=p.count,
                op=role[0],
                slot=role[1],
                quality=p.facts["quality"],
                cost=row["cost"].tolist(),
            )
        )
        images.append(row["alpha"])
    cost = np.stack([q["cost"] for q in candidates])
    estimate = cost @ [1.0, 0.6]
    if simple:
        index = int(np.argmin(estimate))
        return index, records
    prox = overlap([*images, hint])
    if len(images) > 1:
        affinity = (prox[:-1, :-1].sum(1) - 1) / (len(images) - 1)
    else:
        affinity = np.array([0.5])
    conf = np.array([k["quality"] for k in records])
    number = np.array([min(1.0, np.log1p(k["count"]) / np.log(10.0)) for k in records])
    votes = prox[-1, :-1] + 0.55 * affinity + 0.09 * conf + 0.048 * number - 0.135 * estimate
    for j, row in enumerate(records):
        row.update(agreement=float(affinity[j]), guide=float(prox[-1, j]), score=float(votes[j]))
    return int(np.argmax(votes)), records


def candidate(data, batch, index):
    start, step, cost = batch[index]
    end = data.solve(index, start, step)
    item = data.item(index)
    group = int(data.f["count"][index, 2])
    return dict(group=group, base=start, end=end, cost=cost, alpha=render(end, *outline_info(item)))


def choose(data, net, book):
    a = data.predict(net)
    b = data.predict(net, blind=True)
    shapes = {m: {} for m in METHODS}
    notes = []
    for j, c in enumerate(data.names):
        options = data.groups[j]
        if not len(options):
            notes.append(dict(empty=True))
            continue
        blind = [candidate(data, b, i) for i in options]
        guided = [candidate(data, a, i) for i in options]
        hint = data.f["hint"][j]
        i, independent = pick(book, c, None, blind, True)
        k, rec = pick(book, c, hint, guided)
        best = int(np.argmin([r["cost"] @ [1.0, 0.6] for r in guided]))
        origin = options[0]
        item = data.item(origin)
        ext = data.f["box"][origin]
        zoom = np.clip(np.array([108.0, 112.0]) / np.maximum(2.0, ext[2:] - ext[:2]), 0.5, 5.5)
        stretch = (item["x"] - (ext[:2] + ext[2:]) * 0.5) * zoom + 64.0
        case = dict(
            stretch=(guided[0], stretch),
            box=(guided[best], guided[best]["base"]),
            blind=(blind[i], blind[i]["end"]),
            expand=(guided[best], guided[best]["end"]),
            vote=(guided[k], guided[k]["end"]),
        )
        for tag, (entry, xy) in case.items():
            p = book.get(entry["group"])
            assert p.center.shape == xy.shape
            shapes[tag][ord(c)] = p.paths(quantize(xy))
        notes.append(dict(candidates=rec, blind=i, independent=independent, expand=best, vote=k))
    return shapes, notes


def make(root, model, split, style, out=None):
    t = monotonic()
    folder = (out or root / ("solo-" + split)) / style
    folder.mkdir(exist_ok=True, parents=True)
    book = Lexicon(root, style)
    model = model or root / "solo"
    net, cfg = read(model)
    designation = hash_of(model / "model.safetensors")
    corpus = Corpus(root)
    data = Examples(root, style, split, "cpu")
    assert data.note["corpus"] == corpus.version
    assert data.note["lexicon"] == book.stamp
    assert cfg["sources"][STYLES.index(style)]["lexicon"] == book.stamp
    chars = data.names
    assert set(chars).isdisjoint(c for c, _, _ in corpus.rows["train"])
    assert chars == "".join(corpus.rows[split][i][0] for i in data.f["ids"])
    shapes, notes = choose(data, net, book)
    assert hash_of(model / "model.safetensors") == designation
    job = dict(
        style=style,
        split=split,
        chars=chars,
        indices=data.f["ids"].tolist(),
        source=data.note,
        model=designation,
        notes=notes,
        fonts={},
    )
    credit = notices(root, folder)
    for tag, drawing in shapes.items():
        job["fonts"][tag] = freeze(folder, style, tag, drawing, job, credit, preserve=True)
    save(folder, job)
    print(style, split, len(chars), len(shapes["vote"]), round(monotonic() - t, 1), flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--model", type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--style", choices=STYLES, nargs="+", default=STYLES)
    p.add_argument("--split", choices=["val", "test"], default="val")
    a = p.parse_args()
    for s in a.style:
        make(a.root, a.model, a.split, s, a.out)
