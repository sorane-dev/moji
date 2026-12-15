"""Freeze predicted curves and print CFF before target impressions are opened."""

from argparse import ArgumentParser
from pathlib import Path
import json

import numpy as np
import torch

from cubic import build_otf
from loop_data import reconstruct
from nest_batches import Batches
from nest_model import apply, geometry, restore
from nest_ink import recover, atlas_for
from nest_tree import plan
from pieces_data import STYLES
from role_notice import notices
from sources import ROOT, hash_of


def paths(xy, op):
    valid = op > 0
    n = int(valid.sum())
    start = 0
    results = []
    for end in np.flatnonzero(op & 4) + 1:
        sl = slice(start, end)
        results.append(reconstruct(xy[sl] * 1000.0, (op[sl] & 2) > 0))
        start = end
    assert start == n
    return results


def pick(b, folder, method):
    if method == "base":
        return lambda z: apply(z, z["base"]), None
    path = folder / method
    key = hash_of(path / "model.safetensors")
    if "rank" in json.loads((path / "config.json").read_text()):
        net, cfg = recover(path)
        atlas = atlas_for(b, cfg["rank"])

        def fun(z):
            return net(z, atlas)[0]
    else:
        net, cfg = restore(path)

        def fun(z):
            return apply(z, geometry(z["base"], net(z)[1]))

    assert cfg["inputs"] == b.cfg
    return fun, key


def describe(b, ids):
    rows = []
    for v in ids:
        style, k = b.tags[v, :2]
        d = b.data[style]
        name, formula, split, is_deep, n = d.desc(k)
        refs = d.records[k, 4 : 4 + n]
        src = [d.c.rows["train"][j // 4][0] for j in refs]
        parts = [x[0] for x in plan(d.tree(k))]
        rows.append(
            {
                "char": name,
                "expr": formula,
                "mode": is_deep,
                "parts": parts,
                "from": src,
                "row": int(k),
                "id": int(d.records[k, 1]),
                "keys": refs.tolist(),
            }
        )
    return rows


@torch.inference_mode()
def emit(b, root, out, split, methods, short=False):
    out.mkdir(exist_ok=True, parents=True)
    credit = notices(root, out)
    for method in methods:
        predict, key = pick(b, root / "nest", method)
        for k, style in enumerate(STYLES):
            ids = b.subset(split, not short)
            ids = ids[b.tags[ids, 0] == k]
            entry = describe(b, ids)
            contours = {}
            raw = []
            offset = [0]
            for ix in b.sequence(ids, 96):
                z = b.batch(ix, paths=True)
                xy = predict(z).cpu().numpy()
                flags = z["flags"].numpy()
                tag = z["layer"].numpy()
                for x, op, layer in zip(xy, flags, tag, strict=True):
                    name = ord(entry[len(contours)]["char"])
                    leaf = paths(x, op)
                    assert name not in contours
                    contours[name] = leaf
                    v = np.c_[x, op, layer][op != 0]
                    raw.append(v)
                    offset.append(offset[-1] + len(v))
            prefix = out / (style + "-" + method)
            otf = prefix.with_suffix(".otf")
            otf.write_bytes(
                build_otf(
                    contours,
                    "Ink Lab Branch " + style.title() + " " + method.title(),
                    notice=credit,
                    preserve=True,
                )
            )
            src = prefix.with_suffix(".npz")
            np.savez(
                src,
                drawing=np.concatenate(raw).astype("float32"),
                offset=np.array(offset, np.int32),
            )
            sealed = {
                "data": b.cfg,
                "style": style,
                "method": method,
                "checkpoint": key,
                "split": split,
                "otf": hash_of(otf),
                "drawing": hash_of(src),
                "list": entry,
            }
            prefix.with_suffix(".json").write_text(json.dumps(sealed, ensure_ascii=False) + "\n")
            print(split, style, method, len(contours), sealed["otf"][:12])


def folder(root, split, short=False):
    return root / "nest" / (("shallow-" if short else "deep-") + split)


def args():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--split", nargs="+", default=["val"], choices=["val", "gallery", "test"])
    p.add_argument("--methods", nargs="+", default=["base", "blind", "layout", "rigid", "ink"])
    p.add_argument("--shallow", action="store_true")
    return p.parse_args()


if __name__ == "__main__":
    opt = args()
    batches = Batches(opt.root, "cpu", opt.split)
    for name in opt.split:
        emit(batches, opt.root, folder(opt.root, name, opt.shallow), name, opt.methods, opt.shallow)
