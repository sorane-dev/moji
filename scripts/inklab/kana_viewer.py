"""Individual kana impressions and diagnostics, including both recognition errors."""

import argparse
import json
from pathlib import Path

import numpy as np

from kana_data import PANEL, QUERY, positions, index, read
from sources import ROOT
from viewer import gray64, write_page

DEFAULT = "real four printed4 weak repeat mean one sixteen kana kanji both full nearest4 atlas_mean atlas_common atlas_vote atlas_shape atlas_profile atlas_gentle atlas_finish atlas_elastic atlas_unconditioned vector_base vector_pose vector_nib vector_local vector_safe vector_guard vector_stable source32 oracle".split()
TWEAK = "weight horizontal vertical size stress".split()


def group(root, kind):
    path = root / ("kana-press-" + kind)
    score = json.loads((path / "summary.json").read_text())
    config = score["params"]
    assert config["query"] == QUERY and score["faces"] == PANEL[kind]
    refs = config["letters"]["four"]
    x = read(root)
    keys = [k for k in DEFAULT + TWEAK + ["vector_" + s for s in TWEAK] if k in score["metrics"]]
    with np.load(path / "audit.npz") as f:
        cache = dict(f)
    other = root / f"elastic-{kind}"
    with np.load(other / "prints.npz") as f:
        kept = {k: f[k[7:] + "_stats"][:, :, 0] for k in keys if k.startswith("vector_")}
    style = []
    for i, name in enumerate(score["faces"]):
        rows = []
        base = other / f"{i:02}"
        licenses = [f.relative_to(root).as_posix() for f in sorted(base.glob("*-OFL.txt"))]
        downloads = {
            k: score["elastic"]["paths"][k[7:]][i] for k in keys if k.startswith("vector_")
        }
        atlas = {
            k: json.loads(
                (root / f"atlas-{kind}" / f"InkLabAtlas-{i:02}-{k[6:]}.json").read_text()
            )["items"]
            for k in keys
            if k.startswith("atlas_")
        }
        downloads.update({k: f"atlas-{kind}/InkLabAtlas-{i:02}-{k[6:]}.otf" for k in atlas})
        downloads["printed4"] = f"kana-press-{kind}/fonts/InkLabKana-{i + 1:02}.ttf"
        assert all((root / filename).is_file() for filename in downloads.values())
        src = gray64(255 - np.hstack(x[positions(kind)[i], index(refs)]))
        with np.load(path / "draft/four" / f"{i}.npz") as z:
            goals = z["plan"]
        for j, c in enumerate(QUERY):
            cells = {}
            images = []
            for k in keys:

                def prop(field):
                    return cache[k + "_" + field][i, j]

                tile = cache[k][i, j]
                m = dict(
                    top=str(prop("reading")),
                    label=str(prop("letter")),
                    index=len(images),
                    cut=int(prop("cut")),
                    iou=round(float(prop("iou")), 4),
                    black=round(float(tile.mean() / 255), 5),
                    near=round(float(prop("near")), 4),
                    different=bool(prop("combined")),
                    values=np.round(prop("measures").astype(float)[:10], 4).tolist(),
                )
                if k in kept:
                    m["kept"] = float(kept[k][i, j])
                if k in atlas:
                    item = atlas[k][j]
                    m.update(
                        form=item["mode"],
                        expected=item["topology"],
                        support=item["source_count"],
                        dim=item["dimensions"],
                        verified=item["valid"],
                        chance=item["probabilities"][item["mode"] - 1],
                    )
                cells[k] = m
                images.append(tile)
            rows.append(
                dict(
                    ordinal=j,
                    letter=c,
                    images=gray64(255 - np.hstack(images)),
                    total=len(keys),
                    goal=np.round(goals[j, :10], 4).tolist(),
                    methods=cells,
                )
            )
        style.append(
            dict(
                name=name,
                example=src,
                rows=rows,
                carrier=score["copies"][i],
                fonts=downloads,
                licenses=licenses,
            )
        )
    return dict(
        keys=keys,
        cuts=style,
        metrics=score["metrics"],
        contrast=score["contrasts"],
        results=score["per_face"],
        count=score["families"],
        letters=config["letters"],
        seed=config["seed"],
        guide=config["guide"],
        steps=config["steps"],
        controls=score["controls"],
    )


def build(root):
    shapes = json.loads((root / "elastic-test/structures.json").read_text())
    data = {k: group(root, k) for k in ["test", "final", "extra"]}
    write_page(root, "kana", dict(groups=data, guard=shapes, changes=TWEAK, letters=QUERY))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=ROOT)
    build(**vars(ap.parse_args()))
