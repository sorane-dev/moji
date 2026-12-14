"""Audit precomputed decisions by glyph. Compare blind triage and oracle bounds."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.ndimage import maximum_filter
from scipy.stats import rankdata

from cubic import build_otf
from fontout import credits
from identity import Retrieval
from metrics import interval
from pieces_data import STYLES
from print_data import Face, ORDER, indices
from proof_advice import Advisor
from proof_data import load
from proof_errors import ISSUES
from proof_model import apply, choose, fit, propose, metrics, GROUPS, score
from sources import ROOT, FACES, fonts
from type_proposals import stored, folder

SELECTED = ["narrow", "pressure", "matched", "risk", "gap", "balanced", "cautious", "fit"]


def delta(a, b):
    paired = (np.asarray(a).astype(float) - np.asarray(b)).reshape(2, -1).mean(0)
    return dict(mean=float(paired.mean()), ci=interval(paired))


def roc_bootstrap(label, values, other=None):
    n = len(label) // 2
    assert n * 2 == len(label)
    r = np.random.default_rng(82801).integers(n, size=(2000, n))
    ids = np.concatenate([r, r + n], axis=1)
    y = label[ids]

    def auc(a):
        ranks = rankdata(a[ids], axis=1)
        positive = y.sum(1)
        return ((ranks * y).sum(1) / positive - (positive + 1.0) * 0.5) / (y.shape[1] - positive)

    v = auc(values)
    if other is not None:
        v -= auc(other)
    return np.quantile(v, [0.025, 0.975]).round(6).tolist()


def burden(risk, label):
    p = np.argsort(-risk, kind="stable")
    report = {}
    for fraction in [0.1, 0.25, 0.5, 0.75, 0.90]:
        n = round(fraction * len(p))
        seen = label[p[:n]]
        later = label[p[n:]]
        report[round(fraction * 100)] = dict(
            n=n,
            found=int(seen.sum()),
            precision=float(seen.mean()),
            recall=float(seen.sum() / max(1.0, label.sum())),
            later=float(later.mean()),
            left=int(later.sum()),
        )
    return report


def localize(heat, ref):
    pos = ref.sum((1, 2)) > 0
    n = int(pos.sum())
    rect = maximum_filter(ref, size=(1, 3, 3))
    score = heat.copy()
    y, x = np.mgrid[:8, :8]
    b0, b1 = np.zeros(len(heat), bool), np.zeros(len(heat), bool)
    index = np.arange(len(score))
    result = {}
    for j in range(1, 4):
        ry, rx = np.unravel_index(score.reshape(len(score), -1).argmax(1), (8, 8))
        b0 |= ref[index, ry, rx] > 0
        b1 |= rect[index, ry, rx] > 0
        score[(y - ry[:, None, None]) ** 2 + (x - rx[:, None, None]) ** 2 <= 2] = -1.0
        result[j] = dict(exact=float(b0.sum() / max(1, n)), near=float(b1.sum() / max(1, n)))
    result.update(n=n, chance=float(ref[pos].mean()), chance_near=float(rect[pos].mean()))
    return result


def audits(d, ids, o, base):
    labels = d["error"][ids]
    p = o["prob"][ids]
    m = metrics(d, o, ids)
    m["inspection"] = burden(p, labels)
    m["issues"] = {name: int(n) for name, n in zip(ISSUES, d["tags"][ids].sum(0), strict=True)}
    m["by_style"] = {
        name: {
            k: float(s[ids][d["style"] == i].mean())
            for k, s in [
                ("iou", d["iou"]),
                ("error", d["error"]),
                ("ink_pp", d["ink_pp"]),
                ("risk", o["prob"]),
            ]
        }
        for i, name in enumerate(STYLES)
    }
    m["reliability"] = []
    for lo in np.arange(0, 1, 0.2):
        use = (p >= lo) & (p < lo + 0.2)
        if use.any():
            m["reliability"].append(
                dict(
                    lower=round(float(lo), 2),
                    mean=float(p[use].mean()),
                    observed=float(labels[use].mean()),
                    n=int(use.sum()),
                )
            )
    m["delta"] = {
        name: delta(d[name][ids], d[name][base]) for name in ["iou", "error", "count", "ink_pp"]
    }
    changed = d["error"][ids] != d["error"][base]
    m.update(fixed=int((changed & ~labels).sum()), introduced=int((changed & labels).sum()))
    m["localization"] = {
        k: localize(x, d["bad_cells"][ids])
        for k, x in [
            ("estimated", o["heat"][ids]),
            ("ink", d["tiles"][ids, :, :, d["bands"].tolist().index("ink")]),
            ("variation", d["tiles"][ids, :, :, d["bands"].tolist().index("dispersion")]),
            ("field", d["tiles"][ids, :, :, :2].sum(-1)),
        ]
    }
    return m


def materialize(root, d, plans, split, stats):
    read = Retrieval(root)
    readers = {key: [] for key in SELECTED}
    for style_index, style in enumerate(STYLES):
        mask = np.flatnonzero(d["style"] == style_index)
        offset = 0
        glyphs = {key: {} for key in SELECTED}
        ink = {key: [] for key in SELECTED}
        path = folder(root, split, style)
        destination = path / "fonts"
        destination.mkdir(exist_ok=True)
        credit = credits([fonts(root)[FACES["content"][style_index]]], destination)
        for rows, entries in stored(path):
            for (c, q), row in zip(rows, entries, strict=True):
                ix = mask[offset]
                assert c == d["char"][ix] and q == d["ids"][ix]
                for key in SELECTED:
                    local = plans[key][ix] - d["begin"][ix]
                    item = row["candidates"][local]
                    glyphs[key][ord(c)] = sum(item["paths"], [])
                    ink[key].append(item["ink"])
                offset += 1
        assert offset == len(mask)
        for key in SELECTED:
            target = destination / f"InkLabCheck-{style}-{key}.otf"
            target.write_bytes(
                build_otf(glyphs[key], "Ink Lab Check " + style.title() + " " + key.title(), credit)
            )
            face = Face(target)
            printed = np.stack([face.draw(c) for c in d["char"][mask]])
            np.testing.assert_array_equal(printed, np.stack(ink[key]))
            known = np.array([c in ORDER for c in d["char"][mask]])
            if not known.all():
                raise ValueError("照合対象外の文字があります")
            result = read.ranks(printed, "".join(d["char"][mask]))
            readers[key].append(result)
    stored_metrics = {}
    for key, groups in readers.items():
        z = {k: np.concatenate([r[k] for r in groups]) for k in groups[0]}
        z["correct"] = z["label"] == indices("".join(d["char"]))
        z["both"] = z["correct"] & ~d["error"][plans[key]]
        stats[key].update(identify=float(z["correct"].mean()), both=float(z["both"].mean()))
        stored_metrics.update({key + "_" + k: v for k, v in z.items()})
    for key in readers:
        for k in ["correct", "both"]:
            stats[key]["delta"][k] = delta(
                stored_metrics[key + "_" + k], stored_metrics["narrow_" + k]
            )
    return stored_metrics


def evaluate(root, split):
    d = load(root, split)
    path = root / ("check-" + split)
    model = Advisor(root)
    assert (
        model.record["names"] == d["names"].tolist()
        and model.record["bands"] == d["bands"].tolist()
    )
    iso = load(root, "val")
    assert set(iso["char"]).isdisjoint(d["char"])
    assert set(iso["ids"]).isdisjoint(d["ids"])
    p = apply(d["x"], d["counts"], model.weights, d["tiles"])
    plans, prices = propose(p, d["counts"])
    base = plans["narrow"]
    assert np.all(d["mode"][base] == "narrow")
    methods = {}
    for key in SELECTED:
        s = audits(d, plans[key], p, base)
        methods[key] = s
        print(
            split,
            key,
            *[
                f"{k}={s[k]:.5f}"
                for k in ["gap", "iou", "count", "black", "auc", "later", "change"]
            ],
            flush=True,
        )
    tests = []
    # For each family of measurements use exactly the same development
    # labels, weights and hyperparameters as in the combined fit.
    for tag, groups in [
        ("support", GROUPS[:2]),
        ("field", GROUPS[:3]),
        ("lines", GROUPS[:4]),
        ("loops", GROUPS[:5]),
        ("count_only", ["loops"]),
        ("events_only", ["events"]),
        ("all", GROUPS),
    ]:
        model0 = fit(iso, np.ones(len(iso["char"]), bool), groups)
        z = apply(d["x"], d["counts"], model0)["prob"][base]
        y = d["error"][base]
        test = dict(
            method=tag,
            auc=score(y, z),
            ci=roc_bootstrap(y, z),
            full_minus_this=roc_bootstrap(y, p["prob"][base], z),
            brier=float(((y - z) ** 2).mean()),
            queue=burden(z, y),
        )
        tests.append(test)
        print(tag, test["auc"], test["ci"], test["full_minus_this"], flush=True)
    oracle = choose(d["error"].astype(float), d["begin"])
    recognition = materialize(root, d, plans, split, methods)
    ocr = recognition["narrow_margin"]
    y = d["error"][base]
    with_same = dict(
        auc=score(y, -ocr),
        ci=roc_bootstrap(y, -ocr),
        queue=burden(-ocr, y),
        increment=roc_bootstrap(y, p["prob"][base], -ocr),
    )
    record = dict(
        split=split,
        n=len(base) // 2,
        trials=len(d["error"]),
        model=model.version,
        reference="narrow",
        strategy="cautious",
        methods=methods,
        detectors=tests,
        margin=with_same,
        oracle_gap=float(d["error"][oracle].mean()),
    )
    (path / "summary.json").write_text(json.dumps(record, indent=1, allow_nan=False) + "\n")
    np.savez_compressed(path / "decisions.npz", **plans, **recognition, price=prices, **p)
    print(
        "Recognition",
        with_same["auc"],
        methods["narrow"]["identify"],
        methods["cautious"]["identify"],
        flush=True,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--split", nargs="+", default=["test", "gallery"], choices=["test", "gallery"])
    a = p.parse_args()
    for name in a.split:
        evaluate(a.root, name)
