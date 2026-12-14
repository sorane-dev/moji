"""A small, fully crossed Japanese design panel for inference of missing kana.

No target font is used for choosing references. The 38 query characters are
disjoint from the inventory of 16 kanji and 54 selectable kana. No small or
voiced counterparts enter the inventory. Every face has every character.
"""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.request import urlopen
from urllib.parse import quote

import cv2
import numpy as np

from print_data import REF, KREF, KTEST, Face, indices, coverage, matrix
from sources import GOOGLE, ROOT, FACES, fonts, hash_of

MORE = json.loads(Path(__file__).with_name("kana-sources.json").read_text())
HIRA = (
    "あいうえおかきくけこさしすせそたちつてとなにぬねのはひふへほまみむめもやゆよらりるれろわをん"
)
KATA = "".join(chr(ord(c) + 96) for c in HIRA)
SEQUENCE = REF + HIRA + KATA
QUERY = "".join(c for c in SEQUENCE if c in KTEST)
OFFER = "".join(c for c in SEQUENCE if c not in QUERY)
assert len(SEQUENCE) == len(set(SEQUENCE)) == 108 and len(QUERY) == 38 and set(KREF) <= set(OFFER)
PANEL = dict(
    train=FACES["content"] + FACES["train"],
    val=["Murecho[wght]", "Yomogi-Regular"],
    test=FACES["test"],
    final=FACES["final"],
    extra=[Path(f).stem for v in MORE.values() for f in v if f.endswith(".ttf")],
)


def names():
    return sum(PANEL.values(), [])


def family(name):
    # Conservative group for resampling cuts: allow weights and adjacent
    # series by the same producer to move together.
    for i in ("BIZUD", "Yuji", "Kaisei", "Shippori", "Noto", "ipaex", "Zen"):
        if name.startswith(i):
            return i
    return re.split("-|\\[", name)[0]


def files(root, fetch=False):
    result = fonts(root)
    for sub, items in MORE.items():
        folder = root / "sources/extra" / sub
        for name, check in items.items():
            file = folder / name
            if fetch and not file.exists():
                with urlopen(GOOGLE + sub + "/" + quote(name), timeout=120) as r:
                    raw = r.read(50000000)
                if sha256(raw).hexdigest() != check:
                    raise ValueError("unexpected version of " + name)
                folder.mkdir(parents=True, exist_ok=True)
                file.write_bytes(raw)
            if fetch and hash_of(file) != check:
                raise ValueError("source mismatch " + name)
            if name.endswith(".ttf"):
                result[file.stem] = file
    return result


def index(chars):
    return np.array([SEQUENCE.index(c) for c in chars], int)


def positions(split):
    return np.asarray([names().index(n) for n in PANEL[split]])


def boxes(x):
    r = x.shape[-1]
    grid = (np.arange(r) + 0.5) / r
    x = x.astype("float32") / 255
    area = x.mean((1, 2))
    mass = area * r * r
    v = x.sum(1) / mass[:, None]
    h = x.sum(2) / mass[:, None]
    cx = v @ grid
    cy = h @ grid
    rx = np.sqrt(v @ (grid**2) - cx**2)
    ry = np.sqrt(h @ (grid**2) - cy**2)
    xy = ((x @ grid) @ grid) / mass
    skew = (xy - cx * cy) / (rx * ry)
    return np.stack([np.log(area), cx, cy, np.log(rx), np.log(ry), skew], -1)


CORE = [
    "black",
    "center_x",
    "center_y",
    "spread_x",
    "spread_y",
    "tilt",
    "length",
    "contrast",
    "diagonal",
    "curve",
]


def properties(images):
    """Print size, inertia and directionality. No registration to a template.

    Edge projections proxy the contribution of outlines of each normal.
    Autocorrelations include stroke widths as well as neighboring white.
    """
    batch = images.shape[:-2]
    side = images.shape[-1]
    if images.shape[-2] != side or side != 128:
        raise ValueError("一字は 128×128 画素で指定してください")
    v = images.reshape(-1, side, side)
    if (v.sum((1, 2)) < 255 * 2).any():
        raise ValueError("見本に空白があります")

    def features(x):
        m = boxes(x)
        a = x.astype("float32") / 255
        smooth = np.stack(
            [cv2.GaussianBlur(t, (7, 7), 1.1, borderType=cv2.BORDER_CONSTANT) for t in a]
        )
        dy, dx = np.gradient(smooth, axis=(1, 2))
        # Four weights are 1, cos(2t), sin(2t) and cos(4t) of the normal.
        norm = np.sqrt(dx * dx + dy * dy)
        p = norm.sum((1, 2))
        u = (dx * dx - dy * dy) / (norm * norm + 1.0e-8)
        t = 2 * dx * dy / (norm * norm + 1.0e-8)

        def w(z):
            return (norm * z).sum((1, 2)) / p

        directions = np.column_stack((np.log(p / side), w(u), w(t), w(2 * u**2 - 1)))
        total = a.sum((1, 2))
        chords = [
            (
                a[:, : side - y, max(0, -x) : side - max(0, x)]
                * a[:, y:, max(0, x) : side - max(0, -x)]
            ).sum((1, 2))
            / total
            for s in (2, 5, 10, 20)
            for y, x in ((0, s), (s, 0), (s, s), (s, -s))
        ]
        return np.column_stack([m, directions, *chords])

    return np.concatenate([features(v[i : i + 64]) for i in range(0, len(v), 64)]).reshape(
        *batch, -1
    )


def read(root):
    return np.load(root / "kana/ink.npy", mmap_mode="r")


def prepare(root):
    folder = root / "kana"
    folder.mkdir(exist_ok=True)
    extra = files(root, True)
    panel = []
    for n in names():
        if n in PANEL["extra"]:
            face = Face(extra[n])
            letters = [face.draw(c) for c in SEQUENCE]
            if any(x is None for x in letters):
                raise ValueError(n)
            series = np.stack(letters)
        else:
            assert coverage(root, [n])[0, indices(SEQUENCE)].all()
            series = matrix(root, n)[indices(SEQUENCE), :, :, 0].copy()
        panel.append(series)
    tab = np.stack(panel)
    families = {}
    for k, s in PANEL.items():
        f = set(map(family, s))
        assert not f.intersection(set().union(*families.values()))
        families[k] = f
    train = positions("train")
    # Pairwise intersections are an audit only, not a selection score.
    # Test at native resolution with exact alpha equality for each glyph.
    eq = []
    hashes = np.asarray([[sha256(x).hexdigest() for x in z] for z in tab])
    for i, n in enumerate(names()):
        if i in train:
            continue
        j = (hashes[train] == hashes[i]).sum(1)
        if j.max():
            eq.append([n, names()[train[j.argmax()]], int(j.max())])
        if j.max() >= 5:
            raise ValueError("near-duplicate source " + n)
    np.save(folder / "ink.npy", tab)
    np.save(folder / "properties.npy", properties(tab))
    meta = dict(
        panel=PANEL,
        letters=SEQUENCE,
        query=QUERY,
        allowed=OFFER,
        families={k: sorted(s) for k, s in families.items()},
        shared=eq,
        inputs={n: hash_of(extra[n]) for n in names()},
        sha=hash_of(folder / "ink.npy"),
    )
    (folder / "config.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n")
    print(tab.shape, eq)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT)
    prepare(**vars(parser.parse_args()))
