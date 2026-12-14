"""Restricted inference surface for printed proofs. The goal is never an input.

Only the standard sixteen reference ideographs (optionally sixteen more
kana) are read from a style font. Nonstandard user inputs are local only.
"""

from functools import lru_cache
import json

import numpy as np
from PIL import Image
from fontTools.ttLib import TTFont

from fontout import svg_path
from graph_net import load_graph, predict_spacing, predict_graph
from outline_data import FAMILIES, draw_source
from outline_net import instance
from press import generate, load_press
from print_data import Face, REF, KREF, fields, field
from prior import invert, to_mask
from sources import FACES, fonts
from weight_axis import mapped_weight


@lru_cache(maxsize=4)
def weights(root, engine):
    return load_graph(root / (engine + "-model"))


def weight(root, letter, family="NotoSerifJP", value=700, custom=None, idx=0, engine="spacing"):
    source = custom or fonts(root)[family + "[wght]"]
    face = FAMILIES.index(family)
    if len(letter) != 1:
        raise ValueError("一字ずつ指定してください")
    if not 200 <= value <= 900:
        raise ValueError("太さは200〜900の範囲です")
    p, on, ends, asc = draw_source(source, letter, idx)
    if len(p) > 3000:
        raise ValueError("制御点が多すぎます")
    p = np.rint(p).astype("float32")
    model = weights(root, engine)
    if engine == "spacing":
        _, d = predict_spacing(root, model, face, p, on, ends)
    else:
        _, d = predict_graph(model, face, p, on, ends)
    axis = json.loads((root / "outline/axis.json").read_text())[family]["knots"]
    baseline = round(asc * 1000)
    y = instance(p, d, mapped_weight(axis, value))
    note = dict(
        text=letter,
        family=family,
        engine=engine,
        weight=value,
        em=1000,
        ascent=baseline,
        cp=ord(letter),
        xy=np.round(y.astype("float64"), 3).ravel().tolist(),
        flags=(on + ends * 2).astype(int).tolist(),
        base=p.astype(int).ravel().tolist(),
        masters=np.round(p[:, None] + d).astype(int).tolist(),
        axis=axis,
        d=svg_path(y, on, ends, baseline),
    )
    return note, (p, on, ends), d


@lru_cache(maxsize=3)
def press(root, device):
    return load_press(root / "press", device)


@lru_cache(maxsize=16)
def content(root, text):
    # Return arrays isolated from all target-style references.
    source = fonts(root)
    return np.stack([fields(Face(source[name]), text) for name in FACES["content"]], 1)


def grid(file, count):
    """Black on white contact sheet of aligned em squares, in reading order."""
    with Image.open(file) as im:
        if max(im.size) > 8192:
            raise ValueError("見本画像が大きすぎます")
        w, h = im.size
        if w % 4 or h * 4 != w * (count // 4):
            raise ValueError("正方形のマスを横4列、上から順に並べてください")
        layer = Image.new("RGBA", im.size, "white")
        layer.alpha_composite(im.convert("RGBA"))
        sheet = layer.convert("L").resize((512, count // 4 * 128), Image.Resampling.LANCZOS)
    alpha = 255 - np.array(sheet)
    tiles = alpha.reshape(-1, 128, 4, 128).transpose(0, 2, 1, 3).reshape(-1, 128, 128)
    if (tiles.max((1, 2)) < 128).any():
        raise ValueError("見本に空白のマスがあります")
    return np.stack([field(im) for im in tiles])


def chart(root, name, kana=False, custom=None, index=0, sheet=None):
    sample = REF + (KREF if kana else "")
    if sheet is not None:
        return grid(sheet, len(sample))
    return fields(Face(custom or fonts(root)[name], index=index), sample)


def transfer(root, refs, bases, steps=32, device="cpu"):
    if not 0 <= steps <= 128:
        raise ValueError("見本の調整回数を0〜128にしてください")
    if len(refs) not in (len(REF), len(REF + KREF)):
        raise ValueError("見本は漢字16字、またはかなを含めて32字です")
    net, space, cfg = press(root, device)
    v = space.encode(refs[: cfg["k"]])
    if steps:
        source = content(root, (REF + KREF)[: len(refs)])
        v = invert(net, source, refs, v, steps)
    result = generate(net, bases, v)
    return to_mask(result), v


def known_license(path):
    with TTFont(path, fontNumber=0, lazy=True) as face:
        return face["name"].getDebugName(0) or ""


def sheet_template(root, name="NotoSerifCJK-Regular", kana=False):
    data = chart(root, name, kana)
    return Image.fromarray(
        255 - data[..., 0].reshape(-1, 4, 128, 128).transpose(0, 2, 1, 3).reshape(-1, 512)
    )


class PressProof:
    """Freeze the probe-derived design before accepting a glyph or an IDS."""

    def __init__(self, root, refs, steps=32, device="cpu", code=None, selection="auto"):
        from ink_budget import Budget
        from press_proof import profiles

        if not 0 <= steps <= 128:
            raise ValueError("見本の調整回数を0〜128にしてください")
        if len(refs) not in (len(REF), len(REF + KREF)):
            raise ValueError("見本は漢字16字か、かなを含めて32字です")
        self.root = root
        self.refs = refs
        self.lineal = None
        self.net, space, cfg = press(root, device)
        base = content(root, (REF + KREF)[: len(refs)])
        if code is None:
            code = space.encode(refs[: cfg["k"]])
            if steps:
                code = invert(self.net, base, refs, code, steps)
        self.code = np.asarray(code, "float32")
        self.profiles = profiles(self.net, base, refs, self.code, selection)
        self.budget = Budget(root, base, refs)
        self.books = {}

    def close(self):
        for book in self.books.values():
            book.close()
        self.books.clear()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def calibrate_stress(self):
        from lineal import fit

        if self.lineal is None:
            self.lineal = fit(self, self.refs)
        return self.lineal

    def render(self, chars, source=None, engine="budget"):
        from cubic import Contours
        from letter import raster
        from press_proof import project_group

        if source is None:
            x = content(self.root, chars)

            def paths(i, cut):
                if cut not in self.books:
                    self.books[cut] = Contours(fonts(self.root)[FACES["content"][cut]])
                return self.books[cut].read(chars[i])

            script = [int(0x3040 <= ord(c) <= 0x31FF) for c in chars]
        else:
            # Each complete source is formed solely from its specified parts.
            # The assigned Unicode code has no role in rendering.
            def paths(i, cut):
                return sum(source[cut][i]["paths"], [])

            if engine == "field":
                x = np.stack(
                    [np.stack([field(item["alpha"]) for item in run]) for run in source], 1
                )
            else:
                x = np.stack(
                    [
                        np.stack(
                            [field(r) for r in raster([paths(i, k) for i in range(len(chars))])]
                        )
                        for k in range(2)
                    ],
                    1,
                )
            script = [0] * len(chars)
        pred, _, flow = generate(self.net, x, self.code, details=True)
        amount, _ = self.budget.choose(x, script)
        loops = None
        if engine != "field":
            method = "budget" if engine == "stress" else engine
            groups, _ = project_group(
                paths, x, self.profiles, script, pred, flow, (method,), amount
            )
            loops = groups[method]
            if engine == "stress":
                from lineal import rounded, move

                calibration = self.calibrate_stress()
                loops = [
                    move(rounded(q), calibration[k]["offset"])
                    for q, k in zip(loops, script, strict=True)
                ]
        note = dict(
            engine=engine,
            embedding=self.code.tolist(),
            profiles=[v.description() for v in self.profiles],
            estimated_ink_pp=(amount * 100 / 16384).round(5).tolist(),
        )
        if engine == "stress":
            note["lineal"] = self.lineal
        return to_mask(pred), loops, note
