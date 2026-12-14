"""Evaluate directed spelling and diversity separately from transcription.
The reader sees anonymous grayscale crops and never any layouts or labels.
"""

import argparse
from itertools import combinations
import json
from pathlib import Path
from time import monotonic

import numpy as np

from jibo_bank import Forms
from jibo_data import read
from jibo_model import METHODS
from jibo_proofs import folder, load
from jibo_records import open_set
from recognize import make_reader, recognize
from score_kuzu import nearest, equal, expand
from sources import ROOT, hash_of


def avg(x):
    return round(float(np.mean(x)), 7) if len(x) else None


def balanced(y, mask, labels):
    cnt = np.bincount(y, minlength=int(labels.max()) + 1)
    assert (cnt[labels] > 0).all()
    sums = np.bincount(y, weights=mask, minlength=len(cnt))
    return avg(sums[labels] / cnt[labels])


class Judges:
    def __init__(self, root, device, forms):
        self.forms = forms
        self.fine, cfg = make_reader(root / "jibo-reader", device)
        assert cfg["classes"] == forms.entries
        self.coarse, base = make_reader(root / "kuzu-reader", device)
        assert all(ord(v["sound"]) == base["classes"][v["label"] - 1] for v in forms.entries)
        self.stamp = dict(
            fine=hash_of(root / "jibo-reader/model.safetensors"),
            coarse=hash_of(root / "kuzu-reader/model.safetensors"),
        )

    def read(self, x, y, batch=4096):
        s = self.forms.sound
        fine = []
        same = []
        base = []
        for j in range(0, len(x), batch):
            part = x[j : j + batch]
            t = y[j : j + batch]
            z, _ = recognize(self.fine, part)
            fine.append(z.argmax(1) + 1)
            valid = s[None, 1:] == s[t, None]
            same.append(np.where(valid, z, -np.inf).argmax(1) + 1)
            out, _ = recognize(self.coarse, part)
            base.append(out.argmax(1) + 1)
        return dict(
            pred=np.concatenate(fine), given=np.concatenate(same), coarse=np.concatenate(base)
        )

    def decisions(self, x, y, path, stamp, reuse):
        meta = path.with_suffix(".json")
        version = stamp | self.stamp
        if (
            reuse
            and meta.exists()
            and path.exists()
            and read(meta) == version | dict(sha=hash_of(path))
        ):
            with np.load(path) as z:
                assert np.array_equal(z["y"], y)
                return {k: v for k, v in z.items() if k != "y"}
        a = self.read(x, y)
        np.savez_compressed(path, y=y, **a)
        meta.write_text(json.dumps(version | dict(sha=hash_of(path))) + "\n")
        return a


def real_report(labels, variants, book, rx, forms):
    mask = np.isin(labels, variants)
    stats = dict(n=len(labels), primary=int(mask.sum()), books=len(np.unique(book)))
    c = criteria(labels, rx, forms)
    for name, ok in c.items():
        per = [avg(ok[labels == v]) for v in range(1, len(forms.entries) + 1)]
        stats[name] = dict(
            micro=avg(ok), primary=avg(ok[mask]), balanced=balanced(labels, ok, variants), per=per
        )
    return stats


def criteria(y, rx, forms):
    s = forms.sound
    return dict(
        form=rx["pred"] == y,
        known=rx["given"] == y,
        transcription=rx["coarse"] == s[y],
        family=s[rx["pred"]] == s[y],
    )


def distance(a, b):
    m = a >= 128
    n = b >= 128
    return 1.0 - (m & n).sum((1, 2)) / np.maximum(1, (m | n).sum((1, 2)))


def pair_report(forms, labels, variants, ink, rx, each):
    # For every possible pair of different spellings of one reading, test
    # whether *both* requests succeeded with the same noise, not just one.
    order = labels[::each]
    assert np.array_equal(labels, np.repeat(order, each))
    rows = []
    entries = []
    for s in np.unique(forms.sound[variants]):
        options = np.flatnonzero(np.isin(order, variants) & (forms.sound[order] == s))
        for a, b in combinations(options, 2):
            lo = order[a]
            hi = order[b]
            i = np.arange(each) + a * each
            j = np.arange(each) + b * each
            h = rx["pred"]
            g = rx["given"]
            q = forms.item(lo)
            r = forms.item(hi)
            rows.append(
                [
                    avg((h[i] == lo) & (h[j] == hi)),
                    avg((g[i] == lo) & (g[j] == hi)),
                    avg(h[i] == h[j]),
                    avg(np.all(ink[i] == ink[j], axis=(1, 2))),
                    avg(distance(ink[i], ink[j])),
                ]
            )
            entries.append([int(lo), int(hi), bool(q["base"] and q["base"] == r["base"])])
    if not entries:
        return {}
    v = np.array(rows)

    def summarize(select):
        return dict(
            count=int(select.sum()),
            **{
                k: avg(z[select])
                for k, z in zip(["both", "both_given", "collision", "identical", "distance"], v.T)
            },
        )

    return dict(
        overall=summarize(np.ones(len(v), bool)),
        repeated_base=summarize(np.array([a[2] for a in entries])),
        pairs=entries,
        details=rows,
    )


def proximity(data, x, y, variants):
    top = np.zeros(len(y), "float32")
    winners = np.full(len(y), -1, np.int64)
    for v in variants:
        i = np.flatnonzero(y == v)
        k = np.flatnonzero(data["y"][:, 0] == v)
        top[i], j = nearest(x[i], data["x"][k])
        winners[i] = data["ids"][k[j]]
    return top, winners


def analyze(forms, x, y, variants, rx, each, neighbors=None):
    n = len(y) // each
    classes = y[::each]
    assert np.array_equal(y, np.repeat(classes, each))
    primary = np.isin(classes, variants)
    info = criteria(y, rx, forms)
    data = {k: v.reshape(n, each).mean(1) for k, v in info.items()}
    data["diversity"] = equal(x, each)
    data["density"] = x.reshape(n, -1).mean(1) / 255.0
    if neighbors is not None:
        data["nearest"] = neighbors.reshape(n, each).mean(1)
    rare = np.array([forms.item(v)["train"] < 500 for v in classes])
    modern = np.array([ord(forms.item(v)["char"]) < 0x10000 for v in classes])
    grouping = dict(
        primary=primary,
        rare=primary & rare,
        common=primary & ~rare,
        current=primary & modern,
        variant=primary & ~modern,
        all=np.ones(n, bool),
    )
    res = {}
    for name, sel in grouping.items():
        res[name] = dict(n=int(sel.sum()), **{k: avg(row[sel]) for k, row in data.items()})
        if neighbors is not None:
            dist = neighbors[np.repeat(sel, each)]
            res[name]["exact"] = int(np.count_nonzero(dist >= 1.0))
            res[name]["over90"] = int(np.count_nonzero(dist >= 0.9))
    res["pairs"] = pair_report(forms, y, variants, x, rx, each)
    res["classes"] = classes.tolist()
    res["scores"] = {k: np.round(d.astype(float), 7).tolist() for k, d in data.items()}
    return res


def interval(scores, sounds, repeat=12000):
    # Resample readings, retaining all their forms and all paired samples.
    groups, inv = np.unique(sounds, return_inverse=True)
    k = len(groups)
    rng = np.random.default_rng(91331)
    ix = rng.integers(k, size=(repeat, k))
    size = np.bincount(inv)
    samples = np.bincount(inv, weights=scores)[ix].sum(1) / size[ix].sum(1)
    return dict(
        delta=avg(scores),
        lo=round(float(np.quantile(samples, 0.025)), 7),
        hi=round(float(np.quantile(samples, 0.975)), 7),
        unit="sound",
        units=k,
    )


def compare(scores, forms, variants):
    pairs = [
        ("retag", "plain"),
        ("prefer", "retag"),
        ("regroup", "retag"),
        ("full", "regroup"),
        ("full", "without"),
        ("full", "token"),
        ("full", "token_old"),
        ("full", "token_mean"),
        ("average", "regroup"),
        ("full", "plain"),
        ("regroup", "pure_chart"),
        ("full", "pure_chart"),
        ("token", "plain"),
        ("regroup", "prefer"),
        ("regroup", "plain"),
    ]
    comparisons = {}
    for a, b in pairs:
        if a not in scores or b not in scores:
            continue
        rows = {}
        for k in ("form", "known", "transcription", "diversity", "nearest"):
            if k not in scores[a]["scores"]:
                continue

            def pick(tag):
                values = scores[tag]
                return np.array(values["scores"][k])[np.searchsorted(values["classes"], variants)]

            rows[k] = interval(pick(a) - pick(b), forms.sound[variants])
        comparisons[a + "-" + b] = rows
    return comparisons


def report(root, split, out, methods, device, complete, neighbors, reuse):
    start = monotonic()
    f = Forms(root)
    dest = out or folder(root, split)
    meta, panel = load(root, f, split, dest, methods)
    spec = next(iter(meta.values()))
    each = spec["each"]
    v = next(iter(panel.values()))["variant"]
    n = len(v) // each
    variants = np.array(f.catalog["evaluation"][split]["common"])
    eligible = np.isin(variants, v)
    variants = variants[eligible]
    # A shortened pilot may end in the middle of one group.
    counts = np.bincount(f.sound[variants])
    variants = variants[counts[f.sound[variants]] >= 2]
    if not len(variants):
        raise ValueError("too few forms in this pilot")
    r = Judges(root, device, f)
    d, info = open_set(root, split)
    target = d["y"][:, 0]
    rng = np.random.default_rng(304902)
    real = np.concatenate(
        [rng.choice(np.flatnonzero(target == a), 12, replace=False) for a in variants]
    )
    assert np.array_equal(target[real], np.repeat(variants, 12))
    results = dict(
        split=split,
        readers=r.stamp,
        eligible=variants.tolist(),
        sounds=len(np.unique(f.sound[variants])),
        source=d["key"],
        each=each,
        methods=meta,
        neighbors=neighbors,
        limit=spec["limit"],
        metrics={},
    )
    if neighbors:
        train, _ = open_set(root, "train")
        assert not set(d["b"]) & set(train["b"])
    if complete:
        all_rx = r.decisions(
            d["x"], target, dest / "complete-read.npz", dict(input=d["key"]), reuse
        )
        results["all_real"] = real_report(target, variants, d["b"], all_rx, f)
        print(
            "all real",
            results["all_real"]["n"],
            results["all_real"]["form"]["balanced"],
            round(monotonic() - start, 1),
            flush=True,
        )
    inputs = {"real": (d["x"][real], target[real], 12)}
    for name, value in panel.items():
        inputs[name] = (value["ink"], v, each)
    if "regroup" in panel:
        m = panel["regroup"]["global_mode"]
        assert np.array_equal(f.fine[m], v)
        inputs["pure_chart"] = (expand(f.avg[m]), v, each)
    for name, (x, y, k) in inputs.items():
        stamp = dict(
            split=split,
            n=n,
            reader=r.stamp,
            each=k,
            source=d["key"],
            request=meta[name]["sha"]
            if name in meta
            else meta["regroup"]["sha"]
            if name == "pure_chart"
            else d["key"],
        )
        rx = r.decisions(x, y, dest / (name + "-read.npz"), stamp, reuse)
        top = None
        if neighbors:
            file = dest / (name + "-nearest.npz")
            record = json.dumps(stamp | dict(train=train["key"]), sort_keys=True)
            if reuse and file.exists():
                with np.load(file) as z:
                    if z["stamp"].item() == record:
                        top = z["top"]
            if top is None:
                top, winners = proximity(train, x, y, np.unique(y))
                np.savez_compressed(file, y=y, top=top, winners=winners, stamp=record)
        stats = analyze(f, x, y, variants, rx, k, top)
        results["metrics"][name] = stats
        print(
            name,
            stats["primary"],
            stats["pairs"].get("overall"),
            round(monotonic() - start, 1),
            flush=True,
        )
    results["comparisons"] = compare(results["metrics"], f, variants)
    np.savez_compressed(
        dest / "sample.npz", idx=real, records=d["ids"][real], variants=target[real]
    )
    (dest / "summary.json").write_text(json.dumps(results, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument("--split", choices=["val", "test"], default="val")
    p.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    p.add_argument("--methods", nargs="+", choices=list(METHODS))
    p.add_argument("--neighbors", action="store_true")
    p.add_argument("--complete", action="store_true")
    p.add_argument("--reuse", action="store_true")
    report(**vars(p.parse_args()))
