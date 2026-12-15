"""Do kanji contour fragments identify a different cut of the same series?"""

from argparse import ArgumentParser
from pathlib import Path
from time import monotonic

import cv2
import numpy as np
from scipy.special import softmax, expit
from safetensors.numpy import load_file

from kana_data import PANEL, read, SEQUENCE, QUERY, positions, index
from panel_context import write, read_json, PLATES
from sources import ROOT, hash_of
from touch_data import gather, DOMAIN, COUNT


def norm(x):
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1.0e-8)


class Model:
    def __init__(self, root, kind):
        d = root / ("touch-" + kind)
        self.cfg = read_json(d / "config.json")
        assert self.cfg["source"] == hash_of(root / DOMAIN / "training.json")
        assert self.cfg["group"] == kind
        if kind == "zoom":
            assert self.cfg["zoom"] == hash_of(root / DOMAIN / "zoom.json")
        self.sha = hash_of(d / "model.safetensors")
        self.net = load_file(d / "model.safetensors")

    def linear(self, t, v):
        return v @ self.net[t + ".weight"].T + self.net.get(t + ".bias", 0.0)

    def forward(self, dots):
        h = self.linear("local", dots.astype(np.float32) * (2.0 / 255.0) - 1.0)
        f = self.linear("feature", h * expit(h))
        y = f * expit(f)
        focus = softmax(np.swapaxes(self.linear("focus", y), -1, -2).clip(-6.0, 6.0), axis=-1)
        mean = y.mean(-2)
        spread = np.sqrt(np.maximum(1.0e-5, (y * y).mean(-2) - mean * mean))
        pooled = (focus @ y).reshape(*mean.shape[:-1], -1)
        v = self.linear("mix", np.concatenate((mean, spread, pooled), -1))
        return norm(self.linear("emit", v * expit(v))), focus

    def predict(self, images, batch=96):
        x = images.reshape(-1, 128, 128)
        z = []
        for start in range(0, len(x), batch):
            u = np.stack([gather(a) for a in x[start : start + batch]])
            z.append(self.forward(u)[0])
        return np.concatenate(z, axis=0).reshape(*images.shape[:-2], -1)

    def logits(self, z):
        return z @ norm(self.net["centers"]).T * 16.0


def within_group(value, group, include):
    return float(
        np.mean([value[include & (group == label)].mean() for label in np.unique(group[include])])
    )


def retrieval(samples, letters, group, include):
    # The same reference letters form a prototype for every candidate.
    ref = norm(samples[:, index(letters)].mean(1))
    q = samples[:, index(QUERY)]
    sim = q @ ref.T
    same = np.arange(len(samples))
    top = sim.argmax(-1)
    match = group[top] == group[:, None]
    own = top == same[:, None]
    whole = sim.mean(1).argmax(-1)
    a = dict(
        series=within_group(match, group, include),
        cut=within_group(own, group, include),
        set_series=within_group(group[whole] == group, group, include),
        set_cut=within_group(whole == same, group, include),
    )
    sim[same, :, same] = -2.0
    b = group[sim.argmax(-1)] == group[:, None]
    c = group[sim.mean(1).argmax(-1)] == group
    a.update(other=within_group(b, group, include), set_other=within_group(c, group, include))
    return a


def parity(root, kind, net, arrays):
    from touch_net import load
    import torch

    v = np.stack([gather(x) for x in arrays])
    assert v.shape == (len(arrays), COUNT, 128)
    model = load(root / ("touch-" + kind))[0]
    with torch.inference_mode():
        z, a = model(torch.as_tensor(v).float() / 255.0)
        b = model.logits(z).numpy()
    y, t = net.forward(v)
    other, _ = net.forward(v[:, ::-1])
    report = dict(
        vector=float(np.max(np.abs(y - z.numpy()))),
        probability=float(np.max(np.abs(a.numpy() - t))),
        logits=float(np.max(abs(b - net.logits(y)))),
        reverse=float(np.max(np.abs(other - y))),
    )
    assert max(report.values()) < 0.00012, report
    return report


def run(root, kind):
    cv2.setNumThreads(1)
    clock = monotonic()
    net = Model(root, kind)
    raw = read(root)
    folder = root / ("touch-" + kind)
    records = read_json(root / DOMAIN / "training.json")
    assert not set(records["batches"]["train"]["text"]) & set(SEQUENCE)
    assert not set(records["batches"]["val"]["text"]) & set(SEQUENCE)
    report = dict(
        net=net.sha,
        source=hash_of(root / "kana/ink.npy"),
        parity=parity(root, kind, net, raw[positions("val")[0]]),
    )
    vectors = net.predict(raw)
    np.save(folder / "features.npy", vectors, allow_pickle=False)
    report["features"] = hash_of(folder / "features.npy")
    q = vectors[positions("train")]
    group = np.array(records["group"])
    mask = np.bincount(group)[group] > 1
    report.update(cuts=int(mask.sum()), series=int(len(set(group[mask]))))
    report["training_series"] = {k: retrieval(q, r, group, mask) for k, r in PLATES.items()}
    report["other"] = {}
    for split in ["test", "final", "val"]:
        sel = positions(split)
        cohort = vectors[sel]
        # In other series an exact and a cross-weight result are different.
        from touch_data import dictionary

        _, s = dictionary(PANEL[split])
        s = np.asarray(s)
        table = report["other"][split] = {}
        for key, letters in PLATES.items():
            z = retrieval(cohort, letters, s, np.ones(len(s), bool))
            del z["other"], z["set_other"]
            table[key] = z
    report["labels"] = SEQUENCE
    write(folder / "switch.json", report)
    print(
        kind,
        report["parity"],
        report["cuts"],
        report["series"],
        round(monotonic() - clock, 1),
        flush=True,
    )
    for k in PLATES:
        print(
            k,
            "train",
            np.round(list(report["training_series"][k].values()), 4),
            "test",
            np.round(list(report["other"]["test"][k].values()), 4),
            flush=True,
        )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument(
        "--groups", choices=["series", "cut", "zoom"], nargs="+", default=["series", "cut"]
    )
    a = p.parse_args()
    for k in a.groups:
        run(a.root, k)
