"""NumPy inference of kana properties and a distribution over shape sources.

Performance questions here are about the design plan, not the plotted outline.
The same reference observations feed the covariance baseline and all networks.
"""

from argparse import ArgumentParser
from pathlib import Path
from time import monotonic

import numpy as np
from scipy.special import softmax, expit
from safetensors.numpy import load_file

from panel_context import PLATES, DOMAIN, make_example, signature, read_json, write
from kana_atlas import load, probability
from kana_data import PANEL, SEQUENCE, QUERY, index, positions, read, properties
from kana_rules import groups
from metrics import topology, interval
from score_rules import measures
from sources import ROOT, hash_of


NETWORKS = ("attend", "shared", "pure")
METHODS = ("base", *NETWORKS)


def silu(x):
    return x * expit(x)


class Network:
    def __init__(self, folder, sha):
        cfg = read_json(folder / "config.json")
        assert cfg["source"] == sha
        self.setup = cfg["model"]
        self.data = load_file(folder / "model.safetensors")
        self.stamp = hash_of(folder / "model.safetensors")

    def linear(self, name, x):
        return x @ self.data[name + ".weight"].T + self.data.get(name + ".bias", 0.0)

    def predict(self, delta, dist, ref, target, bank, prior):
        # A single job. Data order is D,R,F rather than R,D,F.
        x = delta.clip(-4.0, 4.0)
        d = dist.clip(0.0, 5.0)
        p = np.concatenate([x, np.abs(x) - 0.7, d - 1], axis=-1)
        radiance = silu(self.linear("obs", p) + self.linear("input", ref)[None])
        code = self.linear("refine", radiance)
        w = self.setup["width"]
        k = self.setup["key"]
        value = code[:, :, :w]
        keys = code[:, :, w:]
        if self.setup["shared"]:
            target = np.zeros_like(target)
        query = self.linear("ask", target)
        q = np.matmul(query, keys.transpose(0, 2, 1)) * (k**-0.5)
        vote = target[:, :3] @ ref[:, :3].T
        attn = softmax((q + self.data["same"] * vote[None]).clip(-5, 5), axis=-1)
        middle = attn @ np.concatenate([value, d], axis=-1)
        mixed = middle.transpose(1, 0, 2)
        h = silu(self.linear("mix", mixed) + self.linear("bias", target)[:, None])
        effect = self.linear("notify", h)
        strength = self.data["strength"]
        global_cost = (d * strength).sum(-1).mean(1)
        local = (mixed[..., w:] * strength).sum(-1)
        gain = 4.0 * np.tanh(0.25 * effect[..., 0])
        a = softmax(np.log(prior) + gain - 0.42 * global_cost[None] - 0.58 * local, axis=1)
        change = 2.8 * np.tanh(effect[..., 1:] / 2.8)
        if self.setup["pure"]:
            change *= 0.0
        z = np.einsum("qd,qdf->qf", a, bank + change)
        attention = np.einsum("qd,dqr->qr", a, attn)
        return z, a, attention


class Plans:
    def __init__(self, root, keys=NETWORKS, paths=None):
        self.atlas = atlas = load(root)
        self.style = atlas.design
        self.rules = atlas.rules
        self.source = hash_of(root / DOMAIN / "faces.json")
        meta = read_json(root / DOMAIN / "faces.json")
        assert meta["metric"] == hash_of(root / "kana-atlas/style.json")
        self.net = {
            k: Network((paths or {}).get(k, root / ("panel-" + k)), self.source) for k in keys
        }
        self.letters = signature(self.rules)
        self.bank = self.rules.whiten(self.style.data["properties"], index(SEQUENCE)).astype("f")
        self.prior = np.array(self.style.cfg["prior"], dtype="f")

    def ask(self, refs, images, chars=QUERY):
        if set(refs) & set(chars) or len(set(refs)) != len(refs) or not refs:
            raise ValueError("use disjoint and nonempty references")
        g = index(chars)
        s = index(refs)
        observed, d = make_example(self.style, refs, images)
        prior = self.prior
        logit = -(d.mean(1) @ self.style.data["strength"])
        baseline = softmax(np.log(prior) + logit)
        goal, _ = self.rules.estimate(properties(images), refs, chars)
        result = dict(
            base=(
                goal,
                np.tile(baseline, (len(chars), 1)),
                np.full((len(chars), len(refs)), 1.0 / len(refs)),
            )
        )
        for key, net in self.net.items():
            z, weight, attention = net.predict(
                observed[None] - self.bank[:, s],
                d,
                self.letters[s],
                self.letters[g],
                self.bank[:, g].transpose(1, 0, 2),
                prior,
            )
            goal = self.rules.mean[g] + self.rules.scale[g] * z
            result[key] = (goal, weight, attention)
        return result

    def row(self, c, pred, variant="gentle", choice=None):
        goal, w = pred[:2]
        logits = np.log(np.maximum(w, 1.0e-30)) - np.log(self.prior)
        return self.atlas.write(c, goal, logits, variant=variant, choice=choice)


def collect(root, split, out, strategies=NETWORKS):
    start = monotonic()
    model = Plans(root, strategies)
    ids = positions(split)
    samples = read(root)
    faces = PANEL[split]
    cfg = dict(
        split=split,
        faces=faces,
        methods=["base", *strategies],
        refs=PLATES,
        model={k: m.stamp for k, m in model.net.items()},
        sequence=QUERY,
        source=model.source,
    )
    for face in faces:
        assert face not in PANEL["train"]
    assert all(not set(chars) & set(QUERY) for chars in PLATES.values())
    out.mkdir(exist_ok=True, parents=True)
    for key, letters in PLATES.items():
        data = {}
        for f in ids:
            results = model.ask(letters, samples[f, index(letters)])
            for tag, (goal, weight, attention) in results.items():
                assert goal.shape == (len(QUERY), 26) and np.isfinite(goal).all()
                assert np.allclose(weight.sum(1), 1) and np.allclose(attention.sum(1), 1)
                data.setdefault(tag, []).append(goal)
                data.setdefault(tag + "_mixture", []).append(weight)
                data.setdefault(tag + "_evidence", []).append(attention)
        file = out / (key + ".npz")
        np.savez_compressed(file, **{k: np.stack(v) for k, v in data.items()})
        cfg.setdefault("files", {})[key] = hash_of(file)
        print(split, key, len(ids), round(monotonic() - start, 2), flush=True)
    write(out / "plan.json", cfg)


def averages(items, faces):
    g = groups(faces)
    return {k: np.stack([np.mean(x[ids]) for ids in g]) for k, x in items.items()}


def stats(a, b=None):
    return {
        k: dict(mean=float(x.mean()), ci=interval(x))
        for k, v in a.items()
        for x in [np.asarray(v) if b is None else np.asarray(v) - np.asarray(b[k])]
    }


def check(root, split, out):
    cfg = read_json(out / "plan.json")
    assert cfg["split"] == split and cfg["sequence"] == QUERY and cfg["faces"] == PANEL[split]
    assert cfg["source"] == hash_of(root / DOMAIN / "faces.json")
    book = load(root)
    g = index(QUERY)
    samples = read(root)
    target = np.stack([samples[i, g] for i in positions(split)])
    y = properties(target)
    states = np.array([[topology(im >= 128) for im in face] for face in target])
    summary = {}
    series = {}
    for letter, refs in PLATES.items():
        assert refs == cfg["refs"][letter]
        plan = out / (letter + ".npz")
        assert hash_of(plan) == cfg["files"][letter]
        by = summary[letter] = dict(reports={}, changes={})
        with np.load(plan) as z:
            for key in cfg["methods"]:
                pred = z[key]
                w = z[key + "_mixture"]
                measures0 = measures(pred, y, book.rules.scale[g])
                guess, found = [], []
                for j, c in enumerate(QUERY):
                    rows = book.cfg["letters"][c]
                    probs = np.stack([probability(rows, mix) for mix in w[:, j]])
                    signatures = np.stack([v["topology"] for v in rows])
                    labels = signatures[probs.argmax(1)]
                    guess.append((labels == states[:, j]).all(-1))
                    found.append(
                        (((signatures[None] == states[:, j, None]).all(-1)) * probs).sum(1)
                    )
                measures0.update(form=np.mean(guess, 0), probability=np.mean(found, 0))
                a = averages(measures0, PANEL[split])
                series[letter + "_" + key] = a
                by["reports"][key] = stats(a)
                by["changes"][key] = stats(a, series[letter + "_base"])
                print(
                    split,
                    letter,
                    key,
                    *(
                        round(a[k].mean(), 5)
                        for k in ("mae", "ink_pp", "center_em", "form", "probability")
                    ),
                    flush=True,
                )
    contrasts = {
        key: stats(series["kana_" + key], series["kanji_" + key]) for key in cfg["methods"]
    }
    write(
        out / "property.json",
        dict(
            source=hash_of(out / "plan.json"),
            groups=len(groups(PANEL[split])),
            panels=summary,
            kana_minus_kanji=contrasts,
        ),
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--split", choices=["val", "test", "extra", "final"], nargs="+", default=["val"])
    p.add_argument("--models", nargs="+", choices=NETWORKS, default=NETWORKS)
    p.add_argument("--plan", action="store_true")
    p.add_argument("--check", action="store_true")
    a = p.parse_args()
    if not (a.plan or a.check):
        p.error("supply --plan or --check")
    for split in a.split:
        out = a.root / ("panel-" + split)
        if a.plan:
            collect(a.root, split, out, a.models)
        if a.check:
            check(a.root, split, out)
