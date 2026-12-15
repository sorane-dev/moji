"""Materialize the unmerged CFF layers of a first draft for controlled studies.

The cache contains only predicted geometry and predictions' provenance.
It is checked against the previously published, flattened OpenType font.
"""

from argparse import ArgumentParser
from pathlib import Path
from time import monotonic
from types import SimpleNamespace
import json
import zlib

import numpy as np

from loop_custom import bottom_up, drawing
from pieces_data import STYLES
from role_notice import notices
from score_loops import predictions, freeze
from sources import ROOT, hash_of


def read(path):
    return json.loads(path.read_text())


def encode(results):
    def layer(group):
        return [(s, p.tolist()) for s, p in group]

    return zlib.compress(
        json.dumps(
            [[list(map(layer, forms)), meta] for forms, meta in results],
            separators=(",", ":"),
            allow_nan=False,
            ensure_ascii=False,
        ).encode(),
        6,
    )


def decode(x):
    rows = json.loads(zlib.decompress(x))

    def group(rings):
        return [(tuple(s), np.array(p, float)) for s, p in rings]

    return [(list(map(group, part)), meta) for part, meta in rows]


def folder(root, split, style):
    return root / ("optical-" + split) / style


def fetch(root, split, style):
    base = folder(root, split, style)
    cfg = read(base / "portions.json")
    assert cfg["manifest"] == hash_of(base / "manifest.json")
    assert cfg["drafts"] == hash_of(base / "portions.bin")
    doc = read(base / "manifest.json")
    data = decode((base / "portions.bin").read_bytes())
    assert len(data) == len(doc["chars"])
    assert all(meta == q["ports"] for (_, meta), q in zip(data, doc["notes"], strict=True))
    return data, doc, cfg


def collect(root, split, style):
    from tempfile import TemporaryDirectory

    t = monotonic()
    base = folder(root, split, style)
    cfg = read(base / "manifest.json")
    db, raw, _, recipe = predictions(root, split, style)
    assert "".join(db["chars"]) == cfg["chars"] and cfg["guide"] == recipe["sha"]
    lib = drawing(root, style)
    with np.load(root / ("tree-" + split) / "backoff.npz") as f:
        stages, index = f["stages"], f["index"]
    assert np.array_equal(stages[index, STYLES.index(style)], raw)
    work = SimpleNamespace(
        units=[SimpleNamespace(**x) for x in recipe["units"]],
        dep={i: x["sources"] for i, x in enumerate(recipe["units"]) if x["sources"]},
        index=index,
    )
    records = bottom_up(lib, work, stages, style, "optical", 1.25)
    path = base / "portions.bin"
    blob = encode(records)
    items = decode(blob)
    paper = {
        ord(ch): [r for part in groups for r in part]
        for ch, (groups, _) in zip(cfg["chars"], items, strict=True)
    }
    with TemporaryDirectory(dir=base) as tmp:
        new = freeze(Path(tmp), style, "optical", paper, cfg, notices(root, Path(tmp)))
        old = cfg["fonts"]["optical"]
        assert old == new and old["sha"] == hash_of(base / old["path"]), (old["sha"], new["sha"])
    path.write_bytes(blob)
    rev = dict(
        manifest=hash_of(base / "manifest.json"),
        drafts=hash_of(path),
        style=style,
        split=split,
        n=len(items),
    )
    (base / "portions.json").write_text(json.dumps(rev, indent=1) + "\n")
    fetch(root, split, style)
    print("verified", rev, round(monotonic() - t, 1), flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--split", choices=["val", "test"], default="val")
    p.add_argument("--style", choices=STYLES, required=True)
    collect(**vars(p.parse_args()))
