"""What can be estimated from one impression, and which areas need review?"""

import argparse
import json
from pathlib import Path
import cv2
import numpy as np
from PIL import Image

from impressions import transform
from metrics import topology
from recognize import make_reader
from repeated_ink import clean, load, repeats
from sorts import Fount
from sorts_data import ROOT, data
from sorts_score import per_type, evaluate
from sources import hash_of


def gaussian(x, sigma):
    return np.stack([cv2.GaussianBlur(m, (7, 7), sigma) for m in x])


def sigma_fit(root):
    errors = {}
    pairs = [repeats(root, n, "val")[:2] for n in (2, 3)]
    for sigma in [0.20, 0.35, 0.45, 0.55, 0.65, 0.75, 0.85, 0.95, 1.1, 1.3, 1.5]:
        errors[sigma] = float(
            np.mean([np.square(gaussian(x, sigma).astype("float32") - y).mean() for x, y in pairs])
        )
    return min(errors, key=errors.get), errors


def rank_base(ink):
    # Another unsupervised risk map uses local variance.
    out = []
    for x in ink.astype("float32") / 255:

        def smooth(a):
            return cv2.GaussianBlur(a, (5, 5), 1.0)

        out.append(np.maximum(0.0, smooth(x * x) - smooth(x) ** 2) ** 0.5)
    return np.stack(out)


def top_error(mask, error, score):
    # Share of in-band absolute error covered in the top 10% of in-band pixels.
    out = []
    for m, e, s in zip(mask, error, score, strict=True):
        v = e[m]
        order = np.argsort(-s[m])
        out.append(v[order[: max(1, len(v) // 10)]].sum() / max(v.sum(), 1.0e-8))
    return np.asarray(out)


def metrics(x, avg, first):
    d = (x.astype("float32") - avg) / 255.0
    a = x >= 106
    b = avg >= 106
    return dict(
        rmse=np.square(d).mean((1, 2)) ** 0.5,
        mae=abs(d).mean((1, 2)),
        ink=x.mean((1, 2)) / 255,
        area_pp=abs(d.mean((1, 2))) * 100,
        iou=(a & b).sum((1, 2)) / np.maximum((a | b).sum((1, 2)), 1),
        mismatch=np.array([topology(r) != topology(t) for r, t in zip(a, b)]),
        donor_rmse=np.square((x.astype("float32") - first) / 255.0).mean((1, 2)) ** 0.5,
    )


def registered(x, z, column):
    return np.stack(
        [transform(x[j], t) for j, t in zip(z["donors"][:, column], z["warp"][:, column])]
    )


def calibrate(d, e, band):
    starts = np.asarray([0, 0.01, 0.03, 0.05, 0.075, 0.10, 0.125, 0.15, 0.20, 0.25, 0.35, 2])
    bins = np.digitize(d[band], starts)

    def weight(x):
        return np.bincount(bins, weights=x, minlength=len(starts))

    count = weight(None)
    expected = weight(d[band])
    observed = weight(e[band])
    return dict(
        edges=starts.tolist(),
        count=count.tolist(),
        expected=(expected / np.maximum(count, 1.0)).tolist(),
        observed=(observed / np.maximum(count, 1.0)).tolist(),
        mae=float(np.abs(expected - observed).sum() / count.sum()),
    )


def assess(a):
    root = a.root
    folder = root / "recurring-test"
    folder.mkdir(exist_ok=True)
    model = load(root)
    sigma, grid = sigma_fit(root)
    report = dict(
        sigma=sigma,
        validation_mse=grid,
        model=hash_of(root / "recurring/model.safetensors"),
        checkpoint=json.loads((root / "recurring/best.json").read_text()),
    )
    book = Fount(root / "sorts")
    reader, _ = make_reader(root / "flex-reader", "cpu")
    all_stats = {}
    keys = []
    for n in (2, 3):
        obs, mean, y, ids, h = repeats(root, n, "test")
        orig = data(root, n, "test", True)[0]
        with np.load(root / f"repeats/test-{n}.npz") as z:
            d1 = registered(orig, z, 0)
            d2 = registered(orig, z, 1)
            keep = z["index"]
            assert (z["support_id"][:, :2] >= 0).all()
        estimate, risk = clean(model, obs)
        candidates = dict(
            capture=obs,
            gaussian=gaussian(obs, sigma),
            median=np.stack([cv2.medianBlur(u, 3) for u in obs]),
            recurring=estimate,
            consensus=mean,
        )
        words = [book.decode(q)[0] for q in y]
        keys += words
        cache = dict(
            ink=estimate, risk=risk.astype("float16"), donor1=d1, donor2=d2, id=ids, index=keep
        )
        for name, field in candidates.items():
            m, _ = evaluate(field, y, book, reader, y)
            s = metrics(field, mean, d1)
            s.update(full=m["ok"].all(1), read=m["read"].all(1), bridge=m["line"][:, :, 0].mean(1))
            if name == "recurring":
                band = np.stack(
                    [cv2.dilate((x > 36).astype("uint8"), np.ones((5, 5), "uint8")) for x in obs]
                ).astype(bool)
                diff = abs(estimate.astype("float32") - mean) / 255.0
                s.update(
                    risk=top_error(band, diff, risk), variance=top_error(band, diff, rank_base(obs))
                )
                report[f"calibration{n}"] = calibrate(risk, diff, band)
            for k, v in s.items():
                all_stats.setdefault(name, {}).setdefault(k, []).extend(v)
            cache.update({name + "_" + k: v for k, v in s.items()})
        np.savez_compressed(folder / f"{n}-audit.npz", **cache)
        # Deterministic illustration. Full gallery is searchable independently.
        ids = np.linspace(0, len(y) - 1, 12).astype(int)
        panel = np.vstack(
            [
                np.hstack(z[ids])
                for z in [
                    obs,
                    d1,
                    d2,
                    mean,
                    candidates["gaussian"],
                    estimate,
                    (risk * 750).clip(0, 255).astype("uint8"),
                ]
            ]
        )
        Image.fromarray(255 - panel).save(folder / f"{n}-sample.png")
    for name, stats in all_stats.items():
        report[name] = {k: per_type(keys, v) for k, v in stats.items()}
        print(name, *(f"{k}={v['mean']:.5f}" for k, v in report[name].items()), flush=True)

    def result(k):
        return np.asarray(all_stats["recurring"][k], float)

    report["delta_gaussian"] = {
        k: per_type(keys, result(k) - np.asarray(v, float))
        for k, v in all_stats["gaussian"].items()
    }
    report["risk_delta"] = per_type(keys, result("risk") - result("variance"))
    (folder / "summary.json").write_text(json.dumps(report, indent=1) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    assess(p.parse_args())
