"""Select a correction on validation, then pair OpenType results by character.

Both weights, the set of available input characters, and the saved CFF
programs are checked before computing any contrast. Resample characters,
keeping styles, methods and errors paired.
"""

from argparse import ArgumentParser
import json
from pathlib import Path

import numpy as np

from counterform_edit import METHODS, SELECTED
from pieces_data import STYLES
from rays_inventory import VECTOR_MODE
from sources import ROOT, hash_of

METRICS = "iou right robust gap_error merged split lost added lost_counter extra_counter cross_error".split()
CRITERION = {"iou": 1.0, "robust": 0.35, "right": 0.15}
SEED = 751912
DRAWS = 3000


def read(path):
    return json.loads(path.read_text())


class Shelf:
    def __init__(self, root):
        self.root = root
        source = root / "tree-data/corpus.json"
        self.corpus = hash_of(source)
        self.data = read(source)["splits"]
        self.split = {}
        self.files = {}

    def get(self, folder, split, alias=None):
        base = self.split.setdefault(split, {})
        data = self.data[split]
        full = "".join(row[0] for row in data)
        pairs = []
        manifest = []
        for style in STYLES:
            p = self.root / folder / style
            doc = read(p / "manifest.json")
            score = read(p / "report.json")
            assert score["corpus"] == self.corpus
            assert doc["chars"] == full and doc["ids"] == [x[1] for x in data]
            assert doc["style"] == style and doc["split"] == split
            assert score["manifest"] == hash_of(p / "manifest.json") and score["scores"] == hash_of(
                p / "scores.npz"
            )
            if "inventory" in doc:
                assert doc["mode"] == VECTOR_MODE
                assert doc["inventory"] == hash_of(self.root / "rays" / style / "inventory.json")
                for kind, link in doc["weights"].items():
                    where = self.root / ("rays-model" if kind == "profile" else "rays-plain")
                    assert link["model"] == hash_of(where / "model.safetensors")
                    assert link["config"] == hash_of(where / "config.json")
            if "correction" in doc:
                assert doc["correction"]["model"] == hash_of(
                    self.root / "counterform/model.safetensors"
                )
            if "revision" in doc:
                assert doc["revision"] == hash_of(self.root / "counterform/model.safetensors")
            for method, info in doc["fonts"].items():
                assert hash_of(p / info["path"]) == info["sha"]
            self.files[folder + "/" + style] = dict(
                scores=score["scores"],
                manifest=score["manifest"],
                fonts={key: v["sha"] for key, v in doc["fonts"].items()},
            )
            manifest.append(doc)
            with np.load(p / "scores.npz") as f:
                pairs.append(dict(f))
        assert manifest[0]["fonts"].keys() == manifest[1]["fonts"].keys()
        for key in [*manifest[0]["fonts"], "tree"]:
            name = alias.get(key, key) if alias else key
            if name is None:
                continue
            values = np.stack(
                [np.stack([x[key + "_" + k] for k in METRICS], 1) for x in pairs], 1
            ).astype(float)
            valid = np.stack([x[key + "_valid"] for x in pairs], 1)
            assert values.shape == (len(data), len(STYLES), len(METRICS))
            assert np.array_equal(valid, np.isfinite(values[:, :, 0]))
            if name in base:
                np.testing.assert_allclose(values, base[name], rtol=0, atol=0, equal_nan=True)
            else:
                base[name] = values
        return manifest


def table(data, keys, mask=None):
    rows = {}
    for k in keys:
        x = data[k].copy()
        if mask is not None:
            x[~mask] = np.nan

        def describe(v):
            return dict(
                n=int(np.isfinite(v[..., 0]).sum()),
                reader=int(np.isfinite(v[..., 1]).sum()),
                **{
                    f: float(z)
                    for f, z in zip(
                        METRICS, np.nanmean(v.reshape(-1, len(METRICS)), 0), strict=True
                    )
                },
            )

        row = describe(x)
        row["criterion"] = sum(row[h] * v for h, v in CRITERION.items())
        row["styles"] = {style: describe(x[:, i]) for i, style in enumerate(STYLES)}
        rows[k] = row
    return rows


def select(rows):
    return max(METHODS, key=lambda k: (rows[k]["criterion"], k == "contour"))


def choice(shelf):
    shelf.get("fixed-val", "val")
    shelf.get("motion-val", "val")
    a = table(shelf.split["val"], ["optical", "narrow", "separate", "open", *METHODS])
    assert select(a) == SELECTED
    rename = {k: "raw_" + k for k in [*METHODS, "tree"]}
    shelf.get("rays-sweep", "val", rename)
    b = table(shelf.split["val"], ["center", "regress", "affine", *[rename[k] for k in METHODS]])
    core = {k: b[rename[k]] for k in METHODS}
    assert select(core) == VECTOR_MODE
    return dict(
        criterion=CRITERION,
        policies=METHODS,
        spacing=SELECTED,
        vector=select(core),
        image=a,
        outline=b,
    )


def contrast(data, mask, settings):
    values = []
    for a, b in settings:
        both = data[a] - data[b]
        assert np.array_equal(np.isfinite(data[a][mask]), np.isfinite(data[b][mask]))
        both[~mask] = np.nan
        values.append(both)
    z = np.stack(values, 2)
    valid = mask.any(1)
    sums = np.nansum(z[valid], 1).reshape(int(valid.sum()), -1)
    counts = np.isfinite(z[valid]).sum(1).reshape(sums.shape)
    keep = len(sums)
    estimate = sums.sum(0) / counts.sum(0)
    draws = np.random.default_rng(SEED).multinomial(keep, np.ones(keep) / keep, DRAWS).astype(float)
    boot = (draws @ sums) / (draws @ counts.astype(float))
    comparison = {}
    stats = np.stack([estimate, *np.quantile(boot, [0.025, 0.975], axis=0), counts.sum(0)], 1)
    for (name, ref), group in zip(
        settings, stats.reshape(len(settings), len(METRICS), 4), strict=True
    ):
        comparison[name + "-" + ref] = {
            k: dict(mean=m, interval=[lo, hi], n=int(n))
            for k, (m, lo, hi, n) in zip(METRICS, group, strict=True)
        }
    return dict(characters=keep, cases=int(mask.sum()), paired=comparison)


def study(root, selection, runtime=False):
    shelf = Shelf(root)
    c = shelf.get("interactions-test", "test")
    if runtime:
        shelf.get("spacing-test", "test", {"spacing": SELECTED})
    a = selection["spacing"]
    b = selection["vector"]
    raw = shelf.get("rays-test", "test", {k: "raw_" + k for k in [*METHODS, "tree"]})
    data = shelf.split["test"]
    pure = "raw_" + b
    all_rows = np.ones(data["optical"].shape[:2], bool)
    replace = np.stack([m["eligible"] for m in c], axis=1)
    mask = np.isfinite(data["center"][:, :, 0])
    np.testing.assert_array_equal(np.isfinite(data[pure][:, :, 0]), mask)
    examples = np.zeros((*mask.shape, 2), int)
    groups = np.zeros_like(examples)
    for j, m in enumerate(raw):
        examples[m["order"], j] = m["counts"]
        groups[m["order"], j] = m["groups"]
    assert np.array_equal((examples > 0).all(2), mask)
    img = ["optical", "separate", "contour", a]
    keys = [
        "center",
        "regress",
        "affine",
        "plain",
        *dict.fromkeys(["raw_contour", pure]),
        "tree",
        "optical",
        a,
    ]
    comp = [(pure, k) for k in ("center", "regress", "affine", "tree", "optical")] + [
        (pure, "plain")
    ]
    for k in ["iou", "right", "robust"]:
        np.testing.assert_equal(
            data["raw_tree"][:, :, METRICS.index(k)][mask],
            data["tree"][:, :, METRICS.index(k)][mask],
        )
    image = contrast(data, all_rows, [(a, "optical"), (a, "separate"), ("contour", "optical")])
    image.update(rows=table(data, img), eligible=table(data, img, replace))
    vector = contrast(data, mask, comp)
    axis = np.array([row[1][0] for row in shelf.data["test"]])[:, None]
    conditions = {
        "single": examples.min(2) == 1,
        "repeated": examples.min(2) > 1,
        "well_supported": examples.min(2) >= 5,
        "left": axis == "⿰",
        "top": axis == "⿱",
    }
    vector.update(
        rows=table(data, keys, mask),
        subsets={
            kind: table(data, ["center", "regress", pure, "optical"], mask & eligible)
            for kind, eligible in conditions.items()
            if (mask & eligible).any()
        },
    )
    networks = {}
    for k in ["counterform", "rays-model", "rays-plain"]:
        p = root / k
        networks[k] = dict(
            stamp=hash_of(p / "model.safetensors"),
            config=read(p / "config.json"),
            best=read(p / "best.json"),
        )
    source = {style: read(root / "counterform-data" / style / "config.json") for style in STYLES}
    return dict(
        image=image,
        vector=vector,
        corpus=shelf.corpus,
        files=shelf.files,
        networks=networks,
        source=source,
    )


def run(root, out, select_only, reserve):
    shelf = Shelf(root)
    v = choice(shelf)
    doc = dict(selection=v, files=shelf.files, random=SEED, draws=DRAWS)
    print("validation", v["spacing"], v["vector"], flush=True)
    if not select_only:
        doc["primary"] = study(root, v, True)
        if reserve:
            doc["reserve"] = study(root / "reserve", v)
    path = out or root / ("choice-pairs.json" if select_only else "study-pairs.json")
    path.write_text(json.dumps(doc, indent=1, ensure_ascii=False, allow_nan=False) + "\n")
    print(path, hash_of(path))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument("--select-only", action="store_true")
    p.add_argument("--reserve", action="store_true")
    run(**vars(p.parse_args()))
