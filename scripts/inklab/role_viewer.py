"""Review every generation and its alternatives, including unsupported inputs."""

import argparse
import json
from pathlib import Path
import numpy as np

from print_data import ORDER
from fragment_print import ALL_METHODS as FRAGS, branch
from sources import ROOT
from viewer import write_page, gray64

FIELDS = "iou area_pp gap_error rank cross_error merged split lost added lost_counter extra_counter".split()
ORDERED = "real linear direct witness flow reroll flow_witness counted moved transport more affine extend stock average context matched axes pressure narrow air open slide joint routed routed_narrow layer layer_narrow half net nudge".split()


def read(root, split, style, keys, s=0):
    folder = root / ("roles-" + split)
    with np.load(folder / (style + ".npz")) as raw:
        z = dict(raw)
    # Model and trial seeds are retained to make the stochastic cases repeatable.
    meta = json.loads((folder / "summary.json").read_text())
    pres = {}
    for name in set(branch(k)[0] for k in keys if k in FRAGS):
        origin = folder if name == "role" else root / (name + "-" + split)
        book = json.loads((origin / (style + "-fragments.json")).read_text())
        pres[name] = {x["formula"]: x for x in book["rows"]}
    out = []
    for i, (letter, q) in enumerate(zip(z["chars"], z["ids"], strict=True)):
        details = {}
        images = []
        missing = {}
        for key in keys:
            if not z[key + "_valid"][i]:
                continue
            row = {
                k: round(float(z[key + "_" + k][i]), 4)
                for k in FIELDS
                if key + "_" + k in z and np.isfinite(z[key + "_" + k][i])
            }
            if "rank" in row:
                row["top"] = ORDER[int(z[key + "_label"][i])]
            img = z[key + "_ink"][i]
            row["index"] = len(images)
            images.append(img)
            row["runs"] = np.rint(z[key + "_runs"][i] * 100).astype(int).tolist()
            if key + "_evidence" in z:
                e = json.loads(z[key + "_evidence"][i])
                if any("witness" in rec for rec in e):
                    missing["witness"] = [a["witness"] for a in e]
                if key == "extend":
                    missing["refs"] = e
            if key in FRAGS:
                source, variant = branch(key)
                origin = pres[source][q]["origin"][variant]
                row.update(
                    original=[r["letter"] for r in origin],
                    traced=[r["traced"] for r in origin],
                    shift=round(origin[0].get("clearance_shift", 0.0), 2),
                )
            details[key] = row
        if "estimate" in z and np.isfinite(z["estimate"][i, s]).all():
            missing["prediction"] = np.rint(z["estimate"][i, s] * 100).astype(int).tolist()
        out.append(
            dict(
                letter=str(letter),
                formula=str(q),
                part=split,
                n=z["n"][i].tolist(),
                m=z["m"][i].tolist(),
                stage=str(z["regime"][i]),
                images=gray64(255 - np.hstack(images)),
                total=len(images),
                seed=meta["seed"] + i,
                methods=details,
                **missing,
            )
        )
    return out


def build(root):
    reports = [
        json.loads((root / ("roles-" + k) / "summary.json").read_text())
        for k in ("test", "gallery", "examples")
    ]
    keys = [k for k in ORDERED if all(k in d["methods"] for d in reports)]
    data = {}
    for s, style in enumerate(["gothic", "mincho"]):
        data[style] = [
            r
            for group in ["examples", "test", "gallery"]
            for r in read(root, group, style, keys, s)
        ]
    report = reports[0]
    write_page(
        root,
        "roles",
        dict(
            rows=data,
            keys=keys,
            catalog=len(ORDER),
            fragments=FRAGS,
            stats=report["both"],
            groups=report["groups"],
            deltas=report["contrasts"],
        ),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    build(p.parse_args().root)
