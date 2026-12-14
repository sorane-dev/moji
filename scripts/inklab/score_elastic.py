"""Same four reference letters as kana_flow; retain auditable CFF outputs.

Compare the original training-face donor, the conversions on their own,
affine pose, directional stroke width, localized adjustments, protection of
close edges, and the final print topology check. Scores use actual OTFs.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import time

import numpy as np
from PIL import Image

from cubic import build_otf
from elastic_kana import Blueprint, METHODS
from fontout import credits
from kana_data import PANEL, QUERY, index, read, files, positions, properties
from metrics import compare
from print_data import Face
from sources import ROOT, hash_of

DEMO = ["weight", "size", "stress", "horizontal", "vertical"]


def print_face(job):
    root, folder, split, i, method, seen, reuse = job
    start = time.monotonic()
    target = PANEL[split][i]
    x = read(root)[positions(split)[i], index(seen)]
    bp = Blueprint(root)
    settings = {}
    if method in DEMO:
        settings[method] = 1.0
    mode = "guard" if settings else method
    name, plan, std, goals = bp.plan(QUERY, x, seen, **settings)
    source = files(root)[name]
    folder = folder / f"{i:02}"
    folder.mkdir(exist_ok=True)
    cfg = dict(
        rules=bp.source,
        seen=seen,
        query=QUERY,
        index=i,
        carrier=name,
        source=hash_of(source),
        typeface=target,
        method=method,
        mode=mode,
        settings=settings,
        version=1,
    )
    record = folder / f"{method}.json"
    font = folder / f"InkLab-{i:02}-{method}.otf"
    path = folder / f"{method}.npz"
    if reuse and font.exists() and path.exists() and record.exists():
        if json.loads(record.read_text())["config"] == cfg:
            return
    credit = credits([source], folder)
    shapes, notes = bp.design(QUERY, name, goals, [mode])
    font.write_bytes(build_otf(shapes[mode], f"Ink Lab Kana E{i:02} " + method.title(), credit))
    face = Face(font)
    ink = np.stack([face.draw(c) for c in QUERY])
    value = dict(config=cfg, entries=notes[mode])
    record.write_text(json.dumps(value, ensure_ascii=False, separators=(",", ":")))
    np.savez(path, ink=ink, wish=goals, std=std, plan=plan)
    print(split, i, target, name, method, round(time.monotonic() - start, 2), flush=True)


def combine(root, folder, split, methods, seen):
    ids = positions(split)
    data = read(root)
    truth = np.stack([data[i, index(QUERY)] for i in ids])
    real = properties(truth)
    names = []
    summary = {}
    paths = {}
    audit = {}
    for m in methods:
        settings = []
        pictures = []
        goals = []
        params = []
        for i in range(len(ids)):
            base = folder / f"{i:02}"
            report = json.loads((base / f"{m}.json").read_text())
            settings.append(report["config"]["carrier"])
            paths.setdefault(m, []).append(str((base / f"InkLab-{i:02}-{m}.otf").relative_to(root)))
            with np.load(base / f"{m}.npz") as z:
                pictures.append(z["ink"])
                goals.append(z["wish"])
            params.append(
                [[q[k] for k in ("fraction", "fit", "original", "peak")] for q in report["entries"]]
            )
        if names:
            assert names == settings
        else:
            names = settings
        prior = np.stack([data[PANEL["train"].index(s), index(QUERY)] for s in names])
        a = np.stack(pictures)
        j = np.stack(goals)
        stats = properties(a)
        execution = abs(np.exp(stats[:, :, 0]) - np.exp(j[:, :, 0])) * 100
        amount = abs(np.exp(stats[:, :, 0]) - np.exp(real[:, :, 0])) * 100
        ref = truth.reshape(-1, 128, 128)
        shape = compare(a.reshape(-1, 128, 128), ref)
        base = compare(a.reshape(-1, 128, 128), prior.reshape(-1, 128, 128))
        v = np.asarray(params)
        summary[m] = dict(
            iou=float(shape["iou"].mean()),
            combined=float(np.mean(shape["combined"])),
            donor_iou=float(base["iou"].mean()),
            donor_combined=float(np.mean(base["combined"])),
            ink_error=float(amount.mean()),
            execution_pp=float(execution.mean()),
            retained=float(v[:, :, 0].mean()),
            unchanged=int((v[:, :, 0] == 0).sum()),
            black=float(a.mean() / 255.0),
        )
        print(m, {k: round(e, 5) for k, e in summary[m].items()}, flush=True)
        audit[m] = a
        audit[m + "_stats"] = v
        audit[m + "_wish"] = j
        audit[m + "_measured"] = stats
        for i, name in enumerate(PANEL[split]):
            dest = folder / f"{i:02}"
            if m == "guard":
                imgs = np.vstack([np.hstack(batch[i, ::4]) for batch in (prior, a, truth)])
                Image.fromarray(255 - imgs).save(dest / "proof.png")
    np.savez_compressed(folder / "prints.npz", **audit)
    info = dict(
        split=split,
        refs=seen,
        query=QUERY,
        carriers=names,
        targets=PANEL[split],
        methods=methods,
        metrics=summary,
        paths=paths,
    )
    (folder / "summary.json").write_text(json.dumps(info, indent=1, ensure_ascii=False) + "\n")


def run(a):
    seen = json.loads((a.root / "kana/design.json").read_text())["orders"]["all"][:4]
    for split in a.split:
        dest = a.root / ("elastic-" + split)
        dest.mkdir(exist_ok=True)
        jobs = [
            (a.root, dest, split, i, m, seen, a.reuse)
            for i in range(len(PANEL[split]))
            for m in a.methods
        ]
        if a.workers == 1:
            for job in jobs:
                print_face(job)
        else:
            with ProcessPoolExecutor(max_workers=a.workers) as pool:
                list(pool.map(print_face, jobs))
        combine(a.root, dest, split, a.methods, seen)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--split", nargs="+", choices=["val", "test", "final", "extra"], default=["val"])
    p.add_argument("--methods", nargs="+", choices=[*METHODS, *DEMO], default=METHODS)
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--reuse", action="store_true")
    run(p.parse_args())
