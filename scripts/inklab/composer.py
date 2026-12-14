"""Interactive composition of binary IDS trees, independent of KAGE.

Only the leaves have to be in the donor font. Unary character codes are
never resolved to an existing whole-glyph outline at an internal node.
"""

import json
import numpy as np
import torch

from assembly import load_assembly
from cubic import Contours, turn_box, svg
from frame_data import OP
from pieces_data import STYLES, ORIENT
from pieces_layout import Cases, load_layout
from pieces_render import Proposals
from polish import mapping
from print_data import Face, field
from prior import to_mask
from score_cubic import component_vectors, adjust, motion_fields, REPOSITION
from sources import ROOT, FACES, fonts
from substance import load_amount, dosage


def parse(expression):
    if not expression or len(expression) > 15:
        raise ValueError("左右・上下・囲みで2〜8部品の式を指定してください")

    def walk(pos):
        if pos >= len(expression):
            raise ValueError("部品の数が足りません")
        c = expression[pos]
        if c in ORIENT + OP:
            a, middle = walk(pos + 1)
            b, end = walk(middle)
            if c in OP and type(a) is not str:
                raise ValueError("外側には一つの部品を指定してください")
            return (c, a, b), end
        if 0x2FF0 <= ord(c) <= 0x2FFF or c.isspace() or not c.isprintable():
            raise ValueError(f"対応していない部品または構成 {c!r}")
        return c, pos + 1

    node, stop = walk(0)
    if stop != len(expression) or type(node) is str:
        raise ValueError("左右は ⿰木木、上下は ⿱日月 のように指定してください")
    return node


def spell(expr):
    return expr if isinstance(expr, str) else expr[0] + spell(expr[1]) + spell(expr[2])


class DirectSources:
    def __init__(self, root, file):
        self.folder = root / "pieces"
        record = json.loads((self.folder / "ids.json").read_text())
        self.rows = record["splits"]
        self.face = Face(file)
        self.cache = {}

    def get(self, style, ch):
        if ch not in self.cache:
            a = self.face.draw(ch)
            if a is None:
                raise ValueError(f"手本に部品がありません　{ch} U+{ord(ch):04X}")
            if (a >= 128).sum() < 3:
                raise ValueError("部品の墨が少なすぎます")
            self.cache[ch] = field(a)
        return self.cache[ch]


class Composer:
    def __init__(self, root=ROOT, style="mincho", device="cpu"):
        self.root = root
        self.style = STYLES.index(style)
        self.file = fonts(root)[FACES["content"][self.style]]
        self.data = DirectSources(root, self.file)
        self.font = Contours(self.file)
        self.cases = Cases(self.data, self.style)
        self.props = Proposals(self.cases)
        self.layout = load_layout(root / "pieces-layout")
        self.substance = load_amount(root)
        self.model = load_assembly(root / "assembly", device)
        self.training = {q: i for i, (_, q, _) in enumerate(self.cases.train)}
        self.alias = {}
        for name, rows in self.data.rows.items():
            for c, q, j in rows:
                self.alias.setdefault(q, []).append(dict(char=c, split=name, jp=j))

    def close(self):
        self.font.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def build(
        self, expression, variant="nudge", balance=0.0, use_roles=True, dots=0, frame="spaced"
    ):
        if not -1 <= balance <= 1:
            raise ValueError("配分は -1〜1 で指定してください")
        tree = parse(expression)
        self.sub = []

        def visit(node):
            if isinstance(node, str):
                return node, None
            c1, s1 = visit(node[1])
            c2, s2 = visit(node[2])
            q = node[0] + c1 + c2
            if node[0] in OP:
                from frames import Frames, availability, MODES

                if not use_roles:
                    raise ValueError("囲みには外側の用例が必要です。単体の指定を外してください")
                if frame not in MODES:
                    raise ValueError("内側の仕上げを選んでください")
                if q[:2] not in availability(self.root):
                    raise ValueError("この囲みは用例が足りません　" + q[:2])
                if not hasattr(self, "frames"):
                    self.frames = Frames(self.root, STYLES[self.style], font=self.font)
                internal = self.font.read(c2) if s2 else None
                result = self.frames.build(
                    q[:2], c2, frame, dots, balance if node is tree else 0.0, internal
                )
                if s2:
                    result["meta"]["placement"]["inside"] = s2["ids"]
            else:
                result = self.step(q, variant, balance if node is tree else 0.0, use_roles)
            spec = result["meta"]
            spec.update(ids=spell(node), known=self.alias.get(q, []))
            for side, part in enumerate([s1, s2]):
                if part:
                    spec["sources"][side]["component"] = part["ids"]
                    spec["sources"][side]["sub"] = part
            if node is tree:
                return result, spec
            key = chr(0xF0000 + len(self.sub))
            self.sub.append(key)
            self.data.cache[key] = field(result["alpha"])
            self.font.cache[key] = sum(result["paths"], [])
            return key, spec

        try:
            return visit(tree)[0]
        finally:
            for key in self.sub:
                self.font.cache.pop(key, None)
                self.data.cache.pop(key, None)
                for orientation in (False, True):
                    self.cases.cache.pop((orientation, key), None)

    @torch.inference_mode()
    def step(self, q, variant, ratio, roles):
        turn = q[0] == "⿱"
        exclude = self.training.get(q)
        a, b = self.cases.evidence(q, exclude=exclude, isolated=not roles)
        x = np.concatenate([a[0], b[0], [float(turn), float(self.style), 1.0]]).astype("float32")
        z = np.concatenate([a[1], b[1], a[2], b[2], [a[3], b[3]]]).astype("float32")
        boxes = self.layout(torch.from_numpy(x[None]), torch.from_numpy(z[None]))[0].numpy()
        boxes[0, 2] += ratio * 15.0
        boxes[1, 0] += ratio * 15.0
        boxes[:, :2] = boxes[:, :2].clip(-2.0, 119.0)
        boxes[:, 2:] = np.maximum(boxes[:, :2] + 4, boxes[:, 2:].clip(9.0, 130.0))
        planes, ids = self.props.apply(q, boxes, exclude=exclude)
        if not roles:
            planes[1:] = planes[0]
            ids = [-1, -1]
        flags = np.array(
            [self.style, float(turn), float(ids[0] >= 0), float(ids[1] >= 0)], "float32"
        )
        flow, pred = motion_fields(self.model, planes[None], flags[None])
        pair, origin = component_vectors(
            self.font, self.props, q, boxes, not roles, exclude=exclude
        )
        goals, scale = dosage(self.substance, self.cases, q, boxes)
        pos = None
        if variant in REPOSITION:
            from rhythm import fit, load_rhythm

            if not hasattr(self, "rhythm"):
                self.rhythm = load_rhythm(self.root)
            pos = turn, fit(self.rhythm, planes, flags, boxes)
        after = adjust(
            pair,
            flow[0],
            variant,
            mapping(pred[0]),
            (origin, goals, scale, self.style),
            position=pos,
        )
        for i, v in enumerate(origin):
            v["role_count"] = int(round(np.expm1([a, b][i][3])))
            v["ink_donor"] = self.cases.train[ids[i]][0] if ids[i] >= 0 else None
        meta = dict(
            ids=q,
            ink_target=goals.round(2).tolist(),
            style=STYLES[self.style],
            variant=variant,
            balance=ratio,
            roles=roles,
            box=[np.round(turn_box(t, turn), 3).tolist() for t in boxes],
            sources=origin,
            original=[svg(t) for t in pair],
            paths=[svg(t) for t in after],
            training_formula=exclude is not None,
        )
        return dict(
            paths=after,
            alpha=to_mask(pred[0]),
            layout=planes[0].max(0),
            borrow=planes[1].max(0),
            meta=meta,
        )
