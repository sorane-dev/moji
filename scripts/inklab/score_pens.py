"""Pen families on the exact same planned paths, plus a held-out source."""

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image

from identity import Retrieval
from continuity import batch as continuity, diagnostics
from metrics import compare, summarize, optical, interval
from nib import LABELS, CUTS
from penplan import load_plan, plan, normalize_sketch
from pen_render import METHODS, generate, combine, MIX
from print_data import indices, matrix
from sources import ROOT, hash_of
from traces import read, SOURCE_IDS
from score_nib import simple, storage

FAMILY = ("gothic", "mincho")


def query(root, source, split, limit, planner):
    sha = None
    if source == "hand":
        from hand import load

        items, sha = load(root)
        subset = [r for r in items if r[-1] == split]
        chars = "".join(r[1] for r in subset)
        lines = [r[2] for r in subset]
        codes = np.array([r[0] for r in subset])
    else:
        chars, lines = read(root, source, split)
        codes = np.arange(len(lines))
    if limit:
        j = np.linspace(0, len(chars) - 1, min(len(chars), limit), dtype=int)
        chars = "".join(chars[i] for i in j)
        lines = [lines[i] for i in j]
        codes = codes[j]
    rough = source != "kanjivg"
    before = [normalize_sketch(v) for v in lines] if rough else lines
    after = plan(planner, lines, rough)
    return chars, before, after, codes, sha


def clustered(chars, values):
    keys, idx = np.unique(list(chars), return_inverse=True)
    means = np.bincount(idx.ravel(), weights=values) / np.bincount(idx.ravel())
    return dict(
        chars=len(keys),
        by_char=float(means.mean()),
        ci=interval(means),
        overall=float(values.mean()),
    )


def scores(reader, ink, target, prepared, chars):
    look = reader.ranks(ink, chars)
    measures = (
        compare(ink, target, stem=True)
        | optical(ink, target)
        | continuity(ink, prepared)
        | diagnostics(ink)
    )
    measures.update(retrieve=look["label"] == indices(chars), retrieve5=look["rank"] <= 5)
    return measures, look


def cache_brush(a, place, src, lines, seeds, style):
    """Only materialize completed chunks. Check the plan and model before reuse."""
    import hashlib

    dest = place / "samples"
    dest.mkdir(exist_ok=True)
    state = hash_of(a.root / "brush/model.safetensors")
    inputs = hash_of(place / (src + ".npz"))
    cfg = str((a.steps, a.device, LABELS[:2], style))
    key = hashlib.sha256((inputs + state + cfg).encode() + seeds.tobytes()).hexdigest()
    out = []
    for lo in range(0, len(lines), 36):
        path = dest / f"{key}-{lo}.npy"
        if not path.is_file() or not a.reuse:
            v = generate(
                a.root,
                lines[lo : lo + 36],
                LABELS[:2],
                style,
                ["brush"],
                a.device,
                seeds=seeds[lo : lo + 36],
                steps=a.steps,
            )[0]["brush"]
            tmp = path.with_suffix(".tmp.npy")
            np.save(tmp, v)
            tmp.replace(path)
        out.append(np.load(path))
        if lo % 144 == 0:
            print(src, int(seeds[0]), lo, len(lines), flush=True)
    return np.concatenate(out)


def evaluate(a, place, src, reader, planner):
    chars, basic, planned, ids, sha = query(a.root, src, a.split, a.limit, planner)
    print(src, len(chars), len(set(chars)), sha, flush=True)
    storage(place / (src + ".npz"), chars, basic, planned)
    style = 0.48 if src == "kanjivg" else 1.0
    seeds = a.seed + ids
    others = [m for m in a.methods if m != "brush"]
    imgs, laws, extra = generate(
        a.root,
        planned,
        LABELS[:2],
        style,
        others,
        a.device,
        seeds=seeds,
        steps=a.steps,
        extra=a.split == "val",
    )
    if laws is not None:
        np.savez_compressed(place / (src + "-laws.npz"), data=np.concatenate(laws, axis=1))
    if "brush" in a.methods:
        # A second seed is for diversity, never choose among samples by test score.
        imgs["brush"] = cache_brush(a, place, src, planned, seeds, style)
        imgs["brush2"] = cache_brush(a, place, src, planned, seeds + 599813, style)
    pos = indices(chars)
    kanji = np.array([ord(c) >= 0x3400 for c in chars])
    groups = {
        "all": np.ones(len(chars), bool),
        "kanji": kanji,
        "kana": ~kanji,
        "dense": np.array([len(v) >= 15 for v in basic]),
    }
    result = {}
    for j, name in enumerate(FAMILY):
        truth = matrix(a.root, CUTS[j])[pos, ..., 0]
        methods = {
            "raw": np.stack([simple(t, j) for t in basic]),
            "plan": np.stack([simple(t, j) for t in planned]),
        }
        methods.update({k: v[:, j] for k, v in imgs.items()})
        methods["target"] = truth
        audit = {"label_ids": ids, "chars": np.array(list(chars)), "seeds": seeds}
        by_method = {}
        for label, x in methods.items():
            m, ranks = scores(reader, x, truth, planned, chars)
            audit[label] = x
            for k, v in (m | ranks).items():
                audit[label + "_" + k] = v
            by_method[label] = {g: summarize(m, take) for g, take in groups.items() if np.any(take)}
            print(
                src,
                name,
                label,
                *(
                    round(float(m[k].mean()), 4)
                    for k in ("iou", "retrieve", "combined", "untraced", "tiny")
                ),
                flush=True,
            )
        compare_to = "nib" if "nib" in a.methods else "plan"
        changes = {}
        for k in a.methods:
            if k == compare_to:
                continue
            diff = {
                m: audit[k + "_" + m].astype(float) - audit[compare_to + "_" + m]
                for m in ("iou", "retrieve", "combined", "untraced", "tiny")
            }
            changes[k] = {
                g: {m: clustered(np.asarray(list(chars))[q], v[q]) for m, v in diff.items()}
                for g, q in groups.items()
                if q.any()
            }
        output = dict(scores=by_method, by_char_vs=compare_to, delta=changes, source_key=sha)
        if "brush" in a.methods:
            diff = compare(methods["brush"], methods["brush2"])
            output["two_seeds"] = summarize(diff)
        if a.split == "val" and "hybrid" in a.methods:
            grid = {}
            for w in [0.1, 0.2, 0.3, 0.4, 0.45, 0.5, 0.6, 0.7, 0.8, 0.9]:
                v = combine(extra["field"][:, j], extra["density"][:, j], w)
                m = compare(v, truth) | continuity(v, planned) | diagnostics(v)
                grid[w] = {
                    k: round(float(m[k].mean()), 6) for k in ["iou", "untraced", "tiny", "combined"]
                }
            output["mixtures"] = grid
        result[name] = output
        take = np.linspace(0, len(chars) - 1, 10, dtype=int)
        picture = np.vstack([np.hstack(v[take]) for v in methods.values()])
        Image.fromarray(255 - picture).save(place / (src + "-" + name + ".png"))
        np.savez_compressed(place / (src + "-" + name + ".npz"), **audit)
    return result


def run(a):
    place = a.out or a.root / ("pens-" + a.split)
    place.mkdir(parents=True, exist_ok=True)
    model_names = ["penplan", *["sweep" if k == "curve" else k for k in a.methods if k != "hybrid"]]
    if "hybrid" in a.methods:
        model_names.extend(["nib", "sweep"])
    fingerprint = {k: hash_of(a.root / k / "model.safetensors") for k in model_names}
    metadata = dict(
        models=fingerprint,
        methods=a.methods,
        limit=a.limit,
        steps=a.steps,
        seed=a.seed,
        mix=MIX,
        split=a.split,
        device=a.device,
    )
    path = place / "summary.json"
    if a.reuse and path.exists():
        result = json.loads(path.read_text())
        if metadata != result["setup"]:
            raise ValueError("models changed, use a new output directory")
    else:
        result = dict(setup=metadata)
    planner = load_plan(a.root)
    reader = Retrieval(a.root)
    for src in a.sources:
        if src in result:
            continue
        result[src] = evaluate(a, place, src, reader, planner)
        path.write_text(json.dumps(result, indent=1) + "\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--out", type=Path)
    ap.add_argument(
        "--methods", nargs="+", choices=METHODS, default=["nib", "sweep", "curve", "hybrid"]
    )
    ap.add_argument(
        "--sources", nargs="+", choices=[*SOURCE_IDS, "hand"], default=[*SOURCE_IDS, "hand"]
    )
    ap.add_argument("--split", choices=["val", "test", "show"], default="test")
    ap.add_argument("--steps", type=int, default=14)
    ap.add_argument("--seed", type=int, default=718317)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--device", default="cpu")
    ap.add_argument("--reuse", action="store_true")
    a = ap.parse_args()
    if a.limit and not a.out:
        ap.error("use --out for a subset")
    run(a)
