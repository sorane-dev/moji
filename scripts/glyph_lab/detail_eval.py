"""Compare frozen checkpoints on the same unseen MJ. Only validation can choose settings."""

import argparse
import json
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from experiment import BIN, decode
from highres import images
from metrics import evaluate, save_json, summary
from outline import compile_otf, roundtrip
from prepare import CATALOG, digest
from quality import SIZES, compare

# sigma in native pixels, slope, threshold correction (ink out of 255)
GRIDS = [
    (0.0, 1.0, 0),
    (0.35, 1.7, 0),
    (0.60, 2.0, 0),
    (0.85, 3.0, 0),
    (1.0, 6.0, 0),
    (0.50, 2.0, 8),
    (0.65, 3.0, 14),
    (0.60, 2.0, -8),
]


def model(run, epoch=None):
    history = json.loads((run / "training.json").read_text())
    meta = history[-1 if epoch is None else epoch - 1]
    path = run / f"epoch-{meta['epoch']:03}.bpk"
    spec = {
        "name": run.name,
        "checkpoint": str(path.resolve()),
        "sha256": digest(path),
        "side": meta.get("size", 128),
        "detail": meta.get("detail", False),
        "wide": meta.get("wide", False),
        "guide": meta.get("guide") is not None,
    }
    if meta.get("quad"):
        spec["quad"] = True
    if spec["guide"] and Path(meta["input"]).name == "coarse256.raw":
        spec["coarse"] = json.loads(
            Path(meta["input"]).with_suffix(".json").read_text()
        )["spec"]
    return spec


def infer(spec, x, guide=None):
    side = spec["side"]
    if x.shape[1:] != (side, side) or x.dtype != np.uint8:
        raise ValueError("invalid inference input")
    ckpt = Path(spec["checkpoint"])
    if digest(ckpt) != spec["sha256"]:
        raise ValueError(f"changed checkpoint {ckpt}")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        x.tofile(path / "input.raw")
        cmd = [
            BIN,
            "--input",
            path / "input.raw",
            "--size",
            str(side),
            "--batch",
            str(32 if side <= 128 else 8),
            "--initial",
            ckpt,
            "--out",
            path / "out.raw",
        ]
        if spec["detail"]:
            cmd.append("--detail")
        if spec.get("wide"):
            cmd.append("--wide")
        if spec.get("quad"):
            cmd.append("--quad")
        if spec["guide"]:
            if guide is None or guide.shape != x.shape:
                raise ValueError("missing guide image")
            guide.tofile(path / "guide.raw")
            cmd.extend(["--guide", path / "guide.raw"])
        subprocess.run(cmd, check=True)
        return np.fromfile(path / "out.raw", np.uint8).reshape(x.shape)


def phase_average(spec, x, guide=None):
    """Align predictions across the stride of the encoder without wrapping ink."""
    n = spec.get("phases", 1)
    basis = {1: (0,), 4: (0, spec.get("shift", 1)), 16: (0, 1, -1, 2)}[n]

    def shift(arr, dy, dx):
        if arr is None:
            return None
        z = np.roll(arr, (dy, dx), axis=(1, 2))
        for axis, amount in [(1, dy), (2, dx)]:
            if amount:
                cut = [slice(None)] * 3
                cut[axis] = slice(0, amount) if amount > 0 else slice(amount, None)
                z[tuple(cut)] = 0
        return z

    original = infer(spec, x, guide)
    if n == 1:
        return original
    result = original.astype(np.uint16)
    for dy in basis:
        for dx in basis:
            if (dy, dx) == (0, 0):
                continue
            pred = infer(spec, shift(x, dy, dx), shift(guide, dy, dx))
            aligned = np.roll(pred, (-dy, -dx), axis=(1, 2))
            for axis, amount in [(1, dy), (2, dx)]:
                if amount:
                    cut = [slice(None)] * 3
                    cut[axis] = (
                        slice(-amount, None) if amount > 0 else slice(None, -amount)
                    )
                    aligned[tuple(cut)] = original[tuple(cut)]
            result += aligned
    return np.rint(result.astype(np.float32) / n).astype(np.uint8)


def double(raw):
    """Bilinear magnification with pixel centres aligned to the em boundaries."""

    def block(x):
        x = x.astype(np.uint16)
        for i in (1, 2):
            border = np.concatenate(
                [np.take(x, [0], axis=i), x, np.take(x, [-1], axis=i)], axis=i
            )
            left = np.take(border, np.arange(x.shape[i]), axis=i)
            right = np.take(border, np.arange(x.shape[i]) + 2, axis=i)
            shape = list(x.shape)
            shape[i] *= 2
            x = np.stack([3 * x + left, 3 * x + right], axis=i + 1).reshape(shape)
        return ((x + 8) // 16).astype(np.uint8)

    return np.concatenate([block(raw[i : i + 64]) for i in range(0, len(raw), 64)])


def predict(path, spec, view):
    src = images(path, view, spec["side"])
    if spec.get("guide") and "coarse" not in spec:
        if view == "ref":
            raise ValueError("use distinct views for the two inputs")
        return phase_average(spec, src, images(path, "ref", spec["side"]))
    return from_masks(spec, src)


def from_masks(spec, src):
    """Use a single native raster, including for multiscale prediction."""
    if src.shape[1:] != (spec["side"], spec["side"]):
        raise ValueError("input resolution differs from model")
    if "finish" in spec:
        from finish import infer as finish_infer

        base = {k: v for k, v in spec.items() if k != "finish"}
        base["side"] = 128
        return finish_infer(spec["finish"], src, from_masks(base, as128(src)))
    if "post" in spec:
        from post import refine

        base = {k: v for k, v in spec.items() if k != "post"}
        return refine(spec["post"], src, from_masks(base, src))
    if "members" in spec:
        # All members receive the same view. Only validation can set their weights.
        result = None
        norm = 0
        for weight, child in spec["members"]:
            if weight <= 0 or child["side"] > spec["side"]:
                raise ValueError("bad ensemble")
            member = from_masks(
                child, src if child["side"] == spec["side"] else as128(src)
            )
            if member.shape[1] != spec.get("output_side", spec["side"]):
                if spec.get("output_side", spec["side"]) != 2 * member.shape[1]:
                    raise ValueError(
                        "ensemble members must be native or half resolution"
                    )
                member = double(member)
            if result is None:
                result = np.zeros(member.shape, np.float32)
            result += member.astype(np.float32) * weight
            norm += weight
        return np.rint(result / norm).astype(np.uint8)
    if "coarse" in spec:
        if not spec["guide"] or spec["side"] != 256 or spec["coarse"]["side"] != 128:
            raise ValueError("invalid coarse predictor")
        return phase_average(spec, double(from_masks(spec["coarse"], as128(src))), src)
    return phase_average(spec, src)


def calibrate(pred, params):
    sigma, gain, offset = params
    return decode(pred.astype(np.float32) - offset, sigma, gain)


def as128(x):
    n, s, _ = x.shape
    if s == 128:
        return x
    if s != 256:
        raise ValueError("expected 128 or 256")
    return np.rint(x.reshape(n, 128, 2, 128, 2).mean(axis=(2, 4))).astype(np.uint8)


def rank(stats):
    return stats["iou"] - (0.15 * stats["topology"] + 0.5 * stats["lost"]) / stats["n"]


def choose(raw, truth):
    def trial(params):
        m = summary(evaluate(truth, as128(calibrate(raw, params))))
        return {"tuning": params, "data": m, "score": rank(m)}

    trials = [trial(params) for params in GRIDS]
    return max(trials, key=lambda r: r["score"]), trials


def reference(root, part, sizes=SIZES):
    meta = json.loads((root / part / "manifest.json").read_text())
    if "font_pair" in meta:
        import natural

        return natural.reference(root / part, meta, sizes)
    deps = {}
    if part == "gj":
        data = json.loads(CATALOG.read_text())
        if digest(CATALOG) != meta["sources"][str(CATALOG)]:
            raise ValueError("catalogue changed")
        deps = data["dependencies"]
        rows = sorted(
            (
                {"id": r["figure_name"].lower(), "kage": r["kage"]}
                for r in data["items"]
            ),
            key=lambda r: r["id"],
        )
    else:
        source = root / f"{part}.json"
        if digest(source) != meta["sources"][str(source)]:
            raise ValueError("changed teacher source")
        rows = json.loads(source.read_text())
    batch = {
        "glyphs": [row["kage"] for row in rows],
        "dependencies": deps,
        "gothic": True,
    }
    tiles, _, over = compile_otf(batch, sizes)
    return [r["id"] for r in rows], tiles, over


def print_result(name, result):
    print(name, result["sizes"].get("128"), "passed", result["passed"], flush=True)


def measure(
    root,
    part,
    name,
    spec,
    targets,
    label,
    view="src",
    tune=True,
    save_tiles=False,
    fast=False,
    raw=None,
):
    path = root / part
    out = root / label / part
    out.mkdir(exist_ok=True, parents=True)
    if tune and part != "validation":
        raise ValueError("reserve all tuning for validation")
    truth = images(path, "dst", 128)
    pred = predict(path, spec, view) if raw is None else raw
    if tune:
        best, trials = choose(pred, truth)
        spec = {**spec, "tuning": best["tuning"]}
        save_json(out / f"{name}-search.json", trials)
        print(name, best, flush=True)
    masks = calibrate(pred, spec["tuning"])
    if fast:
        return None
    ids, refs, ref_overflow = targets
    if ids != [
        row["id"] for row in json.loads((path / "manifest.json").read_text())["rows"]
    ]:
        raise ValueError("ordering mismatch")
    rendered, nbytes, overflow = roundtrip(
        masks,
        tuple(refs),
        factor=spec.get("factor", 2),
        fractional=True,
        trace_args=spec.get("trace_args", ()),
        font_args=spec.get("font_args", ()),
    )
    result = compare(refs, rendered, overflow, ids)
    result["reference_overflow"] = ref_overflow
    result["spec"] = spec
    result["bytes"] = nbytes
    result["input"] = view
    result["manifest"] = digest(path / "manifest.json")
    result["raster_target"] = summary(evaluate(truth, rendered[128]))
    if save_tiles:
        for size, tile in rendered.items():
            tile.tofile(out / f"{name}-{size}.raw")
    save_json(out / f"{name}.json", result)
    print_result(name, result)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("runs", type=Path, nargs="+")
    p.add_argument("--epoch", type=int)
    p.add_argument("--fast", action="store_true")
    p.add_argument("--label", default="style")
    p.add_argument("--view", choices=("src", "ref"), default="src")
    p.add_argument("--phases", type=int, choices=(1, 4, 16), default=1)
    p.add_argument("--precise", action="store_true")
    p.add_argument("--fixed", nargs=3, type=float)
    args = p.parse_args()
    targets = None if args.fast else reference(args.root, "validation")
    for run in args.runs:
        spec = model(run, args.epoch)
        name = run.name
        if args.epoch:
            name += f"-{args.epoch:03}"
        if args.phases != 1:
            spec["phases"] = args.phases
            name += f"-p{args.phases}"
        if args.precise:
            spec.update(
                trace_args=["-a", "0.6", "-O", "0.15"],
                font_args=["--upem", "2048", "--no-simplify"],
            )
            name += "-precise"
        if args.fixed:
            spec["tuning"] = args.fixed
        measure(
            args.root,
            "validation",
            name,
            spec,
            targets,
            args.label,
            view=args.view,
            tune=not args.fixed,
            save_tiles=True,
            fast=args.fast,
        )
