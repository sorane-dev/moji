"""Test whole-character weight fitting before regenerating terminals.

The two sources are full, anonymous contours. One uses a typeset
regular master. The second combines the strokes of a KAGE draft.
Fitting uses just the 16 print proofs in CHARS['probes'].
"""

from argparse import ArgumentParser
from pathlib import Path
import json

from fontTools.svgLib.path import parse_path
import numpy as np
import pathops

from cut_geometry import prepare, paths_from
from cut_port import Stylist
from elastic_curves import Convert, Contours
from print_data import Face
from sources import CHARS, ROOT, fonts


CHECK = "木三永水寺雨春泉藿柗煐擋丒嗎祘齝"


def kage_material(root, letters):
    lines = {}
    for batch in ("nibs", "nibs/wide/nibs"):
        with (root / batch / "kage.jsonl").open() as f:
            for line in f:
                c = json.loads(line[: line.find(",")][1:])
                if c in letters:
                    lines[c] = json.loads(line)[1]
    assert set(lines) == letters
    return lines


def as_contours(rows, sans=False):
    p = pathops.Path()
    pen = p.getPen()
    for row in rows:
        if row[4 + int(sans)]:
            parse_path(row[4 + int(sans)], pen)
    out = Convert(None, 0.64, 0.0)
    pathops.simplify(p, clockwise=True).draw(out)
    return [(o, xy * [1, -1]) for o, xy in out.loops]


def parts(paths):
    result = []
    for ops, xy in paths:
        xy = np.round(xy / 0.128, 4).tolist()
        out = list(xy[0])
        i = 1
        for verb in ops[1:-1]:
            n = {"lineTo": 1, "curveTo": 3}[verb]
            out.append(n)
            for j in range(i, i + n):
                out.extend(xy[j])
            i += n
        assert i == len(xy)
        if xy[0] != xy[-1]:
            out.extend([1, *xy[0]])
        result.append(out)
    return result


class Substrate:
    def __init__(self, root, source, target, sans, materials=None, probes=CHARS["probes"]):
        self.style = Stylist()
        self.f = fonts(root)
        if source == "kage":
            self.name = "kage"
            self.source = None
            self.get = lambda c: as_contours(materials[c], sans)
        else:
            self.name = source
            self.source = Contours(self.f[source])
            self.get = self.source.get
        paths = [self.get(c) for c in probes]
        before = [prepare(p)["img"] for p in paths]
        target_face = Face(self.f[target])
        after = [target_face.draw(c) for c in probes]
        self.rule = self.style.learn(probes, paths, before, after, False)

    def solve(self, c, methods):
        paths = self.get(c)
        item = prepare(paths)
        steps = self.style.apply(item, self.rule, methods)
        return {
            "input": paths,
            **{mode: paths_from(item, paths, item["x"] + v) for mode, v in steps.items()},
        }

    def close(self):
        if self.source is not None:
            self.source.close()


def compare(o):
    output = o.root / "nibs/body"
    output.mkdir(exist_ok=True)
    sans = "Gothic" in o.target
    faces = ["NotoSansCJK-Regular" if sans else "NotoSerifCJK-Regular", "kage"]
    letters = list(dict.fromkeys(o.text))
    material = kage_material(o.root, set(letters + list(CHARS["probes"])))
    t = Contours(fonts(o.root)[o.target])
    base = {c: t.get(c) for c in letters if ord(c) in t.map}
    t.close()
    result = {c: {"reference": parts(p)} for c, p in base.items()}
    methods = ("body", "safe", "adapt", "fitted", "airref", "meetref")
    for source in faces:
        infer = Substrate(o.root, source, o.target, sans, material)
        print(source, "style", infer.rule.condition.round(2), flush=True)
        scores = {}
        for c, goal in base.items():
            if infer.source is not None and ord(c) not in infer.source.map:
                continue
            expected = prepare(goal)["img"].astype(float)
            forms = infer.solve(c, methods)
            for mode, form in forms.items():
                mask = prepare(form)["img"].astype(float)
                iou = np.minimum(mask, expected).sum() / np.maximum(mask, expected).sum()
                scores.setdefault(mode, []).append([iou, mask.sum() / expected.sum()])
                result[c][source + "-" + mode] = parts(form)
        for k, v in scores.items():
            print(k, len(v), np.round(np.mean(v, 0), 4))
        infer.close()
    dest = output / (o.target + ".json")
    dest.write_text(json.dumps(result, allow_nan=False, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--target", default="BIZUDMincho-Bold")
    p.add_argument("--text", default=CHECK)
    compare(p.parse_args())
