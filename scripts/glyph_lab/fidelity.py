"""Blind image-to-outline calibration on MJ. No comparison with a target typeface."""

import argparse
import json
from pathlib import Path

import freetype as ft
import numpy as np
from highres import ACGJM, IPAMJ
from metrics import save_json
from outline import compile_otf, roundtrip, set_origin
from prepare import digest, render
from quality import SIZES, compare

TRACES = {
    "previous": {},
    **{
        f"cubic{scale}": {
            "factor": scale,
            "font_args": ["--upem", "2048", "--no-simplify"],
            "trace_args": ["-a", "0.3", "-O", "0.15"],
        }
        for scale in (2, 4, 8)
    },
    "cubic8-a01": {
        "factor": 8,
        "font_args": ["--upem", "2048", "--no-simplify"],
        "trace_args": ["-a", "0.1", "-O", "0.15"],
    },
    "quadratic": {
        "font_args": ["--upem", "2048", "--ttf"],
        "trace_args": ["-a", "0.6", "-O", "0.15"],
    },
    "corners": {
        "font_args": ["--upem", "2048", "--no-simplify"],
        "trace_args": ["-a", "0.3", "-O", "0.1"],
    },
    "precise": {
        "font_args": ["--upem", "4096", "--no-simplify"],
        "trace_args": ["-a", "0.6", "-O", "0.15"],
    },
    "direct-cff": {"direct": True, "font_args": ["--upem", "2048", "--no-simplify"]},
    "direct-ttf": {"direct": True, "font_args": ["--upem", "2048", "--ttf"]},
    "fine": {"font_args": ["--upem", "2048", "--no-simplify"]},
    "sharp": {
        "trace_args": ["-a", "0.6", "-O", "0.15"],
        "font_args": ["--upem", "2048", "--no-simplify"],
    },
    "hi": {"factor": 4, "font_args": ["--upem", "2048", "--no-simplify"]},
    "native": {"factor": 1, "font_args": ["--upem", "2048", "--no-simplify"]},
    "sharp1000": {"trace_args": ["-a", "0.6", "-O", "0.15"]},
    "native1000": {"factor": 1},
}


class Master:
    def __init__(self, font, rows):
        self.face = ft.Face(str(font))
        self.ids = [r["id"] for r in rows]
        self.gids = [self.face.get_name_index(id.encode()) for id in self.ids]
        if not all(self.gids):
            raise ValueError("unknown post name")

    def images(self, size):
        set_origin(self.face, size)
        return np.stack([render(self.face, g, size) for g in self.gids])


def trial(inputs, targets, ids, params, font, save_tiles=None):
    kwargs = {"factor": 2, **params}
    if params.get("direct"):
        masks, nbytes, overflow = compile_otf(
            {"names": ids}, SIZES, font_args=[*params["font_args"], "--reference", font]
        )
    else:
        masks, nbytes, overflow = roundtrip(inputs, SIZES, fractional=True, **kwargs)
    if save_tiles is not None:
        for size, tiles in masks.items():
            tiles.tofile(f"{save_tiles}-{size}.raw")
    metrics = compare(targets, masks, overflow, ids)
    metrics["bytes"] = nbytes
    metrics["options"] = kwargs
    for row in metrics["rows"]:
        row["counts_ok"] = all(
            not any(row[str(s)][k] for k in ("lost", "topology", "overflow"))
            for s in SIZES
        )
    metrics["counts_ok"] = sum(r["counts_ok"] for r in metrics["rows"])
    return metrics


def main():
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument(
        "--part",
        choices=("validation", "test", "gj", "confirm", "novel"),
        default="validation",
    )
    p.add_argument("--sizes", nargs="+", type=int, default=[256])
    p.add_argument("--modes", nargs="+", choices=TRACES, default=["previous", "fine"])
    p.add_argument("--limit", type=int)
    p.add_argument("--save-tiles", action="store_true")
    args = p.parse_args()
    source = args.root / args.part / "manifest.json"
    folder = args.root / "fidelity" / args.part
    folder.mkdir(exist_ok=True, parents=True)
    rows = json.loads(source.read_text())["rows"][: args.limit]
    font = ACGJM if args.part == "gj" else IPAMJ
    master = Master(font, rows)
    refs = {s: master.images(s) for s in SIZES}
    for size in args.sizes:
        images = master.images(size)
        for mode in args.modes:
            label = f"{size}-{mode}"
            if args.limit:
                label += f"-n{args.limit}"
            result = trial(
                images,
                refs,
                master.ids,
                TRACES[mode],
                font,
                folder / label if args.save_tiles else None,
            )
            result.update(input_size=size, source=digest(font), manifest=digest(source))
            print(
                label,
                result["counts_ok"],
                result["passed"],
                [round(m["iou"], 5) for m in result["sizes"].values()],
                [m["lost"] for m in result["sizes"].values()],
                result["bytes"],
                flush=True,
            )
            save_json(folder / f"{label}.json", result)


if __name__ == "__main__":
    main()
