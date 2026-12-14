"""Generated samples vs real images from disjoint books, never used as prompts."""

import argparse
import json
from pathlib import Path
import time

import cv2
import numpy as np
import torch

from archive import ROOT, SEAM, dataset
from kuzu import load_scribe, sample
from recognize import make_reader, recognize

cv2.setNumThreads(1)


def scalar(x):
    return round(float(x), 6)


def avg(values):
    return scalar(np.mean(values))


def make(
    net,
    folder,
    name,
    y,
    guide,
    seed,
    steps,
    batch,
    reuse,
    charts=None,
    embedding=None,
    consistency=0.0,
    contact=None,
    conditions=None,
):
    path = folder / (name + ".npz")
    import hashlib

    plan = hashlib.sha256(charts.tobytes()).hexdigest() if charts is not None else ""
    seeds = np.arange(len(y), dtype="int64") + seed
    key = hashlib.sha256(y.tobytes() + str((guide, seed, steps, batch, plan)).encode())
    for value in net.state_dict().values():
        key.update(value.detach().cpu().numpy().tobytes())
    if embedding is not None:
        key.update(embedding.tobytes())
    if contact is not None:
        key.update(np.asarray(contact).tobytes())
    if consistency:
        key.update(repr(consistency).encode())
    if conditions is not None:
        assert len(conditions) == len(y)
        key.update(
            np.asarray(conditions).tobytes() + repr(getattr(net, "ink_stats", None)).encode()
        )
    key = key.hexdigest()
    if reuse and path.exists():
        with np.load(path) as f:
            assert np.array_equal(f["y"], y) and np.array_equal(f["seed"], seeds)
            assert float(f["guide"]) == guide and int(f["steps"]) == steps
            assert ("plan" not in f and not plan) or f["plan"].item() == plan
            if "key" in f and f["key"].item() == key:
                return f["ink"]
    tmp = folder / (name + ".partial")
    partial = tmp.with_suffix(".index")
    done = 0
    shape = (len(y), 64 * y.shape[1], 64)
    if reuse and tmp.exists() and partial.exists():
        info = json.loads(partial.read_text())
        if info["key"] == key and tmp.stat().st_size == np.prod(shape):
            done = info["done"]
    img = np.memmap(tmp, dtype=np.uint8, mode="r+" if done else "w+", shape=shape)
    for j in range(done, len(y), batch):
        q = y[j : j + batch]
        b = [0] * len(q) if conditions is None else conditions[j : j + batch]
        images = sample(
            net,
            q,
            b,
            seeds[j : j + batch],
            steps=steps,
            guide=guide,
            charts=None if charts is None else charts[j : j + batch],
            embedding=None if embedding is None else embedding[j : j + batch],
            consistency=consistency,
            contact=None if contact is None else contact[j : j + batch],
        )
        img[j : j + len(q)] = np.rint(images * 255).astype("uint8")
        if (j // batch) % 5 == 4 or j + len(q) == len(y):
            img.flush()
            stamp = partial.with_suffix(".writing")
            stamp.write_text(json.dumps(dict(key=key, done=j + len(q))))
            stamp.replace(partial)
        if (j // batch) % 16 == 0:
            print(name, j, len(y), flush=True)
    final = folder / (name + ".tmp.npz")
    np.savez(final, y=y, seed=seeds, guide=guide, steps=steps, ink=img, plan=plan, key=key)
    final.replace(path)
    partial.unlink(missing_ok=True)
    tmp.unlink()
    return np.asarray(img)


def nearest(query, bank):
    # Nearest of every normalized training crop with the same label, no shifting.
    a = np.packbits(query.reshape(len(query), -1) >= 128, axis=-1)
    b = np.packbits(bank.reshape(len(bank), -1) >= 128, axis=-1)
    area = np.bitwise_count(a).sum(-1, dtype=np.int32)
    bb = np.bitwise_count(b).sum(-1, dtype=np.int32)
    best = np.zeros(len(a), np.float32)
    ids = np.zeros(len(a), "int32")
    for j in range(0, len(b), 1024):
        block = b[j : j + 1024]
        inter = np.bitwise_count(a[:, None] & block[None]).sum(-1, dtype=np.int32)
        iou = inter / np.maximum(1, area[:, None] + bb[None, j : j + len(block)] - inter)
        index = iou.argmax(1)
        value = iou[np.arange(len(a)), index]
        mask = value > best
        ids[mask] = j + index[mask]
        best[mask] = value[mask]
    return best, ids


def char_kind(u):
    if 0x3041 <= u <= 0x3096:
        return "hiragana"
    if 0x30A1 <= u <= 0x30FA:
        return "katakana"
    return "kanji"


def accuracy(reader, ink, y):
    n, k = y.shape
    crops = ink.reshape(n * k, 64, 64)
    logits, feat = recognize(reader, crops)
    labels = y.ravel() - 1
    rank = (logits > logits[np.arange(len(labels)), labels, None]).sum(1) + 1
    top = (logits.argmax(1) == labels).reshape(n, k)
    return top, rank.reshape(n, k), feat


def equal(rows, per_class):
    idx = np.indices((per_class, per_class))
    a, b = idx[:, idx[0] < idx[1]]
    mask = (rows >= 128).reshape(-1, per_class, 4096)
    # Per-class diversity = mean of direct Jaccard distances between samples.
    intersection = (mask[:, a] & mask[:, b]).sum(2)
    union = (mask[:, a] | mask[:, b]).sum(2)
    return (1 - intersection / np.maximum(union, 1)).mean(1)


def gap_features(a, b):
    # Classwise unbiased energy-distance estimate with bounded normalized features.
    a = a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1.0e-8)
    b = b / np.maximum(np.linalg.norm(b, axis=-1, keepdims=True), 1.0e-8)

    def dist(x, y):
        return np.linalg.norm(x[:, :, None] - y[:, None], axis=-1)

    n = a.shape[1]
    return 2 * dist(a, b).mean((1, 2)) - (dist(a, a) + dist(b, b)).sum((1, 2)) / (n * (n - 1))


def score_one(a, reader, config, folder):
    scribe, model = load_scribe(a.root / ("modes" if a.planned else "scribe"), a.device)
    chars = model["classes"]
    assert config["classes"] == chars
    test = dataset(a.root, False, a.split, chars)
    train = dataset(a.root, False, "train", chars)
    assert not (set(test["b"]) & set(train["b"]))
    n = a.each
    freq = np.bincount(test["y"][:, 0], minlength=len(chars) + 1)
    code = np.flatnonzero(freq >= n)
    labels = np.repeat(code, n).reshape(-1, 1)
    rng = np.random.default_rng(a.seed)
    indices = np.concatenate(
        [rng.choice(np.where(test["y"][:, 0] == k)[0], n, replace=False) for k in code]
    )
    assert np.array_equal(test["y"][indices], labels)
    res = {
        "n": len(labels),
        "per_class": n,
        "classes": len(code),
        "all_labels": len(chars),
        "all_real_n": len(test["x"]),
        "split": a.split,
        "source_key": test["key"],
        "seed": a.seed,
        "steps": a.steps,
        "book_count": len(np.unique(test["b"])),
    }
    block = {"real": test["x"][indices]}
    plans = None
    if a.planned:
        from modes import Bank

        bank = Bank(a.root / "modes")
        chosen = [bank.lookup(int(q), a.seed + i) for i, q in enumerate(labels[:, 0])]
        plans = np.stack([p[0] for p in chosen])
        np.savez(folder / "choices.npz", ids=[p[1] for p in chosen], labels=labels)
    for guide in a.guide:
        name = f"g{guide:.2f}"
        block[name] = make(
            scribe, folder, name, labels, guide, a.seed, a.steps, a.batch, a.reuse, plans
        )
    if a.planned:
        # Fixed label, noise and guidance, change only the coarse conditioning.
        means = []
        for q in code:
            pick = bank.cls == q
            means.append(np.average(bank.avg[pick], axis=0, weights=bank.freq[pick]))
        mean = np.repeat(np.array(means, np.float32), n, axis=0)
        for name, signals in [("class_mean", mean), ("no_chart", np.zeros_like(plans))]:
            block[name] = make(
                scribe, folder, name, labels, a.guide[0], a.seed, a.steps, a.batch, a.reuse, signals
            )
        block["bicubic"] = expand(plans)
    return measure(folder, reader, chars, train, block, labels, res, indices)


def expand(charts):
    return np.array(
        [
            np.rint(cv2.resize(im, (64, 64), interpolation=cv2.INTER_CUBIC).clip(0, 1) * 255)
            for im in charts
        ],
        np.uint8,
    )


def measure(folder, reader, chars, train, block, labels, res, indices):
    n = res["per_class"]
    code = labels[::n, 0]
    methods = list(block)
    true = np.array(chars)[code - 1]
    kinds = np.array([char_kind(u) for u in true])
    data = {"codes": true, "real_idx": indices}
    for name, imgs in block.items():
        top, rank, feat = accuracy(reader, imgs, labels)
        im = imgs.reshape(len(code), n, 64, 64)
        div = equal(im, n)
        ft = feat.reshape(len(code), n, -1)
        if name == "real":
            reference = ft
        data[name + "_top"] = top
        data[name + "_div"] = div
        data[name + "_energy"] = gap_features(ft, reference)
        margin = im.astype("float32").mean((1, 2, 3)) / 255
        res[name] = {}
        for kind in ["all", "hiragana", "katakana", "kanji"]:
            pick = np.ones(len(code), bool) if kind == "all" else kinds == kind
            if not pick.any():
                continue
            res[name][kind] = dict(
                classes=int(pick.sum()),
                n=int(pick.sum()) * n,
                top1=avg(top.reshape(-1, n)[pick]),
                top5=avg(rank.reshape(-1, n)[pick] <= 5),
                ink=avg(margin[pick]),
                diversity=avg(div[pick]),
                energy=avg(data[name + "_energy"][pick]) if name != "real" else None,
            )
        print(name, res[name]["all"], flush=True)
    print("computing nearest within the full same-label training pool", flush=True)
    nearest_ids = []
    nearest_values = []
    for j, k in enumerate(code):
        where = np.flatnonzero(train["y"][:, 0] == k)
        queries = np.concatenate([block[name][j * n : (j + 1) * n] for name in methods])
        values, matched = nearest(queries, train["x"][where])
        nearest_ids.append(train["ids"][where[matched]])
        nearest_values.append(values)
    for name, value, ids in zip(
        methods,
        np.stack(nearest_values).reshape(len(code), -1, n).transpose(1, 0, 2),
        np.stack(nearest_ids).reshape(len(code), -1, n).transpose(1, 0, 2),
    ):
        data[name + "_nearest"] = ids
        data[name + "_iou"] = value
        res[name]["same_label_train"] = {
            "avg": avg(value),
            "p99": scalar(np.quantile(value, 0.99)),
            "max": scalar(value.max()),
            "exact": int((value == 1).sum()),
        }
    np.savez(folder / "audit.npz", **data)
    return res


def bridge_one(im, y=64, span=12, threshold=128):
    """Any one component travels through the entire horizontal strip."""
    strip = (im[y - span : y + span + 1] >= threshold).astype(np.uint8)
    n, labels = cv2.connectedComponents(strip, connectivity=8)
    if n == 1:
        return False
    return bool(set(labels[0]).intersection(labels[-1]) - {0})


def bridge(ink):
    return np.array(
        [
            [
                bridge_one(im, span=s, threshold=t)
                for s, t in [(12, 128), (8, 128), (12, 96), (12, 160)]
            ]
            for im in ink
        ]
    )


def score_two(a, reader, config, folder):
    one, spec = load_scribe(a.root / "scribe", a.device)
    pair, meta = load_scribe(a.root / "pair", a.device)
    chars = spec["classes"]
    assert chars == config["classes"] == meta["classes"]
    train = dataset(a.root, True, "train", chars)
    seen = set(map(tuple, train["y"]))
    del train
    results = {"seed": a.seed, "guide": a.guide[0], "steps": a.steps}
    for novel in [True, False]:
        split = a.split + ("-novel" if novel else "")
        test = dataset(a.root, True, split, chars)
        valid = np.array([(tuple(y) in seen) != novel for y in test["y"]])
        assert not novel or valid.all()
        idx = np.flatnonzero(valid)
        rng = np.random.default_rng(a.seed)
        idx = rng.choice(idx, min(a.pairs, len(idx)), replace=False)
        y = test["y"][idx]
        block = {"real": test["x"][idx]}
        block["joint"] = make(
            pair, folder, split + "-joint", y, a.guide[0], a.seed, a.steps, a.batch, a.reuse
        )
        block["apart"] = make(
            one,
            folder,
            split + "-apart",
            y.reshape(-1, 1),
            a.guide[0],
            a.seed + 374600,
            a.steps,
            a.batch,
            a.reuse,
        ).reshape(-1, 128, 64)
        result = {
            "n": len(y),
            "book_count": len(np.unique(test["b"][idx])),
            "label_pairs": len(set(map(tuple, y))),
            "pool": int(valid.sum()),
            "key": test["key"],
        }
        stats = dict(indices=idx, ys=y)
        for name, imgs in block.items():
            top, rank, _ = accuracy(reader, imgs, y)
            flags = bridge(imgs)
            record = dict(
                top1=avg(top),
                both=avg(top.all(1)),
                both5=avg((rank <= 5).all(1)),
                ink=scalar(imgs.mean() / 255),
                bridge=avg(flags[:, 0]),
                sensitivity=[avg(v) for v in flags[:, 1:].T],
            )
            if name == "real":
                record["bridge_annotated"] = avg(
                    [bridge_one(im, int(s)) for im, s in zip(imgs, test["rows"][idx, SEAM])]
                )
            result[name] = record
            stats[name + "_top"] = top
            stats[name + "_bridges"] = flags
        np.savez(folder / (split + "-audit.npz"), **stats)
        print(split, result)
        results[split] = result
    return results


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    p.add_argument("--split", choices=["val", "test"], default="test")
    kind = p.add_mutually_exclusive_group()
    kind.add_argument("--two", action="store_true")
    kind.add_argument("--planned", action="store_true")
    p.add_argument("--guide", type=float, nargs="+", default=[1.65])
    p.add_argument("--steps", type=int, default=28)
    p.add_argument("--batch", type=int, default=80)
    p.add_argument("--seed", type=int, default=416500)
    p.add_argument("--each", type=int, default=16)
    p.add_argument("--pairs", type=int, default=3000)
    p.add_argument("--reuse", action="store_true")
    a = p.parse_args()
    folder = a.root / (("pair" if a.two else "modes" if a.planned else "scribe") + "-" + a.split)
    folder.mkdir(exist_ok=True, parents=True)
    reader, config = make_reader(a.root / "kuzu-reader", a.device)
    t = time.time()
    result = (score_two if a.two else score_one)(a, reader, config, folder)
    (folder / "summary.json").write_text(json.dumps(result, indent=1) + "\n")
    print("seconds", round(time.time() - t, 2))


if __name__ == "__main__":
    main()
