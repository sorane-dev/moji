"""Evaluate end-to-end export at static masters and at an untrained weight."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from fontTools.ttLib import TTFont
import numpy as np
import torch

from fontout import credits, proof_font, split_nodes
from outline_data import FAMILIES, HENTA, WEIGHTS, links, weight_set, get_points
from outline_net import from_arrays, load_outline, instance
from print_data import Face, KANA
from sources import ROOT, fonts
from metrics import compare, summarize, optical
from weight_axis import mapped_weight


def inputs(root, face, split="test", folder=None, graph=False, aligned=False, spacing=False):
    with np.load(root / "outline" / FAMILIES[face] / (split + ".npz")) as db:
        p = db["p"][:, 0].copy()
        if graph:
            from graph_net import load_graph, apply_graph

            model = load_graph(folder or root / ("spacing-model" if spacing else "graph-model"))
            p = np.rint(p)
            with np.load(root / "graph" / FAMILIES[face] / (split + ".npz")) as geo:
                idx, edge = geo["idx"], geo["edge"]
                if spacing:
                    with np.load(root / "spacing" / FAMILIES[face] / (split + ".npz")) as more:
                        idx = np.column_stack([idx, more["idx"]])
                        edge = np.concatenate([edge, more["edge"]], 1)
                shifts = apply_graph(
                    model, face, geo["f"], geo["b"], idx, edge, db["ends"], db["offset"]
                )
        else:
            model = load_outline(folder or root / "outline-model")
            shifts = from_arrays(None, *model, face, db["f"], db["b"], *links(db["ends"]))
        if aligned:
            from align import project

            table = json.loads((root / "outline/alignment.json").read_text())
            shifts = (shifts[0], project(table, face, p, db["ends"], shifts[1]))
        return p, db["on"], db["ends"], db["codes"], db["offset"], shifts


def export(shapes, shifts, codes, offset, name, notice, axis=None):
    table = {int(u): shifts[i:j] for i, j, u in zip(offset, offset[1:], codes)}
    return proof_font(shapes, name, shift=table, notice=notice, axis=axis)


def measures(path, codes, weight, n=128):
    font = Face(path, n, weight=weight)
    return np.stack([font.draw(chr(u)) for u in codes])


def truth(path, codes, weight, on, ends):
    with TTFont(path) as font:
        cmap = font.getBestCmap()
        gs = weight_set(font, weight)
        v = [get_points(gs, cmap[int(u)], 1000) for u in codes]
        assert np.array_equal(on, np.concatenate([r[1] for r in v]))
        assert np.array_equal(ends, np.concatenate([r[2] for r in v]))
        return np.concatenate([r[0] for r in v])


def check_font(raw, base, shift, codes, offset):
    # Rounding and F2Dot14 axis quantization must be the only gvar changes.
    with TTFont(BytesIO(raw)) as font:
        cmap = font.getBestCmap()
        for w in WEIGHTS:
            gs = weight_set(font, w)
            for k in np.linspace(0, len(codes) - 1, min(11, len(codes)), dtype=int):
                sl = slice(offset[k], offset[k + 1])
                p, _, _ = get_points(gs, cmap[int(codes[k])], 1000)
                assert np.max(np.abs(p - instance(base[sl], shift[sl], w))) < 0.52


def evaluate(args):
    root, face, weights, size, split, folder, out, graph, calibrated, aligned, spacing = args
    torch.set_num_threads(1)
    name = FAMILIES[face]
    axis = (
        json.loads((root / "outline/axis.json").read_text())[name]["knots"] if calibrated else None
    )
    original = fonts(root)[name + "[wght]"]
    cf = root / "outline" / name / (split + ".npz")
    p, on, ends, codes, offset, (linear, net) = inputs(
        root, face, split, folder, graph, aligned, spacing
    )
    kind = np.array(
        ["hentaigana" if face == HENTA else "kana" if chr(cp) in KANA else "kanji" for cp in codes]
    )
    static = split_nodes(p, on, ends, offset, codes)
    fontpath = out / "fonts"
    notice = credits([original], fontpath)
    family = (
        "Ink Lab Spacing "
        if spacing
        else "Ink Lab Align "
        if aligned
        else "Ink Lab Contour "
        if graph
        else "Ink Lab Study "
    ) + str(face + 1)
    output = fontpath / (family.replace(" ", "") + "-VF.ttf")
    learned = export(static, net, codes, offset, family, notice, axis)
    check_font(learned, p, net, codes, offset)
    output.write_bytes(learned)
    rows = {}
    metrics = {}
    with TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        control = tmp / "control.ttf"
        control.write_bytes(export(static, linear, codes, offset, "Linear Baseline", notice, axis))
        regular = measures(original, codes, 400, size)
        actual = np.load(cf)["p"]
        for weight in weights:
            original_points = (
                actual[:, WEIGHTS.index(weight)]
                if weight in WEIGHTS
                else truth(original, codes, weight, on, ends)
            )
            goal = measures(original, codes, weight, size)
            for method, file, delta in [
                ("static", None, None),
                ("linear", control, linear),
                ("net", output, net),
            ]:
                ink = regular if file is None else measures(file, codes, weight, size)
                pos = p if delta is None else instance(p, delta, mapped_weight(axis, weight))
                error = np.linalg.norm(pos - original_points, axis=-1)
                result = compare(ink, goal) | optical(ink, goal)
                result["node_error"] = np.add.reduceat(error, offset[:-1]) / np.diff(offset)
                result["max_node_error"] = np.maximum.reduceat(error, offset[:-1])
                assert not result["empty"].any()
                for key, val in result.items():
                    metrics[f"{weight}_{method}_{key}"] = val
                for group in ["all", *np.unique(kind).tolist()]:
                    rows.setdefault(str(weight), {}).setdefault(group, {})[method] = summarize(
                        result, slice(None) if group == "all" else kind == group
                    )
            print(
                name,
                weight,
                len(codes),
                "IoU",
                *(q["iou"] for q in rows[str(weight)]["all"].values()),
                flush=True,
            )
    np.savez_compressed(out / (name + ".npz"), codes=codes, kind=kind, **metrics)
    return name, rows


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--folder", type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--graph", action="store_true")
    p.add_argument("--aligned", action="store_true")
    p.add_argument("--spacing", action="store_true")
    p.add_argument("--calibrated", action="store_true")
    p.add_argument("--split", choices=["val", "test"], default="test")
    p.add_argument("--faces", type=int, nargs="+", default=list(range(len(FAMILIES))))
    p.add_argument("--weights", nargs="+", type=int, default=[200, 550, 700, 900])
    p.add_argument("--size", type=int, default=128)
    p.add_argument("--workers", type=int, default=3)
    a = p.parse_args()
    if a.spacing:
        a.aligned = a.graph = True
    kind = (
        "spacing" if a.spacing else "aligned" if a.aligned else "graph" if a.graph else "outline"
    ) + ("-axis" if a.calibrated else "")
    out = a.out or a.root / (kind + "-" + a.split)
    out.mkdir(exist_ok=True, parents=True)
    jobs = [
        (
            a.root,
            i,
            a.weights,
            a.size,
            a.split,
            a.folder,
            out,
            a.graph,
            a.calibrated,
            a.aligned,
            a.spacing,
        )
        for i in a.faces
    ]
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        result = dict(ex.map(evaluate, jobs))
    stats = {}
    files = [np.load(out / (name + ".npz")) for name in result]
    kinds = np.concatenate([a["kind"] for a in files])
    for w in a.weights:
        for group in ["all", *np.unique(kinds).tolist()]:
            mask = kinds == group if group != "all" else slice(None)
            for method in ["static", "linear", "net"]:
                tag = f"{w}_{method}_"
                measures = {
                    k[len(tag) :]: np.concatenate([f[k] for f in files])
                    for k in files[0]
                    if k.startswith(tag)
                }
                stats.setdefault(w, {}).setdefault(group, {})[method] = summarize(measures, mask)
    report = dict(
        size=a.size,
        spacing=a.spacing,
        graph=a.graph,
        aligned=a.aligned,
        calibrated=a.calibrated,
        split=a.split,
        weights=a.weights,
        summary=stats,
        families=result,
    )
    (out / "summary.json").write_text(json.dumps(report, indent=1) + "\n")
    for w in a.weights:
        print(w, stats[w]["all"]["net"])


if __name__ == "__main__":
    main()
