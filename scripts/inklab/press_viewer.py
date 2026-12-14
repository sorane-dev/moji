"""Inspectable optical transfer examples with the original character splits."""

import argparse
import json
from pathlib import Path
import numpy as np
from archive_viewer import strip
from legacy import FONTS
from press_summary import frames, scoped
from print_data import REF, KREF, matrix
from sources import ROOT, FACES
from viewer import write_page, read


def specimen(root, name, split, meta, extension):
    chars, kanji, cuts, *_ = frames(root, name, split)
    columns = ["anchor", "calibrated", "adjusted", "refined", "overlap", "budget", "target"]
    if name in FONTS:
        columns.insert(1, "legacy_flow")
    positions = np.flatnonzero(kanji)
    selected = np.r_[
        positions[np.linspace(0, len(positions) - 1, 52, dtype=int)], np.flatnonzero(~kanji)
    ]
    ix = {k: np.cumsum(scoped(k, kanji)) - 1 for k in cuts}
    examples = []
    with np.load(root / "press-assessment" / (name + ".npz")) as stats:
        assert "".join(stats["chars"]) == chars
        for i in selected:
            keys = (
                columns
                if kanji[i]
                else [k for k in columns if not k.startswith("legacy_")][:-1]
                + ["mixed", "budget32", "target"]
            )
            im = strip([cuts[k][ix[k][i]] for k in keys])
            scores = {
                k: [
                    round(float(stats[k + "_" + m][i]), 4)
                    for m in ("iou", "area_pp", "combined", "counter_pp")
                ]
                for k in keys
            }
            examples.append(
                dict(text=chars[i], kana=not bool(kanji[i]), columns=keys, image=im, scores=scores)
            )
    probes = [strip(matrix(root, name)[a : a + 8, ..., 0]) for a in range(0, 32, 8)]
    return dict(
        rows=examples,
        probes=probes,
        signature=extension[name],
        source=meta["content"],
        neighbor=meta["first"],
        meta={k: v for k, v in meta.items() if k not in ("chars", "content", "first")},
    )


def run(root):
    summary = json.loads(read(root / "press-assessment/summary.json"))
    extensions = json.loads(read(root / "terminals/responses.json"))
    faces = {}
    for split in ("test", "final"):
        for name in FACES[split]:
            faces[name] = specimen(root, name, split, summary["faces"][name], extensions)
    write_page(root, "press", dict(faces=faces, groups=summary["sets"], chars=REF + KREF))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    run(**vars(p.parse_args()))
