"""One-step IDS composition. Independent full forms from two actual font files.

The model is never given the full ideograph for the request. Stop after the
first binary split. Other structures are recorded as coverage failures.
"""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from fontTools.ttLib import TTFont

from print_data import Face, field
from sources import ROOT, FACES, CHARS, fonts

FEATURED = "林休明語地体海紙細森露雲霧泉味読橋湖新村相草神想時虹波花秋枝酒詩望暗精箱記寺緑星械町姉苗傘嫁湖清栄結辞樹信持切秋雪思駅菜言話稲校紙待森盟耐村線雲霧島秋鈴晴朝景愛字空案格針見桜蛙芽"
ORIENT = "⿰⿱"
STYLES = ["gothic", "mincho"]


def read_ids(path):
    result = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if not line.startswith("U+"):
            continue
        num, ch, *rows = line.split("\t")
        assert int(num[2:], 16) == ord(ch)
        prefer = [x for x in rows if "J" in x.partition("$")[2]]
        q = (prefer or rows)[0].removeprefix("^").partition("$")[0]
        # No simplification of variant, abstract or missing components.
        if len(q) == 3 and q[0] in ORIENT and ch not in q[1:]:
            result[ch] = (q, bool(prefer))
    return result


def assign(root):
    used = read_ids(root / "sources/IDS.TXT")
    maps = []
    for key in FACES["content"]:
        with TTFont(fonts(root)[key], fontNumber=0, lazy=True) as f:
            maps.append({chr(u): f.getGlyphID(gid) for u, gid in f.getBestCmap().items()})
    present = set.intersection(*[set(m) for m in maps])
    good = {c: q for c, (q, j) in used.items() if c in present and set(q[1:]) <= present}
    blocks = [set() for _ in maps]
    seen = [set() for _ in maps]
    protected = []  # filled after all three non-training partitions

    def identity(m, q):
        return (q[0], m[q[1]], m[q[2]])

    splits = {}
    pairs = []
    for name, sequence in [
        ("test", CHARS["test"]),
        ("val", CHARS["val"]),
        ("gallery", CHARS["show"] + FEATURED),
        ("train", sorted(good)),
    ]:
        a = []
        for c in dict.fromkeys(sequence):
            if c not in good:
                continue
            q = good[c]
            if any(m[c] in b or identity(m, q) in s for m, b, s in zip(maps, blocks, seen)):
                continue
            if name == "train" and any(m[d] in b for m, b in zip(maps, protected) for d in q[1:]):
                continue
            for m, b, s in zip(maps, blocks, seen):
                b.add(m[c])
                s.add(identity(m, q))
            a.append([c, q, used[c][1]])
        if name == "gallery":
            protected = [set(b) for b in blocks]
        splits[name] = a
        pairs.extend(a)
    counts = Counter((q[0], i, ch) for _, q, _ in splits["train"] for i, ch in enumerate(q[1:]))
    for name, rows in splits.items():
        print(
            name,
            len(rows),
            "explicit J",
            sum(j for c, q, j in rows),
            "LR",
            sum(q[0] == ORIENT[0] for c, q, j in rows),
            "known roles",
            sum(all(counts[q[0], i, ch] > 0 for i, ch in enumerate(q[1:])) for c, q, j in rows),
        )
    allchars = "".join(sorted(set("".join(c + q[1:] for c, q, j in pairs))))
    meta = dict(chars=allchars, styles=FACES["content"], splits=splits)
    folder = root / "pieces"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "ids.json").write_text(json.dumps(meta, ensure_ascii=False, separators=(",", ":")))
    return meta


def draw(args):
    root, j, chars, overwrite = args
    folder = root / "pieces"
    file = folder / (STYLES[j] + ".npy")
    font = Face(fonts(root)[FACES["content"][j]])
    temp = file.with_suffix(".tmp")
    if file.exists() and not overwrite:
        raise FileExistsError(f"{file} already exists, use --replace")
    store = np.lib.format.open_memmap(
        temp, mode="w+", shape=(len(chars), 128, 128, 2), dtype="uint8"
    )
    for i, c in enumerate(chars):
        image = font.draw(c)
        if image is None:
            raise ValueError(f"{c} in {STYLES[j]}")
        store[i] = field(image)
    store.flush()
    del store
    temp.replace(file)


def verify(root):
    idx = Pieces(root)
    held = set()
    for name, items in idx.rows.items():
        if name != "train":
            held.update(c for c, q, j in items)
    train = set("".join(c + q[1:] for c, q, j in idx.rows["train"]))
    assert not held & train
    for i in range(2):
        # Catch aliases invisible to the cmap, including alternate outlines that
        # rasterize identically. Equality is an audit only, not a similarity metric.
        def fingerprint(c):
            return sha256(idx.source[i][idx.index[c], ..., 0].tobytes()).digest()

        used = {fingerprint(c): c for c in train}
        dup = {c: used[fingerprint(c)] for c in sorted(held) if fingerprint(c) in used}
        print(STYLES[i], "exact raster alias", dup)
        assert not dup


class Pieces:
    def __init__(self, root):
        self.folder = root / "pieces"
        info = json.loads((self.folder / "ids.json").read_text())
        self.chars = info["chars"]
        self.index = {c: i for i, c in enumerate(self.chars)}
        self.source = [np.load(self.folder / (style + ".npy"), mmap_mode="r") for style in STYLES]
        self.rows = info["splits"]
        assert all(a.shape == (len(self.chars), 128, 128, 2) for a in self.source)

    def get(self, style, ch):
        return self.source[style][self.index[ch]]

    def isolated(self, style, q):
        if len(q) != 3 or q[0] not in ORIENT:
            raise ValueError("左右か上下の二部品を指定してください")
        return np.stack([self.get(style, ch) for ch in q[1:]])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--verify", action="store_true")
    p.add_argument("--replace", action="store_true")
    a = p.parse_args()
    if not a.verify:
        if not a.replace and (a.root / "pieces/ids.json").exists():
            p.error("specify --replace to rebuild cached data")
        meta = assign(a.root)
        with ProcessPoolExecutor(max_workers=2) as pool:
            list(pool.map(draw, [(a.root, j, meta["chars"], a.replace) for j in range(2)]))
    verify(a.root)
