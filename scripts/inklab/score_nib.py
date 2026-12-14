"""Ablate placement and learned ink, keeping the same explicit input strokes."""

import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from identity import Retrieval
from continuity import batch as continuity, diagnostics
from metrics import compare, summarize, optical, interval
from nib import draw, LABELS, CUTS, load_nib
from penplan import load_plan, plan, normalize_sketch
from print_data import indices, matrix
from prior import to_mask
from sources import ROOT, hash_of
from traces import read, SOURCE_IDS


def simple(paths, serif=False, width=1.0):
    """Circular or axis-aligned elliptical nib. Weight tapers by stroke count."""
    w = max(5.2, 8.8 - len(paths) * 0.115) * width
    q = 4
    r = 3 if serif else 1
    img = np.zeros((128 * q * r, 128 * q), "uint8")
    for points in paths:
        nodes = np.rint(points * np.array([q, q * r]) - 0.5).astype("int32")
        cv2.polylines(img, [nodes], False, 255, max(1, round(w * q)) - 1, lineType=cv2.LINE_AA)
    return cv2.resize(img, (128, 128), interpolation=cv2.INTER_AREA)


def storage(dest, chars, before, after):
    sizes = np.array([len(v) for v in before])
    np.savez_compressed(
        dest,
        chars=np.array(list(chars)),
        sizes=sizes,
        raw=np.concatenate(before),
        plan=np.concatenate(after),
    )


def inputs(src):
    with np.load(src) as f:
        at = np.cumsum(f["sizes"])[:-1]
        return "".join(f["chars"]), np.split(f["raw"], at), np.split(f["plan"], at)


def assess(root, folder, engine, planner, reader, source, split, limit):
    k = SOURCE_IDS.index(source)
    chars, traces = read(root, source, split)
    if limit:
        selected = np.linspace(0, len(traces) - 1, min(limit, len(traces)), dtype=int)
        chars = "".join(chars[j] for j in selected)
        traces = [traces[j] for j in selected]
    ordinals = indices(chars)
    prepared = plan(planner, traces, k == 1)
    basic = [normalize_sketch(t) for t in traces] if k else traces
    storage(folder / (source + ".npz"), chars, basic, prepared)
    signals = {"raw": basic, "plan": prepared}
    # Use exactly the same renderer in both cases.
    condition = 0.48 if not k else 1.0
    images = {
        "nib": to_mask(draw(engine, basic, LABELS[:2], condition)),
        "ink": to_mask(draw(engine, prepared, LABELS[:2], condition)),
        "direct": to_mask(draw(engine, prepared, LABELS[:2], 0.0)),
    }
    if split == "val":
        images.update(
            reverse=to_mask(draw(engine, [t[:, ::-1] for t in prepared], LABELS[:2], condition))
        )
    script = np.array([ord(c) >= 0x3400 for c in chars])
    count = np.array(list(map(len, traces)))
    parts = dict(all=count > 0, kanji=script, kana=~script, dense=count >= 15, light=count <= 7)
    report = {}
    for j, cut in enumerate(["gothic", "mincho"]):
        choices = {key: np.stack([simple(t, j) for t in paths]) for key, paths in signals.items()}
        choices.update({key: v[:, j] for key, v in images.items()})
        # The complete printed targets are read only now.
        target = matrix(root, CUTS[j])[ordinals, ..., 0]
        stats = {}
        scores = {}
        stored = {}
        for key, v in [*choices.items(), ("target", target)]:
            m = (
                compare(v, target, stem=True)
                | optical(v, target)
                | continuity(v, prepared)
                | diagnostics(v)
            )
            ranks = reader.ranks(v, chars)
            m.update(retrieve=ranks["label"] == ordinals, retrieve5=ranks["rank"] <= 5)
            stats[key] = {q: summarize(m, z) for q, z in parts.items() if z.any()}
            scores[key] = m
            print(
                source,
                cut,
                key,
                *(round(float(m[u].mean()), 4) for u in ("iou", "retrieve", "combined", "area_pp")),
                flush=True,
            )
            stored[key] = v
            for col, array in (m | ranks).items():
                stored[key + "_" + col] = array
        change = {}
        for a, b in [("plan", "raw"), ("ink", "nib"), ("ink", "plan")]:
            for metric in ("iou", "retrieve"):
                gap = (scores[a][metric].astype(float) - scores[b][metric])[script]
                if len(gap):
                    change[a + "-" + b + "-" + metric] = dict(
                        delta=float(gap.mean()), ci=interval(gap)
                    )
        report[cut] = dict(scores=stats, kanji=change)
        np.savez_compressed(folder / (source + "-" + cut + ".npz"), **stored)
        take = np.linspace(0, len(chars) - 1, 10, dtype=int)
        full = np.vstack(
            [np.hstack(stored[t][take]) for t in ["raw", "plan", "nib", "ink", "direct", "target"]]
        )
        Image.fromarray(255 - full).save(folder / (source + "-" + cut + ".png"))
    return report


def run(a):
    folder = a.out or a.root / (a.model + "-" + a.split)
    folder.mkdir(exist_ok=True, parents=True)
    cfg = json.loads((a.root / a.model / "config.json").read_text())
    if cfg["planner"] != hash_of(a.root / "penplan/model.safetensors"):
        raise ValueError("planner changed after rendering training")
    engine = load_nib(a.root, a.device, a.model)
    planner = load_plan(a.root)
    reader = Retrieval(a.root)
    report = {}
    fingerprint = dict(
        nib=hash_of(a.root / a.model / "model.safetensors"),
        planner=cfg["planner"],
        split=a.split,
        limit=a.limit,
    )
    id_file = folder / "models.json"
    if (
        a.reuse
        and id_file.exists()
        and json.loads(id_file.read_text()) == fingerprint
        and (folder / "summary.json").exists()
    ):
        report = json.loads((folder / "summary.json").read_text())
    if not report:
        (folder / "summary.json").unlink(missing_ok=True)
    id_file.write_text(json.dumps(fingerprint, indent=1) + "\n")
    for source in SOURCE_IDS:
        if source in report:
            continue
        report[source] = assess(a.root, folder, engine, planner, reader, source, a.split, a.limit)
        (folder / "summary.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=1) + "\n"
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--model", default="nib")
    p.add_argument("--reuse", action="store_true")
    p.add_argument("--device", default="cpu")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--out", type=Path)
    p.add_argument("--split", default="test", choices=["test", "val", "show"])
    a = p.parse_args()
    if a.limit and not a.out:
        p.error("--limit requires --out")
    run(a)
