"""Measure changes *within* one printed family at three static positions.

12x12 integrates black areas before pooling. The learner never sees an em
raster or codepoint as an input. Split membership is fixed in sources.CHARS.
"""

import json
import numpy as np
from print_data import Face, CHARS
from sources import ROOT, hash_of
from ..probe import LAB

HOME = LAB / "response"
WEIGHTS = (300, 400, 500)
FACE = ROOT / "sources/extra/notoserifjp/NotoSerifJP[wght].ttf"
SPLITS = ("train", "val", "test", "probes", "show", "extra")
TEXT = "".join(CHARS[s] for s in SPLITS)
assert len(TEXT) == len(set(TEXT)) == 10050


def read(path=FACE):
    faces = [Face(path, 576, weight=w) for w in WEIGHTS]
    for face, w in zip(faces, WEIGHTS, strict=True):
        assert face.face.get_var_design_coords()[0] == w
    data = []
    for i, c in enumerate(TEXT):
        rgb = [f.draw(c) for f in faces]
        assert all(ink is not None and ink.max() > 0 for ink in rgb), c
        data.append(np.stack(rgb).reshape(3, 12, 48, 12, 48).mean((2, 4)) / 255.0)
        if (i + 1) % 1000 == 0:
            print(i + 1, flush=True)
    return np.array(data, dtype=np.float32)


def main():
    HOME.mkdir(exist_ok=True)
    data = read()
    info = {
        "font": FACE.name,
        "sha": hash_of(FACE),
        "em": 576,
        "wght": WEIGHTS,
        "splits": SPLITS,
        "sizes": [len(CHARS[s]) for s in SPLITS],
        "text": TEXT,
    }
    np.save(HOME / "teacher.npy", data)
    (HOME / "letters.json").write_text(json.dumps(info, ensure_ascii=False) + "\n")
    total = data.mean((2, 3))
    print("area", total.mean(0), "mean factor", (total / total[:, 1:2]).mean(0))
    for c in "三川木永水口心鬱":
        if c in TEXT:
            p = total[TEXT.index(c)]
            print(c, p, p / p[1])


if __name__ == "__main__":
    main()
