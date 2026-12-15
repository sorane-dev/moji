"""Compile the role dictionary for the two-part vector composer.

The dictionary holds one or more learned native contour programs per
(component, position, layout). No complete font, complete test glyph,
KAGE program or joint image prediction is needed by the deployed engine.
"""

from argparse import ArgumentParser
from dataclasses import dataclass
from pathlib import Path
import json
from time import monotonic
import numpy as np

from counterform_edit import predict, network, adjust
from ids_tree import parse, write
from loop_model import Lexicon, limit
from loop_press import support
from pieces_data import STYLES
from counterform_data import build
from rays_data import inspect
from sources import ROOT, hash_of, HERE

SCALE = 128.0
ROLES = "⿰⿱"
# Selected before testing, including the two diagnostic controls.
VECTOR_MODE = "strong"


def fields(formula):
    tree = parse(formula)
    if isinstance(tree, str) or tree[0] not in ROLES:
        raise ValueError("左右か上下の2部品です")
    op, parts = tree
    keys = [(op, j, write(p)) for j, p in enumerate(parts)]
    return keys


def examples(book, entry, number=3):
    def rank(i):
        p = book.get(i)
        return float(support(p) + 0.23 * np.log1p(p.count))

    return sorted(book.keys.get(entry, []), key=rank, reverse=True)[:number]


def make(root, style, number):
    tick = monotonic()
    book = Lexicon(root, style)
    out = root / "rays" / style
    out.mkdir(parents=True, exist_ok=True)
    coords = []
    rows = []
    previous = 0
    count = 0
    for key, entry in book.index.items():
        if len(key) != 3 or key[0] not in ROLES:
            continue
        groups = examples(book, entry, number)
        if not groups:
            continue
        count += 1
        for g in groups:
            p = book.get(g)
            a = p.center
            if not 2 <= len(a) < 1024 or (abs(a) > 245).any():
                raise ValueError(str(key))
            assert p.ends[-1] == len(a)
            r = np.rint(a * SCALE).astype("<i2")
            flags = p.anchor.astype("<i2").copy()
            assert set(np.unique(flags)).issubset({0, 1})
            flags[p.ends - 1] += 2
            packed = np.column_stack((r, flags)).astype("<i2")
            coords.append(packed)
            quality = (
                np.rint(
                    1000
                    * np.array(
                        [p.facts[k] for k in ("quality", "confidence", "uncertainty", "complete")]
                    )
                )
                .astype(int)
                .tolist()
            )
            rows.append([*key, g, p.count, p.examples, previous, len(a), quality])
            previous += len(a)
    table = np.concatenate(coords)
    table.tofile(out / "shape.bin")
    data = dict(
        style=style,
        scale=SCALE,
        source=book.stamp,
        sha=hash_of(out / "shape.bin"),
        profiles=hash_of(HERE / "rays.rs"),
        size=len(table),
        roles=count,
        items=rows,
    )
    (out / "inventory.json").write_text(
        json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
    )
    print(
        style, len(rows), len(table), table.nbytes, count, round(monotonic() - tick, 1), flush=True
    )


@dataclass
class Source:
    key: tuple
    group: int
    count: int
    samples: str
    data: np.ndarray
    quality: list

    def paths(self):
        end = np.flatnonzero(self.data[:, 2] & 2) + 1
        return build(self.data[:, :2] / SCALE, self.data[:, 2] & 1, end)


class Inventory:
    def __init__(self, root, style):
        folder = root / "rays" / style
        self.style = style
        self.path = folder / "inventory.json"
        self.meta = json.loads(self.path.read_text())
        assert self.meta["style"] == style and self.meta["scale"] == SCALE
        assert self.meta["sha"] == hash_of(folder / "shape.bin")
        table = np.fromfile(folder / "shape.bin", dtype="<i2").reshape(-1, 3)
        assert len(table) == self.meta["size"]
        self.entries = {}
        for op, j, key, g, n, chars, offset, m, q in self.meta["items"]:
            token = op, j, key
            p = Source(token, g, n, chars, table[offset : offset + m], q)
            self.entries.setdefault(token, []).append(p)

    def pair(self, formula, choice=(0, 0)):
        keys = fields(formula)
        if not all(self.entries.get(t) for t in keys):
            return
        return [self.entries[t][i] for t, i in zip(keys, choice, strict=True)]


def geometry(pair, style):
    counts = []
    vectors = []
    for i, source in enumerate(pair):
        assert source.key[1] == i
        counts.append(source.count)
        vectors.append(source.data)
    assert pair[0].key[0] == pair[1].key[0]
    layers = [o.paths() for o in pair]
    # The archived node list is canonical, also for closing cubics. A
    # closing handle can be coincident with the start after quantization,
    # so gather by program here instead of inferring from coordinates.
    z = np.concatenate(vectors)
    pos = z[:, :2].astype("float32") / SCALE
    flags = z[:, 2]
    starts = np.r_[0, np.flatnonzero(flags & 2)[:-1] + 1]
    where = []
    for i, j in zip(starts, np.flatnonzero(flags & 2), strict=True):
        where.append(np.arange(i, j + 1) if flags[j] & 1 else np.r_[i : j + 1, i])
    assert len(where) == sum(map(len, layers))
    views = inspect(
        pos,
        flags & 1 != 0,
        flags & 2 != 0,
        len(vectors[0]),
        counts,
        pair[0].key[0] == "⿱",
        STYLES.index(style),
    )
    return layers, (pos, where, views)


def contextual(book, pair):
    progs = [book.get(p.group) for p in pair]
    codes = [p.token for p in progs]
    layers = []
    for j, p in enumerate(progs):
        if p.rank:
            z = book.partner(codes, j) @ p.context_slope + p.context_origin
            x = p.coordinates(limit(z))
        else:
            x = p.center
        layers.append(p.paths(x))
    return layers


def planar(layers, origin, delta):
    # Closest affine motion per part, in least squares on all points,
    # given the actual motion predicted by the nonlinear model.
    x, take, _ = origin
    z = delta.copy()
    cut = take[len(layers[0])][0]
    for part in (slice(0, cut), slice(cut, None)):
        a = np.column_stack([np.ones(len(x[part])), x[part]])
        z[part] = a @ np.linalg.lstsq(a, delta[part], rcond=1.0e-7)[0]
    return z


def corrections(model, style, symbols, methods, plain=False):
    net = network(model, hash_of(model / "model.safetensors"))
    cfg = json.loads((model / "config.json").read_text())
    assert cfg["structure"]["vector"] and cfg["structure"]["plain"] == plain
    cases = {}
    layers = {}
    for j, pair in symbols.items():
        layers[j], cases[j] = geometry(pair, style)
    for i, motion, log in predict(net, cases):
        items = {}
        for name in methods:
            mode = VECTOR_MODE if name in ("affine", "plain") else name
            items[name] = adjust(
                layers[i], cases[i], motion, log, mode, project=planar if name == "affine" else None
            )
        yield i, items


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--style", choices=STYLES, required=True)
    p.add_argument("--number", type=int, default=3)
    make(**vars(p.parse_args()))
