"""Synthesize a family of cubic outlines, without opening a donor font."""

from functools import lru_cache
import json

import numpy as np
import pathops

from atlas_curves import contours
from atlas_style import Style
from elastic_curves import Form
from elastic_ink import fit, scales
from kana_controls import revise
from kana_data import index, PANEL
from shape_guard import vector
from sources import hash_of

VARIANTS = [
    "mean",
    "common",
    "vote",
    "profile",
    "finish",
    "soft",
    "hard",
    "unconditioned",
    "shape",
    "gentle",
    "elastic",
]


def probability(cases, weights):
    score = np.asarray([weights[row["classes"]].sum() for row in cases])
    return score / score.sum()


def compatible(paths, expected):
    try:
        return vector(paths) == tuple(expected)
    except pathops.PathOpsError:
        return False


class Atlas:
    def __init__(self, root):
        self.folder = root / "kana-atlas"
        self.design = Style(root)
        self.rules = self.design.rules
        with (self.folder / "basis.json").open() as f:
            self.cfg = json.load(f)
        self.version = hash_of(self.folder / "basis.json")
        if self.cfg["faces"] != PANEL["train"]:
            raise ValueError("書体のリストが一致しません")

    @lru_cache(maxsize=260)
    def basis(self, key):
        with np.load(self.folder / "bases" / (key + ".npz")) as f:
            return dict(f)

    def plan(self, text, letters, reference, **settings):
        if not text or any(c not in self.cfg["letters"] for c in text):
            raise ValueError("清音のかなを指定してください")
        estimate, std = self.design.estimate(text, letters, reference)
        desired = revise(self.rules, text, estimate, **settings)
        logits = self.design.likelihood(letters, reference)
        return desired, estimate, std, logits

    def weights(self, logits, temp=1.0):
        from scipy.special import softmax

        return softmax(np.log(self.design.cfg["prior"]) + logits / temp)

    def model(self, c, mode, w, goal, shift, mean=False):
        j = index(c)[0]
        target = self.cfg["letters"][c][mode]
        data = self.basis(target["id"])
        ids = data["ids"]
        assert ids.tolist() == target["classes"]
        # Code coordinates index a low-rank subspace. Conditional averages
        # transfer correlations learned across letters. The ridge step
        # corrects remaining discrepancies in width, contrast and spacing.
        p = w[ids]
        p = p / p.sum()
        v = data["code"].astype(float)
        base = p @ v
        if mean:
            base = np.zeros_like(base)
        if shift:
            z = self.design.data["properties"][ids, j]
            x = (z - p @ z) / self.rules.scale[j]
            delta = (goal - p @ z) / self.rules.scale[j]
            factors = np.array(
                [1.0, 0.08, 0.08, 0.26, 0.26, 0.64, 0.68, 1.0, 0.36, 0.52] + [0.23] * 16
            )
            x = x * factors
            d = delta * factors
            # Shrink when the reference evidence favors a single typeface.
            prior = 0.44 / len(ids) + 0.56 * p
            gram = x.T @ (x * prior[:, None])
            gain = np.linalg.solve(gram + 0.47 * np.eye(len(gram)), x.T * prior[None])
            base += shift * (d @ gain) @ (v - base)
        norm = float(np.linalg.norm(base))
        if norm > 0.95:
            base *= 0.95 / norm
        return data, base

    def write(self, c, goal, logits, variant="finish", choice=None, detail=1.0, edit=None):
        if variant not in VARIANTS:
            raise ValueError("生成方式を確認してください")
        if not 0.5 <= detail <= 2.0:
            raise ValueError("曲線の細かさは 0.5〜2 で指定してください")
        temp = {"soft": 1.65, "hard": 0.57}.get(variant, 1.0)
        w = self.weights(logits if variant != "unconditioned" else np.zeros_like(logits), temp)
        modes = self.cfg["letters"][c]
        prob = probability(modes, w)
        if choice is not None and not 0 <= choice < len(modes):
            raise ValueError(c + " の形の候補がありません")
        picked = int(
            choice
            if choice is not None
            else (0 if variant in ("mean", "common") else prob.argmax())
        )
        template = modes[picked]
        adjust = 0.96 if variant in ("profile", "finish", "soft", "hard", "unconditioned") else 0.0
        adjust = {"shape": 0.36, "gentle": 0.36, "elastic": 0.0}.get(variant, adjust)
        data, code = self.model(c, picked, w, goal, adjust, variant == "mean")
        if edit is not None:
            edit = np.asarray(edit, float)
            if edit.shape != code.shape or np.max(abs(edit)) > 0.65:
                raise ValueError("変位量が範囲外です")
            code += edit
        displacement = np.einsum("i,ijk->jk", code, data["basis"])
        best = None
        damp = 1.0
        valid = False
        for scale in (1.0, 0.8, 0.58, 0.35, 0.12, 0.0):
            vertices = data["center"] + scale * displacement
            trial = contours(vertices, data["n"], goal, detail)
            valid = compatible(trial, template["topology"])
            if best is None or valid:
                best = trial
                damp = scale
            if valid:
                break
        kept = 1.0
        if variant in ("finish", "soft", "hard", "unconditioned", "gentle", "elastic"):
            form = Form(best)
            x, score = fit(form, goal, scales(self.rules, index(c))[0], "stable", 4)
            best = form.write(x)
            kept = score["fraction"]
        row = dict(
            char=c,
            cp=ord(c),
            mode=picked + 1,
            probabilities=prob.tolist(),
            topology=template["topology"],
            source_count=len(template["classes"]),
            dimensions=len(code),
            code=code.tolist(),
            damping=damp,
            fraction=kept,
            valid=bool(compatible(best, template["topology"])),
            points=sum(len(y) for _, y in best),
            loops=len(best),
            version=template["id"],
        )
        return best, row


@lru_cache(maxsize=2)
def _load(root, t):
    return Atlas(root)


def load(root):
    return _load(
        root,
        tuple(
            (root / "kana-atlas" / file).stat().st_mtime_ns for file in ["basis.json", "style.json"]
        ),
    )
