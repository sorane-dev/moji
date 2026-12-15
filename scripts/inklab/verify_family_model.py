"""Compare the point network and the ridge solves with the training implementation."""

from argparse import ArgumentParser
from pathlib import Path
import json

import numpy as np
import torch

from compose_proof import BIZ
from compose_strokes import plate, examples, select
from cut_geometry import prepare
from family_draw import SUBSET
from family_edit import Letter, fit_change, TERMS
from family_model import load, pad
from family_port import Laws
from print_data import REF, matrix
from sources import ROOT, FACES, fonts, hash_of


@torch.no_grad()
def check(root):
    torch.set_num_threads(1)
    base = root / "family"
    trainer, fit, _ = load(base)
    local = Laws(base)
    links = fonts(root)
    chart = [examples(links[name]) for name in FACES["content"]]
    result = {}
    mask = np.array([c in SUBSET for c in REF])
    for name in BIZ + FACES["val"]:
        images = examples(links[name])
        k = select(chart, images)
        assert k == select([v[mask] for v in chart], images[mask])
        key = FACES["content"][k]
        paths = plate(links[key])
        r = matrix(root, key)[: len(REF)].copy()
        t = matrix(root, name)[: len(REF)].copy()
        assert np.array_equal(images, t[..., 0])
        obs = local.reference(paths, chart[k])
        pred = obs.solve(images)
        reduced = local.reference(
            [p for p, m in zip(paths, mask, strict=True) if m], chart[k][mask]
        )
        four = obs.solve(images, visible=mask)
        assert np.allclose(four.coefficients, reduced.solve(images[mask]).coefficients, atol=1e-9)
        items = [prepare(u) for u in paths]
        g = pad(items, "cpu")
        modes = trainer(*g)
        theta, gram = fit(
            g, modes, torch.from_numpy(r[..., 1]), torch.from_numpy(t[None, ..., 1]), stats=True
        )
        error = [
            np.max(abs(local.modes(s) - modes[i, : len(s["x"])].numpy()))
            for i, s in enumerate(items)
        ]
        scores = dict(
            points=float(max(error)),
            coefficient=float(np.max(abs(pred.coefficients - theta.numpy()[0]))),
            gram=float(np.max(abs(pred.gram - gram.numpy()[0]))),
        )
        assert max(scores.values()) < 1.0e-4
        eye = np.eye(len(pred.coefficients))
        for it in items:
            row = Letter.create(it, local.modes(it))
            assert np.array_equal(row.x, row.draw(eye[0] * 0))
            y = row.draw(pred.coefficients)
            assert not (((y[row.next] - y) * (row.x[row.next] - row.x)) < 0).any()
            assert not (y[row.next] - y)[row.x[row.next] == row.x].any()
            x = row.response[::3].astype(float) / 4096
            values = np.ones(len(x))
            v = fit_change(pred.gram, x, values, "detail")
            assert np.max(abs(pred.gram[:TERMS] @ v)) < 1.0e-8
            assert not fit_change(pred.gram, x, values, "basic")[TERMS:].any()
        result[name] = scores
        print(name, scores, flush=True)
    obj = dict(model=hash_of(base / "model.safetensors"), errors=result)
    (base / "parity.json").write_text(json.dumps(obj, indent=1) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    check(p.parse_args().root)
