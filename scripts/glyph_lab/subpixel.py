"""Supervised single-image upsampling for tracing anti-aliased glyphs.

Each covered edge pixel predicts its own subpixel cells. Predictions use
only the surrounding coverage, independent of character identity or style.
"""

import argparse
import json
from pathlib import Path

import freetype as ft
import numpy as np
from fidelity import SIZES, Master, trial
from highres import ACGJM, IPAMJ, images
from metrics import save_json
from outline import set_origin
from prepare import digest, render
from sklearn.neural_network import MLPRegressor


def pixels(image, width):
    edge = np.nonzero((image > 0) & (image < 255))
    window = np.lib.stride_tricks.sliding_window_view(
        np.pad(image, width // 2), (width, width)
    )
    return edge, window[edge]


def cells(high, side):
    f = len(high) // side
    return high.reshape(side, f, side, f).transpose(0, 2, 1, 3)


def samples(data, count, side, width, factor, rng, editor=False):
    rows = json.loads((data / "train" / "manifest.json").read_text())["rows"]
    face = ft.Face(str(IPAMJ))
    pairs = []
    view = images(data / "train", "ref", side) if editor else None
    for index, row in enumerate(rows):
        gid = face.get_name_index(row["id"].encode())
        try:
            if editor:
                small = view[index]
            else:
                set_origin(face, side)
                small = render(face, gid, side)
            set_origin(face, side * factor)
            big = render(face, gid, side * factor)
        except ValueError:
            continue
        (y, x), patch = pixels(small, width)
        if not len(y):
            continue
        select = rng.choice(len(y), min(768, len(y)), replace=False)
        target = cells(big, side)[y[select], x[select]]
        pairs.append((patch[select], target))
        if len(pairs) >= count:
            break
    if len(pairs) != count:
        raise ValueError("insufficient eligible images")
    x, y = (np.concatenate(a, axis=0) for a in zip(*pairs, strict=True))
    # Reflections and 90 degree rotations must also be applied within the label patch.
    # The editor rasterizer is anisotropic, so keep the original orientation.
    for a in [] if editor else [x, y]:
        for i in range(8):
            part = a[i::8]
            part[:] = np.rot90(
                part if i < 4 else part[:, ::-1, :], i % 4, (1, 2)
            ).copy()
    return x.reshape(len(x), -1).astype(np.float32) / 255.0 - 0.5, y.reshape(
        len(y), -1
    ).astype(np.float32) / 255.0 - 0.5


def train(args):
    x, y = samples(
        args.root,
        args.count,
        args.side,
        args.width,
        args.factor,
        np.random.default_rng(133),
        args.editor,
    )
    print("edge patches", len(x), flush=True)
    mlp = MLPRegressor(
        hidden_layer_sizes=(64, 64),
        activation="relu",
        batch_size=1024,
        learning_rate_init=0.002,
        random_state=133,
        shuffle=True,
        alpha=0.0001,
    )
    history = []
    for epoch in range(args.epochs):
        mlp.partial_fit(x, y)
        history.append(float(mlp.loss_))
        print("epoch", epoch + 1, mlp.loss_, flush=True)
    np.savez(
        args.model,
        **{f"W{i}": w for i, w in enumerate(mlp.coefs_)},
        **{f"b{i}": b for i, b in enumerate(mlp.intercepts_)},
    )
    save_json(
        args.model.with_suffix(".json"),
        {
            "count": args.count,
            "patches": len(x),
            "side": args.side,
            "width": args.width,
            "factor": args.factor,
            "loss": history,
            "source": digest(IPAMJ),
            "training": digest(args.root / "train/manifest.json"),
            "editor": args.editor,
            "sha256": digest(args.model),
        },
    )


def predict(image, params, steps=1):
    width = round(np.sqrt(params["W0"].shape[0]))
    factor = round(np.sqrt(params["W2"].shape[1]))
    edge, patch = pixels(image, width)
    out = np.broadcast_to(
        image[:, :, None, None], (*image.shape, factor, factor)
    ).copy()
    if len(patch):
        patch = patch.astype(np.float32) / 255.0 - 0.5
        total = 0
        for i in range(steps):
            z = patch if i < 4 else patch[:, ::-1, :]
            z = np.rot90(z, i % 4, (1, 2)).reshape(len(z), -1)
            for j in range(3):
                z = z @ params[f"W{j}"] + params[f"b{j}"]
                if j < 2:
                    z = np.maximum(z, 0)
            z = np.rot90(z.reshape(len(z), factor, factor), -(i % 4), (1, 2))
            total = total + (z if i < 4 else z[:, ::-1, :])
        out[edge] = np.clip(np.rint((total / steps + 0.5) * 255), 0, 255).astype(
            np.uint8
        )
    return out.transpose(0, 2, 1, 3).reshape(len(image) * factor, -1)


def audit(args):
    meta = json.loads(args.model.with_suffix(".json").read_text())
    if digest(args.model) != meta["sha256"]:
        raise ValueError("changed edge model")
    with np.load(args.model, allow_pickle=False) as archive:
        params = dict(archive)
    section = args.root / args.part
    rows = json.loads((section / "manifest.json").read_text())["rows"][: args.limit]
    font = ACGJM if args.part == "gj" else IPAMJ
    master = Master(font, rows)
    refs = {s: master.images(s) for s in SIZES}
    raw = refs[args.side] if args.side in refs else master.images(args.side)
    if meta.get("editor"):
        raw = images(section, "ref", args.side)[: args.limit]
    output = np.empty(
        (len(raw), args.side * meta["factor"], args.side * meta["factor"]), np.uint8
    )
    for i, tile in enumerate(raw):
        output[i] = predict(tile, params, args.steps)
    print("predicted", output.shape, flush=True)
    for alpha in args.alpha:
        opts = {
            "font_args": ["--upem", "2048", "--no-simplify"],
            "trace_args": ["-a", str(alpha), "-O", "0.15"],
            "factor": 1,
        }
        if args.ttf:
            opts["font_args"] = ["--upem", "2048", "--ttf"]
        result = trial(output, refs, master.ids, opts, font)
        result.update(
            model=meta["sha256"], steps=args.steps, side=args.side, source=digest(font)
        )
        label = f"{args.side}-{args.model.stem}-r{args.steps}-a{alpha}" + (
            "-ttf" if args.ttf else ""
        )
        if args.limit:
            label += f"-n{args.limit}"
        print(
            label,
            result["counts_ok"],
            result["passed"],
            [round(m["iou"], 5) for m in result["sizes"].values()],
            [m["lost"] for m in result["sizes"].values()],
            result["bytes"],
            flush=True,
        )
        folder = args.root / "fidelity" / args.part
        folder.mkdir(parents=True, exist_ok=True)
        save_json(folder / f"{label}.json", result)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=("train", "audit"))
    p.add_argument("root", type=Path)
    p.add_argument("model", type=Path)
    p.add_argument("--side", type=int, default=256)
    p.add_argument("--editor", action="store_true")
    p.add_argument("--count", type=int, default=1024)
    p.add_argument("--epochs", type=int, default=12)
    p.add_argument("--width", type=int, default=5)
    p.add_argument("--factor", type=int, default=4)
    p.add_argument("--part", choices=("validation", "test", "gj"), default="validation")
    p.add_argument("--steps", type=int, choices=(1, 4, 8), default=1)
    p.add_argument("--alpha", nargs="+", type=float, default=[0.6])
    p.add_argument("--limit", type=int)
    p.add_argument("--ttf", action="store_true")
    args = p.parse_args()
    if args.width % 2 != 1 or args.factor < 1:
        p.error("expected odd window width and positive scale")
    (train if args.action == "train" else audit)(args)
