"""Print complete kana proofs from aligned latent contours and audit the result."""

import argparse
import json
from pathlib import Path
from time import monotonic

import numpy as np
from PIL import Image

from atlas_notice import copy
from cubic import build_otf
from kana_atlas import load, VARIANTS
from kana_data import index, PANEL, QUERY, positions, properties, read
from metrics import compare
from print_data import Face
from sources import ROOT, hash_of


def produce(root, group, methods, refs, reuse, folder=None):
    a = load(root)
    seen = index(refs)
    if set(QUERY) & set(refs):
        raise ValueError("query overlap")
    xs = read(root)
    t = monotonic()
    folder = folder or root / ("atlas-" + group)
    folder.mkdir(exist_ok=True, parents=True)
    author = copy(root, folder)
    split = positions(group)
    outputs = {}
    rows = {}
    for i, (f, name) in enumerate(zip(split, PANEL[group], strict=True)):
        observed = xs[f, seen] if refs else None
        goal, _, _, logits = a.plan(QUERY, refs, observed)
        record = {}
        for how in methods:
            config = dict(
                method=how,
                target=name,
                style=a.design.cfg["table"],
                basis=a.version,
                refs=refs,
                sequence=QUERY,
                version=1,
            )
            output = folder / f"InkLabAtlas-{i:02}-{how}.otf"
            path = output.with_suffix(".json")
            if reuse and output.exists() and path.exists():
                data = json.loads(path.read_text())
                if config != data["config"] or data["hash"] != hash_of(output):
                    raise ValueError("stale atlas cache")
                details = data["items"]
            else:
                shapes = {}
                details = []
                for c, y in zip(QUERY, goal, strict=True):
                    p, item = a.write(c, y, logits, how)
                    shapes[ord(c)] = p
                    details.append(item)
                family = "Ink Lab Atlas " + str(i + 1) + " " + how.replace("_", " ").title()
                output.write_bytes(build_otf(shapes, family, author))
                data = dict(config=config, items=details, hash=hash_of(output))
                path.write_text(
                    json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
                    + "\n"
                )
                print(
                    group,
                    i,
                    how,
                    "outline mismatches",
                    sum(not item["valid"] for item in details),
                    round(monotonic() - t, 1),
                    flush=True,
                )
            font = Face(output)
            outputs.setdefault(how, []).append(np.stack([font.draw(c) for c in QUERY]))
            record[how] = details
        rows[name] = record
    # All the generated fonts are frozen before opening the targets.
    target = np.stack([xs[f, index(QUERY)] for f in split])
    vals = properties(target)
    audit = {}
    for m in methods:
        ink = np.stack(outputs[m])
        shape = compare(ink.reshape(-1, 128, 128), target.reshape(-1, 128, 128))
        measured = properties(ink)
        x = np.abs(measured - vals) / a.rules.scale[index(QUERY)]
        err = np.abs(np.exp(measured[..., 0]) - np.exp(vals[..., 0]))
        records = [item for name, r in rows.items() for item in r[m]]
        audit[m] = dict(
            iou=float(np.mean(shape["iou"])),
            mae=float(x[..., :10].mean()),
            ink_pp=float(err.mean() * 100),
            structure=float(np.mean(shape["combined"])),
            valid=float(np.mean([r["valid"] for r in records])),
            points=float(np.mean([r["points"] for r in records])),
        )
        print(group, m, {k: round(v, 4) for k, v in audit[m].items()}, flush=True)
    for i in range(len(split)):
        photo = np.vstack(
            [np.hstack(x[i, ::4]) for x in (target, *map(np.asarray, outputs.values()))]
        )
        Image.fromarray(255 - photo).save(folder / (str(i) + ".png"))
    np.savez_compressed(folder / "prints.npz", **outputs)
    meta = dict(refs=refs, query=QUERY, methods=methods, targets=PANEL[group], metrics=audit)
    (folder / "summary.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--split", choices=["val", "test", "extra", "final"], nargs="+", default=["val"])
    p.add_argument("--methods", choices=VARIANTS, nargs="+", default=VARIANTS)
    p.add_argument("--refs", default="ウへきル")
    p.add_argument("--out", type=Path)
    p.add_argument("--reuse", action="store_true")
    a = p.parse_args()
    if a.out and len(a.split) > 1:
        p.error("use --out on a single split")
    for s in a.split:
        produce(a.root, s, a.methods, a.refs, a.reuse, a.out)
