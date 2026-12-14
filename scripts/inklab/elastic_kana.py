"""Solve an inverse typesetting problem on editable cubic contours.

Only the requested support glyphs are read from a reference typeface.
This path deliberately has a different information budget from kana_flow:
a real training face supplies the contour graph and its shape details.
"""

import numpy as np

from cubic import build_otf, svg
from elastic_curves import Contours, Form
from elastic_ink import scales, fit
from fontout import credits
from kana_controls import revise
from kana_data import files, index, PANEL, properties
from kana_rules import TypeRules
from mask_vector import svg_document
from print_data import Face
from sources import hash_of

METHODS = ("base", "pose", "nib", "local", "safe", "guard", "stable")
CARRIERS = ["auto", *PANEL["train"]]


class Blueprint:
    def __init__(self, root):
        self.root = root
        self.rules = TypeRules.load(root)
        self.source = hash_of(root / "kana/rules.npz")
        self.measures = np.load(root / "kana/measured.npy", mmap_mode="r")[0]
        if self.measures.shape[0] != len(PANEL["train"]):
            raise ValueError("手本の版が一致しません")

    def choose(self, observations, letters):
        # One and the same contour donor throughout the typeface. Keys are
        # the ten measured properties used by the nearest-face baseline.
        if not letters:
            z = (
                abs(self.measures[..., :10] - self.rules.mean[..., :10])
                / self.rules.scale[..., :10]
            )
        else:
            p = index(letters)
            z = (
                abs(observations[None, :, :10] - self.measures[:, p, :10])
                / self.rules.scale[p, :10]
            )
        return PANEL["train"][int(z.mean((1, 2)).argmin())]

    def plan(self, text, ref, letters, carrier="auto", **adjustments):
        if not text or set(text) & set(letters):
            raise ValueError("作る字を手本から外してください")
        ids = index(text)
        if not letters:
            seen = None
            plan = self.rules.mean[ids]
            std = self.rules.scale[ids]
        else:
            seen = properties(ref)
            plan, std = self.rules.estimate(seen, letters, text)
        if carrier not in CARRIERS:
            raise ValueError("元にする輪郭を選んでください")
        origin = self.choose(seen, letters) if carrier == "auto" else carrier
        goal = revise(self.rules, text, plan, **adjustments)
        if not np.isfinite(goal).all():
            raise ValueError("手本の濃さや位置を確認してください")
        return origin, plan, std, goal

    def design(self, text, origin, goal, methods=("stable",), steps=4):
        shapes = {k: {} for k in methods}
        records = {k: [] for k in methods}
        tolerance = scales(self.rules, index(text))
        book = Contours(files(self.root)[origin])
        try:
            for c, target, tol in zip(text, goal, tolerance, strict=True):
                form = Form(book.get(c))
                for k in methods:
                    x, report = fit(form, target, tol, k, steps)
                    shapes[k][ord(c)] = form.write(x)
                    records[k].append(
                        dict(char=c, cp=ord(c), desired=target.tolist(), points=len(x), **report)
                    )
        finally:
            book.close()
        return shapes, records


def generate(a, text, source, ref, adjustments):
    from draft import sheet, proof

    bp = Blueprint(a.root)
    name, plan, uncertainty, goal = bp.plan(text, ref, a.refs, a.carrier, **adjustments)
    source_file = files(a.root)[name]
    credit = credits([source_file], a.out)
    notice = (
        "試作。"
        + name
        + " の輪郭を、かなの黒み・重心・線の方向と間隔から補正。SIL OFL 1.1。"
        + credit
    )
    designs, records = bp.design(text, name, goal, [a.mode])
    shapes = designs[a.mode]
    values = records[a.mode]
    path = a.out / "InkLabKanaDraft.otf"
    path.write_bytes(build_otf(shapes, "Ink Lab Kana Draft", credit))
    proof(a.out, path, shapes)
    original = Face(source_file)
    face = Face(path)
    before = np.stack([original.draw(c) for c in text])
    images = np.stack([face.draw(c) for c in text])
    sheet(a.out, "kana-start", before)
    sheet(a.out, "field", images)
    for c, v, p, u, z in zip(text, values, plan, uncertainty, properties(images), strict=True):
        (a.out / f"u{ord(c):x}.svg").write_text(svg_document([svg(shapes[ord(c)])], c, notice))
        v.update(
            estimated=p.tolist(),
            uncertainty=u.tolist(),
            printed=z.tolist(),
            printed_black=float(np.exp(z[0])),
        )
    (a.out / "SOURCE.txt").write_text(notice + "\n")
    return dict(
        kind="kana",
        engine="cubic",
        mode=a.mode,
        font=path.name,
        values=values,
        style=source,
        carrier=name,
        refs=a.refs,
        text=text,
        settings=adjustments,
        model=bp.source,
        notice=notice,
        source_digest=hash_of(source_file),
        ink=[r["printed_black"] for r in values],
        planned=np.exp(goal[:, 0]).tolist(),
        kept=[r["fraction"] for r in values],
        measurements=None if ref is None else properties(ref).tolist(),
        input_hash=hash_of(a.sheet or a.font) if a.sheet or a.font else None,
    )
