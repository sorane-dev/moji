"""Paired GJ outline audit, without rewriting or proposing any catalogue entry."""

import argparse
import json
from pathlib import Path

import freetype as ft
import numpy as np
from metrics import evaluate, save_json, summary
from outline import compile_otf, roundtrip, set_origin
from prepare import CATALOG, ROOT, digest, render


def main():
    p = argparse.ArgumentParser()
    p.add_argument("data", type=Path)
    p.add_argument(
        "--acgjm",
        type=Path,
        default=Path.home() / ".local/share/ibisOffice/fonts/ACGJMincho/acgjm.ttf",
    )
    p.add_argument(
        "--renderer",
        type=Path,
        default=ROOT / "target/release/examples/gj_grass_render",
    )
    p.add_argument("--factor", type=int, default=2)
    p.add_argument("--input-size", type=int, default=128)
    args = p.parse_args()
    path = args.data
    meta = json.loads((path / "manifest.json").read_text())
    for src in (CATALOG, args.renderer, args.acgjm):
        if digest(src) != meta["sources"][str(src)]:
            raise ValueError("source changed, regenerate the experiment")
    rows = meta["rows"]
    catalog = json.loads(CATALOG.read_text())
    glyphs = {r["figure_name"].lower(): [r["kage"]] for r in catalog["items"]}
    if sorted(glyphs) != [r["id"] for r in rows]:
        raise ValueError("unexpected GJ identifiers")
    sizes = [24, 48, 128, 256]
    face = ft.Face(str(args.acgjm))
    gids = [face.get_name_index(r["id"].encode()) for r in rows]

    def reference(size):
        set_origin(face, size)
        return np.stack([render(face, gid, size) for gid in gids])

    ref = reference(args.input_size)
    traced, nbytes, overflow = roundtrip(ref, sizes, args.factor, fractional=True)
    batch = {
        "dependencies": catalog["dependencies"],
        "glyphs": [glyphs[r["id"]][0] for r in rows],
    }
    current, base_bytes, base_overflow = compile_otf(batch, sizes)
    result = {
        "sizes": {},
        "rows": [dict(r) for r in rows],
        "overflow_gids": overflow,
        "base_overflow": base_overflow,
        "input_size": args.input_size,
        "factor": args.factor,
        "bytes": nbytes,
        "base_bytes": base_bytes,
        "builder": digest(ROOT / "target/release/examples/glyph_lab_otf"),
    }
    for s in sizes:
        target = reference(s)
        baseline = current[s]
        scores = {}
        for name, images in [("bunsen", baseline), ("trace", traced[s])]:
            ms = evaluate(target, images)
            for r, m in zip(result["rows"], ms):
                r[f"{name}{s}"] = m
            scores[name] = {"all": summary(ms)}
            for flag in (True, False):
                scores[name]["cursive" if flag else "regular"] = summary(
                    [m for r, m in zip(rows, ms) if r["cursive"] == flag]
                )
        result["sizes"][s] = scores
        print(s, scores, flush=True)
    for gid, r in enumerate(result["rows"], 1):
        r["preserved"] = all(
            gid not in overflow[s]
            and not r[f"trace{s}"]["topology"]
            and not r[f"trace{s}"]["lost"]
            and r[f"trace{s}"]["iou"] >= r[f"bunsen{s}"]["iou"]
            for s in sizes
        )
    print("Passed all comparisons", sum(r["preserved"] for r in result["rows"]))
    save_json(path / f"outline-{args.input_size}-{args.factor}.json", result)


if __name__ == "__main__":
    main()
