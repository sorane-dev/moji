"""Re-render every example, then measure local and whole-face responses."""

from argparse import ArgumentParser
import json
import numpy as np
import torch
from safetensors.torch import load_file
from .teacher import CHARS, HOME, TEXT
from .learn import pools, Model, load
from sources import hash_of

NAMES = ("uniform", "global", "stroke")


def relative(z):
    # axis -2: R, L, M, ... (first slot always Regular).
    den = np.full(z.shape[-1], 0.09)
    den[0] = 0
    return 100 * (z[..., 1:, :] - z[..., :1, :]) / (z[..., :1, :] + den)


def compare(target, actual, index, names=NAMES):
    y = target[index]
    z = actual[index]
    err = np.abs(z - y[:, None])
    area = err[..., 0]
    whole = area.mean(2)
    report = {"n": len(y), "target": y[:, :, 0].mean(0).tolist()}
    for k, name in enumerate(names):
        value = area[:, k]
        delta = whole[:, 1] - whole[:, k]
        report[name] = dict(
            factor=z[:, k, :, 0].mean(0).tolist(),
            mean=float(value.mean()),
            byWeight=value.mean(0).tolist(),
            p95=float(np.quantile(value, 0.95)),
            grid3=float(err[:, k, :, 1:10].mean()),
            grid6=float(err[:, k, :, 10:].mean()),
            better=int((delta > 1e-8).sum()),
            worse=int((delta < -1e-8).sum()),
            outOfOrder=int(((z[:, k, 0, 0] >= 0) | (z[:, k, 1, 0] <= 0)).sum()),
        )
    return report


def run(extra=None):
    model = json.loads((HOME / "model.json").read_text())
    mean = np.array(model["mean"], np.float32)
    scale = np.array(model["scale"], np.float32)
    net = Model()
    net.load_state_dict(load_file(HOME / "stroke.safetensors"))
    net.eval()
    read = json.loads
    chars = []
    count = []
    teacher = []
    samples = []
    worst = 0
    evidence = {}
    feed = iter(load())
    with torch.no_grad(), (HOME / "native.jsonl").open() as f:
        for c, line in zip(TEXT, f, strict=True):
            item = read(line)
            assert item["ch"] == c
            if "cell" not in item:
                continue
            key, x, _, _, y = next(feed)
            assert key == c
            q = net.predict(torch.from_numpy((x - mean) / scale)).numpy()
            worst = max(worst, float(np.abs(q - item["controls"]).max()))
            teacher.append(y[[1, 0, 2]])
            samples.append(item["cell"])
            chars.append(c)
            count.append(item["n"])
            if item["svg"]:
                evidence[c] = dict(strokes=item["n"], svg=item["svg"], shifts=item["controls"])
    assert next(feed, None) is None
    assert worst < 0.00001, worst
    area = np.asarray(samples)
    names = list(NAMES)
    if extra is not None:
        extra_rows = [read(line) for line in extra.open()]
        filtered = [row for row in extra_rows if "cell" in row]
        assert chars == [row["ch"] for row in filtered]
        for row in filtered:
            if row["ch"] in evidence:
                v = evidence[row["ch"]]
                v["svg"].extend(row["svg"])
                v["guard"] = row["guard"]
        area = np.concatenate([area, np.array([row["cell"] for row in filtered])], axis=1)
        names.append("balanced" if extra.name == "balanced.jsonl" else "guarded")
    y = relative(np.array(teacher) @ pools())
    z = relative(area @ pools()).reshape(len(y), len(names), 2, -1)
    report = {
        "controlMaxError": worst,
        "sha": hash_of(HOME / "model.json"),
        "glyphs": len(chars),
        "strokes": int(sum(count)),
        "missing": list(sorted(set(TEXT) - set(chars))),
        "example": {},
        "results": {},
    }
    for name in ["train", "val", "test", "extra"]:
        ink = set(CHARS[name])
        inds = np.array([c in ink for c in chars])
        report["results"][name] = compare(y, z, inds, names)
        if name == "test":
            for label, mask in [("simple", np.array(count) <= 7), ("dense", np.array(count) >= 20)]:
                report["results"][label] = compare(y, z, inds & mask, names)
    held = set(CHARS["test"] + CHARS["extra"])
    report["results"]["held"] = compare(y, z, np.array([c in held for c in chars]), names)
    for c, v in evidence.items():
        i = chars.index(c)
        report["example"][c] = dict(
            strokes=v["strokes"],
            regular=area[i, 0].mean(),
            held=c in held,
            target=y[i, :, 0].tolist(),
            **{nm: z[i, j, :, 0].tolist() for j, nm in enumerate(names)},
        )
    print(worst, report["glyphs"], report["missing"])
    for group, x in report["results"].items():
        print(
            group,
            x["n"],
            [
                (k, round(x[k]["mean"], 3), round(x[k]["grid6"], 3), x[k]["outOfOrder"])
                for k in names
            ],
            x[names[-1]]["better"],
            x[names[-1]]["worse"],
        )
    prefix = ("balanced-" if extra.name == "balanced.jsonl" else "guard-") if extra else ""
    (HOME / (prefix + "render.json")).write_text(
        json.dumps(report, indent=1, ensure_ascii=False) + "\n"
    )
    (HOME / (prefix + "examples.json")).write_text(json.dumps(evidence, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--guard", action="store_true")
    p.add_argument("--balanced", action="store_true")
    o = p.parse_args()
    run(HOME / "balanced.jsonl" if o.balanced else HOME / "protected.jsonl" if o.guard else None)
