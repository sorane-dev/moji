"""Estimate the probability that a proposed bridge belongs to a single line.

Select the checkpoint on MJ validation only. Use a separate GJ calibration
group for score thresholds. The conservative budget constrains the chance of
touching an intact glyph, including glyphs with multiple eligible pairs.
"""

import argparse
import subprocess
from pathlib import Path
from time import monotonic

import numpy as np
from comparison import read
from fault_net import threshold
from join_data import DATA, SETS, dataset
from metrics import save_json
from peer_data import load as peer_rows
from prepare import digest
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score
from terminal_gpu import EXE

EPOCHS = (1, 2, 4, 6, 8, 10, 12)
BUDGETS = (0.001, 0.005, 0.01, 0.025, 0.05)
RATE = 0.005
BATCH = 128
SEED = 775869


def fields(data):
    x = []
    proxies = []
    for j in (0, 4):
        line, region, other, target = [
            data[:, j + i].astype(np.float32) / 255 for i in range(4)
        ]
        stroke = (line - other).clip(0, 1)
        cost = np.abs(other - target) - np.abs(line - target)
        proxies.append(
            (cost * region).sum((1, 2)) / np.maximum(0.1, (region * stroke).sum((1, 2)))
        )
        for v in (line, other, target, stroke, target - other, cost):
            grid = v.reshape(len(v), 6, 8, 6, 8).mean((2, 4)).reshape(len(v), 36)
            x.append(grid)
        for w in (
            stroke,
            region,
            region * stroke,
            (region * stroke) ** 2,
            region * (1 - other),
        ):
            total = w.sum((1, 2))
            x.append(total[:, None])
            for v in (other, stroke, target, target - other, cost):
                x.append(((w * v).sum((1, 2)) / np.maximum(total, 0.01))[:, None])
    return np.column_stack(x), np.mean(proxies, 0)


def observations(raw):
    return tuple(
        np.concatenate(z)
        for z in zip(
            *(fields(raw[i : i + 128]) for i in range(0, len(raw), 128)), strict=True
        )
    )


def metadata(rows):
    return (
        np.asarray([r["master"] for r in rows]),
        np.asarray([r["axis"] for r in rows]),
        np.asarray([r["valid"] for r in rows]),
        np.asarray([r["kind"] for r in rows]),
    )


def learn(root):
    raw, rows, _ = dataset(root, "train")
    x, _ = observations(raw)
    _, axis, ok, kind = metadata(rows)
    trees = []
    for i in (0, 1):
        model = HistGradientBoostingClassifier(
            max_iter=175,
            max_leaf_nodes=17,
            learning_rate=0.065,
            early_stopping=False,
            random_state=SEED + i,
            l2_regularization=1.0,
        )
        ids = ok & (axis == i)
        trees.append(model.fit(x[ids], kind[ids] != "natural"))
    return trees


def apply(trees, raw, rows):
    x, proxy = observations(raw)
    axis = metadata(rows)[1]
    z = np.zeros(len(rows))
    for i, model in enumerate(trees):
        ids = axis == i
        if ids.any():
            z[ids] = model.decision_function(x[ids])
    return proxy, z


def analyze(scores, rows, keep=None, calibration=None):
    ids, _axis, ok, kind = metadata(rows)
    if keep is not None:
        ok &= keep[ids]
    controls = ok & (kind == "natural")
    winners = np.full(int(ids.max()) + 1, -np.inf)
    np.maximum.at(winners, ids[controls], scores[controls])
    maximum = winners[np.isfinite(winners)]
    result = {"controls": int(controls.sum()), "ids": len(maximum), "points": {}}
    if np.any(ok & ~controls):
        result["auc"] = float(roc_auc_score(~controls[ok], scores[ok]))
    for p in BUDGETS:
        limit = (
            threshold(maximum, p)
            if calibration is None
            else calibration["points"][str(p)]["threshold"]
        )
        changes = ok & (scores > limit)
        row = {
            "threshold": limit,
            "natural": int((changes & controls).sum()),
            "touched": int(np.sum(maximum > limit)),
        }
        for typ in ("cut", "shift"):
            positive = ok & (kind == typ)
            row[typ] = {
                "n": int(positive.sum()),
                "found": int((changes & positive).sum()),
                "unambiguous": int(
                    (changes & positive & (scores > winners[ids])).sum()
                ),
            }
        result["points"][str(p)] = row
    return result


def grade(result):
    return sum(
        v[k]["unambiguous"] / v[k]["n"]
        for v in result["points"].values()
        for k in ("cut", "shift")
    ) / (2 * len(BUDGETS))


def spec(root):
    return {
        "splits": {p: digest(root / f"joins/{p}/data.json") for p in SETS},
        "budget": list(BUDGETS),
        "rate": RATE,
        "seed": SEED,
    }


def report(root, name, scores, info):
    def evaluate(part, **kwargs):
        _, rows, _ = dataset(root, part)
        return analyze(scores[part], rows, **kwargs)

    val = evaluate("validation")
    controls = peer_rows(root)
    cal = np.asarray([x["partition"] == "cal" for x in controls])
    peer = evaluate("peer", keep=cal)
    hold = evaluate("peer", keep=~cal, calibration=peer)
    out = {
        "validation": val,
        "calibration": peer,
        "heldout": hold,
        "unadjusted": evaluate("peer", keep=~cal, calibration=val),
        "gj": evaluate("gj", calibration=peer),
    }
    for group in ("test", "confirm", "reserve512"):
        out[group] = evaluate(group, calibration=val)
    for group in ("validation", "test", "confirm", "reserve512", "heldout", "gj"):
        z = out[group]
        q = z["points"][str(RATE)]
        print(
            name,
            group,
            round(z.get("auc", 0), 4),
            q["touched"],
            z["ids"],
            [(q[k]["found"], q[k]["n"]) for k in ("cut", "shift")],
            flush=True,
        )
    p = root / f"joins/{name}.npz"
    np.savez_compressed(p, **scores)
    save_json(
        p.with_suffix(".json"),
        {
            "method": name,
            "source": info,
            "config": spec(root),
            "scores": digest(p),
            "results": out,
            "grade": grade(val),
        },
    )


def classical(root):
    start = monotonic()
    models = learn(root)
    print("trained", round(monotonic() - start, 1), flush=True)
    scores = {"proxy": {}, "trees": {}}
    for part in SETS[1:]:
        raw, rows, _ = dataset(root, part)
        scores["proxy"][part], scores["trees"][part] = apply(models, raw, rows)
    for tag, data in scores.items():
        report(root, tag, data, {})


def results(root, name):
    p = root / f"joins/{name}.npz"
    desc = read(p.with_suffix(".json"))
    if (
        desc["scores"] != digest(p)
        or desc["config"] != spec(root)
        or desc["method"] != name
    ):
        raise ValueError("changed continuity classifier")
    with np.load(p, allow_pickle=False) as a:
        return {k: a[k] for k in a.files}, desc


def options():
    return [
        "--device",
        "wgpu",
        "--batch",
        str(BATCH),
        "--seed",
        str(SEED),
        "--view",
        "paired",
    ]


def train(root):
    folder = root / "joins"
    data = folder / "train"
    out = folder / "cnn"
    if out.exists():
        raise FileExistsError(out)
    dataset(root, "train")
    subprocess.run(
        [
            EXE,
            "--input",
            data / DATA,
            "--labels",
            data / "indices.tsv",
            "--out",
            out,
            "--epochs",
            str(EPOCHS[-1]),
            *options(),
        ],
        check=True,
    )
    history = read(out / "training.json")
    if len(history) != EPOCHS[-1] or any(
        row["epoch"] != j
        or row["seed"] != SEED
        or row["device"] != "wgpu"
        or not np.isfinite(row["loss"])
        for j, row in enumerate(history, 1)
    ):
        raise ValueError("wrong training run")
    save_json(
        out / "source.json",
        {
            "tool": digest(EXE),
            "train": digest(data / "data.json"),
            "history": digest(out / "training.json"),
            "weights": {str(k): digest(out / f"epoch-{k:03}.bpk") for k in EPOCHS},
        },
    )


def infer(root, part, epoch, *, cases=None):
    folder = root / "joins/cnn"
    info = read(folder / "source.json")
    path = folder / f"epoch-{epoch:03}.bpk"
    if (
        info["tool"] != digest(EXE)
        or info["weights"][str(epoch)] != digest(path)
        or info["train"] != digest(root / "joins/train/data.json")
    ):
        raise ValueError("unrecognized network")
    rows = dataset(root, part)[1] if cases is None else cases
    out = folder / f"{part}-{epoch}.f32"
    subprocess.run(
        [
            EXE,
            "--input",
            root / "joins" / part / DATA,
            "--initial",
            path,
            "--out",
            out,
            *options(),
        ],
        check=True,
    )
    values = np.fromfile(out, "<f4").reshape(-1, 2)
    if values.shape != (len(rows), 2) or not np.isfinite(values).all():
        raise ValueError("bad joint scores")
    return values[np.arange(len(rows)), metadata(rows)[1]]


def test(root):
    _, rows, _ = dataset(root, "validation")
    scores = {epoch: infer(root, "validation", epoch) for epoch in EPOCHS}
    quality = {k: grade(analyze(value, rows)) for k, value in scores.items()}
    epoch = max(quality, key=quality.get)
    info = {
        "epoch": epoch,
        "quality": quality,
        "training": digest(root / "joins/cnn/source.json"),
    }
    data = {"validation": scores[epoch], **{k: infer(root, k, epoch) for k in SETS[2:]}}
    report(root, "paired", data, info)
    trees, _ = results(root, "trees")
    scale = {
        name: float(np.std(values["validation"]))
        for name, values in (("trees", trees), ("paired", data))
    }
    combo = {k: trees[k] / scale["trees"] + data[k] / scale["paired"] for k in data}
    report(
        root,
        "mean",
        combo,
        {**info, "scale": scale, "trees": digest(root / "joins/trees.json")},
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("task", choices=("train", "test", "classical"))
    args = p.parse_args()
    {"train": train, "test": test, "classical": classical}[args.task](args.root)
