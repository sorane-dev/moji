"""Browse every retained impression, with alignments and uncertainty."""

import argparse
from pathlib import Path
import json
import numpy as np

from sorts_data import ROOT, REV
from repeated_ink import repeats
from repeated_score import gaussian
from viewer import write_page, gray64


def build(root):
    d = root / "recurring-test"
    summary = json.loads((d / "summary.json").read_text())
    index = {row["id"]: row for row in json.loads((root / "sorts-flex/index.json").read_text())}
    items = []
    for n in (2, 3):
        obs, avg, _, ids, h = repeats(root, n, "test")
        with np.load(root / f"repeats/test-{n}.npz") as z:
            pairs = z["support_id"]
            scores = z["score"]
            assert np.array_equal(z["capture_id"], ids)
        with np.load(d / f"{n}-audit.npz") as z:
            assert np.array_equal(ids, z["id"])
            cache = dict(z)
        blurred = gaussian(obs, summary["sigma"])
        values = [
            obs,
            cache["donor1"],
            cache["donor2"],
            avg,
            blurred,
            cache["ink"],
            (cache["risk"].astype("float32") * 850).clip(0, 255).round().astype("uint8"),
        ]
        for i, ident in enumerate(ids):
            row = index[int(ident)]
            comp = np.hstack([v[i] for v in values])
            info = dict(
                id=int(ident),
                text=row["char"],
                parent=row["jibo"],
                h=int(h[i]),
                image=gray64(255 - comp),
                scores=[round(float(x), 4) for x in scores[i] if x > 0],
                paths=[index[int(k)]["url"] for k in [ident, *pairs[i]] if k >= 0],
            )
            for k in ["capture", "gaussian", "recurring"]:
                info[k] = round(float(cache[k + "_rmse"][i]), 6)
            info["new"] = bool(cache["recurring_bridge"][i] != cache["capture_bridge"][i])
            items.append(info)
    assert len(items) == summary["capture"]["rmse"]["n"]
    out = dict(
        items=items,
        stats=summary,
        url="https://raw.githubusercontent.com/nakamura196/codh-mirror/" + REV + "/soan/",
    )
    write_page(root, "recurring", out)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    build(p.parse_args().root)
