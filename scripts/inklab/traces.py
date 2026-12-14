"""Anonymous pen paths from independent, non-KAGE sources, or a user's sketch.

Tomoe data by Hiroyuki Komatsu, https://github.com/hiroyuki-komatsu/tomoe_data/
CC BY 4.0. KanjiVG © Ulrich Apel and contributors,
https://kanjivg.tagaini.net/, CC BY-SA 3.0.
Polyline samples retain drawing order, not elapsed time or pressure.
"""

import argparse
from collections import defaultdict
from gzip import open as gunzip
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET
from urllib.request import urlopen

from fontTools.pens.basePen import BasePen
from fontTools.svgLib.path import parse_path
import numpy as np

from print_data import CHARS, KREF, KTRAIN, KVAL, KTEST, ORDER
from sources import ROOT, HERE, hash_of

TOMOE = "https://raw.githubusercontent.com/hiroyuki-komatsu/tomoe_data/eb972ca751cc6c2dc6c7250a8ce29f08975876e4/"
CHECKS = {
    "all.tdic": "41d50c6ae4df24bac0c53f9ddc8a3d1eb96e436c4ab544b8c5b9b61dc267e8f4",
    "LICENSE": "658db76865743b3d619c69b756a7450565c56fd3b9cfab5537a0f9b1245b896c",
    "README.md": "dacf375e2e6e89fbfc19e30f09a9236f38051d23c0307cee2ddc7c2d53795a54",
}
LENGTH = 20
SIDE = 128
SPLITS = {
    "train": CHARS["train"] + KTRAIN,
    "val": CHARS["val"] + KVAL,
    "test": CHARS["test"] + KTEST,
    "show": CHARS["show"] + CHARS["probes"] + KREF,
}
assert set("".join(SPLITS.values())) == set(ORDER)
SOURCE_IDS = ("kanjivg", "tomoe")


def fetch(root):
    folder = root / "sources/tomoe"
    folder.mkdir(exist_ok=True, parents=True)
    for name, digest in CHECKS.items():
        path = folder / name
        if not path.exists():
            with urlopen(TOMOE + name, timeout=45) as res:
                path.write_bytes(res.read(8_000_000))
        if hash_of(path) != digest:
            raise ValueError(f"筆跡データのチェックサムが異なります {path}")
    specs = json.loads((HERE.parent.parent / "data/sources.json").read_text())
    ref = next(s for s in specs["sources"] if s["id"] == "kanjivg")["artifacts"][0]
    path = root / "sources/kanjivg" / ref["name"]
    if not path.is_file() or hash_of(path) != ref["sha256"]:
        raise ValueError(
            "先に scripts/fetch_sources.py --out "
            + str(root / "sources")
            + " kanjivg を実行してください"
        )
    return path


class TracePen(BasePen):
    def __init__(self):
        super().__init__(None)
        self.points = []

    def _moveTo(self, p):
        self.points.append(p)

    _lineTo = _moveTo

    def _curveToOne(self, b, c, d):
        p = np.array([self.points[-1], b, c, d])
        t = np.linspace(0, 1, 25)[1:]
        w = np.stack([(1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t**3], 1)
        self.points.extend((w @ p).tolist())


def sample_line(p, n=LENGTH):
    p = np.asarray(p, "float64")
    length = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    t = np.linspace(0, length[-1], n)
    return np.stack([np.interp(t, length, x) for x in p.T], -1).astype("float32")


def to_array(lines, width=128, height=None):
    if not isinstance(lines, list) or not 1 <= len(lines) <= 42:
        raise ValueError("ペンを上げるたびに分けた 1〜42 画の座標列を渡します")
    size = max(float(width), float(height or width))
    if not np.isfinite(size) or size <= 0:
        raise ValueError("用紙の大きさが正しくありません")
    strokes = []
    for line in lines:
        p = np.asarray(line, "float32")
        if p.ndim != 2 or p.shape[1] != 2 or not 1 <= len(p) <= 4096 or not np.isfinite(p).all():
            raise ValueError("各画は1〜4096個の [x, y] の並びで指定してください")
        if p.min() < -size * 0.1 or p.max() > size * 1.1:
            raise ValueError("用紙の外に点があります")
        strokes.append(
            sample_line((p + [(size - width) / 2, (size - (height or width)) / 2]) * (128 / size))
        )
    return np.stack(strokes)


def kanjivg(path):
    with gunzip(path, "rb") as f:
        for _, node in ET.iterparse(f, events=("end",)):
            if node.tag != "kanji":
                continue
            code = node.get("id").split("_")[-1]
            c = chr(int(code, 16))
            lines = []
            for tag in node.iter("path"):
                pen = TracePen()
                parse_path(tag.get("d"), pen)
                if pen.points:
                    lines.append(sample_line(pen.points) * (128 / 109))
            if lines:
                yield c, np.stack(lines)
            node.clear()


def tomoe(path):
    lines = iter(path.read_text().splitlines())
    while True:
        letter = next(lines, None)
        if letter is None:
            return
        if not letter.strip():
            continue
        count = next(lines)
        if not count.startswith(":"):
            raise ValueError((letter, count))
        ink = []
        for _ in range(int(count[1:])):
            record = next(lines)
            nums = list(map(int, re.findall(r"-?\d+", record)))
            assert nums[0] * 2 == len(nums) - 1, (letter, record)
            if nums[0]:
                ink.append(sample_line(np.array(nums[1:]).reshape(-1, 2)) * (128 / 320))
        if ink:
            yield letter, np.stack(ink)


def prepare(root):
    path = fetch(root)
    out = root / "trace"
    out.mkdir(exist_ok=True)
    report = {}
    raw = {}
    for name, provider in zip(
        SOURCE_IDS, (kanjivg(path), tomoe(root / "sources/tomoe/all.tdic")), strict=True
    ):
        chars = defaultdict(list)
        total = 0
        for letter, coords in provider:
            chars[letter].append(coords)
            total += 1
        raw[name] = chars
        report[name] = dict(distinct=len(chars), records=total)
        for split, text in SPLITS.items():
            # Only the first example of a test character enters the comparisons.
            codes = []
            lines = []
            for c in text:
                if c not in chars:
                    continue
                for a in chars[c] if split == "train" else chars[c][:1]:
                    codes.append(c)
                    lines.append(a)
            n = np.array([len(t) for t in lines])
            np.savez(
                out / (name + "-" + split + ".npz"),
                chars=np.array(codes),
                p=np.concatenate(lines),
                sizes=n,
            )
            report[name][split] = dict(
                records=len(lines),
                unique=len(set(codes)),
                kanji=len(set(c for c in codes if ord(c) >= 0x3400)),
                max_strokes=int(n.max()),
                strokes=int(n.sum()),
            )
            print(name, split, report[name][split], flush=True)
    for split, text in SPLITS.items():
        both = [c for c in text if all(c in v for v in raw.values())]
        report[split] = dict(
            common=len(both),
            same_stroke_count=sum(
                len(raw["kanjivg"][c][0]) == len(raw["tomoe"][c][0]) for c in both
            ),
        )
    (out / "traces.json").write_text(json.dumps(report, indent=2) + "\n")


def read(root, source, split):
    with np.load(root / "trace" / (source + "-" + split + ".npz")) as data:
        return "".join(data["chars"]), np.split(data["p"], np.cumsum(data["sizes"])[:-1])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    prepare(**vars(p.parse_args()))
