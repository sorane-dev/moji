"""Match the openings in a fixed practice sheet to a demonstrated hand.

Only a row's membership in the practice sheet is retained, so a model
does not have to know the character being edited. All paired coordinates
are measured on the 16 original and up to 16 additional practice letters.
"""

from argparse import ArgumentParser
import json
from pathlib import Path

import numpy as np
import torch

from elastic_curves import Contours
from sources import ROOT, fonts, hash_of
from tip_arcs import curves, extract, STEPS
from tip_compare import Cast, THRESH
from tip_labels import CHARS
from tip_exchange import FACES
from tip_matrix import Matrix, encode, format_query
from tip_harvest import observe
from tip_set import context
from tip_panel import sans
from tip_serif import decode, rise, summarize
from tip_serif_inputs import load_rise
from tip_serif_path import load_shape
from tip_net import restore
from tip_prior import Context


def panel(root):
    d = json.loads((root / "nibs" / "practice" / "panel.json").read_text())
    assert d["generation"] == CHARS["probes"]
    assert len(set(d["generation"] + d["practice"])) == 32
    return "".join(sorted(d["generation"])) + "".join(sorted(d["practice"]))


def base_controls(root, cast, sans):
    order = {ord(c): i for i, c in enumerate(panel(root))}
    ids = np.flatnonzero((cast.tags[:, 2] == int(sans)) & np.isin(cast.tags[:, 0], list(order)))
    return dict(
        letter=np.array([order[x] for x in cast.tags[ids, 0]]),
        kind=cast.kind[ids],
        f=cast.feat[ids],
        x=np.c_[cast.queries[ids], cast.photo[ids]],
    )


def printed(root, m, name, inputs=False):
    c = Contours(fonts(root)[name])
    guides = json.loads((root / "nibs" / "hints.json").read_text())["hints"]
    records = []
    ink = []
    try:
        for order, ch in enumerate(panel(root)):
            if ch not in guides or ord(ch) not in c.map:
                continue
            rings = curves(c.get(ch))
            for tip in extract(rings, guides[ch][1]):
                image, f = observe(rings, tip)
                records.append((order, tip.kind, f, tip.path))
                ink.append(image)
    finally:
        c.close()
    letter, kind, f, arc = map(np.stack, zip(*records))
    x = format_query(f, kind)
    if inputs:
        photo = context(np.stack(ink)).astype(np.float32) / 128 - 0.32
        return dict(letter=letter, kind=kind, f=f, x=np.c_[x, photo])
    y = (encode(arc, f) - m.mean) @ m.basis.T / (m.scale**0.76)
    return dict(letter=letter, kind=kind, f=f, x=x, y=y.astype(np.float32))


def align(source, target):
    """Pair by observed class and letter, then by proximity. No terminal shapes."""

    def pos(z):
        f = z["f"]
        return f[:, :2] + STEPS[z["kind"]] * f[:, 2:3]

    a, b = pos(source), pos(target)
    same = (source["letter"][:, None] == target["letter"]) & (
        source["kind"][:, None] == target["kind"]
    )
    i, j = np.nonzero(same)
    d = np.linalg.norm(a[i] - b[j], axis=1)
    seen_a, seen_b = set(), set()
    pairs = []
    for x in np.argsort(d, kind="stable"):
        if d[x] > THRESH:
            break
        if i[x] in seen_a or j[x] in seen_b:
            continue
        pairs.append((i[x], j[x]))
        seen_a.add(i[x])
        seen_b.add(j[x])
    return np.asarray(sorted(pairs), dtype=int).reshape(-1, 2).T


def controls(printed, m):
    ids = printed["letter"] < 16
    x, y, f = (printed[k][ids] for k in ("x", "y", "f"))
    use = x[:, 0] == 1
    h = rise(decode(m, y[use], f[use]), f[use, 3])
    p = summarize(x[use], h)
    r = torch.tensor(x[None]), torch.tensor(y[None]), torch.ones(1, len(y), dtype=torch.bool)
    return r, torch.tensor(p[None])


class Pens:
    def __init__(self, root):
        base = root / "nibs"
        self.m = Matrix(root)
        self.net = Context(restore(base / "paired")[0], root, 1.5)
        self.rank = load_rise(base / "serif-one")
        self.path = load_shape(base / "serif-turn")

    def supply(self, target):
        self.refs, self.panel = controls(target, self.m)

    @torch.inference_mode()
    def draw(self, source):
        x = source["x"]
        f = source["f"]
        old = []
        new = []
        for start in range(0, len(f), 768):
            s = slice(start, start + 768)
            q = torch.tensor(x[s])
            args = (q[:, :16], q[:, 16:], torch.zeros(len(q), dtype=torch.long))
            z = self.net.encode(args, self.refs)[1]
            old.append(z.numpy())
            w = z.clone()
            use = q[:, 0] == 1
            if use.any():
                n = int(use.sum())
                h = self.panel.expand(n, -1)
                wanted = self.rank(q[use], q.new_zeros(n, 1, 17), h).clamp(0, 150)
                g = f[s][use.numpy()]
                first = z[use]
                orig = decode(self.m, first.numpy(), g)
                peak = torch.tensor(rise(orig, g[:, 3]))
                w[use] = self.path(q[use, :16], first, peak, wanted, h)
            new.append(w.numpy())
        return np.vstack(old), np.vstack(new)

    def packet(self, source, target):
        self.supply(target)
        i, j = align(source, target)
        z, v = self.draw({k: val[i] for k, val in source.items()})
        g = target["f"][j]
        u = source["f"][i]
        actual = target["y"][j]
        return dict(
            letter=target["letter"][j],
            kind=target["kind"][j],
            f=u,
            g=g,
            x=source["x"][i],
            z=z,
            z1=v,
            code=actual,
            goal=decode(self.m, actual, g),
            row=i,
        )


def prepare(root):
    torch.set_num_threads(3)
    book = Cast(root)
    pens = Pens(root)
    folder = root / "nibs" / "practice"
    source = [base_controls(root, book, s) for s in (False, True)]
    for name, rows in zip(("mincho", "gothic"), source):
        np.savez(folder / (name + ".npz"), **rows)
    log = {}
    for j, name in enumerate(FACES):
        if j == 9:
            continue
        target = printed(root, pens.m, name)
        d = pens.packet(source[sans(j)], target)
        counts = [np.bincount(d["kind"][d["letter"] < n], minlength=4).tolist() for n in [16, 32]]
        print(name, *counts, flush=True)
        file = folder / (name + ".npz")
        np.savez(file, **d)
        log[name] = dict(sha=hash_of(file), counts=counts, font=hash_of(fonts(root)[name]))
    (folder / "evidence.json").write_text(json.dumps(log, indent=1) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    prepare(**vars(p.parse_args()))
