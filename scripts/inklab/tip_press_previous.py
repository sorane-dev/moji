"""Rebuild the pen-only comparison from the previous frozen editor.

Use all 3,694 extra letters, including the letters where alignment found
no corresponding tips. Do not rescale the former editor's output.
"""

from argparse import ArgumentParser
import json
from pathlib import Path

import cv2
import numpy as np

from print_data import Face
from sources import ROOT, fonts, hash_of
from tip_audit import decode
from tip_press_audit import paths, proof, print_fit, edges
from tip_practice_gallery import read
from tip_wide import FONTS


def check(root, j):
    cv2.setNumThreads(1)
    name, sans = FONTS[j]
    face = Face(fonts(root)[name], 128)
    book, facts = read(root / "nibs/practice", name)
    atlas = root / "nibs/wide/nibs/atlas.jsonl"
    assert hash_of(atlas) == facts["models"][2]
    scores = []
    n = 0
    for line in atlas.open():
        c, entries = json.loads(line)
        raw = entries[int(sans)]
        tips = []
        for layer, role, *_ in raw[1]:
            k, _, before, _, (alt, way), _ = book[ord(c), layer]
            assert k == role and decode(raw[0][layer][2]) == before
            tips.append([layer, role, alt, way])
            n += 1
        p = paths(raw, tips)
        ref = face.draw(c)
        scores.append(
            [ord(c), int(ref is not None), *print_fit(proof(p, 128), ref), min(edges(p, True))]
        )
    assert len(scores) == 3694 and n == facts["n"]
    a = np.array(scores)
    np.save(root / "nibs/press" / (name + "-prior.npy"), a)
    print(name, n, a[:, 2:7].mean(0), (a[:, -1] < 0).sum(), flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    a = p.parse_args()
    for i in range(4):
        check(a.root, i)
