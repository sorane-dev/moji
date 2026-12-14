"""Spacing after contour generation, with external proof through HarfBuzz.

Compare changes to metrics and changes to the absolute whitespace outside
each newly generated shape. A spacing estimate cannot recover the advance
and both outside margins simultaneously if a generated letter is too wide.
"""

import argparse
import json
from pathlib import Path
from collections import defaultdict

import numpy as np
import uharfbuzz as hb

from atlas_draft import synthesize
from atlas_notice import copy
from bearings import baseline, calibrate, describe, integer_shift, predict, safe
from bearings_data import read, TEST, PROBES, QUERY, group, fetch, layout
from cubic import build_otf
from kana_atlas import load
from kana_data import files
from letter import raster
from print_data import Face, KANA
from setting import proofs
from sources import ROOT, hash_of
from train_bearings import costs


def check(blob, text, metrics):
    font = hb.Font(hb.Face(blob))
    assert font.face.upem == 1000
    rows = []
    for j in (0, 1):
        ids, a = layout(font, text, j)
        gid, b = layout(font, text, j, True)
        assert np.array_equal(ids, gid) and ids.min() > 0
        assert np.all(a[:, 0] == 1000) and np.all(a[:, 1] == (880 if j else 0))
        changes = b - a
        for row, d in zip(metrics, changes, strict=True):
            assert tuple(d) == integer_shift(row[j])[::-1]
        rows.append(np.stack([changes[:, 1], changes[:, 0] - changes[:, 1]], 1))
    return np.stack(rows, 1)


def generate(root, folder):
    artist = load(root)
    all_files = files(root)
    variations = fetch(root, False)
    author = copy(root, folder)
    assert not set(PROBES) & set(QUERY)
    for i, name in enumerate(TEST):
        file = all_files[name]
        refs = np.stack([Face(file).draw(c) for c in PROBES])
        # The companion is sampled at the same four characters, nothing else.
        supplied = calibrate(file, PROBES, alternate=variations.get(name))
        shapes, _, _, _, _ = synthesize(artist, QUERY, PROBES, refs, {})
        x = raster([shapes[ord(c)] for c in QUERY])
        generic = predict(root, QUERY, x)
        fitted = predict(root, QUERY, x, supplied)
        table = {}
        bbox = []
        for j in (0, 1):
            reprs, _ = describe(x, QUERY, j)
            bbox.append(safe(reprs, baseline(reprs, supplied[j])))
        table["bbox"] = np.stack(bbox, 1)
        table["full"] = np.zeros_like(generic)
        table["generic"] = generic
        table["fitted"] = fitted
        path = folder / f"InkLabSpacing-{i:02}.otf"
        for mode in table:
            blob = build_otf(
                shapes,
                "Ink Lab Spacing " + str(i + 1),
                author,
                positions=dict(zip(map(ord, QUERY), table[mode], strict=True)),
            )
            table[mode] = check(blob, QUERY, table[mode])
            if mode == "fitted":
                path.write_bytes(blob)
        saved = Face(path)
        assert all(np.array_equal(saved.draw(c), r) for c, r in zip(QUERY, x, strict=True))
        np.savez_compressed(folder / (name + ".npz"), ink=x, **table)
        out = folder / name
        out.mkdir(exist_ok=True)
        preview = proofs(out, path, "くれゆくもりをココロヲ", 96)
        (out / "report.json").write_text(json.dumps(preview, indent=1) + "\n")
        print(name, hash_of(path)[:10], "four layouts checked", flush=True)


def score(folder, root):
    ix = [KANA.index(c) for c in QUERY]
    results = {}
    for name in TEST:
        with np.load(folder / (name + ".npz")) as f, read(root, name) as d:
            target = d["adjust"][:, ix]
            source = d["ink"][:, ix]
            review = {}
            for j, axis in enumerate(["h", "v"]):
                actual, _ = describe(source[j], QUERY, j)
                draft, _ = describe(f["ink"], QUERY, j)
                v = review[axis] = {}
                for key in ["full", "bbox", "generic", "fitted"]:
                    want = target[j]
                    pos = f[key][:, j]
                    v[key] = dict(
                        shift=costs(pos, want),
                        gap=costs(draft[..., 0] * 1000.0 + pos, actual[..., 0] * 1000.0 + want),
                        envelope=costs(
                            (draft[..., 0] + draft[..., 25]) * 1000.0 + pos,
                            (actual[..., 0] + actual[..., 25]) * 1000.0 + want,
                        ),
                    )
            results[name] = review
    groups = defaultdict(list)
    for name in TEST:
        groups[group(name)].append(name)
    means = {}
    for axis in ("h", "v"):
        means[axis] = {}
        for method in ["full", "bbox", "generic", "fitted"]:
            row = {}
            for query, metric in [
                ("shift", "advance"),
                ("shift", "pair"),
                ("gap", "pair"),
                ("envelope", "pair"),
            ]:
                grouped = [
                    np.mean([results[k][axis][method][query][metric] for k in names])
                    for names in groups.values()
                ]
                row[query + "_" + metric] = round(float(np.mean(grouped)), 5)
            print(axis, method, row, flush=True)
            means[axis][method] = row
    info = dict(letters=QUERY, refs=PROBES, styles=TEST, means=means, individual=results)
    (folder / "summary.json").write_text(json.dumps(info, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--measure", action="store_true")
    a = p.parse_args()
    out = a.root / "bearings-drafts"
    out.mkdir(exist_ok=True)
    if not a.measure:
        generate(a.root, out)
    score(out, a.root)
