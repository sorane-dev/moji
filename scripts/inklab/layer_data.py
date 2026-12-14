"""Two independent checks of unsupervised component recovery.

Make Me a Hanzi is a collection of strokes extracted from Arphic Kai fonts.
KanjiVG is Japanese stroke data, printed here with a round nib of known
width. We use their stroke membership ONLY in the evaluation. The input
to each algorithm is one flattened image and an IDC with two components.
No pixels or identities from these tasks are added to the type models.
"""

import argparse
from collections import Counter
from gzip import open as gunzip
import json
from pathlib import Path
from time import monotonic
from urllib.request import urlopen
from xml.etree import ElementTree as ET

import cv2
from fontTools.svgLib.path import parse_path
import numpy as np

from elastic_curves import Convert, polygon, render
from sources import ROOT, HERE, hash_of
from traces import TracePen

cv2.setNumThreads(1)
MMREF = "bddc96d41bef78427ed0e034e9f7e31d71fd1b92"
MMFILES = {
    "graphics.txt": "a28c478b5178e98f67f510b2d52fde08a69dc664654ef43498253b9b764d46ee",
    "dictionary.txt": "744bb05d5b0742e9ee35c37791f94d56a173349b3367569e7ca11e510364d203",
    "COPYING": "26fa6b699b32401de4b75a4af574c2e0a99b3df6cb12df9313d257ee4634359c",
    "LGPL": "eeb6fd06beac4a94a12ffb66876ecd6af68d5b6f38650d5f11aa90125933098b",
    "APL/english/ARPHICPL.TXT": "3a5e90c0957524a89e48203febcd4492ca4393678abaa7e5b4d70f3ff32b386d",
}
BOOKS = ["arphic", "kanjivg"]


def fetch(root):
    folder = root / "sources/makemeahanzi"
    for name, sha in MMFILES.items():
        path = folder / name
        if not path.is_file():
            src = "https://raw.githubusercontent.com/skishore/makemeahanzi/" + MMREF + "/" + name
            with urlopen(src, timeout=80) as r:
                raw = r.read(32_000_000)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        if hash_of(path) != sha:
            raise ValueError("inconsistent Make Me a Hanzi release " + str(path))
    return folder


def arphic(root, excluded):
    folder = fetch(root)
    with (folder / "dictionary.txt").open() as f, (folder / "graphics.txt").open() as g:
        for d, w in zip(f, g, strict=True):
            rec = json.loads(d)
            ink = json.loads(w)
            c = rec["character"]
            assert c == ink["character"]
            q = rec["decomposition"]
            if len(q) != 3 or q[0] not in "⿰⿱" or "？" in q or c in q[1:]:
                excluded["formula"] += 1
                continue
            groups = rec["matches"]
            if (
                len(groups) != len(ink["strokes"])
                or not all(groups)
                or {a[0] for a in groups} != {0, 1}
            ):
                excluded["unmatched"] += 1
                continue
            layers = np.zeros((2, 128, 128), np.uint8)
            for match, path in zip(groups, ink["strokes"], strict=True):
                pen = Convert(None, 1 / 8.0, 900 / 8.0)
                parse_path(path, pen)
                x, tag, end, *_ = polygon(pen.loops)
                np.maximum(layers[match[0]], render(x, tag, end), out=layers[match[0]])
            if np.any(layers.sum((1, 2)) < 2000):
                excluded["small"] += 1
                continue
            yield c, q, layers


def attr(node, key):
    return next((v for k, v in node.attrib.items() if k.rsplit("}", 1)[-1] == key), "")


def kanjivg(root, excluded):
    source = json.loads((HERE.parent.parent / "data/sources.json").read_text())
    spec = next(a for a in source["sources"] if a["id"] == "kanjivg")["artifacts"][0]
    path = root / "sources/kanjivg" / spec["name"]
    if not path.is_file() or hash_of(path) != spec["sha256"]:
        raise ValueError(
            "先に scripts/fetch_sources.py --out "
            + str(root / "sources")
            + " kanjivg を実行してください"
        )
    with gunzip(path, "rb") as f:
        for _, node in ET.iterparse(f, events=("end",)):
            if node.tag != "kanji":
                continue
            c = chr(int(node.get("id").split("_")[-1], 16))
            base = node[0]
            node.clear()
            if len(base) != 2 or not all(a.tag == "g" for a in base):
                excluded["structure"] += 1
                continue
            axis = tuple(attr(a, "position") for a in base)
            op = {("left", "right"): "⿰", ("top", "bottom"): "⿱"}.get(axis)
            names = [attr(a, "element") for a in base]
            if not op or any(len(t) != 1 or t == c for t in names):
                excluded["unassigned"] += 1
                continue
            layers = np.zeros((2, 128, 128), np.uint8)
            for i, a in enumerate(base):
                mask = np.zeros((512, 512), np.uint8)
                for path0 in a.iter("path"):
                    pen = TracePen()
                    parse_path(path0.get("d"), pen)
                    pts = np.rint(np.array(pen.points) * (512.0 / 109.0)).astype(np.int32)
                    cv2.polylines(mask, [pts], False, 255, 18, cv2.LINE_AA)
                layers[i] = cv2.resize(mask, (128, 128), interpolation=cv2.INTER_AREA)
            if np.any(layers.sum((1, 2)) < 2000):
                excluded["small"] += 1
                continue
            yield c, op + "".join(names), layers


def build(root, name):
    t = monotonic()
    path = root / "layer-data" / name
    path.mkdir(parents=True, exist_ok=True)
    rows = []
    seen = set()
    excluded = Counter()
    with (path / "ink.bin").open("wb") as merged, (path / "answers.bin").open("wb") as target:
        for c, q, layers in (arphic if name == "arphic" else kanjivg)(root, excluded):
            if c in seen:
                raise ValueError("duplicate: " + c)
            seen.add(c)
            rows.append((c, q, None))
            merged.write(np.maximum(*layers).tobytes())
            target.write(np.packbits(layers >= 128, axis=2).tobytes())
            if len(rows) % 1000 == 0:
                print(name, len(rows), round(monotonic() - t, 1), flush=True)
    tb = sum(q[0] == "⿱" for c, q, _ in rows)
    print(name, len(rows), tb, excluded, round(monotonic() - t, 1), flush=True)
    (path / "index.json").write_text(
        json.dumps(
            dict(
                rows=rows,
                n=len(rows),
                tb=tb,
                excluded=excluded,
                ink=hash_of(path / "ink.bin"),
                answers=hash_of(path / "answers.bin"),
            ),
            ensure_ascii=False,
        )
        + "\n"
    )


class InkBook:
    def __init__(self, root, name):
        self.folder = root / "layer-data" / name
        self.config = json.loads((self.folder / "index.json").read_text())
        self.rows = {"train": self.config["rows"]}
        self.index = {c: i for i, (c, q, _) in enumerate(self.rows["train"])}
        self.input = np.memmap(
            self.folder / "ink.bin", np.uint8, mode="r", shape=(len(self.index), 128, 128)
        )
        assert hash_of(self.folder / "ink.bin") == self.config["ink"]

    def get(self, k, c):
        return self.input[self.index[c], :, :, None]


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--sets", nargs="+", choices=BOOKS, default=BOOKS)
    a = ap.parse_args()
    for s in a.sets:
        build(a.root, s)
