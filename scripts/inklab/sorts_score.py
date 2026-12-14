"""Hold out whole readings, allowing changes in jibo and occupied height.

Report both reading and jibo. A reader's top label does not test whether
the style is beautiful, a gesture is authentic, or the page is meaningful.
"""

import argparse
import json
from pathlib import Path
import time

import cv2
import numpy as np
from PIL import Image
import torch

from kuzu import load_scribe
from metrics import interval
from recognize import make_reader, recognize
from score_kuzu import make, bridge_one, nearest
from sorts import Fount, bodycode
from sorts_data import ROOT, data, tiles, lookup


def per_type(keys, values):
    _, i = np.unique(keys, return_inverse=True)
    v = np.asarray(values, float)
    avg = np.bincount(i.ravel(), weights=v) / np.bincount(i.ravel())
    return dict(
        n=len(v), count=len(avg), overall=float(v.mean()), mean=float(avg.mean()), ci=interval(avg)
    )


def decisions(book, y):
    answers = [book.select(book.decode(label)[0]) for label in y]
    return np.asarray([z[0] for z in answers]), np.asarray(
        [z[1] - len(label) + 2 for label, z in zip(y, answers)]
    )


def classify(reader, book, ink):
    logits, features = recognize(reader, ink.reshape(-1, 64, 64), batch=64)
    pred = (logits.argmax(1) + 1).reshape(len(ink), -1)
    return pred, features.reshape((*pred.shape, -1))


def boundaries(ink, n):
    index = [64 * j for j in range(1, n)]
    vals = []
    for center in index:
        strip = ink[:, center - 5 : center + 5]
        gaps = (strip.max(2) < 110).sum(1)
        row = np.array(
            [[bridge_one(z, center, s, t) for s, t in [(8, 128), (6, 112), (10, 128)]] for z in ink]
        )
        vals.append(np.column_stack([row, strip.mean((1, 2)) / 255, gaps]))
    return np.stack(vals, 1)


def sample_singles(root, y, seed, allow_extended=False):
    single, labels, indices, h = data(root, 1, "train", True)
    b = bodycode(h, 1)
    rng = np.random.default_rng(seed)
    choice = {}
    for k in np.unique(y):
        opts = np.flatnonzero((labels[:, 0] == k) & (b == 2))
        if not len(opts) or allow_extended:
            opts = np.flatnonzero(labels[:, 0] == k)
        choice[k] = opts
    ix = np.array([[rng.choice(choice[k]) for k in row] for row in y])
    return single[ix].reshape(len(y), -1, 64), indices[ix]


def baseline(plan):
    return np.stack(
        [
            np.rint(
                cv2.resize(a, None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC).clip(0.0, 1.0) * 255
            )
            for a in plan
        ]
    ).astype("uint8")


def evaluate(ink, y, book, reader, supplied, features=None):
    n = y.shape[1]
    pred, feats = classify(reader, book, ink)
    letters = np.array(["?"] + [t[0] for t in book.classes])
    rtrue = letters[y]
    rpred = letters[pred]
    ok = pred == y
    read = rtrue == rpred
    amb = np.array([[len(book.ids[c]) > 1 for c in row] for row in rtrue])
    cross = boundaries(ink, n)
    result = dict(
        top=pred,
        ok=ok,
        read=read,
        amb=amb,
        direct=(pred == supplied),
        ink=ink.mean((1, 2)) / 255,
        line=cross,
    )
    if features is not None:

        def unit(x):
            return x / (np.linalg.norm(x, axis=-1, keepdims=True) + 1.0e-9)

        result["reader_distance"] = 1 - (unit(features) * unit(feats)).sum(-1)
    return result, feats


def nearest_scores(query, y, realbank):
    ref, ids = realbank
    rows = query.reshape(-1, 64, 64)
    ind = y.ravel()
    result = np.empty(len(rows), "float32")
    ix = np.empty(len(rows), "int32")
    for k in np.unique(ind):
        i = np.flatnonzero(ind == k)
        j = np.flatnonzero(ids == k)
        v, best = nearest(rows[i], ref[j])
        result[i] = v
        ix[i] = j[best]
    return result.reshape(y.shape), ix.reshape(y.shape)


def summary(keys, stats):
    pick = stats["amb"]
    line = stats["line"]
    result = dict(
        read=stats["read"].mean(1),
        jibo=stats["ok"].mean(1),
        full=stats["ok"].all(1),
        full_read=stats["read"].all(1),
        assigned=stats["direct"].all(1),
        ink=stats["ink"],
        bridge=line[:, :, 0].mean(1),
        gap=line[:, :, 4].mean(1),
        strip=line[:, :, 3].mean(1),
        bridge_soft=line[:, :, 1].mean(1),
        bridge_hard=line[:, :, 2].mean(1),
        full_bridge=stats["ok"].all(1) & line[:, :, 0].astype(bool).all(1),
    )
    for col in ["nearest", "reader_distance"]:
        if col in stats:
            result[col] = stats[col].mean(1)
    out = {k: per_type(keys, v) for k, v in result.items()}
    if pick.any():
        repeated = np.broadcast_to(np.asarray(keys)[:, None], pick.shape)
        out["ambiguous"] = per_type(repeated[pick], stats["ok"][pick])
        out["amb_assigned"] = per_type(repeated[pick], stats["direct"][pick])
    if "nearest" in result:
        out["identical_tiles"] = int((stats["nearest"] == 1).sum())
    return out


def reference(root, book, reader, split):
    for n in (2, 3):
        real, y, ix, h = data(root, n, split, True)
        q, _ = evaluate(real, y, book, reader, y)
        keys = [book.decode(v)[0] for v in y]
        rec = summary(keys, q)
        print(
            split,
            n,
            len(keys),
            len(set(keys)),
            *(
                round(rec[k]["mean"], 4)
                for k in ["read", "jibo", "full_read", "full", "bridge", "ink"]
            ),
        )


def case_summary(all_stats):
    report = {}
    for name, parts in all_stats.items():
        metrics = [
            "full_read",
            "full",
            "assigned",
            "jibo",
            "read",
            "bridge",
            "strip",
            "ink",
            "gap",
            "bridge_hard",
            "bridge_soft",
            "full_bridge",
            "ambiguous",
            "amb_assigned",
            "nearest",
        ]
        out = {}
        for k in metrics:
            if any(k not in p for p in parts):
                continue
            rows = [q[k] for q in parts]
            count = sum(r["count"] for r in rows)
            n = sum(r["n"] for r in rows)
            out[k] = dict(
                mean=sum(r["mean"] * r["count"] for r in rows) / count,
                overall=sum(r["overall"] * r["n"] for r in rows) / n,
                count=count,
                n=n,
            )
        report[name] = out
    return report


def run(a):
    root = a.root
    model = a.model or root / "sorts"
    output = a.out or root / ("sorts-" + a.split)
    output.mkdir(parents=True, exist_ok=True)
    book = Fount(model)
    net, config = load_scribe(model, a.device)
    reader, rcfg = make_reader(root / "flex-reader", a.device)
    assert config["classes"] == book.classes == rcfg["classes"]
    assert lookup(root, True)["index_sha256"] == config["split"] == rcfg["key"]
    bank = tiles(root, "train", True) if a.nearest else None
    all_stats = {}
    joint = {}
    report = dict(
        methods=a.methods,
        split=a.split,
        seed=a.seed,
        steps=a.steps,
        guide=a.guide,
        checkpoint=json.loads((model / "best.json").read_text()),
    )
    t0 = time.monotonic()
    for n in [2, 3]:
        real, y, ix, h = data(root, n, a.split, True)
        if a.limit:
            subset = np.random.default_rng(a.seed).permutation(len(y))[: a.limit]
            real, y, ix, h = [q[subset] for q in (real, y, ix, h)]
        b = bodycode(h, n)
        keys = [book.decode(v)[0] for v in y]
        auto, extent = decisions(book, y)
        chart = book.plan(y, b)
        seed = a.seed + 100000 * n
        separate, single_idx = sample_singles(root, y, seed)
        audit = dict(
            y=y,
            b=b,
            idx=ix,
            height=h,
            auto=auto,
            extent=extent,
            single=single_idx,
            seed=seed + np.arange(len(y)),
            text=keys,
        )
        names = ["real", "type", "blur", *a.methods]
        summary_n = {}
        reference_feats = None
        specimens = []
        for name in names:
            cond = y
            if name == "real":
                ink = real
            elif name == "type":
                ink = separate
            elif name == "blur":
                ink = baseline(chart)
            else:
                token, dimensions, plans = y, b, chart
                if name == "auto":
                    token, dimensions = auto, extent
                    plans = book.plan(token, dimensions)
                    cond = token
                elif name == "plain":
                    plans = None
                elif name == "alone":
                    token = y.reshape(-1, 1)
                    dimensions = np.full(len(token), 2, dtype="int64")
                    plans = book.plan(token, dimensions)
                elif name == "single_plan":
                    plans = book.plan(token, b, alone=True)
                elif name == "normal":
                    dimensions = np.full(len(y), 2, dtype="int64")
                    plans = book.plan(token, dimensions)
                elif name not in ("joint", "projected"):
                    raise ValueError(name)
                ink = make(
                    net,
                    output,
                    f"{n}-{name}",
                    token,
                    a.guide,
                    seed,
                    a.steps,
                    a.batch,
                    a.reuse,
                    charts=plans,
                    consistency=0.21 if name == "projected" else 0.0,
                    conditions=dimensions,
                )
                ink = ink.reshape(len(y), n * 64, 64)
            m, feat = evaluate(ink, y, book, reader, cond, reference_feats)
            if name == "real":
                reference_feats = feat
            if name in ("joint", "real") and a.nearest:
                m["nearest"], m["match"] = nearest_scores(ink, y, bank)
            summary_n[name] = s = summary(keys, m)
            audit.update({name + "_" + k: v for k, v in m.items()})
            all_stats.setdefault(name, []).append(s)
            by = joint.setdefault(name, dict(keys=[], full=[], read=[], bridge=[], strip=[]))
            by["keys"].extend(keys)
            by["full"].extend(m["ok"].all(1))
            by["read"].extend(m["read"].all(1))
            by["bridge"].extend(m["line"][:, :, 0].mean(1))
            by["strip"].extend(m["line"][:, :, 3].mean(1))
            print(
                n,
                name,
                *(
                    round(s[k]["mean"], 5)
                    for k in [
                        "full_read",
                        "full",
                        "assigned",
                        "ambiguous",
                        "bridge",
                        "strip",
                        "ink",
                    ]
                ),
                "elapsed",
                round(time.monotonic() - t0, 1),
                flush=True,
            )
            specimens.append(np.hstack(ink[:15]))
        np.savez_compressed(output / f"{n}-audit.npz", **audit)
        Image.fromarray(255 - np.vstack(specimens)).save(output / f"{n}-panel.png")
        report[str(n)] = summary_n
    report["all"] = case_summary(all_stats)
    report["differences"] = {}
    if "joint" in joint:
        r = joint["joint"]
        for name, s in joint.items():
            if name == "joint":
                continue
            assert r["keys"] == s["keys"]
            report["differences"][name] = {
                k: per_type(r["keys"], np.array(r[k], float) - s[k])
                for k in ("full", "read", "bridge", "strip")
            }
    (output / "summary.json").write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--model", type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument(
        "--methods",
        nargs="+",
        choices=["joint", "alone", "plain", "single_plan", "auto", "normal", "projected"],
        default=["joint", "alone", "plain", "single_plan", "auto", "normal"],
    )
    p.add_argument("--split", choices=["test", "val"], default="test")
    p.add_argument("--seed", type=int, default=878221)
    p.add_argument("--steps", type=int, default=22)
    p.add_argument("--batch", type=int, default=40)
    p.add_argument("--guide", type=float, default=1.55)
    p.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--reuse", action="store_true")
    p.add_argument("--nearest", action="store_true")
    args = p.parse_args()
    if args.limit and not args.out:
        p.error("use --out to score a subset")
    run(args)
