"""Check the order of all three static faces on every encoded glyph ID.

Measure the actual FreeType bitmap, including any ink outside the em.
No rescaling per glyph. Also flag glyphs with no observable response.
"""

from argparse import ArgumentParser
from ctypes import string_at
import json

from fontTools.ttLib import TTFont
import freetype as ft
import numpy as np
from sources import hash_of
from ..readback import pair
from .build import HOME

FLAGS = ft.FT_LOAD_RENDER | ft.FT_LOAD_NO_HINTING | ft.FT_LOAD_NO_AUTOHINT | ft.FT_LOAD_NO_BITMAP


def draw(face, gid):
    face.load_glyph(gid, FLAGS)
    b = face.glyph.bitmap
    if b.width * b.rows == 0:
        return 0
    assert b.pitch >= b.width
    a = np.frombuffer(string_at(b._FT_Bitmap.buffer, b.pitch * b.rows), np.uint8)
    return int(a.reshape(-1, b.pitch)[:, : b.width].sum())


def measure(model, group, mode):
    current = pair("regular", group, mode)

    def font(label):
        if model == "uniform":
            return pair(label, group, mode)
        return HOME / "fonts" / model / label / pair(label, group, mode).name

    paths = [font("light"), current, font("medium")]
    with TTFont(current) as anchor:
        labels = anchor.getGlyphOrder()
    faces = [ft.Face(str(p)) for p in paths]
    assert all(f.num_glyphs == len(labels) for f in faces)
    summary = []
    outliers = []
    for i in range(1, len(labels)):

        def read(size):
            for f in faces:
                f.set_pixel_sizes(0, size)
            return [draw(f, i) for f in faces]

        if i % 10000 == 0:
            print(model, group, mode, i, flush=True)
        ink = read(192)
        summary.append(ink)
        if (min(np.diff(ink)) <= 0 or min(ink) == 0) and max(ink) > 0:
            outliers.append(dict(gid=i, name=labels[i], ink=ink, large=read(512)))
    values = np.array(summary)
    empty = values.max(1) == 0
    steps = np.diff(values, axis=1)
    reversedAt = steps.min(1) < 0
    equalAt = ~empty & (steps.min(1) == 0)
    keep = ~empty
    return dict(
        checked=len(summary),
        empty=int(empty.sum()),
        reversedAt192=int(reversedAt.sum()),
        tiesAt192=int(equalAt.sum()),
        inOrder=int((steps.min(1) > 0).sum()),
        stillReversed=sum(bool(min(np.diff(o["large"])) < 0) for o in outliers),
        missing=int(((values.min(1) == 0) & keep).sum()),
        black=values[keep].mean(0).tolist(),
        sha=[hash_of(p) for p in paths],
        check=outliers,
    )


def run(model):
    folder = HOME / "family"
    folder.mkdir(exist_ok=True)
    table = {"freetype": ft.version(), "model": model, "em": 192, "groups": {}}
    for cohort in ("MJ", "GJ"):
        data = table["groups"][cohort] = {}
        for mode in ("ttf", "cff"):
            data[mode] = measure(model, cohort, mode)
            print(
                model,
                cohort,
                mode,
                {k: v for k, v in data[mode].items() if k not in ["sha", "check"]},
                flush=True,
            )
    (folder / (model + ".json")).write_text(json.dumps(table, indent=1) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("models", nargs="+")
    for model in p.parse_args().models:
        run(model)
