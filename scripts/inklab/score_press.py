"""Leave out face and character together, plus simple geometric controls."""

import argparse
import json
from pathlib import Path
import time

import numpy as np

from metrics import compare, optical, summarize
from press import generate, load_press
from print_data import REF, KREF, KVAL, KTEST, coverage, matrix, indices
from prior import order_fonts, nearest, calibrate, correct, invert, to_mask
from sources import FACES, ROOT, CHARS, hash_of

CLOSED = "おすなのぬはほまみむめゆる"


def test_conditions(root, face, split):
    text = CHARS["val"] + KVAL if split == "val" else CHARS["test"] + KTEST
    rows = indices(text)
    keep = coverage(root, [face])[0, rows]
    chars = "".join(q for q, ok in zip(text, keep) if ok)
    ids = rows[keep]
    assert not set(chars) & set(REF + KREF + CHARS["train"])
    return chars, ids


def controls(root, ids, refs):
    ranking, score = order_fonts(root, refs)
    ordered, _ = order_fonts(root, refs, FACES["content"])
    first, winner = nearest(root, ranking, ids)
    anchor = matrix(root, ordered[0])
    params = calibrate(np.array(anchor[: len(refs)]), refs)
    neighbor = np.array(matrix(root, ranking[0])[: len(refs)])
    adjust = calibrate(neighbor, refs)
    result = {
        "anchor": anchor[ids, ..., 0],
        "calibrated": correct(anchor[ids], params),
        "closest": first[..., 0],
        "adjusted": correct(first, adjust),
    }
    record = dict(
        content=ordered[0],
        first=ranking[0],
        backup=int((winner > 0).sum()),
        ref_iou=float(score[0]),
        anchor_profile=params.tolist(),
        neighbor_profile=adjust.tolist(),
    )
    return result, record


def neural(root, idx, refs, model, with_kana=False, steps=32):
    net, space, cfg = model
    count = cfg["k"]
    requested = len(refs) if with_kana else count
    code = space.encode(refs[:count])
    chart = np.stack([matrix(root, key)[:requested] for key in FACES["content"]], 1)
    adapted = invert(net, chart, refs[:requested], code, steps)
    target = np.stack([matrix(root, key)[idx] for key in FACES["content"]], 1)
    result = {}
    if not with_kana:
        pred, warp, _ = generate(net, target, code, details=True)
        result["press"] = to_mask(pred)
        result["flow"] = to_mask(warp)
    name = "mixed" if with_kana else "refined"
    result[name] = to_mask(generate(net, target, adapted))
    return result, {name: adapted.tolist(), "style": code.tolist()}


def report(name, chars, frames, ref):
    subset = {
        "all": np.ones(len(chars), bool),
        "kanji": np.array([ord(c) >= 0x3400 for c in chars]),
        "kana": np.array([ord(c) < 0x3400 for c in chars]),
        "closed": np.array([c in CLOSED for c in chars]),
    }
    summary = {}
    for method, images in frames.items():
        values = compare(images, ref, stem=False) | optical(images, ref)
        summary[method] = {k: summarize(values, m) for k, m in subset.items() if m.any()}
    print(
        name,
        {
            k: [round(t[g]["iou"], 4) for g in ["kanji", "kana"] if g in t]
            for k, t in summary.items()
        },
        flush=True,
    )
    return summary


def evaluate(a):
    out = a.out or a.root / ("press-" + a.split)
    out.mkdir(exist_ok=True, parents=True)
    model = None if a.controls else load_press(a.root / "press", a.device)
    signature = dict(
        model=None if a.controls else hash_of(a.root / "press/model.safetensors"),
        steps=a.steps,
        controls=a.controls,
        net_only=a.net_only,
        skip_kana=a.skip_kana,
        split=a.split,
    )
    faces = FACES[a.split]
    result = {}
    start = time.time()
    for f in faces:
        if a.faces and f not in a.faces:
            continue
        cache = out / (f + ".npz")
        stats = out / (f + ".json")
        if a.reuse and cache.exists() and stats.exists():
            saved = json.loads(stats.read_text())
            if saved.get("signature") == signature:
                result[f] = saved
                continue
        chars, idx = test_conditions(a.root, f, a.split)
        chart = np.array(matrix(a.root, f)[: len(REF + KREF)])
        frames = {}
        meta = {}
        if not a.net_only:
            frames, meta = controls(a.root, idx, chart[: len(REF)])
        if model:
            for more in [False] if a.skip_kana else [False, True]:
                extra, rec = neural(a.root, idx, chart, model, more, a.steps)
                frames.update(extra)
                meta.update(rec)
        # Only read the target letters after all predictions have been made.
        ref = matrix(a.root, f)[idx, ..., 0]
        result[f] = dict(
            chars=chars, params=meta, signature=signature, metrics=report(f, chars, frames, ref)
        )
        np.savez_compressed(cache, idx=idx, **frames)
        stats.write_text(json.dumps(result[f], ensure_ascii=False, indent=1) + "\n")
        print("elapsed", round(time.time() - start, 2), flush=True)
    (out / "summary.json").write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument("--device", default="cpu")
    p.add_argument("--split", choices=["val", "test", "final"], default="val")
    p.add_argument("--steps", type=int, default=32)
    p.add_argument("--faces", nargs="+")
    p.add_argument("--reuse", action="store_true")
    p.add_argument("--controls", action="store_true")
    p.add_argument("--net-only", action="store_true")
    p.add_argument("--skip-kana", action="store_true")
    evaluate(p.parse_args())
