"""Select on validation only. Freeze the plan before a separate test pass."""

import argparse
import json
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from metrics import evaluate, load, save_json, summary
from outline import roundtrip
from PIL import Image
from prepare import ROOT, digest
from scipy import ndimage as ndi

BIN = ROOT / "target/release/examples/glyph_transfer"


def predict(src, run, epoch, out):
    model = run / f"epoch-{epoch:03}.bpk"
    subprocess.run([BIN, "--input", src, "--initial", model, "--out", out], check=True)
    return np.fromfile(out, np.uint8).reshape(-1, 128, 128)


def shift_average(data, run, epoch, first, view):
    """Average four aligned subpixel phases to reduce periodic decoder errors."""
    src = load(data, view)
    total = first.astype(np.float32)
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory)
        for delta in [(0, 2), (2, 0), (2, 2)]:
            shifted = np.roll(src, delta, axis=(1, 2))
            shifted[:, : delta[0], :] = 0
            shifted[:, :, : delta[1]] = 0
            shifted.tofile(path / "input.raw")
            pred = predict(path / "input.raw", run, epoch, path / "pred.raw")
            aligned = np.roll(pred, (-delta[0], -delta[1]), axis=(1, 2))
            for axis, amount in enumerate(delta, 1):
                if amount:
                    cut = [slice(None)] * 3
                    cut[axis] = slice(-amount, None)
                    aligned[tuple(cut)] = first[tuple(cut)]
            total += aligned
    return (total / 4).round().astype(np.uint8)


def decode(images, sigma, gain):
    v = images.astype(np.float32)
    if sigma:
        v = ndi.gaussian_filter(v, (0, sigma, sigma))
    return np.clip((v - 127.5) * gain + 127.5, 0, 255).round().astype(np.uint8)


def objective(s):
    # A validation ranking heuristic, never a release gate.
    return s["iou"] - (0.1 * s["topology"] + 0.5 * s["lost"]) / s["n"]


def dilate(x, strength):
    broad = ndi.maximum_filter(x, (1, 3, 1))
    return np.rint(x + (broad - x) * strength).astype(np.uint8)


def select(args):
    data = args.data / "validation"
    x = load(data, "src")
    y = load(data, "dst")
    args.out.mkdir(exist_ok=True, parents=True)
    candidates = []

    def record(pred, **options):
        s = summary(evaluate(y, pred))
        candidates.append({"options": options, "metrics": s, "score": objective(s)})

    for strength in (0.0, 0.25, 0.5, 0.75, 1.0):
        record(dilate(x, strength), kind="control", strength=strength)
    for run in args.runs:
        training = json.loads((run / "training.json").read_text())
        epochs = sorted(set([1, len(training)] + list(range(2, len(training) + 1, 2))))
        for epoch in epochs:
            raw = predict(
                data / "src.raw", run, epoch, args.out / f"{run.name}-{epoch}.raw"
            )
            for sigma, gain in [(0.0, 1.0), (0.65, 4.0), (1.0, 6.0), (1.35, 8.0)]:
                record(
                    decode(raw, sigma, gain),
                    kind=run.name,
                    epoch=epoch,
                    sigma=sigma,
                    gain=gain,
                )
        print(
            run.name,
            max(
                (r for r in candidates if r["options"]["kind"] == run.name),
                key=lambda r: r["score"],
            ),
            flush=True,
        )
    # Refine the strongest learned candidate using validation alone.
    if args.phases:
        best = max(
            (r for r in candidates if r["options"]["kind"] != "control"),
            key=lambda r: r["score"],
        )
        opt = best["options"]
        run = next(r for r in args.runs if r.name == opt["kind"])
        epoch = opt["epoch"]
        raw = predict(data / "src.raw", run, epoch, args.out / "phase.raw")
        averaged = shift_average(data, run, epoch, raw, "src")
        for sigma, gain in [
            (0.0, 1.0),
            (0.45, 4.0),
            (0.65, 4.0),
            (1.0, 6.0),
            (1.35, 8.0),
        ]:
            record(
                decode(averaged, sigma, gain),
                kind="phases",
                base=run.name,
                epoch=epoch,
                sigma=sigma,
                gain=gain,
            )
    finalists = []
    for name in (
        ["control"] + [r.name for r in args.runs] + (["phases"] if args.phases else [])
    ):
        choice = max(
            (r for r in candidates if r["options"]["kind"] == name),
            key=lambda r: r["score"],
        )
        opt = choice["options"]
        if name != "control":
            run = next(r for r in args.runs if r.name == opt.get("base", name))
            ckpt = run / f"epoch-{opt['epoch']:03}.bpk"
            opt.update(run=str(run.resolve()), sha256=digest(ckpt))
        pred = apply(opt, data, args.out)
        reconstructed, size, overflow = roundtrip(
            pred, fractional=(data / "ref.raw").exists()
        )
        result = summary(evaluate(y, reconstructed[128]))
        finalists.append(
            {
                "options": opt,
                "otf": result,
                "overflow": len(overflow[128]),
                "bytes": size,
                "score": objective(result),
            }
        )
        print("validation OTF", finalists[-1], flush=True)
    winner = max(finalists, key=lambda r: r["score"])
    save_json(
        args.out / "selection.json",
        {
            "candidates": candidates,
            "finalists": finalists,
            "validation": digest(data / "manifest.json"),
            "winner": winner["options"]["kind"],
        },
    )


def apply(opt, data, out, view="src"):
    if opt["kind"] == "control":
        return dilate(load(data, view), opt["strength"])
    run = Path(opt["run"])
    if digest(run / f"epoch-{opt['epoch']:03}.bpk") != opt["sha256"]:
        raise ValueError("changed checkpoint")
    raw = predict(
        data / f"{view}.raw",
        run,
        opt["epoch"],
        out / f"{data.name}-{view}-{opt['kind']}.raw",
    )
    if opt["kind"] == "phases":
        raw = shift_average(data, run, opt["epoch"], raw, view)
    return decode(raw, opt["sigma"], opt["gain"])


def test(args):
    plan = json.loads((args.out / "selection.json").read_text())
    if digest(args.data / "validation" / "manifest.json") != plan["validation"]:
        raise ValueError("validation split changed")
    data = args.data / "test"
    truth = load(data, "dst")
    x = load(data, "src")
    rows = json.loads((data / "manifest.json").read_text())["rows"]
    result = {
        "winner": plan["winner"],
        "manifest": digest(data / "manifest.json"),
        "unmodified": summary(evaluate(truth, x)),
        "methods": {},
        "rows": rows,
    }
    tiles = [x]
    for finalist in plan["finalists"]:
        opt = finalist["options"]
        name = opt["kind"]
        pred = apply(opt, data, args.out)
        reconstructed, size, overflow = roundtrip(
            pred, fractional=(data / "ref.raw").exists()
        )
        actual = reconstructed[128]
        scores = evaluate(truth, actual)
        for row, score in zip(rows, scores, strict=True):
            row[name] = score
        result["methods"][name] = {
            "otf": summary(scores),
            "raw": summary(evaluate(truth, pred)),
            "overflow": overflow[128],
            "bytes": size,
        }
        print(name, result["methods"][name], flush=True)
        actual.tofile(args.out / f"{name}-otf.raw")
        tiles.append(actual)
    tiles.append(truth)
    # Fixed order; avoid hand-picking successful examples.
    grid = np.vstack([np.hstack([a[i] for a in tiles]) for i in range(min(8, len(x)))])
    Image.fromarray(255 - grid).save(args.out / "test.png")
    save_json(args.out / "test.json", result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=["select", "test"])
    parser.add_argument("data", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("runs", type=Path, nargs="*")
    parser.add_argument("--phases", action="store_true")
    args = parser.parse_args()
    if args.stage == "select" and (
        not args.runs or len({r.name for r in args.runs}) != len(args.runs)
    ):
        parser.error("specify unique training directories")
    (select if args.stage == "select" else test)(args)
