"""Budgets for style transfer, legacy comparisons, independently trained probes."""

import argparse
import json
from pathlib import Path
import time

import numpy as np

from identity import Retrieval
from legacy import FONTS
from metrics import compare, optical, interval
from print_data import indices, matrix, CHARS
from sources import ROOT, FACES, hash_of
from type_reader import open_reader, measure

PRIMARY = [
    "anchor",
    "calibrated",
    "closest",
    "adjusted",
    "press",
    "flow",
    "refined",
    "mixed",
    "control",
    "warp",
    "overlap",
    "budget",
    "budget32",
    "target",
]


def read(f):
    return json.loads(f.read_text())


def frames(root, name, split):
    first = root / ("press-" + split)
    cff = root / ("press-proof-" + split)
    more = root / ("press-mixed-" + split)
    meta = read(first / (name + ".json"))
    proof = read(cff / (name + ".json"))
    extras = read(more / (name + ".json"))
    assert meta["signature"]["model"] == hash_of(root / "press/model.safetensors")
    for check in [proof, extras]:
        if check["archive"]:
            assert hash_of(root / check["archive"]["path"]) == check["archive"]["sha256"]
    chars = meta["chars"]
    assert proof["chars"] == chars
    ix = indices(chars)
    kanji = np.array([ord(c) >= 0x3400 for c in chars])
    assert np.array_equal(kanji, np.arange(len(chars)) < sum(kanji))
    cuts = {}
    with np.load(first / (name + ".npz")) as z:
        assert np.array_equal(ix, z["idx"])
        for k in [
            "anchor",
            "calibrated",
            "closest",
            "adjusted",
            "press",
            "flow",
            "refined",
            "mixed",
        ]:
            cuts[k] = z[k]
    with np.load(cff / (name + ".npz")) as z:
        assert np.array_equal(ix, z["idx"])
        for k in ["control", "warp", "overlap", "budget", "blend"]:
            cuts[k] = z[k]
    with np.load(more / (name + ".npz")) as z:
        assert np.array_equal(ix[~kanji], z["idx"])
        cuts["budget32"] = z["budget"]
    cuts["target"] = matrix(root, name)[ix, ..., 0]
    if name in FONTS:
        assert "".join(c for c in chars if ord(c) >= 0x3400) == CHARS["test"]
        with np.load(root / "legacy" / (name + ".npz")) as z:
            assert np.array_equal(z["ids"], ix[kanji])
            for k in ["standard", "probes", "flow"]:
                cuts["legacy_" + k] = z[k]
    return chars, kanji, cuts, meta, proof, extras


def scoped(key, kanji):
    return (
        kanji if key.startswith("legacy_") else ~kanji if key == "budget32" else np.ones_like(kanji)
    )


def lean(row):
    return {
        k: row[k]
        for k in ("iou", "combined", "area_pp", "pixel_mae", "center", "counter_pp", "face_pp")
    }


def fixed_set(root, split, name):
    a = read(root / ("press-" + split) / (name + ".json"))["metrics"]
    b = read(root / ("press-proof-" + split) / (name + ".json"))["metrics"]
    more = read(root / ("press-mixed-" + split) / (name + ".json"))["metrics"]
    return {**a, **b, "budget32": more["budget"]}


def audit(root, folder, reader, probes, split, name):
    chars, kanji, cuts, meta, proof, extras = frames(root, name, split)
    baseline = fixed_set(root, split, name)
    items = {}
    results = {}
    family = "Mincho" in name or name == "ipaexm"
    for method, z in cuts.items():
        select = scoped(method, kanji)
        script = kanji[select]
        target = cuts["target"][select]
        which = "".join(c for c, m in zip(chars, select, strict=True) if m)
        values = lean(compare(z, target) | optical(z, target))
        if name in FONTS and method in [
            "legacy_flow",
            "legacy_standard",
            "anchor",
            "calibrated",
            "refined",
            "overlap",
            "budget",
            "target",
        ]:
            values.update(reader.top(z, which))
        if (
            name in FONTS + FACES["final"]
            and script.any()
            and method
            in [
                "legacy_flow",
                "legacy_standard",
                "anchor",
                "calibrated",
                "adjusted",
                "refined",
                "overlap",
                "budget",
                "target",
            ]
        ):
            for label, probe in zip(["style", "stress"], probes, strict=True):
                pred = measure(probe, z[script])
                q = np.full(len(z), np.nan)
                q[script] = pred
                values[label + "_positive"] = q
                values[label] = np.where(script, (q >= 0.5) == family, np.nan)
        # Measures with an incompatible domain are never counted as zero.
        for key, sub in [("kanji", script), ("kana", ~script)]:
            if not sub.any():
                continue
            row = {
                k: round(float(v[sub].mean()), 6)
                for k, v in values.items()
                if np.isfinite(v[sub]).all()
            }
            r = dict(n=int(sub.sum()), **row)
            if method in baseline:
                for v in ["iou", "combined", "area_pp"]:
                    assert abs(r[v] - baseline[method][key][v]) < 2.0e-6, (name, method, key, v)
            results.setdefault(key, {})[method] = r
        for k, v in values.items():
            column = np.full(len(chars), np.nan, dtype="float32")
            column[select] = v
            items[method + "_" + k] = column
    np.savez_compressed(folder / (name + ".npz"), chars=np.array(list(chars)), **items)
    result = dict(
        split=split,
        chars=chars,
        kanji=results["kanji"],
        kana=results["kana"],
        content=meta["params"]["content"],
        first=meta["params"]["first"],
        selection=proof["profiles"],
        selected32=extras["profiles"],
        archives=[x["archive"] for x in [proof, extras]],
    )
    return result


def aggregate(records, part):
    out = {}
    for k in set.intersection(*(set(r[part]) for r in records)):
        examples = [r[part][k] for r in records]
        out[k] = {
            field: round(float(np.mean([r[field] for r in examples])), 6)
            for field in sorted(set.intersection(*(set(r) for r in examples)))
            if field != "n"
        }
    return dict(
        n=sum(r[part]["budget"]["n"] for r in records),
        cuts=len(records),
        scores=dict(sorted(out.items())),
    )


def paired(folder, names, group):
    keys = [
        ("refined", "calibrated"),
        ("budget", "calibrated"),
        ("budget", "refined"),
        ("budget", "overlap"),
        ("budget32", "budget"),
        ("mixed", "refined"),
        ("budget", "legacy_flow"),
        ("budget", "control"),
    ]
    diffs = {}
    codes = {}
    for name in names:
        with np.load(folder / (name + ".npz")) as f:
            cols = f["chars"]
            for part, choose in [
                ("kanji", [ord(c) >= 0x3400 for c in cols]),
                ("kana", [ord(c) < 0x3400 for c in cols]),
            ]:
                for a, b in keys:
                    for metric in ["iou", "area_pp", "combined"]:
                        x = a + "_" + metric
                        y = b + "_" + metric
                        if x not in f or y not in f:
                            continue
                        d = f[x] - f[y]
                        chosen = np.isfinite(d) & choose
                        if not chosen.any():
                            continue
                        key = part + "_" + a + "-" + b + "_" + metric
                        unit = name.rsplit("-", 1)[0] if group == "family" else name
                        diffs.setdefault(key, {}).setdefault(unit, []).append(d[chosen].mean())
                        for ch, val in zip(cols[chosen], d[chosen], strict=True):
                            codes.setdefault(key, {}).setdefault(ch, []).append(val)
    out = {}
    for k, rows in sorted(diffs.items()):
        table = rows if group == "family" else codes[k]
        values = np.asarray([np.mean(v) for v in table.values()], dtype="float64")
        out[k] = dict(
            unit=group, n=len(values), delta=round(float(values.mean()), 6), ci=interval(values)
        )
    return out


def run(root, reuse):
    folder = root / "press-assessment"
    folder.mkdir(exist_ok=True)
    tic = time.monotonic()
    reader = Retrieval(root)
    probes = [open_reader(root, b) for b in (False, True)]
    faces = {}
    for split in ["test", "final"]:
        for name in FACES[split]:
            cache = folder / (name + ".json")
            if reuse and cache.exists():
                row = read(cache)
            else:
                row = audit(root, folder, reader, probes, split, name)
                cache.write_text(json.dumps(row, indent=1, ensure_ascii=False) + "\n")
            faces[name] = row
            print(
                name,
                *(row["kanji"]["budget"].get(k) for k in ["iou", "combined", "stress"]),
                round(time.monotonic() - tic, 1),
                flush=True,
            )
    datasets = {"biz": FONTS, "test": FACES["test"], "ipa": FACES["final"]}
    out = {}
    for key, names in datasets.items():
        rows = [faces[k] for k in names]
        out[key] = {part: aggregate(rows, part) for part in ("kanji", "kana")}
        out[key]["paired"] = paired(folder, names, "family" if key == "test" else "character")
    data = dict(sets=out, faces=faces)
    (folder / "summary.json").write_text(
        json.dumps(data, ensure_ascii=False, allow_nan=False, indent=1) + "\n"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--reuse", action="store_true")
    run(**vars(p.parse_args()))
