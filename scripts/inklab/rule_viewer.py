"""Ship the inference surface, not a prerecorded list of posterior means."""

import argparse
from pathlib import Path
import json

import numpy as np

from kana_data import SEQUENCE, OFFER, QUERY, REF, KREF, positions, read, names
from kana_rules import TypeRules
from sources import ROOT
from viewer import gray64, pack_json, write_page


def run(root):
    folder = root / "kana"
    n = TypeRules.load(root)
    prop = np.load(folder / "properties.npy")
    ink = read(root)
    design = json.loads((folder / "design.json").read_text())
    results = json.loads((folder / "rules-test.json").read_text())

    def rounded(a):
        return np.round(a, 7).tolist()

    payload = dict(
        d=n.basis.shape[-1],
        mean=rounded(n.mean),
        std=rounded(n.scale),
        noise=rounded(n.noise),
        basis=rounded(n.basis),
    )
    faces = []
    for source in ["test", "final", "extra", "val"]:
        for k in positions(source):
            sheet = ink[k].reshape(9, 12, 128, 128).transpose(0, 2, 1, 3).reshape(9 * 128, 12 * 128)
            faces.append(
                dict(
                    name=names()[k],
                    split=source,
                    ink=gray64(255 - sheet),
                    features=rounded(prop[k]),
                )
            )
    records = {}
    for key in ("test", "extra", "final"):
        records[key] = {
            k: {z: row["mean"] for z, row in ref.items()}
            for k, ref in results[key]["methods"].items()
        }
    write_page(
        root,
        "rules",
        dict(
            model=pack_json(payload),
            sequence=SEQUENCE,
            pool=OFFER,
            query=QUERY,
            faces=faces,
            orders=design["orders"] | dict(standard=KREF, ref=REF),
            stats=records,
        ),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    run(**vars(p.parse_args()))
