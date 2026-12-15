"""Read labelled changes of direction only on the 32-letter practice panel.

Angular discontinuities are observed before PCA or re-fitting. These data
supplement the existing practice pack. A sample that the user deselects
must never contribute a turn to the program.
"""

from argparse import ArgumentParser
from pathlib import Path
import json
import numpy as np

from elastic_curves import Contours
from sources import ROOT, fonts, hash_of
from tip_arcs import curves, extract
from tip_edges import features
from tip_exchange import DEV, KNOWN
from tip_matrix import Matrix
from tip_practice_inputs import panel, printed
from tip_joint_record import describe
from tip_wide import FONTS


def study(root, name):
    guides = json.loads((root / "nibs/hints.json").read_text())["hints"]
    face = Contours(fonts(root)[name])
    rows = []
    try:
        for j, c in enumerate(panel(root)):
            if c not in guides or ord(c) not in face.map:
                continue
            rings = curves(face.get(c))
            for t in extract(rings, guides[c][1]):
                f = np.r_[t.anchor, t.depth, t.width, t.run.ravel()].astype(np.float32)
                s, q = features(rings[t.layer], t.kind, (t.before, t.after), f, t.path)
                rows.append((j, t.kind, f, describe(q, s)))
    finally:
        face.close()
    letter, k, f, marks = zip(*rows)
    return {"letter": np.array(letter), "kind": np.array(k), "f": np.stack(f)}, list(marks)


def controls(root, name, markers, matched):
    from tip_edge_read import read

    d = read(root / "nibs/edge", name + "-control")
    output = []
    for letter, k, f in zip(d["letter"], d["kind"], d["g"], strict=True):
        same = (markers["kind"] == k) & (markers["letter"] == letter)
        a = np.flatnonzero(same & np.isclose(markers["f"], f[None, :], atol=0.001).all(1))
        if len(a) != 1:
            raise ValueError("Ambiguous practice pair")
        output.append(matched[a[0]])
    return output


def generate(o):
    base = o.root / "nibs/edge/panel"
    base.mkdir(parents=True, exist_ok=True)
    m = Matrix(o.root)
    for name in o.faces or [*[v[0] for v in FONTS[:4]], *KNOWN, *DEV]:
        markers, table = study(o.root, name)
        practice = printed(o.root, m, name)
        assert all(np.array_equal(markers[k], practice[k]) for k in markers)
        output = controls(o.root, name, markers, table)
        data = {
            "font": hash_of(fonts(o.root)[name]),
            "letters": panel(o.root),
            "all": table,
            "pairs": output,
        }
        (base / (name + ".json")).write_text(
            json.dumps(data, allow_nan=False, ensure_ascii=False) + "\n"
        )
        print(name, len(table), len(output), flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--faces", nargs="+")
    generate(p.parse_args())
