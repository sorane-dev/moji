"""Independent static specimen of actual FreeType rasters at 16, 24 and 64 ppem."""

import argparse
from base64 import b64encode
import json
from pathlib import Path

import numpy as np
from archive import ROOT
from sorts import Fount
from sorts_font import proof
from viewer import gray64, write_page


def specimen(root):
    folder = root / "lot-proof"
    vf = (folder / "InkLabSortsOptical.ttf").read_bytes()
    rows = json.loads((folder / "recipe.json").read_text())["blocks"]
    results = []
    for r in rows:
        if r["fallback"]:
            continue
        sizes = {}
        for size in (16, 24, 64):
            sizes[size] = [
                gray64(255 - proof(vf, r["text"], size, True, r["set"], axis))
                for axis in (48, 0.75 * size)
            ]
        results.append(
            dict(word=r["text"], parent=r["jibo"], set=r["set"], height=r["body"], img=sizes)
        )
    return dict(font=b64encode(vf).decode("ascii"), rows=results)


def build(root):
    folder = root / "optical-test"
    report = json.loads((folder / "summary.json").read_text())
    check = (
        json.loads((folder / "size-reader.json").read_text())
        if (folder / "size-reader.json").is_file()
        else None
    )
    book = Fount(root / "sorts")
    entries = []
    for n in (2, 3):
        with np.load(root / f"sorts-test/{n}-audit.npz") as z:
            y, b, seed = z["y"], z["b"], z["seed"]
        with np.load(folder / f"{n}-audit.npz") as z:
            assert np.array_equal(y, z["y"])
            _, take = np.unique(np.column_stack([y, b]), axis=0, return_index=True)
            sizes = [
                "large",
                *[f"{k}_0_{m}" for k in [16, 24] for m in ["base", "uniform", "fine", "balanced"]],
            ]
            fields = {m: z[m][take] for m in sizes}
            crosses = {m: z[m + "_cross"][take] for m in sizes}
            pred = {m: z[m + "_top"][take] for m in sizes}
        for j, i in enumerate(take):
            text, parent = book.decode(y[i])
            inks = np.hstack([fields[k][j] for k in sizes])
            values = {
                k: dict(q=round(float(crosses[k][j]), 4), read=book.decode(pred[k][j])[1])
                for k in sizes
            }
            entries.append(
                dict(
                    word=text,
                    parent=parent,
                    body=int(b[i] + n - 2),
                    seed=int(seed[i]),
                    ink=gray64(255 - inks),
                    data=values,
                )
            )
    write_page(
        root,
        "sizes",
        dict(items=entries, demo=specimen(root), stats=report["all"], small=check, fields=sizes),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    build(**vars(p.parse_args()))
