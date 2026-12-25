"""Reproduce two worked examples from the published development blocks and fonts."""

import argparse
import json
from pathlib import Path

import freetype as ft
import numpy as np
from PIL import Image

from bunsen_families import EDITIONS
from duo_otc import digest, require
from family_plates import face, ink
from motion_data import SCALES, SOURCE, describe
from motion_select import native
from motion_study import predict
from outline import set_origin
from pan_codec import mini
from pan_predict import describe_rows, load
from pan_shapes import WIDTH, chunk_read
from prepare import render


def model_example(source, model, binary, device, out):
    gid = 9771  # U+53E3, MJ face of the published two-face Mincho
    block = gid // WIDTH * WIDTH
    folder = source / "Duo/MJ/development/pan/Mincho/MJ"
    raw = folder / f"regular/{block:05}.json.gz"
    row = chunk_read(raw)["rows"][gid - block]
    trained, token = load(folder / f"prediction/{block:05}.npz", raw)
    require(digest(model) == token, "wrong motion model")
    ((idx, loops, flipped, inputs),) = describe_rows([row])
    points = describe(loops)[0][::4]
    require(idx == gid and inputs.shape == (38, 784), "unexpected traced contour")
    saved = native(loops, trained[gid])[1] if flipped else trained[gid]
    if binary:
        actual = predict(inputs, model, binary=binary, device=device)
        delta = float(np.max(np.abs(actual - saved)))
        print(device, "all 38 × 3 × 2 values, max absolute error", delta)
        require(delta < 0.001, "unexpected replay error")
    # Track the largest predicted motion at 700, in the model's canonical order.
    pos = int(np.linalg.norm(saved[:, 2], axis=-1).argmax())
    glyph, gids = mini([row["loops"]])
    set_origin(glyph, SOURCE)
    photo = render(glyph, gids[0], SOURCE, [])
    Image.fromarray(255 - photo).save(out / "mouth-trace.png")
    crops = inputs[pos, :768].reshape(3, 16, 16)
    for i, crop in enumerate(crops):
        Image.fromarray(255 - crop).save(out / f"patch-{i}.png")
    return {
        "gid": idx,
        "point": pos,
        "xy": points[pos].tolist(),
        "n": len(points),
        "scales": SCALES,
        "model": token,
        "shifts": saved[pos].tolist(),
    }


def plate_example(before, after, out):
    require(
        digest(before)
        == "672bcc8225d1f59952c27d6921fbd377cf7fb89fbebc2dcbe004a9906446fb53",
        "expected the Pan-CJK Mincho v0.10.0 collection",
    )
    char = "齋"
    faces = [face(p, 128) for p in (before, after)]
    sizes = (24, 48, 128, 256)
    weights = (300, 400, 473, 500, 600, 700)
    counts = []
    for f in faces:
        require(f.get_char_index(ord(char)) == 30548, "wrong character mapping")
        f.load_char(
            char, ft.FT_LOAD_NO_BITMAP | ft.FT_LOAD_NO_SCALE | ft.FT_LOAD_NO_HINTING
        )
        counts.append(len(f.glyph.outline.points))
    result = {}
    for size in sizes:
        for f in faces:
            f.set_pixel_sizes(size, size)
        plates = []
        for w in weights:
            a, b = (ink(f, char, w, padding=1).astype(np.int16) for f in faces)
            score = float(np.minimum(a, b).sum() / np.maximum(a, b).sum())
            result[f"{size}-{w}"] = round(score, 8)
            # The difference image uses the same integer origin, without alignment.
            diff = b - a
            shade = np.minimum(1.0, abs(diff) * (5 / 255))[:, :, None]
            tint = np.where((diff > 0)[:, :, None], [181, 51, 22], [28, 94, 153])
            heat = np.rint(255 - (255 - tint) * shade)
            plates.append(
                np.hstack(
                    [np.repeat((255 - x)[:, :, None], 3, axis=2) for x in (a, b)]
                    + [heat]
                )
            )
        Image.fromarray(np.vstack(plates).astype(np.uint8)).save(
            out / f"comparison-{size}.webp", lossless=True
        )
    return {
        "character": char,
        "gid": 30548,
        "sizes": sizes,
        "weights": weights,
        "points": counts,
        "padding": 1,
        "iou": result,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("source", "models", "before", "fonts", "out"):
        parser.add_argument(key, type=Path)
    parser.add_argument(
        "--binary", type=Path, help="also replay the example with glyph_motion"
    )
    parser.add_argument("--device", default="flex", choices=("flex", "wgpu"))
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    point = model_example(
        args.source,
        args.models / "lab2/motion/projected/epoch-026.bpk",
        args.binary,
        args.device,
        args.out,
    )
    comparison = plate_example(args.before, args.fonts / EDITIONS[2].filename, args.out)
    data = json.dumps(
        {"point": point, "comparison": comparison},
        ensure_ascii=False,
        separators=(",", ":"),
    )
    print(data)
    (args.out / "probes.js").write_text(
        "window.bunsenProbes=" + data + ";\n", encoding="utf8"
    )
