"""Which changes survive producing and reprinting a cubic font?"""

from argparse import ArgumentParser
from pathlib import Path
from time import monotonic

import numpy as np

from atlas_notice import copy
from cubic import build_otf
from panel_context import read_json, write, PLATES
from kana_atlas import load
from kana_data import QUERY, PANEL, positions, index, read, properties, OFFER
from metrics import compare
from panel_estimate import averages, stats, METHODS
from print_data import Face
from score_rules import measures
from sources import ROOT, hash_of


def stamps(root, split, ref):
    src = root / ("panel-" + split)
    plan = read_json(src / "plan.json")
    assert plan["split"] == split and plan["sequence"] == QUERY and plan["refs"][ref] == PLATES[ref]
    bank = src / (ref + ".npz")
    assert hash_of(bank) == plan["files"][ref]
    return plan, bank


def generate(root, split, ref, methods, variant, reuse, folder):
    start = monotonic()
    folder.mkdir(parents=True, exist_ok=True)
    src, bank = stamps(root, split, ref)
    atlas = load(root)
    credit = copy(root, folder)
    table = read_json(root / ("panel-" + split) / "plan.json")
    prior = np.asarray(atlas.design.cfg["prior"], dtype=np.float32)
    outlines = {}
    for how in methods:
        with np.load(bank) as state:
            goals = state[how]
            mix = state[how + "_mixture"]
        volumes = []
        for i, name in enumerate(table["faces"]):
            slug = f"{ref}-{how}-{i:02}"
            filename = folder / (slug + ".otf")
            listing = filename.with_suffix(".json")
            setup = dict(
                source=src["files"][ref],
                index=i,
                kind=how,
                model=atlas.version,
                design=name,
                curve=variant,
            )
            if reuse and listing.is_file() and filename.is_file():
                finish = read_json(listing)
                assert setup == finish["settings"] and hash_of(filename) == finish["sha"]
            else:
                items = []
                glyphs = {}
                for c, v, w in zip(QUERY, goals[i], mix[i], strict=True):
                    logits = np.log(np.maximum(w.astype(float), 1.0e-30)) - np.log(prior)
                    shape, note = atlas.write(c, v, logits, variant=variant)
                    glyphs[ord(c)] = shape
                    items.append(note)
                filename.write_bytes(build_otf(glyphs, "Ink Lab Kana Study " + slug, credit))
                finish = dict(settings=setup, sha=hash_of(filename), items=items)
                write(listing, finish)
            volumes.append(dict(file=filename.name, sha=finish["sha"], manifest=hash_of(listing)))
        outlines[how] = volumes
        print(split, ref, how, len(volumes), round(monotonic() - start, 2), flush=True)
    write(
        folder / "edition.json",
        dict(
            inputs=src["files"][ref],
            split=split,
            letters=QUERY,
            refs=PLATES[ref],
            variant=variant,
            inventory=outlines,
            license=hash_of(folder / "Training-OFL.txt"),
        ),
    )


def draw(folder, method, inventory):
    images = []
    for item in inventory["inventory"][method]:
        path = folder / item["file"]
        assert item["sha"] == hash_of(path)
        assert item["manifest"] == hash_of(path.with_suffix(".json"))
        face = Face(path)
        line = np.stack([face.draw(c) for c in QUERY])
        assert np.all(np.max(line, axis=(-1, -2)) >= 128)
        images.append(line)
    return np.stack(images)


def score(root, split, ref, folder):
    from blocks import load_weights
    from kana_reader import load as load_reader, spelling
    from style_rank import Reader, features, unit

    info = read_json(folder / "edition.json")
    plan, _ = stamps(root, split, ref)
    assert plan["files"][ref] == info["inputs"]
    source = read(root)
    ids = positions(split)
    refs = PLATES[ref]
    g = index(QUERY)
    # Witness letters for style matching are held out of both generation
    # and query here. Use the same 36 others across all four panels.
    other = "".join(c for c in OFFER if c not in "".join(PLATES.values()))
    assert not set(other) & set(QUERY + refs) and len(other) > 20
    reader = load_reader(root)
    style_file = root / "style-rank/model.safetensors"
    judge = load_weights(Reader(), style_file, "cpu")
    proto = unit(np.stack([features(judge, source[i, index(other)]).mean(0) for i in ids]))
    target = np.stack([source[i, g] for i in ids])
    expected = properties(target)
    scale = load(root).rules.scale[g]
    summary = {}
    comparisons = {}
    prints = {}
    n = len(ids)
    groups = {}
    for method in ["truth", *info["inventory"]]:
        actual = target if method == "truth" else draw(folder, method, info)
        if method != "truth":
            prints[method] = actual
        sample = actual.reshape(-1, 128, 128)
        x = properties(actual)
        scores = compare(sample, target.reshape(-1, 128, 128))
        labels = spelling(reader, sample).reshape(n, -1)
        vectors = features(judge, sample).reshape(n, len(QUERY), -1)
        sims = vectors @ proto.T
        style = sims.argmax(-1)
        same = style == np.arange(n)[:, None]
        letters = labels == np.array(list(QUERY))[None, :]
        fields = measures(x, expected, scale)
        fields.update(
            {k: scores[k].reshape(n, -1).mean(1) for k in ("iou", "combined", "pixel_mae")}
        )
        fields.update(
            recognized=letters.mean(1),
            style=same.mean(1),
            series=sims.mean(1).argmax(1) == np.arange(n),
            similarity=sims[np.arange(n), :, np.arange(n)].mean(1),
        )
        overall = groups[method] = averages(fields, PANEL[split])
        summary[method] = stats(overall)
        if method != "truth":
            comparisons[method] = stats(overall, groups["base"])
        print(
            split,
            ref,
            method,
            *(
                round(overall[k].mean(), 5)
                for k in ["mae", "ink_pp", "iou", "combined", "recognized", "style", "similarity"]
            ),
            flush=True,
        )
    np.savez_compressed(folder / "prints.npz", **prints)
    write(
        folder / "summary.json",
        dict(
            edition=hash_of(folder / "edition.json"),
            reader=hash_of(root / "kana-reader/model.safetensors"),
            style=hash_of(style_file),
            others=other,
            metrics=summary,
            changes=comparisons,
            groups={k: {m: q.tolist() for m, q in t.items()} for k, t in groups.items()},
            prints=hash_of(folder / "prints.npz"),
        ),
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--split", choices=["val", "test", "extra", "final"], nargs="+", default=["val"])
    p.add_argument("--refs", choices=list(PLATES), nargs="+", default=["four"])
    p.add_argument("--methods", choices=METHODS, nargs="+", default=METHODS)
    p.add_argument("--curve", choices=["gentle", "shape"], default="gentle")
    p.add_argument("--generate", action="store_true")
    p.add_argument("--score", action="store_true")
    p.add_argument("--reuse", action="store_true")
    a = p.parse_args()
    if not (a.generate or a.score) or a.methods[0] != "base":
        p.error("need base and --generate or --score")
    for split in a.split:
        for ref in a.refs:
            dest = a.root / ("panel-" + split) / (ref + "-" + a.curve)
            if a.generate:
                generate(a.root, split, ref, a.methods, a.curve, a.reuse, dest)
            if a.score:
                score(a.root, split, ref, dest)
