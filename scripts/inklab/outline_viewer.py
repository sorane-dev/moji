"""Compact TrueType nodes and reference instances for offline inspection."""

import argparse
from base64 import b64encode
from fontTools.ttLib import TTFont
import json
from pathlib import Path

import numpy as np

from outline_data import FAMILIES, WEIGHTS
from score_outline import inputs, truth
from sources import ROOT, fonts
from viewer import read, write_page, pack_json


def template(root, report):
    path = next((root / "fonts").glob("*-VF.ttf"))
    with TTFont(path) as f:
        # Strip variation, glyph and naming tables. All variable-length
        # structures are recreated from the edited points in web/proof.js.
        f["post"].formatType = 3.0
        tags = ("head", "OS/2", "hhea", "maxp", "vhea", "post")
        return {tag: b64encode(f.getTableData(tag)).decode("ascii") for tag in tags}


def arrays(root, i, split, report, base, folder=None):
    name = FAMILIES[i]
    positions, on, ends, cp, offset, (linear, net) = inputs(
        root,
        i,
        split,
        folder,
        graph=True,
        aligned=report.get("aligned", False),
        spacing=report.get("spacing", False),
    )
    dc = json.loads(read(root / "outline/axis.json"))[name]
    src = fonts(root)[name + "[wght]"]
    original = np.load(root / "outline" / name / (split + ".npz"))["p"]
    other = [w for w in report["weights"] if w not in WEIGHTS]
    refs = {w: truth(src, cp, w, on, ends) for w in other}
    refs.update({w: original[:, j] for j, w in enumerate(WEIGHTS)})
    metrics = np.load(base / (name + ".npz"))
    assert np.array_equal(metrics["codes"], cp)
    data = []
    for n, u in enumerate(cp):
        sl = slice(offset[n], offset[n + 1])
        p = positions[sl]

        def flat(v):
            return np.rint(v).astype("int32").ravel().tolist()

        def per_weight(delta):
            return {int(w): flat(p + delta[sl, k]) for k, w in enumerate(WEIGHTS[1:])}

        scores = {
            m: {w: round(float(metrics[f"{w}_{m}_iou"][n]), 5) for w in report["weights"]}
            for m in ("net", "linear", "static")
        }
        record = dict(
            cp=int(u),
            kind=str(metrics["kind"][n]),
            curve=flat(on[sl].astype(int) + ends[sl] * 2),
            base=flat(p),
            net=per_weight(net),
            linear=per_weight(linear),
            truth={w: flat(v[sl]) for w, v in refs.items()},
            scores=scores,
        )
        data.append(record)
    license_text = read(base / "fonts" / (name + "-OFL.txt"))
    with TTFont(src, lazy=True) as f:
        copyright = f["name"].getDebugName(0) or ""
    return dict(name=name, axis=dc["knots"], data=data, license=license_text, copyright=copyright)


def build(root, split="test", folder=None, engine="spacing", filename=None):
    base = root / (engine + "-axis-" + split)
    report = json.loads(read(base / "summary.json"))
    assert report["graph"] and report["calibrated"]
    desc = json.loads(read(root / "outline/mj.json"))
    data = {
        "mj": desc,
        "weights": report["weights"],
        "summary": report["summary"],
        "faces": [],
        "fontPath": base.name + "/fonts/",
        "split": split,
        "template": template(base, report),
        "prefix": {"graph": "InkLabContour", "aligned": "InkLabAlign", "spacing": "InkLabSpacing"}[
            engine
        ],
        "engine": engine,
    }
    for i in range(len(FAMILIES)):
        obj = arrays(root, i, split, report, base, folder)
        data["faces"].append(dict(name=obj["name"], count=len(obj["data"]), z=pack_json(obj)))
        print(obj["name"], len(obj["data"]))
    write_page(
        root,
        "outline",
        data,
        filename=filename or ("outline" if split == "test" else "outline-val"),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--split", default="test", choices=["val", "test"])
    p.add_argument("--engine", choices=["graph", "aligned", "spacing"], default="spacing")
    p.add_argument("--filename")
    build(**vars(p.parse_args()))
