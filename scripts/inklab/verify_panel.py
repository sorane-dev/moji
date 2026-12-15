"""Re-run inference against PyTorch, NumPy, reversal and a disjoint query."""

from argparse import ArgumentParser
from pathlib import Path

import numpy as np
import torch

from kana_data import PANEL, QUERY, read, positions, index
from kana_fit import Composer, KANA
from panel_context import Data, PLATES, write
from panel_estimate import Plans
from proof_attention import load
from sources import ROOT, hash_of


@torch.inference_mode()
def verify(root):
    d = Data(root, "cpu")
    plans = Plans(root)
    press = Composer(root)
    src = read(root)
    net = {key: load(root / ("panel-" + key))[0].eval() for key in plans.net}
    values = {}

    def worst(label, x, y):
        error = float(np.max(np.abs(x - y)))
        assert np.isfinite(error) and error < 1.0e-4, (label, error)
        values[label] = max(error, values.get(label, 0.0))

    kana = [KANA.index(c) for c in QUERY]
    for label, r in PLATES.items():
        tasks, _ = d.validation(r)
        ref = src[positions("val")][:, index(r)]
        table = [plans.ask(r, book) for book in ref]
        backwards = [plans.ask(r[::-1], book[::-1]) for book in ref]
        for i in range(len(PANEL["val"])):
            base, _, weight = press.plan(r, ref[i])
            worst("press", base[kana], table[i]["base"][0])
            worst("weight", weight[None], table[i]["base"][1])
        for key, model in net.items():
            z, w, t, *_ = model(*tasks)
            proof = torch.einsum("bqd,bdqr->bqr", w, t).numpy()
            for i in range(len(table)):
                prediction, mixture, attention = table[i][key]
                goal, bank, evidence = backwards[i][key]
                worst("normalized", z[i].numpy(), plans.rules.whiten(prediction, index(QUERY)))
                worst("posterior", w[i].numpy(), mixture)
                worst("attention", proof[i], attention)
                worst("reversed_goal", goal, prediction)
                worst("reversed_weights", bank, mixture)
                worst("reversed_proof", evidence[:, ::-1], attention)
        print(label, values)
    write(
        root / "kana-proof/inference.json",
        dict(
            maximum=values,
            faces=PANEL["val"],
            model={k: m.stamp for k, m in plans.net.items()},
            curves=press.library.stamp,
            engine=hash_of(Path(__file__).with_name("kana_pressure.rs")),
        ),
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    verify(p.parse_args().root)
