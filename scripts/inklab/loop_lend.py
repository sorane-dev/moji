"""Propose replacement drawings from other contexts of a constituent.

Reading only training outlines, even when the desired glyph happens to be
encoded in a font on disk. A source may be a compound *containing* the
constituent, or the constituent used on its own. Keep a provenance trail.
"""

from dataclasses import dataclass

import cv2
import numpy as np

from elastic_axes import coupled, contact
from ids_tree import parse, write
from loop_data import Loops
from loop_flex import bend, fit, loss, mask_of, match, residual
from loop_press import Draft, Unsupported, support
from tree_data import Corpus
from tree_ridge import Vocabulary


@dataclass
class Proposal:
    paths: list
    source: str
    group: int
    count: int
    quality: float


class Library:
    def __init__(self, root, book):
        self.book = book
        self.corpus = Corpus(root)
        self.reg = Vocabulary(self.corpus.rows["train"])
        self.loops = Loops(root, book.style, self.corpus)
        self.boxes = {}
        with np.load(self.loops_folder(root) / "records.npz") as r:
            links = r["links"]
            bounds = r["bounds"]
            for op, ids in self.reg.layouts.items():
                if not ids:
                    continue
                for s in range(len(self.reg.forms[ids[0]][1])):
                    assert (links[ids, s] > 0).all()
                    xy = bounds[ids, s]
                    if (xy[:, 2] > xy[:, 0]).any():
                        self.boxes[op, s] = np.median(xy[xy[:, 2] > xy[:, 0]], 0) * 0.128

    def loops_folder(self, root):
        return root / "loop-data" / self.book.style

    def peers(self, key, limit=5, include=False, exclude=()):
        op, k, x = key
        options = []
        i = self.reg.known(parse(x))
        if i >= 0:
            symbols = self.reg.records[i][0]
            yield Proposal(self.loops.paths(self.loops.ids(i)), symbols, -1, 1, 1.0)
        for other in self.reg.peers.get(x, []):
            if not include and other == key:
                continue
            tok = self.book.index[other]
            for g in self.book.keys.get(tok, [])[:3]:
                if g in exclude:
                    continue
                p = self.book.get(g)
                q = support(p) + 0.57 * np.log1p(p.count) + 1.0 * (key == other)
                options.append((q, g))
        for _, g in sorted(options, reverse=True)[:limit]:
            p = self.book.get(g)
            yield Proposal(p.paths(p.center), p.examples, g, p.count, p.facts["quality"])


def bounds(field, edge=0.009):
    h = []
    for axis in [0, 1]:
        d = np.cumsum(field.sum(axis=axis))
        x, y = np.searchsorted(d, [edge * d[-1], (1.0 - edge) * d[-1]])
        h.append((x, y + 1.0))
    return np.array(h, dtype=float).T.ravel()


def fit_box(paths, destination, strength=1.0):
    a = bounds(mask_of(paths))
    b = destination
    sz = ((b[2:] - b[:2]) / np.maximum(2.0, a[2:] - a[:2])).clip(0.4, 2.15)
    m = (b[:2] + b[2:]) * 0.5
    center = (a[:2] + a[2:]) * 0.5
    return [(cmd, p + strength * ((p - center) * sz + m - p)) for cmd, p in paths]


def expected(field, other, box):
    # Subtract a narrow halo as well. Otherwise the small errors at the
    # boundary of the neighboring shape can dominate the quantiles.
    occupied = cv2.dilate(other, np.ones((5, 5), np.uint8))
    rest = np.maximum(field - 0.88 * occupied - 0.08, 0.0)
    if rest.sum() < 28:
        return box
    a = bounds(rest, 0.016)
    return np.clip(a, box - 31.0, box + 31.0)


def polish(paths, other, field, surface, op):
    directions = (0, 1) if op in "⿰⿲" else (1, 0)
    mask = mask_of(paths)
    err = loss(field, mask, other)
    for axis in directions:
        offsets = match(mask, other, field, axis, reach=20, sigma=1.25)
        if np.max(abs(offsets)) < 0.15:
            continue
        update = bend(paths, axis, offsets)
        tmp = mask_of(update)
        diff = loss(field, tmp, other)
        if diff < err:
            paths, mask, err = update, tmp, diff
    return coupled(paths, surface)[0]


def screen(entry, field, other, box, target):
    # Each start is an independent placement proposal. An oracular
    # bounding box is never available to this function.
    options = [entry.paths, fit_box(entry.paths, target), fit_box(entry.paths, box)]
    return min(((loss(field, mask_of(x), other), j, x) for j, x in enumerate(options)))


def borrow(lib, draft, field, surface, keys, paths, minimum=5, beam=3, balance=False):
    maps = [mask_of(f) if f else np.zeros_like(field) for f in paths]
    if draft is not None:
        counts = [s.pattern.count for s in draft.winners]
        winners = [s.group for s in draft.winners]
    else:
        counts = [0] * len(keys)
        winners = []
    events = []
    # First estimate the most secure parts to avoid a blank dominating
    # every term in residual ink when no same-role realization exists.
    for j in sorted(range(len(keys)), key=lambda i: -counts[i]):
        key = keys[j]
        box = lib.boxes.get(key[:2])
        if box is None:
            raise Unsupported("版面の用例なし　" + key[0])
        if counts[j] > minimum:
            continue
        other = residual(maps, j)
        current = loss(field, maps[j], other)
        miss = np.maximum(maps[j] - field, 0.0).sum() / max(1.0, maps[j].sum())
        if counts[j] > 0 and miss < 0.105:
            if not balance:
                continue
            expected_mass = np.maximum(field - other, 0.0).sum()
            short = expected_mass - maps[j].sum()
            if short < max(46.0, 0.046 * expected_mass):
                continue
        goal = expected(field, other, box)
        choices = []
        for item in lib.peers(key, limit=6, include=True, exclude=winners):
            quick, idx, x = screen(item, field, other, box, goal)
            choices.append((quick, x, item, idx))
        best = current if paths[j] else 1.0e9
        win = None
        for quick, x, item, idx in sorted(choices, key=lambda r: r[0])[:beam]:
            if not balance and quick > best * 1.5 + 120:
                continue
            h = polish(x, other, field, surface, key[0])
            v = mask_of(h)
            raw = loss(field, v, other)
            penalty = (
                21.0
                + 0.033 * min(2500.0, maps[j].sum())
                + 49.0 * (1.0 - item.quality)
                + 11.0 * np.log1p(counts[j])
            )
            value = raw + penalty
            if value < best:
                best = value
                win = (
                    h,
                    v,
                    dict(
                        slot=j,
                        old=current,
                        new=raw,
                        start=idx,
                        group=item.group,
                        support=item.count,
                        source=item.source,
                    ),
                )
        if win is not None:
            paths[j], maps[j], record = win
            record["old"] = float(record["old"])
            events.append(record)
        if not paths[j]:
            raise Unsupported("借用できる形がありません　" + key[-1])
    return paths, events


def compose(lib, q, guide, draft=None, method="lend"):
    g = draft
    field = guide.astype(np.float32) / 255.0
    if g is None:
        try:
            g = Draft(lib.book, q, guide)
        except Unsupported:
            pass
    if g is not None:
        paths = fit(g, "seated")
        keys = g.keys
        surface = g.surface
        info = g.describe()
    else:
        tree = parse(q)
        if not isinstance(tree, tuple):
            raise Unsupported("単体の文字")
        keys = [(tree[0], j, write(t)) for j, t in enumerate(tree[1])]
        surface = contact(guide)
        paths = []
        for key in keys:
            ix = lib.book.index.get(key, 0)
            options = lib.book.keys.get(ix, [])
            if not options:
                paths.append([])
            else:
                top = lib.book.get(options[0])
                paths.append(top.paths(top.center))
        info = dict(ids=q, keys=keys)
    out, events = borrow(lib, g, field, surface, keys, paths, balance=method == "balance")
    info["borrow"] = events
    return out, info


if __name__ == "__main__":
    import argparse
    from pathlib import Path
    from time import monotonic
    from sources import ROOT
    from pieces_data import STYLES
    from loop_model import Lexicon
    from role_notice import notices
    from score_loops import predictions, freeze, scores, save

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--style", choices=STYLES, required=True)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--split", default="val", choices=["val", "test", "gallery"])
    p.add_argument("--out", type=Path)
    p.add_argument("--method", choices=["lend", "balance"], default="lend")
    a = p.parse_args()
    folder = (a.out or a.root / (a.method + "-" + a.split)) / a.style
    folder.mkdir(exist_ok=True, parents=True)
    t = monotonic()
    book = Lexicon(a.root, a.style)
    c, raw, _, rec = predictions(a.root, a.split, a.style)
    lib = Library(a.root, book)
    record = dict(
        style=a.style,
        split=a.split,
        book=book.stamp,
        loops=lib.loops.stamp,
        guide=rec["sha"],
        chars="".join(c["chars"]),
        ids=c["ids"].tolist(),
        fonts={},
        notes=[],
    )
    count = 0
    shapes = {}
    for i, (ch, q) in enumerate(zip(record["chars"], record["ids"], strict=True)):
        try:
            layer, notes = compose(lib, q, raw[i], method=a.method)
        except Unsupported as e:
            record["notes"].append({"failure": str(e)})
            continue
        shapes[ord(ch)] = [t for part in layer for t in part]
        record["notes"].append(notes)
        count += bool(notes["borrow"])
        if i % 80 == 0:
            print(a.style, i, len(shapes), count, round(monotonic() - t, 1), flush=True)
    record["fonts"][a.method] = freeze(
        folder, a.style, a.method, shapes, record, notices(a.root, folder)
    )
    save(folder, record)
    scores(a, folder)
