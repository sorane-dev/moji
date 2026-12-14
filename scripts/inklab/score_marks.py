"""Score native outlines after compilation, including actual collisions."""

import argparse
import json
from pathlib import Path
import time

import cv2
import numpy as np

from cubic import svg
from letter import raster
from marks import Voicer, components, infer
from marks_output import repair
from marks_data import list_faces, stages, SUPPORT
from metrics import compare, summarize, interval
from sources import ROOT


def spacing(paths):
    layers = raster([p for v in paths for p in v]).reshape(len(paths), 2, 128, 128)
    masks = layers >= 128
    gaps = []
    for body, point in masks:
        if not point.any():
            gaps.append(-100.0)
            continue
        d = cv2.distanceTransform((~body).astype("uint8"), cv2.DIST_L2, 5)
        gaps.append(float(d[point].min()) - 1)
    gap = np.array(gaps)
    return dict(overlap=gap < 0, touch=gap < 0.5, gap=gap, blank=gap < -10)


def evaluate(root, name, split, folder, variant, white):
    with Voicer(root, name) as v:
        # Only cmap membership is used for coverage before creating the outputs.
        chars = "".join(
            c
            for c in stages(split)
            if ord(c) in v.source.cmap and ord(components(c)[0]) in v.source.cmap
        )
        samples = [v.prepare(c) for c in chars]
        x = np.stack([t["x"] for t in samples])
        plain = np.zeros((len(samples), 10), "float32")
        fitted = infer(v.model, x, variant)
        methods = {
            "anchor": (plain, 0.0),
            "guard": (plain, white),
            "average": (infer(v.model, x, -1), 0.0),
            "predict": (fitted, 0.0),
            "clear": (fitted, white),
            "optical": (v.adapted(x, variant), white),
            "proof": (v.adapted(x, variant), white),
        }
        if split == "val":
            for k in range(6):
                sig = infer(v.model, x, k)
                for gap in (0.0, 1.5, 2.75, 4.0):
                    methods[f"model-{k}-{gap}"] = (sig, gap)
        results = {}
        for method, (design, margin) in methods.items():
            cases = [v.realize(s, p, margin) for s, p in zip(samples, design, strict=True)]
            if method == "proof":
                cases = repair(cases)
            paths = [q["paths"] for q in cases]
            ink = raster([a + b for a, b in paths])
            results[method] = (ink, spacing(paths), cases)
        assert not set(chars) & set(v.source.cache)
        ref = np.stack([v.face.draw(c) for c in chars])
        flags = np.array([components(c)[1] == "\u309a" for c in chars])
        pack = dict(chars=np.array(list(chars)), target=ref, semi=flags)
        metrics = {}
        for method, (ink, sep, cases) in results.items():
            metrics[method] = compare(ink, ref) | sep
            if not method.startswith("model-"):
                pack[method] = ink
                pack[method + "_params"] = np.stack([e["params"] for e in cases])
                for k, w in metrics[method].items():
                    pack[method + "_" + k] = w
        np.savez_compressed(folder / (name + ".npz"), **pack)
        if split == "test" and not name.startswith("ipaex"):
            meta = []
            for i, c in enumerate(chars):
                a = results["proof"][2][i]
                rec = dict(
                    ch=c,
                    source=a["source"],
                    seq=a["seq"],
                    proof=a["proof"],
                    paths=[svg(q) for q in a["paths"]],
                    body=svg(samples[i]["base"]),
                    mark=svg(samples[i]["mark"]),
                )
                meta.append(rec)
            (folder / (name + ".json")).write_text(
                json.dumps(meta, ensure_ascii=False, separators=(",", ":"))
            )
    return metrics, chars


def run(root, split, variant, white):
    tic = time.monotonic()
    dst = root / ("marks-" + split)
    dst.mkdir(parents=True, exist_ok=True)
    record = {}
    stats = {}
    if split == "final":
        raise ValueError("use --split test, with a distinct final report")
    for group in [split, "final"] if split == "test" else [split]:
        group_stats = {}
        letters = []
        for name in list_faces(group):
            scores, chars = evaluate(root, name, split, dst, variant, white)
            record[name] = {
                k: summarize(v) for k, v in scores.items() if not k.startswith("model-")
            }
            group_stats[name] = scores
            letters.extend(chars)
            print(
                name,
                len(chars),
                *(f"{v['iou']:.4f}/{v['touch']:.3f}" for v in record[name].values()),
                round(time.monotonic() - tic, 1),
                flush=True,
            )
        values = {}
        masks = {
            "all": np.ones(len(letters), bool),
            "hi": np.array([ord(c) < 0x30A0 for c in letters]),
            "da": np.array([components(c)[1] == "\u3099" for c in letters]),
        }
        masks["ka"] = ~masks["hi"]
        masks["semi"] = ~masks["da"]
        for method, metrics in scores.items():
            r = {
                k: np.concatenate([item[method][k] for item in group_stats.values()])
                for k in metrics
            }
            values[method] = {k: summarize(r, m) for k, m in masks.items()}
            v = values[method]["all"]
            print(group, method, v["iou"], v["touch"], v["combined"], v["gap"])
        stats[group] = values
        if group == "test":
            # Pair related weights of the same family before bootstrapping.
            varied = {}
            for name, row in group_stats.items():
                key = name.split("-")[0]
                varied.setdefault(key, []).append(
                    row["optical"]["iou"].mean() - row["anchor"]["iou"].mean()
                )
            d = np.array([np.mean(q) for q in varied.values()])
            stats["difference"] = dict(delta=float(d.mean()), families=len(d), ci95=interval(d))
    info = dict(
        variant=variant,
        white=white,
        source=SUPPORT,
        letters=stages(split),
        faces=record,
        results=stats,
    )
    (dst / "summary.json").write_text(json.dumps(info, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--split", choices=["val", "test"], default="val")
    p.add_argument("--variant", type=int, default=5)
    p.add_argument("--white", type=float, default=2.75)
    run(**vars(p.parse_args()))
