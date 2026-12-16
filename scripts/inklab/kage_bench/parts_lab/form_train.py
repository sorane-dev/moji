"""Choose the reader's final lexical ranking using training glyphs alone.

The two networks have already been fitted. Use the 3,395 eligible two-part
roots among the same training characters. Choose one source font per root,
never consult the evaluation source Shippori. Count each part in each role,
not the full pair. Subtract the observed training usage in candidate features.
"""

import json
from argparse import ArgumentParser
from collections import defaultdict
from math import log1p
from pathlib import Path

import numpy as np
from scipy.optimize import minimize
from sources import CHARS, hash_of

from . import HOME
from .compositor import printed
from .library import symbol


def learning():
    rows = np.load(HOME / "layout.npz")["entry"]
    return rows[
        (rows[:, 6] == 0)
        & (rows[:, 7] == 1)
        & np.isin(rows[:, 1], [ord(c) for c in CHARS["train"]])
    ]


def prepare(dst):
    src = learning()
    codes = src[:, 1]
    rng = np.random.default_rng(4527)
    ids = rng.permutation(len(codes)) % 3
    ink = np.zeros((len(codes), 128, 128), np.uint8)
    sources = ("noto", "biz", "sans")
    for i, name in enumerate(sources):
        ink[ids == i] = printed(codes[ids == i], name)
    dst.mkdir(exist_ok=True, parents=True)
    np.savetxt(dst / "omit", codes, fmt="%d")
    ink.tofile(dst / "ink.bin")
    manifest = {
        "count": len(codes),
        "masks": hash_of(dst / "ink.bin"),
        "codes": hash_of(dst / "omit"),
        "training": [hash_of(HOME / "teachers" / (key + ".npz")) for key in sources],
    }
    (dst / "inputs.json").write_text(json.dumps(manifest, indent=1) + "\n")
    print(manifest, flush=True)


def reference():
    idx = [
        json.loads(s) for s in (HOME / "source/index.jsonl").read_text().splitlines()
    ]
    for i, cp, axis, rev, *_ in learning():
        label, _, (_, children) = idx[i]
        if label != "u" + format(cp, "x"):
            raise ValueError("wrong training root")
        yield (
            int(cp),
            int(axis),
            [x.split("@")[0] for x in (children[::-1] if rev else children)],
        )


def by_label(parts, slot, gold=None, lexicon=frozenset()):
    # This is the specification for the two small heads used in lookup.rs.
    groups = defaultdict(list)
    for part in parts:
        groups[part["scalar"]].append(part)
    for base, values in groups.items():
        total = values[0]["total"] - int(gold in lexicon and ord(symbol(gold)) == base)
        features = []
        labels = []
        for v in values:
            name = v["placement"]["name"]
            role = v["role"] - int(name == gold)
            assert 0 <= role <= total
            x, y, r, b = v["placement"]["rect"]
            errorX = (abs(x) + abs(r - 200)) / 200
            errorY = (abs(y) + abs(b - 200)) / 200
            preset = name.partition("-")[2]
            expected = preset.split("-")[0] == ("01", "02", "03", "04")[slot]
            standard = preset in ("j", "jn")
            usual = (role + 0.3) / (total + 1.2)
            features.append(
                [
                    v["neural"],
                    v["shape"],
                    v["score"],
                    errorX,
                    errorY,
                    max(0, (r - x) / 200 - 1) + max(0, (b - y) / 200 - 1),
                    log1p(role),
                    usual,
                    float(role > 0),
                    float(expected),
                    float(standard),
                    float(preset == ""),
                    float("var-" in preset),
                    float(preset in ("07", "08") and slot == 3),
                    float(preset == "jn"),
                ]
            )
            labels.append(name)
        f = np.array(features)
        high = f.max(0)
        rank = [
            high[0],
            high[1],
            high[2],
            f[:, 3].min(),
            f[:, 4].min(),
            log1p(total),
            float(total > 0),
            high[6],
            high[7],
            high[9],
            high[10],
            log1p(len(f)),
        ]
        yield base, rank, labels, f


def fit(examples):
    # Conditional log likelihood. One list per query, not a sum over all
    # negatives. Center within each list so larger shelves cannot dominate.
    sizes = np.array([len(x) for x, y in examples])
    starts = np.r_[0, np.cumsum(sizes)[:-1]]
    y = np.array([y for x, y in examples]) + starts
    raw = np.concatenate([x for x, y in examples])
    centered = raw - raw[y].repeat(sizes, 0)
    dev = np.maximum(centered.std(0), 0.025)
    x = centered / dev

    def objective(w):
        logits = x @ w
        top = np.maximum.reduceat(logits, starts)
        a = np.exp(logits - top.repeat(sizes))
        sums = np.add.reduceat(a, starts)
        loss = (np.log(sums) + top).sum()
        prob = a / sums.repeat(sizes)
        return loss + 0.5 * (w @ w), x.T @ prob + w

    r = minimize(
        objective,
        np.zeros(x.shape[1]),
        method="L-BFGS-B",
        jac=True,
        options={"ftol": 1e-11, "maxiter": 400},
    )
    if not r.success:
        raise RuntimeError(r.message)
    print("decisions", len(y), len(x), float(r.fun) / len(y))
    return (r.x / dev).round(7).tolist()


def train(dst):
    folder = dst / "learn"
    src = json.loads((folder / "inputs.json").read_bytes())
    if src["codes"] != hash_of(folder / "omit") or src["masks"] != hash_of(
        folder / "ink.bin"
    ):
        raise ValueError("different training source")
    lexicon = set((dst / "part-list.txt").read_text().splitlines())
    by_code = []
    by_name = []
    with (folder / "short.jsonl").open() as stream:
        for (cp, axis, truth), data in zip(
            reference(), map(json.loads, stream), strict=True
        ):
            if data["omit"] != cp:
                raise ValueError("different input")
            if data.get("axis") != axis:
                continue
            for j, (label, entries) in enumerate(
                zip(truth, data["parts"], strict=True)
            ):
                ids = []
                classes = []
                scalar = ord(symbol(label))
                for c, row, names, p in by_label(entries, axis * 2 + j, label, lexicon):
                    ids.append(c)
                    classes.append(row)
                    if label in names and len(names) > 1:
                        by_name.append((p, names.index(label)))
                if scalar in ids and len(ids) > 1:
                    by_code.append((np.array(classes), ids.index(scalar)))
    model = {
        "classes": fit(by_code),
        "roles": fit(by_name),
        "train": src,
        "library": hash_of(dst / "parts.gz"),
    }
    (dst / "order.json").write_text(json.dumps(model, indent=1) + "\n")
    print(model)


def evaluate(dst):
    from .transfer import names

    params = json.loads((dst / "order.json").read_bytes())
    correct = []
    slots = []
    val, meta = names("val")
    with (dst / "val" / "short.jsonl").open() as stream:
        for c, (orientation, *tags), data in zip(
            val, meta, map(json.loads, stream), strict=True
        ):
            if data["omit"] != c:
                raise ValueError("incorrect validation input")
            axis = int(orientation == "tb")
            if data.get("axis") != axis:
                correct.append([0] * 5)
                continue
            row = []
            for j, (tag, parts) in enumerate(zip(tags, data["parts"], strict=True)):
                groups = list(by_label(parts, axis * 2 + j))
                pred = sorted(groups, key=lambda g: -np.dot(params["classes"], g[1]))
                variant = []
                for _, _, labels, f in pred:
                    variant.append(
                        [
                            labels[i]
                            for i in np.argsort(-(f @ params["roles"]), kind="stable")
                        ]
                    )
                top = variant[0][0]
                row.append(
                    [
                        symbol(top) == symbol(tag),
                        top == tag,
                        top == tag.split("@")[0],
                        any(symbol(item[0]) == symbol(tag) for item in variant[:3]),
                        any(tag in items[:2] for items in variant[:3]),
                    ]
                )
            slots.extend(row)
            correct.append(np.all(row, 0))
    print("tuning split", len(correct), np.sum(correct, 0), np.sum(slots, 0))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("command", choices=["prepare", "train", "evaluate"])
    p.add_argument("out", type=Path)
    a = p.parse_args()
    if a.command == "prepare":
        prepare(a.out / "learn")
    elif a.command == "train":
        train(a.out)
    else:
        evaluate(a.out)
