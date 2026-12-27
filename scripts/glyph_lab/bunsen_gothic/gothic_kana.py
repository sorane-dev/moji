"""Create a separate kana adapter dataset. All transforms are paired and training-only."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import freetype as ft
import numpy as np

if __package__:
    from .gothic_data import ROOT, digest, kana_family, noto_face, save, save_pairs
    from .gothic_quality import ink, render
else:
    from gothic_data import ROOT, digest, kana_family, noto_face, save, save_pairs
    from gothic_quality import ink, render


def partition(rows, fold=None):
    families = sorted({kana_family(r["cp"]) for r in rows})
    shuffled = np.random.default_rng(107).permutation(families).tolist()
    if len(shuffled) <= 12:
        raise ValueError("Missing kana families")
    if fold is None:
        return {"train": shuffled[12:], "valid": shuffled[:6], "test": shuffled[6:12]}
    if fold not in range(5):
        raise ValueError("Expected a fold in [0, 4]")
    # Keep the original six test families sealed in all five training runs.
    pool = shuffled[:6] + shuffled[12:]
    return {
        "train": [x for i, x in enumerate(pool) if i % 5 != fold],
        "valid": pool[fold::5],
        "test": shuffled[6:12],
    }


def pairs(rows, src, teacher, noto=False):
    for r in rows:
        cp = r["cp"]
        a, b = (
            (src.get_char_index(cp), teacher.get_char_index(cp))
            if noto
            else (r["id"], r["target"])
        )
        if not a or not b:
            raise ValueError(f"Missing kana U+{cp:04X}")
        x, y = render(src, a, baseline=226), render(teacher, b, baseline=226)
        if not ink(x) or not ink(y):
            raise ValueError(f"Empty kana U+{cp:04X}")
        yield {**r, "noto": noto}, (x, x, y)


def augmented(primary, extra, count):
    rng = np.random.default_rng(107)
    size = len(primary)
    order = np.concatenate(
        [rng.permutation(size) for _ in range((count + size - 1) // size)]
    )
    for i, idx in enumerate(order[:count]):
        record, images = (extra if extra and i % 4 == 3 else primary)[idx]
        # Keep the two outlines aligned and reject a transform which crops either.
        for _ in range(32):
            scale = rng.uniform(0.79, 1.035)
            mat = cv2.getRotationMatrix2D((127.5, 127.5), rng.uniform(-3.2, 3.2), scale)
            mat[:, 0] *= rng.uniform(0.93, 1.07)
            mat[:, 2] = (
                127.5 - mat[:, :2].sum(axis=1) * 127.5 + rng.uniform(-7.0, 7.0, size=2)
            )
            x, y = (
                cv2.warpAffine(m, mat, (256, 256), flags=cv2.INTER_CUBIC)
                for m in images[1:]
            )
            if not any(
                np.any(t[[0, -1]] > 16) or np.any(t[:, [0, -1]] > 16) for t in (x, y)
            ):
                break
        else:
            raise ValueError(f"Could not fit U+{record['cp']:04X}")
        yield {**record, "transform": mat.tolist()}, (x, x, y)


def prepare(proto, out, noto=None, count=1024, fold=None):
    sources = {
        "classes": proto / "classification.json",
        "mj": proto / "sources/ipamj/ipamjm.ttf",
        "teacher": proto / "sources/ipaex/IPAexfont00401/ipaexg.ttf",
    }
    rows = []
    for r in json.loads(sources["classes"].read_text())["rows"]:
        if not r["tier"].startswith("tier1_") or not r.get("seq"):
            continue
        cp = r["seq"][0]
        if 0x3041 <= cp <= 0x3096 or 0x30A1 <= cp <= 0x30FA:
            rows.append({"id": r["gid"], "cp": cp, "target": r["exg_gid"]})
    rows.sort(key=lambda r: r["cp"])
    parts = partition(rows, fold)
    out.mkdir(parents=True)
    sets = {}
    mj = ft.Face(str(sources["mj"]))
    teacher = ft.Face(str(sources["teacher"]))
    for name, fams in parts.items():
        selected = [r for r in rows if kana_family(r["cp"]) in fams]
        items = list(pairs(selected, mj, teacher))
        if name == "train":
            save(out / "train-identities.json", selected)
            extra = []
            if noto:
                sources["serif"], sources["sans"] = noto
                extra = list(
                    pairs(
                        selected,
                        noto_face(noto[0], "Serif"),
                        noto_face(noto[1], "Sans"),
                        True,
                    )
                )
            if count < len(selected):
                raise ValueError("Too few examples for the kana training set")
            items = augmented(items, extra, count)
        sets[name] = save_pairs(out / name, items, augmented=name == "train")
    save(
        out / "manifest.json",
        {
            "kind": "kana",
            **({"fold": fold} if fold is not None else {}),
            "families": parts,
            "size": 256,
            "sets": sets,
            "sources": {key: digest(path) for key, path in sources.items()},
        },
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--proto", type=Path, default=ROOT)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--noto", type=Path, nargs=2, metavar=("SERIF", "SANS"))
    p.add_argument("--count", type=int, default=1024)
    p.add_argument("--fold", type=int, choices=range(5))
    cv2.setNumThreads(1)
    prepare(**vars(p.parse_args()))


if __name__ == "__main__":
    main()
