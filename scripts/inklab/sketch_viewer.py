"""Offline editable ink-law specimens, before vector fitting."""

import argparse
import json
from pathlib import Path

import numpy as np
from archive_viewer import strip
from pen_draft import NOTICE
from score_nib import inputs
from sources import ROOT
from viewer import write_page, pack_json


def subset(src, split, chars):
    # No output-dependent selection. Use every kana sample. Thin kanji by
    # position and retain the specimen panel of characters reserved for demos.
    if split == "show" or src == "hand":
        return np.arange(len(chars))
    kanji = np.where([ord(c) >= 0x3400 for c in chars])[0]
    marks = np.where([ord(c) < 0x3400 for c in chars])[0]
    take = kanji[np.linspace(0, len(kanji) - 1, 64, dtype=int)]
    return np.sort(np.concatenate([take, marks]))


def examples(path, src, split, brush):
    chars, _, orig = inputs(path / (src + ".npz"))
    laws = np.load(path / (src + "-laws.npz"))["data"]
    selected = subset(src, split, chars)
    breaks = np.r_[0, np.cumsum(list(map(len, orig)))]
    assert breaks[-1] == laws.shape[1]
    tables = {}
    methods = ["raw", "plan", "nib", "sweep", "curve", "hybrid"]
    if brush:
        methods += ["brush", "brush2"]
    methods += ["target"]
    for kind in ("gothic", "mincho"):
        with np.load(path / (src + "-" + kind + ".npz")) as z:
            tables[kind] = {k: z[k][selected] for k in [*methods, "label_ids"]}
            for k in methods:
                for name in ["iou", "combined", "retrieve"]:
                    tables[kind][k + "_" + name] = z[k + "_" + name][selected]
    packed = (np.rint(laws * 10000) / 10000).astype("float64").round(4)
    rows = []
    for j, i in enumerate(selected):
        fields = {}
        for kind, z in tables.items():
            scores = {
                k: [
                    float(z[k + "_iou"][j]),
                    bool(z[k + "_combined"][j]),
                    bool(z[k + "_retrieve"][j]),
                ]
                for k in methods
            }
            fields[kind] = dict(scores=scores, ink=strip([z[k][j] for k in methods]))
        rows.append(
            dict(
                c=chars[i],
                group=split,
                id=int(z["label_ids"][j]),
                law=pack_json(packed[:, breaks[i] : breaks[i + 1]].tolist()),
                **fields,
            )
        )
    return methods, rows


def run(root, brush=False):
    records = {}
    scores = {}
    for name in ["kanjivg", "tomoe", "hand"]:
        records[name] = []
        for k in ["show", "test"]:
            path = root / (("pens-brush-" if brush else "pens-") + k)
            methods, part = examples(path, name, k, brush)
            records[name] += part
            if k == "test":
                report = json.loads((path / "summary.json").read_text())[name]
                scores[name] = {cut: doc["scores"] for cut, doc in report.items()}
    write_page(root, "sketch", dict(rows=records, methods=methods, metrics=scores, notices=NOTICE))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--brush", action="store_true")
    run(**vars(p.parse_args()))
