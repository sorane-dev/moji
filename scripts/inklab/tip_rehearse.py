"""Pack the study sheet for client-side calibration.

No fitted coefficients and no target test letters. For a print outline
there is a separate pair of neutral sources, without KAGE renderings.
"""

from pathlib import Path
from argparse import ArgumentParser
import json

import numpy as np
from safetensors.numpy import load_file

from sources import ROOT, HERE, hash_of
from tip_matrix import Matrix
from tip_reference import zip32
from tip_practice_inputs import printed, panel
from tip_practice import taper
from tip_web import brief, forms, quantize


def controls(rows):
    raw = np.column_stack([rows["letter"], rows["kind"], rows["f"]])
    photo = np.rint((rows["x"][:, 16:] + 0.32) * 128)
    assert photo.shape == (len(raw), 448)
    assert np.all((photo >= 0) & (photo <= 255))
    return zip32(np.column_stack([raw, photo]))


def build(root):
    folder = root / "nibs"
    m = Matrix(root)
    letters = panel(root)
    second = json.loads((HERE / "tip-practice.json").read_text())
    assert letters[16:] == "".join(sorted(second["letters"]))
    a, b = folder / "serif-one", folder / "serif-turn"
    assert json.loads((a / "config.json").read_text())["network"] == {"group": False}
    assert json.loads((b / "config.json").read_text())["network"] == {"opening": True}
    weights = {}
    for head, path in [("rise.", a), ("shape.", b)]:
        for key, value in load_file(path / "model.safetensors").items():
            if not key.startswith("relation."):
                weights[head + key] = value
    encoded = quantize(weights)
    for _, rows, _, _ in encoded["spec"]:
        assert rows % 8 == 0
    controls_kage, controls_print = [], []
    for name, blank in [("mincho", "NotoSerifCJK-Regular"), ("gothic", "NotoSansCJK-Regular")]:
        with np.load(folder / "practice" / (name + ".npz")) as file:
            controls_kage.append(controls(file))
        controls_print.append(controls(printed(root, m, blank, inputs=True)))
    hands = forms(root)
    hands.extend(json.loads((folder / "exchange" / "swap.json").read_text())["hands"])
    data = {}
    for face in sorted({hand["id"] for hand in hands}):
        t = printed(root, m, face)
        vals = np.column_stack([t["letter"], t["kind"], t["f"], t["y"]])
        print(face, len(vals), flush=True)
        assert vals.shape[1] == 50 and len(vals) <= 384
        data[face] = zip32(vals)
    book = dict(
        revision=1,
        parent=json.loads((folder / "transfer" / "pen.json").read_text())["sha"],
        basis=hash_of(folder / "matrix.json"),
        reader=hash_of(HERE / "tip-practice.json"),
        rise=hash_of(a / "model.safetensors"),
        turn=hash_of(b / "model.safetensors"),
        source=hash_of(folder / "atlas.jsonl"),
        letters=letters,
        control=[controls_kage, controls_print],
        samples=data,
        taper=zip32(taper(m)),
        net=encoded,
    )
    output = folder / "practice" / "sheet.json"
    output.write_text(brief(book))
    print(output.stat().st_size, hash_of(output))


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=ROOT)
    build(**vars(cli.parse_args()))
