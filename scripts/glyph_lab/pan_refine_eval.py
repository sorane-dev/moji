"""Validate single-input KAGE refinements against held-out Noto Serif forms.

Compare untouched renders on the same coordinate grid. Registered targets
are used in training only. Selection uses validation, not test glyphs.
"""

import argparse
from collections import Counter
from pathlib import Path

import cv2
import numpy as np
from detail_eval import infer, model
from pan_plan import digest, read, store
from pan_refine import data
from pan_transform import structure
from PIL import Image, ImageDraw


def overlaps(x, y):
    if x.shape != y.shape or len(x.shape) != 3:
        raise ValueError("not a pair of identically shaped batches")
    keep = np.minimum(x, y).sum((1, 2), dtype=np.uint32)
    union = np.maximum(x, y).sum((1, 2), dtype=np.uint32)
    if np.any(union == 0):
        raise ValueError("unexpected blank")
    return keep / union


def reduced(xs):
    return np.stack([cv2.resize(x, (24, 24), interpolation=cv2.INTER_AREA) for x in xs])


def metrics(ref, small, y):
    a = overlaps(ref, y)
    b = overlaps(ref >= 128, y >= 128)
    c = overlaps(small, reduced(y))
    return dict(
        soft128=float(a.mean()),
        hard128=float(b.mean()),
        soft24=float(c.mean()),
        p05=float(np.percentile(a, 5)),
        score=float((a * 0.5 + b * 0.25 + c * 0.25).mean()),
    )


def decode(x, y, mix, gain, cut):
    lut = (np.arange(256, dtype=np.float32) - 128 - cut) * gain + 128
    q = cv2.LUT(y.reshape(-1, y.shape[-1]), np.clip(np.rint(lut), 0, 255).astype(np.uint8)).reshape(y.shape)
    return cv2.addWeighted(x.reshape(-1, x.shape[-1]), 1 - mix, q.reshape(-1, q.shape[-1]), mix, 0).reshape(
        x.shape
    )


def guard(x, y):
    # Never consult the held-out target here. This is deliberately a
    # raster screen only. It is not an outline or full-axis certificate.
    result = x.copy()
    reasons = Counter()
    close = overlaps(x, y)
    ratio = y.sum((1, 2)) / x.sum((1, 2))
    for i, (src, dst) in enumerate(zip(x, y, strict=True)):
        if close[i] < 0.78:
            reason = "different"
        elif not 0.86 <= ratio[i] <= 1.15:
            reason = "coverage"
        else:
            reason = structure(src, dst)
        if not reason:
            result[i] = dst
        reasons[reason or "applied"] += 1
    return result, dict(reasons)


def stats(x, y, target, small):
    gain = overlaps(y, target) - overlaps(x, target)
    changes = Counter(structure(a, b) or "unchanged" for a, b in zip(x, y, strict=True))
    return metrics(target, small, y) | dict(
        structure=changes,
        better=int((gain > 1e-6).sum()),
        worse=int((gain < -1e-6).sum()),
        mean_gain=float(gain.mean()),
        median_gain=float(np.median(gain)),
        bottom_gain=float(gain.min()),
    )


def coefficients(x, y, t):
    # Choose a monotone intensity curve once across the validation set.
    a, b, c = x[:384], y[:384], t[:384]
    small = reduced(c)
    best = None
    for gain in (1.0, 1.65, 2.5, 4.0):
        for cut in (-40, -24, -12, 0, 12, 24):
            for mix in (1.0, 0.68, 0.4):
                z = decode(a, b, mix, gain, cut)
                record = metrics(c, small, z)
                if best is None or best["score"] < record["score"]:
                    best = record | dict(params=[mix, gain, cut])
    return best


def predict(out, part, name, epoch, x):
    spec = model(out / name, epoch)
    log = read(out / name / "training.json")[epoch - 1]
    if log["guide"] or log["initial"] or Path(log["input"]).resolve() != (out / "train/src.raw").resolve():
        raise ValueError("unexpected model inputs")
    source = out / "train"
    if Path(log["target"]).resolve() not in (
        (source / "dst.raw").resolve(),
        (source / "registered.raw").resolve(),
    ):
        raise ValueError("unexpected target")
    location = out / part / (name + f"-{epoch:03}.raw")
    info = location.with_suffix(".json")
    cfg = dict(model=spec["sha256"], set=digest(out / part / "pairs.json"))
    if info.exists():
        meta = read(info)
        if cfg != meta["input"] or digest(location) != meta["sha"]:
            raise ValueError("stale output")
        return np.fromfile(location, dtype=np.uint8).reshape(x.shape)
    pred = infer(spec, np.asarray(x))
    pred.tofile(location)
    store(info, dict(input=cfg, sha=digest(location)))
    return pred


def gallery(file, records, shown):
    # Label the probe with its actual codepoint and show the first cases
    # in seeded holdout order. No quality sorting or hand-picked examples.
    n = 7
    count = 2
    width = 136
    height = 136
    block = height * len(shown) + 36
    canvas = Image.new("L", (110 + width * n, block * count + 6), 255)
    draw = ImageDraw.Draw(canvas)
    for i in range(n * count):
        x = 110 + i % n * width
        y = i // n * block
        draw.text((x + 7, y + 6), f"U+{records[i]['cp']:04X}", fill=50)
        for j, (label, arr) in enumerate(shown.items()):
            top = y + j * height + 28
            if i % n == 0:
                draw.text((5, top + 50), label, fill=20)
            canvas.paste(Image.fromarray(255 - arr[i]), (x, top))
    canvas.save(file)


def validate(out, name, epochs):
    rows, x, t = data(out / "validation")
    small = reduced(t)
    results = []
    print("unchanged", metrics(t, small, x), flush=True)
    for epoch in epochs:
        pred = predict(out, "validation", name, epoch, x)
        cal = coefficients(x, pred, t)
        output = decode(x, pred, *cal["params"])
        safe, decisions = guard(x, output)
        item = dict(
            name=name,
            epoch=epoch,
            params=cal["params"],
            checkpoint=digest(out / name / f"epoch-{epoch:03}.bpk"),
            plain=stats(x, output, t, small),
            guarded=stats(x, safe, t, small),
            decisions=decisions,
        )
        results.append(item)
        print(name, epoch, cal["params"], item["plain"], item["guarded"], flush=True)
        gallery(
            out / "validation" / (name + f"-{epoch:03}.png"),
            rows,
            {"KAGE": x, "prediction": output, "screened": safe, "Noto": t},
        )
    best = max(results, key=lambda e: e["guarded"]["score"])
    store(
        out / name / "choice.json",
        dict(results=results, best=best, split=digest(out / "validation/pairs.json")),
    )


def test(out, names):
    choices = []
    for name in names:
        z = read(out / name / "choice.json")
        if digest(out / "validation/pairs.json") != z["split"] or z["best"]["name"] != name:
            raise ValueError("wrong experiment")
        choices.append(z["best"])
    best = max(choices, key=lambda e: e["guarded"]["score"])
    lock = out / "selection.json"
    if lock.exists() and read(lock) != best:
        raise ValueError("a selection was already tested")
    store(lock, best)
    rows, x, t = data(out / "test")
    small = reduced(t)
    pred = predict(out, "test", best["name"], best["epoch"], x)
    arbitrary = decode(x, pred, *best["params"])
    screened, decisions = guard(x, arbitrary)
    report = dict(
        selection=best,
        baseline=metrics(t, small, x),
        unconstrained=stats(x, arbitrary, t, small),
        screened=stats(x, screened, t, small),
        decisions=decisions,
        n=len(x),
        split=digest(out / "test/pairs.json"),
    )
    store(out / "test/metrics.json", report)
    gallery(
        out / "test/comparison.png",
        rows,
        {"KAGE": x, "prediction": arbitrary, "screened": screened, "Noto": t},
    )
    print("test", best["name"], best["epoch"], report["baseline"], report["screened"], flush=True)


if __name__ == "__main__":
    cv2.setNumThreads(1)
    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path)
    jobs = p.add_subparsers(dest="mode", required=True)
    t = jobs.add_parser("validate")
    t.add_argument("name")
    t.add_argument("epochs", type=int, nargs="+")
    v = jobs.add_parser("test")
    v.add_argument("names", nargs="+")
    a = vars(p.parse_args())
    {"validate": validate, "test": test}[a.pop("mode")](**a)
