"""Estimate and verify problem locations on real proposals.

fit() labels validation letters only and freezes the predictors. emit()
needs no real letters. score() is the only consumer of held-out targets.
Each fold holds out both typefaces and both proposals together.
"""

from argparse import ArgumentParser
import json
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from train_witness import average_precision_score
from witness_spots import path, read, targets, POLICY
from sources import hash_of, ROOT

SEEDS = (7310, 11344, 31079)
METHODS = ("shape", "mixed")
EPOCHS = 12
THRESHOLDS = (64, 128)


class Estimator(nn.Module):
    def __init__(self, n):
        super().__init__()
        self.register_buffer("center", torch.zeros(n))
        self.register_buffer("scale", torch.ones(n))
        self.net = nn.Sequential(
            nn.Linear(n, 32),
            nn.SiLU(),
            nn.Dropout(0.08),
            nn.Linear(32, 12),
            nn.SiLU(),
            nn.Linear(12, 1),
        )
        nn.init.constant_(self.net[-1].bias, -3.2)

    def forward(self, x):
        value = ((x - self.center) * self.scale).clamp(-5, 5)
        return self.net(value).squeeze(-1)


def learn(x, y, seed):
    torch.manual_seed(seed)
    z = torch.from_numpy(x)
    t = torch.from_numpy(y.astype("f"))
    model = Estimator(x.shape[-1])
    model.center.copy_(z.mean(0))
    model.scale.copy_(1 / z.std(0).clamp_min(0.02))
    opt = torch.optim.AdamW(model.parameters(), lr=0.008, weight_decay=0.015)
    for j in range(EPOCHS):
        opt.param_groups[0]["lr"] = 0.008 * (1.0 - 0.95 * j / EPOCHS)
        for i in torch.randperm(len(z)).split(2048):
            pred = model(z[i])
            loss = F.binary_cross_entropy_with_logits(pred, t[i])
            opt.zero_grad(set_to_none=True)
            loss.backward()
            opt.step()
    return model.eval()


@torch.inference_mode()
def use(model, x):
    y = torch.cat([model(z).sigmoid() for z in torch.from_numpy(x).split(8192)]).numpy()
    assert np.isfinite(y).all()
    return y


def write(file, items):
    file.write_text(json.dumps(items, ensure_ascii=False, indent=1, allow_nan=False) + "\n")


def batch(src, split):
    result = {}
    facts = {}
    for tag in ("shapes", "alerts"):
        file = path(src, split, tag)
        info = read(file.with_suffix(".json"))
        assert info["definition"] == POLICY and hash_of(file) == info["sha"]
        if facts:
            assert info["letters"] == facts["shapes"]["letters"]
        facts[tag] = info
        with np.load(file) as z:
            result[tag] = z["data"]
            result[tag + "_mean"] = z["votes"]
            if tag == "shapes":
                result["valid"] = z["valid"]
    return facts, result


def features(z, key):
    if key == "shape":
        return z["shapes"]
    if key != "mixed":
        raise ValueError(key)
    return np.concatenate([z["shapes"], z["alerts"]], -1)


def maps(v):
    return np.rint(255 * v.clip(0, 1)).astype("u1")


def report(truth, value):
    # Tied scores are kept together, including zero and full opacity.
    positive = int(truth.sum())
    tested = int(truth.size)
    n = int(truth.shape[0] * truth.shape[1] * truth.shape[2])
    results = {}
    for level in THRESHOLDS:
        active = value >= level
        pix = int(active.sum())
        hits = int(truth[active].sum())
        comparisons = active.reshape(n, -1)
        cases = truth.reshape(n, -1)
        marked = comparisons.any(1)
        relevant = (cases & comparisons).any(1)
        results[str(level)] = dict(
            highlights=pix,
            hits=hits,
            precision=hits / max(1, pix),
            recall=hits / max(1, positive),
            marked_letters=int(marked.sum()),
            letters_with_hit=int(relevant.sum()),
        )
    return dict(
        cells=tested,
        positive=positive,
        proposals=n,
        ap=float(average_precision_score(truth.ravel(), value.astype("f").ravel())),
        brier=float(np.mean((truth - value.astype(float) / 255.0) ** 2)),
        levels=results,
    )


def validate(samples, metrics):
    for tag in ("shapes", "alerts"):
        file = path(samples, "val", "net") if tag == "alerts" else samples / "val.npz"
        assert hash_of(file) == metrics[tag]["source"]


def fit(root, samples, src, dest):
    t = monotonic()
    dest.mkdir(exist_ok=True, parents=True)
    facts, z = batch(src, "val")
    validate(samples, facts)
    words = facts["shapes"]["letters"]
    y = targets(root, samples, "val")
    valid = z["valid"]
    assert not (y & ~valid).any()
    idx = np.random.default_rng(7809).permutation(len(words)) % 4
    raw = {k: report(y, maps(z[k + "_mean"])) for k in ("shapes", "alerts")}
    checks = {}
    for key in METHODS:
        x = features(z, key)
        estimates = np.zeros_like(valid, dtype="f")
        for fold in range(4):
            split = (idx == fold)[None, :, None, None, None, None]
            train = valid & ~split
            query = valid & split
            model = learn(x[train], y[train], SEEDS[0] + fold)
            estimates[query] = use(model, x[query])
        checks[key] = report(y, maps(estimates))
        print(
            "cv",
            key,
            round(checks[key]["ap"], 5),
            checks[key]["levels"]["64"],
            round(monotonic() - t, 1),
            flush=True,
        )
    best = max(checks, key=lambda tag: checks[tag]["ap"])
    sizes = {}
    weights = {}
    for key in METHODS:
        x = features(z, key)[valid]
        for i, seed in enumerate(SEEDS):
            model = learn(x, y[valid], seed)
            sizes[key] = sum(q.numel() for q in model.parameters())
            for k, v in model.state_dict().items():
                weights[f"{key}/{i}/{k}"] = v.numpy()
        print("frozen", key, sizes[key], round(monotonic() - t, 1), flush=True)
    file = dest / "models.npz"
    np.savez(file, **weights)
    write(
        dest / "fit.json",
        dict(
            inputs=facts,
            baseline=raw,
            fit=checks,
            chosen=best,
            parameters=sizes,
            epochs=EPOCHS,
            seeds=SEEDS,
            weights=hash_of(file),
            definition=POLICY,
        ),
    )


def emit(samples, src, dest):
    start = monotonic()
    cfg = read(dest / "fit.json")
    assert cfg["definition"] == POLICY
    facts, z = batch(src, "test")
    assert hash_of(samples / "test.npz") == facts["shapes"]["source"]
    assert hash_of(samples / "test-net.npz") == facts["alerts"]["source"]
    assert not set(cfg["inputs"]["shapes"]["letters"]) & set(facts["shapes"]["letters"])
    valid = z["valid"]
    results = {k: maps(z[k + "_mean"]) for k in ("alerts", "shapes")}
    assert hash_of(dest / "models.npz") == cfg["weights"]
    with np.load(dest / "models.npz") as weights:
        for key in METHODS:
            x = features(z, key)[valid]
            pred = []
            model = Estimator(x.shape[1]).eval()
            for i, seed in enumerate(cfg["seeds"]):
                model.load_state_dict(
                    {k: torch.from_numpy(weights[f"{key}/{i}/{k}"]) for k in model.state_dict()}
                )
                pred.append(use(model, x))
            probs = np.zeros_like(valid, dtype="f")
            probs[valid] = np.mean(pred, axis=0)
            results[key] = maps(probs)
    file = dest / "spots.npz"
    np.savez_compressed(file, **results)
    write(
        dest / "spots.json",
        dict(
            inputs=facts,
            source=hash_of(dest / "fit.json"),
            key=cfg["chosen"],
            letters=facts["shapes"]["letters"],
            sha=hash_of(file),
        ),
    )
    print("exported", cfg["chosen"], round(monotonic() - start, 1), flush=True)


def paired_ap(y, images, reports, draws=2000):
    # Each resampled unit includes the two type designs, both proposals,
    # every grid location and both signs. Work directly with the tied bins.
    n = y.shape[1]
    runs = np.random.default_rng(87544).multinomial(n, np.full(n, 1.0 / n), draws)
    weights = np.vstack([np.ones(n), runs])
    hit = y.swapaxes(0, 1).reshape(n, -1)
    values = {}
    for tag in METHODS:
        z = images[tag].swapaxes(0, 1).reshape(n, -1).astype(np.int64)
        locations = 256 * np.arange(n)[:, None] + z

        def count(ids):
            group = np.bincount(ids.ravel(), minlength=n * 256).reshape(n, 256)
            return weights @ np.ascontiguousarray(group[:, ::-1])

        all_items = count(locations).cumsum(1)
        additions = count(locations[hit])
        correct = additions.cumsum(1)
        ap = (additions * correct / np.maximum(all_items, 1)).sum(1) / np.maximum(correct[:, -1], 1)
        assert abs(ap[0] - reports[tag]["all"]["ap"]) < 1.0e-9
        values[tag] = ap
    diff = values["mixed"] - values["shape"]
    return dict(
        letters=n,
        draws=draws,
        delta=float(diff[0]),
        ci=np.quantile(diff[1:], [0.025, 0.975]).tolist(),
    )


def score(root, samples, dest):
    note = read(dest / "spots.json")
    assert hash_of(dest / "spots.npz") == note["sha"] and note["source"] == hash_of(
        dest / "fit.json"
    )
    assert note["inputs"]["shapes"]["source"] == hash_of(samples / "test.npz")
    y = targets(root, samples, "test")
    styles = ("gothic", "mincho")
    chosen = []
    for s in styles:
        row = read(root / "solo-mix" / s / "manifest.json")
        names = "".join(row["chars"][j] for j in row["inverse"])
        assert names == note["letters"]
        chosen.append([int(row["chosen"][j]) for j in row["inverse"]])
    idx = np.array(chosen)
    select = (np.arange(2)[:, None], np.arange(len(names)), idx)

    def case(p):
        return {tag: report(y[..., j], p[..., j]) for j, tag in enumerate(["missing", "excess"])}

    results = {}
    with np.load(dest / "spots.npz") as z:
        for key in z.files:
            p = z[key]
            assert p.shape == y.shape
            item = results[key] = dict(
                all=report(y, p),
                original=report(y[select][:, :, None], p[select][:, :, None]),
                by_channel=case(p),
            )
            print("test", key, round(item["all"]["ap"], 5), item["all"]["levels"]["64"], flush=True)
        contrast = paired_ap(y, z, results)
    write(
        dest / "summary.json",
        dict(
            file=hash_of(dest / "spots.json"),
            chosen=note["key"],
            reports=results,
            mixed_minus_shape=contrast,
        ),
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--data", type=Path)
    p.add_argument("--fit", action="store_true")
    p.add_argument("--emit", action="store_true")
    p.add_argument("--score", action="store_true")
    p.add_argument("--threads", type=int, default=1)
    a = p.parse_args()
    if not (a.fit or a.emit or a.score):
        p.error("choose --fit, --emit or --score")
    torch.set_num_threads(a.threads)
    folder = a.data or a.root
    samples, src = folder / "witness-input", folder / "witness-spot"
    dest = folder / "witness-mix" / "heat"
    if a.fit:
        fit(a.root, samples, src, dest)
    if a.emit:
        emit(samples, src, dest)
    if a.score:
        score(a.root, samples, dest)
