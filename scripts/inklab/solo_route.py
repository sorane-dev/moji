"""Decide between two hypotheses using only other letters and predictions.

One proposal composes the requested parts; one recovers the requested *name*
from its use in a larger design. A selector is fitted to validation letters.
The two scripts of a character are always left out together in cross-fitting.
"""

from argparse import ArgumentParser
from pathlib import Path
from time import monotonic
import json

import cv2
import numpy as np

from cubic import Contours
from metrics import compare
from pieces_data import STYLES
from score_loops import save, freeze, draws, verify, predictions
from role_notice import notices
from sources import ROOT, hash_of
from structure import spatial
from tree_data import Corpus


def read(path):
    return json.loads(path.read_text())


def figures(a, b):
    x = a.astype(np.float32) / 255.0
    y = b.astype(np.float32) / 255.0
    return 2 * (x * y).sum((-1, -2)) / ((x * x + y * y).sum((-1, -2)).clip(0.01))


def theme(a):
    x = a.astype(np.float32) / 255.0
    area = x.sum((1, 2)).clip(1.0)
    v = [np.log(area), (x * (1.0 - x)).sum((1, 2)) / area]
    blur = np.stack([cv2.GaussianBlur(q, (7, 7), 1.5) for q in x])
    v.append(abs(blur - x).sum((1, 2)) / area)
    for k in (1, 2):
        v.extend(
            [abs(np.diff(x, axis=k)).sum((1, 2)) / area, np.std(x.mean(axis=k), axis=1) / area]
        )
    return v


def affinity(a, b):
    raw = figures(a, b)
    coarse = [
        np.stack([cv2.resize(t, (22, 22), interpolation=cv2.INTER_AREA) for t in x]) for x in (a, b)
    ]
    return [raw, figures(*coarse)]


def utility(tiles, truth):
    q = compare(tiles, truth)
    fail = np.array(
        [spatial(a >= 128, b >= 128)["gap_error"] for a, b in zip(tiles, truth, strict=True)]
    )
    return np.stack([q["iou"], fail, q["area_pp"]], 1)


def value(m):
    return m @ np.array([1.0, -0.12, -0.007])


class Study:
    def __init__(self, root, split, style, solo=None):
        self.split = split
        self.style = style
        self.cut = STYLES.index(style)
        self.src = root / ("motion-val" if split == "val" else "interactions-test") / style
        self.dest = (solo or root / ("solo-" + split)) / style
        self.front = read(self.src / "manifest.json")
        self.back = read(self.dest / "manifest.json")
        self.index = np.array(self.back["indices"])
        self.chars = self.front["chars"]
        self.sub = self.back["chars"]
        assert self.sub == "".join(self.chars[i] for i in self.index)
        assert not self.back["source"]["missing"]
        c, guide, _, stamp = predictions(root, split, style)
        assert stamp["sha"] == self.front["guide"]
        self.query = c
        assert np.array_equal(np.flatnonzero(c["inverse"]), self.index)
        path = root / ("tree-" + split) / "inverse.npz"
        if not path.is_file():
            path = root / ("solo-inverse-" + split) / "inverse.npz"
        rec = read(path.with_suffix(".json"))
        assert hash_of(path) == rec["sha"] == self.back["source"]["guide"]
        assert rec["indices"] == self.back["indices"]
        self.guide = guide[self.index]
        with np.load(path) as z:
            self.inv = z["raw"][:, self.cut]
            self.traced = z[style]
        ok, raster = draws(self.src, self.front, "soft")
        assert ok.all()
        self.all = raster
        self.drafts = {"front": raster[self.index], "trace": self.traced}
        for k in self.back["fonts"]:
            ok, ink = draws(self.dest, self.back, k)
            assert ok.all()
            self.drafts[k] = ink

    def features(self, method):
        # All these attributes are available before rendering a test goal.
        u = self.drafts
        a = u["front"]
        b = u[method]
        forward = self.guide
        inverse = self.inv
        h = []
        for j, i in enumerate(self.index):
            note = self.front["notes"][i]
            source = note["ports"]
            support = [p.get("count", 0) for p in source] or [0]
            route = self.back["notes"][j]
            evidence = route["candidates"]
            record = evidence[route[method]]
            op = self.query["operator"][i]
            h.append(
                [
                    self.cut,
                    *(op == k for k in ("⿰", "⿱", "⿻", "atomic")),
                    op in "⿴⿵⿶⿷⿸⿹⿺",
                    self.query["same"][i],
                    self.query["single"][i],
                    self.query["peers"][i],
                    self.query["tree"][i],
                    self.query["depth"][i],
                    note.get("traced", False),
                    len(source),
                    sum(q.get("kind") == "role" for q in source),
                    np.log1p(min(support)),
                    np.log1p(max(support)),
                    np.log1p(len(evidence)),
                    np.log1p(record["count"]),
                    record["quality"],
                    record["agreement"],
                    *record["cost"],
                ]
            )
        feats = [np.asarray(h)]
        for x, y in (
            (a, b),
            (a, forward),
            (b, inverse),
            (a, inverse),
            (b, forward),
            (forward, inverse),
            (b, u["blind"]),
            (a, u["blind"]),
        ):
            feats.append(np.column_stack(affinity(x, y)))
        for layer in [a, b, forward, inverse]:
            feats.append(np.column_stack(theme(layer)))
        mat = np.column_stack(feats)
        if not np.isfinite(mat).all():
            raise ValueError("non-finite proposal features")
        return mat

    def validation(self, root):
        if self.split != "val":
            raise ValueError("selection on validation letters only")
        truth = Corpus(root).ink("val")[self.index, self.cut, ..., 0]
        return {key: utility(tiles, truth) for key, tiles in self.drafts.items()}

    def freeze(self, folder, method, use, confidence):
        folder.mkdir(parents=True, exist_ok=True)
        front = Contours(verify(self.front["fonts"]["soft"], self.src))
        back = Contours(verify(self.back["fonts"][method], self.dest))
        layers = {}
        notes = []
        selected = np.zeros(len(self.chars), bool)
        selected[self.index] = use
        inner = {i: j for j, i in enumerate(self.index)}
        try:
            for i, c in enumerate(self.chars):
                if selected[i]:
                    j = inner[i]
                    row = self.back["notes"][j]
                    p = row["candidates"][row[method]]
                    assert c not in p["examples"]
                    drawing = back.read(c)
                    n = dict(traced=False, ports=[dict(p, kind="inverse", key=c)])
                else:
                    drawing = front.read(c)
                    n = self.front["notes"][i]
                layers[ord(c)] = drawing
                notes.append(n)
        finally:
            front.close()
            back.close()
        rec = dict(
            style=self.style,
            split=self.split,
            chars=self.chars,
            ids=self.front["ids"],
            guide=self.front["guide"],
            notes=notes,
            chosen=selected.tolist(),
            inverse=self.index.tolist(),
            confidence=confidence.tolist(),
            method=method,
            forward=hash_of(self.src / "manifest.json"),
            restored=hash_of(self.dest / "manifest.json"),
            fonts={},
        )
        return rec, layers


def regress(x, y, regularizer):
    center = x.mean(0)
    sd = x.std(0).clip(1.0e-8)
    values = np.clip((x - center) / sd, -3, 3)
    mean = y.mean()
    beta = np.linalg.solve(
        values.T @ values + np.eye(values.shape[1]) * regularizer, values.T @ (y - mean)
    )
    return dict(center=center.tolist(), sd=sd.tolist(), beta=beta.tolist(), offset=float(mean))


def apply(x, fit):
    active = np.clip((x - fit["center"]) / fit["sd"], -3, 3)
    return active @ fit["beta"] + fit["offset"]


def select(root, folder, solo=None):
    studies = [Study(root, "val", s, solo) for s in STYLES]
    assert studies[0].sub == studies[1].sub
    report = [s.validation(root) for s in studies]
    opts = {k: np.stack([row[k] for row in report]) for k in report[0]}
    effects = {k: v.mean(axis=(0, 1)).tolist() for k, v in opts.items()}
    ranked = {}
    names = studies[0].sub
    fold = np.random.default_rng(594).permutation(len(names)) % 6
    fits = {}
    for method in ["expand", "vote"]:
        # Never use the test targets to decide which route to trust.
        a = np.stack([s.features(method) for s in studies])
        y = value(opts[method]) - value(opts["front"])
        for ridge in (25, 120, 600):
            score = np.zeros_like(y)
            for k in range(6):
                hold = fold == k
                fit = regress(np.vstack(a[:, ~hold]), y[:, ~hold].ravel(), ridge)
                score[:, hold] = apply(a[:, hold], fit)
            for pair in (True, False):
                pred = score.mean(0, keepdims=True) if pair else score
                chosen = pred > 0
                valid = np.where(chosen[..., None], opts[method], opts["front"])
                key = f"{method}-{ridge}-" + ("both" if pair else "one")
                ranked[key] = dict(
                    iou_gap_area=valid.mean(axis=(0, 1)).tolist(),
                    score=float(value(valid).mean()),
                    selected=float(chosen.mean()),
                )
                fits[key] = dict(
                    method=method,
                    pair=pair,
                    ridge=ridge,
                    law=regress(np.vstack(a), y.ravel(), ridge),
                )
    best = max(ranked, key=lambda k: ranked[k]["score"])
    row = dict(
        choices=effects,
        trials=ranked,
        best=best,
        setting=fits[best],
        validation=names,
        model=studies[0].back["model"],
        records=[hash_of(s.dest / "manifest.json") for s in studies],
    )
    folder.mkdir(exist_ok=True, parents=True)
    (folder / "route.json").write_text(
        json.dumps(row, indent=1, allow_nan=False, ensure_ascii=False) + "\n"
    )
    print(
        "validation", [(k, round(v[0], 4), round(v[1], 4)) for k, v in effects.items()], flush=True
    )
    print("cross-fit", best, ranked[best], flush=True)


def draw(root, folder):
    policy = read(folder / "route.json")
    fit = policy["setting"]
    method = fit["method"]
    studies = [Study(root, "test", s) for s in STYLES]
    assert studies[0].sub == studies[1].sub
    assert not set(studies[0].chars) & set(policy["validation"])
    assert all(s.back["model"] == policy["model"] for s in studies)
    x = np.stack([apply(s.features(method), fit["law"]) for s in studies])
    if fit["pair"]:
        x[:] = x.mean(0)
    for s, pred in zip(studies, x, strict=True):
        here = folder / s.style
        rec, layers = s.freeze(here, method, pred > 0, pred)
        rec["route"] = hash_of(folder / "route.json")
        rec["fonts"]["named"] = freeze(
            here, s.style, "named", layers, rec, notices(root, here), preserve=True
        )
        save(here, rec)
        print("proposed", s.style, len(s.chars), len(s.sub), int((pred > 0).sum()), flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--select", action="store_true")
    p.add_argument("--generate", action="store_true")
    p.add_argument("--val", type=Path)
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    if not (a.select or a.generate):
        p.error("choose --select or --generate")
    out = a.out or a.root / "solo-mix"
    start = monotonic()
    if a.select:
        select(a.root, out, a.val)
    if a.generate:
        draw(a.root, out)
    print(round(monotonic() - start, 2), "seconds")
