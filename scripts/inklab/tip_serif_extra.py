"""Additional test against two locally supplied IPAex weights.

Do not serialize font paths, response curves or the example panels. The
figures are aggregate statistics on the same held-out character split.
"""

from argparse import ArgumentParser
from pathlib import Path
import json

import cv2
import torch
import numpy as np

from sources import ROOT, fonts, hash_of
from elastic_curves import Contours
from tip_arcs import extract, curves
from tip_compare import Cast, match
from tip_harvest import observe
from tip_labels import LABELS
from tip_matrix import Matrix, encode, format_query
from tip_serif import decode, Panels
from tip_serif_inputs import load_rise
from tip_serif_path import load_shape
from tip_serif_test import average, metrics, together
from tip_prior import Context
from tip_net import restore


def examples(root, name):
    c = Contours(fonts(root)[name])
    hints = json.loads((root / "nibs" / "hints.json").read_text())["hints"]
    found = []
    try:
        for ch, (_, marks) in hints.items():
            if LABELS[ch] not in [4, 2] or ord(ch) not in c.map:
                continue
            rings = curves(c.get(ch))
            for t in extract(rings, marks):
                if t.kind and LABELS[ch] != 4:
                    continue
                obs, f = observe(rings, t)
                found.append(
                    ([0, len(found), ord(ch), LABELS[ch], t.kind, t.stroke], obs, f, t.path)
                )
    finally:
        c.close()
    tags, ink, feat, y = map(np.stack, zip(*found))
    return tags, ink, feat, y.astype(np.float32)


def pairs(cast, sans, t, f, split):
    selected = cast.select(split, sans)
    group = np.flatnonzero(t[:, 3] == split)
    a, b, _ = match(cast.tags[selected], cast.feat[selected], t[group, 2:5], f[group])
    return selected[a], group[b]


@torch.inference_mode()
def predict(pen, cast, ids, ref):
    output = []
    for i in range(0, len(ids), 512):
        j = ids[i : i + 512]
        x = (
            torch.from_numpy(cast.queries[j]),
            torch.from_numpy(cast.photo[j]),
            torch.zeros(len(j), dtype=torch.long),
        )
        output.append(pen.encode(x, ref)[1])
    return torch.cat(output)


@torch.inference_mode()
def one(root, m, cast, name, sans):
    base = root / "nibs"
    t, ink, f, target = examples(root, name)
    q = format_query(f, t[:, 4])
    y = (encode(target, f) - m.mean) @ m.basis.T / (m.scale**0.76)
    demo = t[:, 3] == 4
    hand = Panels(dict(tags=t, features=f, x=q, y=y), m)
    panel = torch.tensor(hand.sample()[:1])
    refs = (
        torch.tensor(q[demo][None]),
        torch.tensor(y[demo][None]),
        torch.ones(1, int(demo.sum()), dtype=torch.bool),
    )
    x, z = pairs(cast, sans, t, f, 2)
    assert (t[z, 4] == 0).all()
    c = cast.feat[x]
    summary = {}

    def add(method, path):
        meas = metrics(path, target[z], c, f[z])
        summary[method] = dict(
            **average(meas), pairs=together(dict(chars=t[z, 2], hand=t[z, 0]), meas)
        )

    add("kage", cast.original[x])
    for method in ["echo-long", "paired"]:
        net, _ = restore(base / method)
        sample = net if method == "echo-long" else Context(net, root, 1.5)
        code = predict(sample, cast, x, refs)
        p = decode(m, code.numpy(), c)
        add("transfer" if method == "paired" else "echo-long", p)
    grow = load_rise(base / "serif-one")
    alter = load_shape(base / "serif-turn")
    state = torch.from_numpy(np.c_[cast.queries[x], cast.photo[x]])
    panel = panel.expand(len(x), -1)
    desired = grow(state, torch.zeros(len(x), 1, 17), panel).clamp(0, 150)
    start = torch.tensor(-p[:, :, 1].min(1) - 0.5 * c[:, 3])
    final = alter(state[:, :16], code, start, desired, panel)
    add("serif-turn:single", decode(m, final.numpy(), c))
    return dict(
        sha=hash_of(fonts(root)[name]),
        glyphs=int(len(np.unique(t[z, 2]))),
        matched=int(len(x)),
        panel=np.bincount(t[demo, 4]).tolist(),
        measurements=summary,
    )


def run(root, out):
    cv2.setNumThreads(1)
    torch.set_num_threads(3)
    m, cast = Matrix(root), Cast(root)
    report = {}
    for name, sans in [("ipaexm", False), ("ipaexg", True)]:
        v = one(root, m, cast, name, sans)
        report[name] = v
        for k, r in v["measurements"].items():
            print(
                name, v["matched"], k, *[round(r[j], 3) for j in ["arc", "height", "area", "shaft"]]
            )
    out.write_text(json.dumps(report, indent=1, allow_nan=False) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path, default=ROOT / "nibs" / "serif-held" / "ipa.json")
    run(**vars(p.parse_args()))
