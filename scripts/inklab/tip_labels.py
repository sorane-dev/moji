"""Independent hints for terminal *classes* from KanjiVG.

KanjiVG © Ulrich Apel and contributors, CC BY-SA 3.0.
Only the extraction stage consults these paths. The decoder never sees
KanjiVG coordinates, codepoints, KAGE data, or glyph identifiers.
"""

from argparse import ArgumentParser
from collections import Counter
from gzip import open as gunzip
import json
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np

from print_data import CHARS
from traces import TracePen, sample_line, parse_path
from sources import ROOT, hash_of

KINDS = ["鱗", "左払い", "右払い", "はね"]
OPS = {"㇐": 0, "㇒": 1, "㇏": 2, "㇚": 3, "㇆": 3, "㇆a": 3, "㇁": 3, "㇆/㇚": 3}
SPLITS = ["train", "val", "test", "show", "probes"]
LABELS = {ch: i for i, key in enumerate(SPLITS) for ch in CHARS[key]}


def hints(path):
    with gunzip(path, "rb") as f:
        for _, node in ET.iterparse(f):
            if node.tag != "kanji":
                continue
            c = chr(int(node.get("id").split("_")[-1], 16))
            if c in LABELS:
                tags = list(node.iter("path"))
                strokes = []
                for i, tag in enumerate(tags):
                    typ = next((v for k, v in tag.attrib.items() if k.endswith("}type")), "")
                    if typ not in OPS:
                        continue
                    pen = TracePen()
                    parse_path(tag.get("d"), pen)
                    if len(pen.points) < 2:
                        continue
                    v = sample_line(pen.points, 32) * (1000.0 / 109)
                    k = OPS[typ]
                    x, y = v[-1]
                    if k == 3:
                        # The lowest point of the turning hook is usually
                        # closer to the underlying stem than the final dot.
                        x, y = v[v[:, 1].argmax()]
                    length = np.linalg.norm(np.diff(v, axis=0), axis=-1).sum()
                    strokes.append(
                        [i, k, round(float(x), 1), round(float(y), 1), round(float(length), 1)]
                    )
                if strokes:
                    yield c, [len(tags), strokes]
            node.clear()


def prepare(root):
    files = list((root / "sources/kanjivg").glob("kanjivg-*.xml.gz"))
    if len(files) != 1:
        raise ValueError("expected one KanjiVG release")
    content = dict(hints(files[0]))
    dest = root / "nibs"
    dest.mkdir(parents=True, exist_ok=True)
    info = {"kanjivg": hash_of(files[0]), "hints": content}
    (dest / "hints.json").write_text(
        json.dumps(info, ensure_ascii=False, separators=(",", ":")) + "\n"
    )
    print(
        len(content),
        Counter(k for c, (n, strokes) in content.items() if LABELS[c] == 0 for i, k, *_ in strokes),
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    prepare(p.parse_args().root)
