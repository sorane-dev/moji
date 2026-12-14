"""Is the blackness of an unknown kanji or kana predictable from probes?"""

import argparse
import json
from pathlib import Path
import numpy as np

from ink_budget import Budget, mass
from print_data import REF, KREF, matrix
from score_press import test_conditions
from sources import FACES, ROOT


def run(root):
    report = {}
    medians = {}
    for part in ["val", "test", "final"]:
        results = {}
        for name in FACES[part]:
            text, idx = test_conditions(root, name, part)
            script = np.array([ord(c) < 0x3400 for c in text])
            x = np.stack([matrix(root, k)[idx] for k in FACES["content"]], 1)
            refs = matrix(root, name)[: len(REF + KREF)]
            support = np.stack([matrix(root, k)[: len(REF + KREF)] for k in FACES["content"]], 1)
            est = {}
            for n, kind in [(len(REF), "kanji"), (len(REF + KREF), "both")]:
                y, s = Budget(root, support[:n], refs[:n]).estimate(x, script)
                est["ratio_" + kind] = s
                est["budget_" + kind] = y
            est["ratio_kana"] = (
                mass(x[:, 0, ..., 0])
                * mass(refs[len(REF) :, ..., 0]).sum()
                / mass(support[len(REF) :, 0, ..., 0]).sum()
            )
            target = mass(matrix(root, name)[idx, ..., 0])
            result = {
                k: {
                    group: float(np.mean(abs(y[mask] - target[mask])) * 100 / 16384)
                    for group, mask in [("kanji", ~script), ("kana", script)]
                }
                for k, y in est.items()
            }
            results[name] = result
        report[part] = results
        medians[part] = {
            m: {g: float(np.mean([a[m][g] for a in results.values()])) for g in ["kanji", "kana"]}
            for m in result
        }
        for m, d in medians[part].items():
            print(part, m, *[round(v, 4) for v in d.values()], flush=True)
    (root / "ink-budget/summary.json").write_text(
        json.dumps(dict(faces=report, averages=medians), indent=1) + "\n"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    run(**vars(p.parse_args()))
