"""One preselected case per held-out label pair. Preserve failures and the actual page link."""

import argparse
from pathlib import Path
import json
import numpy as np

from archive import ROOT, SEAM, dataset
from archive_viewer import origin
from viewer import write_page, gray64


def build(root, consensus=None):
    run = root / "joining-test"
    summary = json.loads((run / "summary.json").read_text())
    report = summary["test-novel"]
    classes = json.loads((root / "joining/config.json").read_text())["classes"]
    test = dataset(root, True, "test-novel", classes)
    db = json.loads((root / "crops/books.json").read_text())
    stats = dict(np.load(run / "test-novel-audit.npz"))
    ids = stats["indices"]
    assert report["key"] == test["key"] and np.array_equal(test["y"][ids], stats["ys"])
    _, take = np.unique(stats["ys"], axis=0, return_index=True)
    assert len(take) == report["label_pairs"]
    fields = [
        "real",
        "apart",
        "joint",
        "separate",
        "natural",
        "projected",
        "open",
        "closed",
        "signal_off",
        "signal_on",
    ]
    views = {"real": test["x"][ids[take]]}
    for k in fields[1:]:
        p = root / "pair-test" if k in ("apart", "joint") else run
        with np.load(p / ("test-novel-" + k + ".npz")) as f:
            assert np.array_equal(f["y"].reshape(-1, 2), stats["ys"])
            views[k] = f["ink"].reshape(-1, 128, 64)[take]
    if consensus:
        path = root / "seam-flow-test"
        with np.load(path / "audit.npz") as z:
            assert np.array_equal(z["indices"], ids) and np.array_equal(z["ys"], stats["ys"])
            for suffix in ["_top", "_bridges"]:
                stats["consensus" + suffix] = z[consensus + suffix]
        with np.load(path / (consensus + ".npz")) as z:
            views["consensus"] = z["ink"][take]
        summary["test-novel"]["consensus"] = json.loads((path / "summary.json").read_text())[
            "results"
        ][consensus]
        fields.insert(6, "consensus")
    rows = []
    for j, i in enumerate(take):
        row = test["rows"][ids[i]]
        text = "".join(chr(classes[k - 1]) for k in stats["ys"][i])
        detail = {
            k: [int(a) for a in (*stats[k + "_top"][i], *stats[k + "_bridges"][i])] for k in fields
        }
        rows.append(
            dict(
                text=text,
                ink=gray64(255 - np.hstack([views[k][j] for k in fields])),
                detail=detail,
                origin=origin(db, row),
                seam=int(row[SEAM]),
                signal=int(stats["contact"][i]) - 1,
                probability=round(float(stats["probability"][i]), 4),
                seed=int(summary["seed"] + i),
            )
        )
    write_page(root, "pair", dict(rows=rows, fields=fields, summary=summary, window=consensus))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--consensus")
    build(**vars(ap.parse_args()))
