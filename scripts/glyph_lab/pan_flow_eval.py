"""Validation-only search over a KAGE outline motion field.

The fast, inverse-grid raster pass is only a parameter search. Compare the
actual installed-size glyph programs separately with pan_flow_font.py.
"""

import argparse
import subprocess
from pathlib import Path

import cv2
import numpy as np
from pan_plan import digest, read, store
from pan_refine import data
from pan_refine_eval import gallery, guard, metrics, reduced, stats
from pan_warp import GRID, labels, raster

BIN = Path("target/release/examples/glyph_warp")


def predict(out, part, epoch, name="warp", source=None):
    model = out / name
    checkpoint = model / f"epoch-{epoch:03}.bpk"
    job = read(model / "training.json")[epoch - 1]
    master = out / "train"
    if (
        Path(job["input"]).resolve() != (master / "src.raw").resolve()
        or Path(job["labels"]).resolve() != (master / "flow.f32").resolve()
        or job["epoch"] != epoch
        or job["initial"]
        or job["grid"] != GRID
        or job["device"] != "wgpu"
    ):
        raise ValueError("foreign model")
    label = read(master / "flow.json")
    if (
        label["input"] != digest(master / "pairs.json")
        or label["sha"] != digest(master / "flow.f32")
        or read(master / "pairs.json")["src"] != digest(master / "src.raw")
    ):
        raise ValueError("training data mismatch")
    prefix = out / part
    tile = source or prefix / "src.raw"
    path = prefix / f"{name}-{epoch:03}.f32"
    cfg = dict(model=digest(checkpoint), binary=digest(BIN), image=digest(tile))
    info = path.with_suffix(".json")
    if not info.exists():
        tmp = path.with_suffix(".new")
        tmp.unlink(missing_ok=True)
        subprocess.run([BIN, "--input", tile, "--initial", checkpoint, "--out", tmp], check=True)
        tmp.replace(path)
        store(info, dict(config=cfg, sha=digest(path)))
    meta = read(info)
    if meta["config"] != cfg or meta["sha"] != digest(path):
        raise ValueError("cached deformation is stale")
    field = np.fromfile(path, "<f4").reshape(-1, 3, GRID, GRID)
    if len(field) * 128**2 != tile.stat().st_size or not np.isfinite(field).all():
        raise ValueError("missing fields")
    return field


def paint(x, f, options):
    return np.stack([raster(ink, field, **options) for ink, field in zip(x, f, strict=True)])


def estimate(x, t, field):
    small = reduced(t)
    choices = []
    for s in (0.45, 0.72, 1.0, 1.28):
        for w in (0.0, 0.8, 1.65):
            for blur in (2.4, 5.0):
                params = dict(scale=s, width=w, sigma=blur)
                outputs = paint(x, field, params)
                score = metrics(t, small, outputs)
                # The final judgement is on outline-based renders.
                choices.append(dict(params=params, **score))
    return max(choices, key=lambda r: r["score"])


def validation(out, epochs, name):
    records, x, t = data(out / "validation")
    sm = reduced(t)
    print("unchanged", metrics(t, sm, x), flush=True)
    for epoch in epochs:
        field = predict(out, "validation", epoch, name)
        opts = estimate(x[:144], t[:144], field[:144])
        new = paint(x, field, opts["params"])
        screened, reasons = guard(x, new)
        report = dict(
            epoch=epoch,
            model=name,
            options=opts,
            decisions=reasons,
            all=stats(x, new, t, sm),
            safe=stats(x, screened, t, sm),
            checkpoint=digest(out / name / f"epoch-{epoch:03}.bpk"),
        )
        store(out / "validation" / f"probe-{name}-{epoch:03}.json", report)
        print(epoch, opts["params"], report["all"], report["safe"], flush=True)
        gallery(
            out / "validation" / f"probe-{name}-{epoch:03}.png",
            records,
            {"KAGE": x, "raster preview": new, "screened": screened, "Noto": t},
        )


def oracle(out):
    # An upper bound exercise only. These masks are training rows, not
    # results or candidates, and no test images are passed to labels().
    rows, x, y = data(out / "train")
    x = x[:192]
    y = y[:192]
    f = np.stack([labels(a, b)[:3] for a, b in zip(x, y, strict=True)])
    best = estimate(x, y, f)
    z = paint(x, f, best["params"])
    print(metrics(y, reduced(y), x), best, flush=True)
    gallery(out / "train/registration.png", rows, {"KAGE": x, "registration": z, "target": y})
    store(out / "train/registration.json", best)


if __name__ == "__main__":
    cv2.setNumThreads(1)
    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path)
    p.add_argument("epochs", nargs="*", type=int)
    p.add_argument("--name", default="warp")
    a = p.parse_args()
    if a.epochs:
        validation(a.out, a.epochs, a.name)
    else:
        oracle(a.out)
