"""Prepare transient proof pages for local measurements; never publish these."""

import json
import sys
from time import monotonic

import numpy as np

from print_data import Face
from sources import ROOT, fonts, hash_of
from tip_labels import CHARS
from tip_practice_inputs import panel
from tip_press_cache import GOTHIC, TRAIN
from tip_press_data import probe
from tip_wide import FONTS

base = ROOT / "nibs/craft/aisles"
base.mkdir(exist_ok=True, parents=True)
p = fonts(ROOT)
pick = [(name, weight, int(i >= GOTHIC)) for i, (name, weight) in enumerate(TRAIN)] + [
    (n, 0, g) for n, g in FONTS[:4]
]
omit = set(panel(ROOT))
n = 128
start, stride = map(int, sys.argv[1:] or (0, 1))
for i in range(start, len(pick), stride):
    name, w, sans = pick[i]
    t = monotonic()
    chars = (
        "".join(c for c in CHARS["train"] if c not in omit) + CHARS["val"]
        if i < len(TRAIN)
        else CHARS["test"] + CHARS["extra"] + "木林森水永聱艗"
    )
    chars = "".join(dict.fromkeys(chars))
    path = p[name]
    face = Face(path, n, weight=w or None)
    stem = base / f"hand{i:02d}"
    stamp = probe(ROOT, name, sans, w)
    known = set(CHARS["train"])
    with stem.with_suffix(".bin").open("wb") as stream:
        blank = np.zeros((n, n), np.uint8)
        for c in chars:
            a = face.draw(c)
            stream.write((a if a is not None else blank).tobytes())
    data = {
        "name": name,
        "weight": w,
        "font": hash_of(path),
        "n": n,
        "card": list(stamp),
        "chars": chars,
        "split": "".join(
            "2" if i >= len(TRAIN) else "0" if c in known else "1" for c in chars
        ),
        "raster": hash_of(stem.with_suffix(".bin")),
    }
    stem.with_suffix(".json").write_text(json.dumps(data, ensure_ascii=False))
    print(i, name, len(chars), round(monotonic() - t, 2), flush=True)
