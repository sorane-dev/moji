"""Compare validation stability of the early and final two-sided designs.

Use the same cost rule as the training validation pass, with all eligible
validation rows, visible guidance and the final rounding in both variants.
The reversal count concerns coordinate order, not whole outline winding.
"""

from argparse import ArgumentParser
import json
from pathlib import Path

import numpy as np
import torch

from cut_motion import outline_info
from elastic_curves import render
from pieces_data import STYLES
from solo_model import read
from solo_tasks import Examples
from sources import ROOT, hash_of
from structure import spatial


def sample(s, truth, net):
    raw = s.predict(net)
    records = []
    for j, z in enumerate(s.groups):
        if not len(z):
            continue
        i = min(z, key=lambda k: raw[k][2] @ [1.0, 0.6])
        item = s.item(i)
        base, step, _ = raw[i]
        x = s.solve(i, base, step)
        adj = item["adj"][:, 1]
        a = base[adj] - base
        b = a + step[adj] - step
        row = {
            "reversed": int(((a * b) < 0).any(1).sum()),
            "max_step": float(np.max(np.linalg.norm(step, axis=1))),
        }
        for stage, points in [("raw", np.rint((base + step) / 0.128) * 0.128), ("projected", x)]:
            alpha = render(points, *outline_info(item))
            u, v = alpha > 127, truth[j] > 127
            t = spatial(u, v)
            row[stage + "_iou"] = (u & v).sum() / max(1, (u | v).sum())
            row[stage + "_area"] = abs(alpha.mean() - truth[j].mean()) * (100 / 255)
            for name in ["gap_error", "merged", "split", "lost_counter", "extra_counter"]:
                row[stage + "_" + name] = float(t[name])
        records.append(row)
    return dict(
        n=len(records), **{k: round(float(np.mean([r[k] for r in records])), 6) for k in records[0]}
    )


def main(root, methods, out):
    table = {}
    for name in methods:
        folder = root / name
        checkpoint = json.loads((folder / "best.json").read_text())
        mem = torch.load(folder / "state.pt", map_location="cpu", weights_only=True)
        a, cfg = read(folder)
        b, _ = read(folder)
        b.load_state_dict(mem["shadow"])
        assert mem["step"] == cfg["steps"]
        rec = table[name] = dict(
            model=hash_of(folder / "model.safetensors"),
            best=checkpoint["step"],
            last=mem["step"],
            validation={},
        )
        for style in STYLES:
            s = Examples(root, style, "val", "cpu")
            truth = s.goal(root)[..., 0]
            r = rec["validation"][style] = dict(data=s.note["sha"])
            for tag, net in [("best", a), ("last", b)]:
                val = r[tag] = sample(s, truth, net)
                print(
                    name,
                    style,
                    tag,
                    *(
                        val[k]
                        for k in (
                            "reversed",
                            "max_step",
                            "raw_gap_error",
                            "projected_gap_error",
                            "projected_iou",
                            "projected_area",
                        )
                    ),
                    flush=True,
                )
    out.write_text(json.dumps(table, indent=1, allow_nan=False) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--methods", nargs="+", default=["solo", "solo-guard"])
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    if a.methods != ["solo", "solo-guard"] and not a.out:
        p.error("supply --out for a separate ablation study")
    main(a.root, a.methods, a.out or a.root / "solo-drift.json")
