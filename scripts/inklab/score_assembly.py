"""Separate structural composition, optical layout, role reuse and local correction."""

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image

from assembly import load_assembly, compose, read_inputs
from identity import Retrieval
from metrics import compare, optical, summarize, interval
from pieces_data import Pieces, STYLES
from pieces_render import combine, Proposals, predict, Cases, load_layout
from sources import ROOT


def alpha(field):
    return np.rint(255 * np.clip(field + 0.5, 0, 1)).astype("uint8")


def simple_only(root, data, style, split):
    bank = Cases(data, style)
    rows = data.rows[split]
    layout = load_layout(root / "pieces-layout")
    _, pos, _ = predict(layout, bank, rows)
    # Empty role context and only isolated sources. No donors are used.
    simple = np.load(data.folder / (STYLES[style] + "-" + split) / "simple.npy")
    expected = simple[:, 1]
    render = Proposals(bank)
    result = []
    for i, (c, q, j) in enumerate(rows):
        forms, _ = render.apply(q, pos[i])
        forms[1:] = forms[0]
        result.append(forms)
    result = np.stack(result)
    assert np.array_equal(combine(result[:, 0]), expected)
    return result


def prepare(root, data, style, split, model):
    frames, flags = read_inputs(data, style, split, labels=False)
    path = data.folder / (STYLES[style] + "-" + split)
    simple = np.load(path / "simple.npy")
    mean = np.load(path / "meta.npz")
    out = dict(
        half=simple[:, 0],
        layout=simple[:, 1],
        typical=simple[:, 2],
        context=combine(frames[:, 0]),
        borrow=combine(frames[:, 1]),
        blend=combine(frames[:, 2]),
    )
    if model is not None:
        pred, guide = compose(model, frames, flags)
        out["warp"] = np.rint(guide * 255).astype("uint8")
        out["net"] = alpha(pred)
        # The ablation also removes role statistics from the box regressor.
        bare = simple_only(root, data, style, split)
        out["no_donor"] = alpha(compose(model, bare, flags, isolated=True)[0])
        out["no_exemplar"] = alpha(compose(model, frames, flags, isolated=True)[0])
    return out, mean["donor"]


def run(a):
    data = Pieces(a.root)
    model = None if a.baseline else load_assembly(a.root / "assembly", a.device)
    out = a.root / (("layout-" if a.baseline else "assembly-") + a.split)
    out.mkdir(exist_ok=True, parents=True)
    rows = data.rows[a.split]
    chars = "".join(c for c, _, _ in rows)
    both = []
    for j, name in enumerate(STYLES):
        imgs, donors = prepare(a.root, data, j, a.split, model)
        assert all(c not in {p[0] for p in data.rows["train"]} for c in chars)
        np.savez(out / (name + ".npz"), donor=donors, **imgs)
        both.append((imgs, donors))
    # Only now load composed targets, and the independent retrieval catalog.
    reader = Retrieval(a.root)
    values = {}
    masks = {}
    for j, (imgs, donors) in enumerate(both):
        goal = np.stack([data.get(j, c)[..., 0] for c in chars])
        masks["all"] = np.ones(len(chars), bool)
        if j:
            assert np.array_equal(masks["known"], (donors >= 0).all(1))
        masks["known"] = (donors >= 0).all(1)
        masks["absent"] = ~masks["known"]
        masks["lr"] = np.array([q[0] == "⿰" for _, q, _ in rows])
        masks["tb"] = ~masks["lr"]
        rec = {}
        for key, group in [*imgs.items(), ("target", goal)]:
            scores = compare(group, goal) | optical(group, goal) | reader.top(group, chars)
            print(
                STYLES[j],
                key,
                *(round(float(scores[k].mean()), 5) for k in ("iou", "combined", "retrieve")),
                flush=True,
            )
            rec[key] = scores
        values[STYLES[j]] = rec
        np.savez_compressed(
            out / (STYLES[j] + "-metrics.npz"),
            **{f"{k}_{m}": v for k, vv in rec.items() for m, v in vv.items()},
        )
        chosen = np.linspace(0, len(chars) - 1, 8, dtype=int)
        examples = np.vstack([np.hstack(v[chosen]) for v in [*imgs.values(), goal]])
        Image.fromarray(255 - examples).save(out / (STYLES[j] + ".png"))
    combined = {
        name: {
            subset: {key: summarize(v, k) for key, v in rec.items()} for subset, k in masks.items()
        }
        for name, rec in values.items()
    }
    if model is not None:
        # Pair by character before sampling: the two cuts are not independent.
        delta = np.mean([v["net"]["iou"] - v["borrow"]["iou"] for v in values.values()], 0)
        combined["change"] = dict(
            mean=float(delta.mean()), ci95=interval(delta), wins=int((delta > 0).sum())
        )
    report = dict(n=len(chars), split=a.split, chars=chars, catalog=6531, metrics=combined)
    (out / "summary.json").write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--split", default="test", choices=["val", "test", "gallery"])
    p.add_argument("--device", default="cpu")
    p.add_argument("--baseline", action="store_true")
    run(p.parse_args())
