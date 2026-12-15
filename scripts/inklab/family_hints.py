"""Treat two ruler marks in 口 as user measurements. Probe other letters.

Only the generic serif/sans switch and the crossing of the chosen lines in
one glyph are available. No style classifier reads the rest of the alphabet.
Compare learned actions to six explicit geometric actions and no change.
"""

from argparse import ArgumentParser
import json
from pathlib import Path

import numpy as np

from compose_proof import BIZ, inputs, deliver
from cut_geometry import prepare, paths_from
from elastic_curves import Contours
from family_edit import Letter, blank, adjust, RATE, RIDGE
from family_port import Laws
from fontout import credits
from ids_tree import Lexis
from print_data import Face
from sources import ROOT, FACES, fonts, hash_of


def crossings(ink):
    # Body-coordinate scanlines. Integrate one pixel of antialiasing
    # on either side of the threshold transition to recover subpixels.
    boundaries = []
    for z in (ink, ink.T):
        # Average the middle two samples, exactly on the centre line.
        a = z[len(z) // 2 - 1 : len(z) // 2 + 1].mean(0) / 255.0
        edge = np.flatnonzero(np.diff((a >= 0.5).astype(int))) + 1
        if len(edge) != 4 or min(np.diff(edge)) < 3 or edge[0] < 2 or edge[-1] > len(z) - 2:
            raise ValueError("expected four isolated central crossings")
        boundaries.append(
            [
                round((j + (-1) ** i * (2.0 - a[j - 2 : j + 2].sum())) * 1000 / len(z))
                for i, j in enumerate(edge)
            ]
        )
    return np.array(boundaries)


def propose(body, goal):
    measured = {}
    x = body.x
    for axis in (0, 1):
        a, b, c, d = body.handles(axis)
        side = np.array([a, b, c, d])
        desired = goal[axis] - x[side, axis]
        for i, p in enumerate(side):
            measured[axis, i] = ("口", int(p), axis, int(desired[i]), None)
        measured[axis, "width"] = ("口", b, axis, int(desired[1] - desired[0]), a)
    return {
        "left": [measured[0, "width"]],
        "width": [measured[i, "width"] for i in (0, 1)],
        "eight": [measured[i, j] for i in (0, 1) for j in range(4)],
    }


def generate(root, out, recipe):
    m = root / "family"
    links = fonts(root)
    net = Laws(m)
    data, rows = inputs(root, "test", recipe)
    data.update(model=hash_of(m / "model.safetensors"), refs="口", ridge=RIDGE, fonts={})
    table = Lexis(root / "sources/IDS.TXT")

    def uses(symbol, depth=14):
        tree = table.one(symbol)
        if symbol == "口":
            return True
        if depth <= 0 or isinstance(tree, str):
            return False
        return any(uses(k, depth - 1) for k in tree[1])

    data["uses_reference"] = [uses(c) for c in data["chars"]]
    out.mkdir(exist_ok=True, parents=True)
    for k, name in enumerate(FACES["content"]):
        drawing = Contours(links[name])
        try:
            body = Letter.from_paths(net, drawing.get("口"))
        finally:
            drawing.close()
        glyphs = []
        for row in rows[k]:
            path = row["paths"][0]
            item = prepare(path)
            glyphs.append((Letter.create(item, net.modes(item)), item, path))
        for face in BIZ:
            if ("Mincho" in face) != bool(k):
                continue
            sample = Face(links[face], 512).draw("口")
            goal = crossings(sample)
            variants = propose(body, goal)
            trials = {"initial": blank(net).coefficients}
            for key, hints in variants.items():
                for mode in ["basic", "all"]:
                    trials[key + "-" + mode] = adjust(
                        blank(net), net.fit["ridge"], {"口": body}, hints, mode
                    )
            folder = out / face
            notice = credits([links[name], links[face]], folder)
            book = data["fonts"][face] = dict(
                anchor=k, hints=variants, crossings=goal.tolist(), cff={}
            )
            for label, theta in trials.items():
                result = [
                    paths_from(item, path, letter.draw(theta) * RATE)
                    for letter, item, path in glyphs
                ]
                book["cff"][label] = deliver(folder, label, data["chars"], result, notice)
            print(face, goal.tolist(), variants["width"], flush=True)
    (out / "generated.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=1, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--recipe", choices=["soft", "named"], default="soft")
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    generate(a.root, a.out or a.root / ("family-hints-" + a.recipe), a.recipe)
