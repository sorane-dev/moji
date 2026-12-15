"""Measure growth prediction by target letter on unambiguous sections."""

from argparse import ArgumentParser
from pathlib import Path
import json
import numpy as np
import torch

from cut_design import SETS
from cut_style import examples
from report_sections import measurements
from sources import ROOT, hash_of
from stroke_archive import directory
from stroke_law import Scale, trained
from stroke_tasks import features, NUM, REF

DRAWS = 3000
SEED = 663828
TAGS = ("body", "constant", "linear", "blind", "learn")


def models(root):
    return {
        "constant": Scale(kind="constant"),
        "linear": Scale(kind="linear"),
        "blind": trained(root / "stroke-blind"),
        "learn": trained(root / "stroke-model"),
    }


def by_letter(index):
    return (1.0 / np.bincount(index)[index]).astype(np.float32)


class Coefficients:
    def __init__(self, rule, axis, methods, source):
        self.style = rule
        self.axis = axis
        self.methods = methods
        self.fits = {}
        use = (source["index"] < NUM) & (source["axis"] == axis) & (source["match"] > 0.0)
        seen = {k: v[use] for k, v in source.items()}
        if not len(seen["match"]):
            raise ValueError("missing usable sections")
        self.n = int(np.unique(seen["index"]).size)
        xs = torch.from_numpy(features(seen, axis))[None]
        wt = torch.from_numpy(by_letter(seen["index"].astype(int)))[None, :, None]
        y = torch.from_numpy(np.column_stack([seen["change"], seen["slide"]]))[None]
        with torch.inference_mode():
            for key, net in methods.items():
                self.fits[key] = net.calibrate(xs, y, wt)

    @torch.inference_mode()
    def predict(self, data):
        s = self.style
        a = self.axis
        width = data["width"]
        if not len(width):
            return {k: np.zeros((0, 2), np.float32) for k in ("body", *self.methods)}
        baseline = 2.0 * s[a] + width * s[4 + a] / 64.0
        x = features(data, a)
        results = dict(body=np.column_stack([baseline, np.zeros_like(width)]))
        for name, net in self.methods.items():
            results[name] = np.concatenate(
                [
                    net.infer(torch.from_numpy(q)[None], self.fits[name])[0].numpy()
                    for q in np.array_split(x, 1 + len(x) // 8192)
                ]
            )
        return results


def results(values):
    mask = np.isfinite(values[:, 0, 0])
    x = values[mask]
    if len(x) == 0:
        return dict(n=0)
    if not np.isfinite(x).all():
        raise ValueError("unpaired results")
    idx = np.random.default_rng(SEED).multinomial(len(x), np.ones(len(x)) / len(x), DRAWS)
    overall = {}
    for j, k in enumerate(TAGS):
        value = x[:, j]
        diff = x[:, -1] - value
        boot = idx @ diff / len(x)
        overall[k] = dict(
            mae=value.mean(0).tolist(),
            delta=diff.mean(0).tolist(),
            interval=np.quantile(boot, [0.025, 0.975], axis=0).T.tolist(),
        )
    return dict(n=len(x), methods=overall)


def score(v, ok, forecast, n):
    indices = v["index"].astype(int)
    target = np.column_stack([v["change"], v["slide"]])
    all_values = np.full((n, len(TAGS), 2), np.nan, float)
    errors = np.stack([abs(forecast[k] - target) for k in TAGS], axis=1)
    sample = indices[ok]
    totals = np.zeros_like(all_values)
    np.add.at(totals, sample, errors[ok])
    num = np.bincount(sample, minlength=n)
    valid = num > 0
    all_values[valid] = totals[valid] / num[valid, None, None]
    return all_values


def evaluate(root, size, split):
    torch.set_num_threads(1)
    nets = models(root)
    digests = {k: hash_of(root / k / "model.safetensors") for k in ("stroke-model", "stroke-blind")}
    summary = dict(size=size, split=split, draws=DRAWS, random=SEED, networks=digests, results={})
    all_groups = [[], []]
    for group in SETS[split]:
        for goal, ref in examples(root, group).items():
            path = directory(root, size) / (goal + ".npz")
            chars, data = measurements(path)
            assert chars[:NUM] == REF and not set(chars[NUM:]) & set(REF)
            record = summary["results"][goal] = dict(dataset=hash_of(path))
            for j, k in enumerate(("vertical", "horizontal")):
                take = (data["index"] >= NUM) & (data["axis"] == j)
                rule = Coefficients(ref["kanji"], j, nets, data)
                # Predict on *every* query section, selecting reliable
                # correspondences only after predictions have been formed.
                v = {a: b[take] for a, b in data.items()}
                supplied = {
                    a: v[a]
                    for a in (
                        "left",
                        "right",
                        "line",
                        "width",
                        "opening",
                        "runs",
                        "span",
                        "ink",
                        "outer",
                        "seam",
                    )
                }
                forecasts = rule.predict(supplied)
                ok = v["match"] > 0
                block = record[k] = dict(n=int(ok.sum()), tried=len(ok), refs=rule.n)
                for name, mask in [
                    ("all", True),
                    ("inner", v["outer"] == 0),
                    ("edge", v["outer"] > 0),
                    ("seam", v["seam"] > 0),
                ]:
                    x = score(v, ok & mask, forecasts, len(chars))
                    block[name] = results(x)
                    if name == "all":
                        if split == "test":
                            all_groups[j].append(x[NUM:])
                        print(
                            goal,
                            k,
                            *[round(block[name]["methods"][m]["mae"][0], 4) for m in TAGS],
                            flush=True,
                        )
    if split == "test":
        for j, k in enumerate(("vertical", "horizontal")):
            z = np.stack(all_groups[j])
            # Preserve all comparisons, the three typefaces and both
            # drift and growth for each letter. Require full coverage here.
            summary[k] = results(z.mean(0))
    file = directory(root, size) / ("learned-" + split + ".json")
    file.write_text(json.dumps(summary, indent=1, allow_nan=False) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--size", type=int, default=256)
    p.add_argument("--split", choices=["val", "test"], default="test")
    evaluate(**vars(p.parse_args()))
