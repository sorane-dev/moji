"""Create all candidate files before opening the sheets of answers."""

import argparse
import json
from pathlib import Path
from time import monotonic

import numpy as np

from cast_data import PROBES, Partition
from cast_model import get, draw, undo, pixels
from cast_print import proof, Donors, DETAIL, KINDS, MASKS
from cast_plan import version
from cubic import build_otf, svg
from fontout import credits
from letter import raster
from print_data import Face
from sources import ROOT, FACES, fonts, hash_of


def read(path):
    return json.loads(path.read_text())


def folder(root, group, split):
    return root / ("cast-" + group + "-" + split)


def reprint(root, path, name, shapes, key):
    text = "".join(shapes)
    if name in FACES["final"]:
        # Private in-memory measurement only. Do not distribute IPA-derived fonts.
        return raster(list(shapes.values())), None
    output = path / "fonts" / name
    notice = credits([fonts(root)[v] for v in [*FACES["content"], name]], output)
    dest = output / (key + ".otf")
    title = (
        "Ink Lab Study "
        + str(
            sum(
                FACES[k].index(name) + 1 + 100 * i
                for i, k in enumerate(["test", "val"])
                if name in FACES[k]
            )
        )
        + " "
        + key.title()
    )
    blob = build_otf({ord(c): v for c, v in shapes.items()}, title, notice)
    dest.write_bytes(blob)
    face = Face(dest)
    x = np.stack([face.draw(c) for c in text])
    return x, hash_of(dest)


def generate(root, out, name, source, book, model, space, limit, kinds, signature):
    with np.load(source) as z:
        data = dict(z)
    assert not set(data["read"]) & set(data["queries"])
    if limit:
        data = {k: v[:limit] if k not in ("chart", "read") else v for k, v in data.items()}
    start = monotonic()
    n = len(data["queries"])
    response = draw(model, space, data, keys=DETAIL)
    plain = draw(model, space, data, mask=(False, False))["field"]
    v = data["vertical"]
    got = {k: undo(pixels(response[k]), v) for k in MASKS}
    got.update(
        bare=undo(pixels(plain), v),
        stock=undo(pixels((data["samples"].max(1).astype("float32") - 128) / 20.0), v),
    )
    # An independent regression test: the 14-only branch may not use
    # hidden references through either the spatial or global signals.
    subset = {k: d[: min(5, n)] if k not in ("chart", "read") else d for k, d in data.items()}
    subset.update(samples=255 - subset["samples"], box=subset["base"], base=subset["layout"])
    null = draw(model, space, subset, mask=(False, False))["field"]
    if np.max(abs(null - plain[: len(null)])) > 0.001:
        raise ValueError("hidden reference appeared in the negative control")
    images = Donors(book, fonts(root)[name], allowed=set(data["read"]))
    rows = []
    outlines = {k: {} for k in kinds}
    try:
        for i, (c, q) in enumerate(zip(data["queries"], data["formulas"], strict=True)):
            versions, items, shift = proof(images, data, i, response, kinds)
            assert all(
                t["char"] != c
                and t["formula"] != q
                and t["formula"][0] == q[0]
                and t["formula"][s + 1] == q[s + 1]
                for s, t in enumerate(items)
            )
            examples = [t["char"] for t in items]
            assert set(examples) <= set(data["read"])
            count = len(set(PROBES + "".join(examples)))
            assert count <= 16 and c not in PROBES
            curves = {}
            for k, parts in versions.items():
                outlines[k][c] = sum(parts, [])
                if k in ("pressure", "light", "open") and name not in FACES["final"]:
                    curves[k] = [svg(p) for p in parts]
            rows.append(
                dict(
                    char=c,
                    ids=q,
                    items=items,
                    count=count,
                    curves=curves,
                    clearance=shift,
                    trust=float(response["trust"][i].mean()),
                )
            )
            if i % 96 == 0:
                print(name, i, n, round(monotonic() - start, 1), flush=True)
    finally:
        images.close()
    reports = {}
    for k in kinds:
        got[k], reports[k] = reprint(root, out, name, outlines[k], k)
    tmp = out / (name + "-writing.npz")
    arrays = out / (name + ".npz")
    np.savez_compressed(tmp, **got)
    tmp.replace(arrays)
    entry = dict(inputs=signature, impressions=hash_of(arrays), fonts=reports, rows=rows)
    (out / (name + ".json")).write_text(
        json.dumps(entry, ensure_ascii=False, allow_nan=False) + "\n"
    )
    print(
        name,
        n,
        "references traced",
        sum(t["traced"] for r in rows for t in r["items"]),
        "fields",
        list(got),
        round(monotonic() - start, 1),
        flush=True,
    )


def execute(root, group, split, out, weights, kinds, names, limit, device, reuse):
    path = out or folder(root, group, split)
    path.mkdir(exist_ok=True, parents=True)
    packed = root / "cast-episodes" / (group + "-" + split)
    cfg = read(packed / "inputs.json")
    book = Partition(root)
    weights = weights or root / "cast"
    net, space, info = get(root, device, weights)
    assert (
        version(root) == info["source"] == cfg["source"]
        and cfg["probes"] == info["probes"] == PROBES
    )
    selected = names or FACES[group]
    for name in selected:
        assert name in FACES[group]
        src = packed / (name + ".npz")
        doc = path / (name + ".json")
        signature = dict(
            group=group,
            split=split,
            support=hash_of(src),
            limit=limit,
            kinds=kinds,
            generator=hash_of(weights / "model.safetensors"),
            space=info["space"],
        )
        assert cfg["files"][name] == signature["support"]
        if reuse and doc.exists():
            old = read(doc)
            if old["inputs"] == signature and old["impressions"] == hash_of(path / (name + ".npz")):
                continue
        generate(root, path, name, src, book, net, space, limit, kinds, signature)
    if not names and not limit:
        verified = {name: hash_of(path / (name + ".json")) for name in selected}
        (path / "ready.json").write_text(json.dumps(verified, indent=1) + "\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--group", choices=["val", "test", "final"], default="test")
    ap.add_argument("--split", choices=["val", "test", "gallery"], default="test")
    ap.add_argument("--weights", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--kinds", nargs="+", choices=KINDS, default=KINDS)
    ap.add_argument("--names", nargs="+")
    ap.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--reuse", action="store_true")
    a = ap.parse_args()
    if (a.limit or a.weights) and not a.out:
        ap.error("use --out for an experimental proof")
    execute(**vars(a))
