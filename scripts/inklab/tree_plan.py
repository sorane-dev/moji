"""Compile a formula into reusable subexpressions without glyph coordinates.

The assembly path receives a tree only. Only the separately reported
'inverse' task is allowed to know the root character as a symbol.
"""

from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
import re

import numpy as np
import torch

from cool import pace
from ids_tree import parse, write, SLOTS
from tree_inputs import Tables, compress
from tree_model import read_model, warp_grids, ink
from tree_ridge import COUNT, MAX

MODES = ["same", "single", "peers", "tree", "expand", "inverse", "backoff"]


@lru_cache(maxsize=2)
def alternatives(path):
    # Published approximate substitutions for unencoded parts are last
    # resorts, never silently merged into the identity of a symbol.
    result = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        hit = re.fullmatch(r"#\s*(\{[0-9]+\})\t[^\t]+\t([^\t ]+)\s*", line)
        if hit:
            key, q = hit.groups()
            if "？" in q:
                continue
            try:
                t = parse(q)
            except ValueError:
                continue
            if not isinstance(t, str):
                result[key] = t
    return result


@dataclass
class Compiled:
    recipe: str
    signals: tuple
    steps: list
    flags: dict

    @property
    def depth(self):
        return 1 + max([k.depth for _, k in self.steps], default=0)

    def identity(self):
        return (self.recipe, self.flags["policy"])

    def dump(self):
        return dict(
            recipe=self.recipe,
            depth=self.depth,
            children=[dict(slot=i, plan=t.dump()) for i, t in self.steps],
            **self.flags,
        )


class Unsupported(ValueError):
    pass


class Algebra:
    def __init__(self, root, source):
        self.source = source
        self.words = source.book.rules
        self.reg = source.reg
        self.approx = alternatives(root / "sources/IDS.TXT")

    def explain(self, signals):
        head, refs, whole = signals
        trace = []
        for j in range(MAX):
            channels = []
            for token, n, origin in refs[j]:
                if n:
                    op, where, key = self.reg.entries[token]
                    assert (op, where) == SLOTS[origin - 1]
                    ids = self.reg.groups[op, where, key]
                    channels.append(
                        dict(
                            operator=op,
                            slot=int(where),
                            key=key,
                            count=int(n),
                            examples="".join(self.reg.records[k][0] for k in ids[:6]),
                        )
                    )
                else:
                    channels.append(None)
            if not any(channels) and whole[j] == -1:
                continue
            single = None if whole[j] < 0 else self.reg.records[whole[j]][0]
            trace.append(
                dict(
                    slot=j,
                    role=channels[0],
                    other=channels[1],
                    whole=single,
                    generated=bool(whole[j] == -2),
                )
            )
        return trace

    def lift(self, c):
        x = self.source.inversion(c)
        if x is None:
            raise Unsupported("他の字に含まれる用例がありません　" + c)
        return Compiled(c, x, [], dict(policy="inverse", evidence=self.explain(x), alias=None))

    def expression(self, node, mode, chain=()):
        token = write(node)
        if len(chain) > 8 or token in chain:
            raise Unsupported("再帰の上限です　" + token)
        alias = None
        p = self.words.one(node)
        if isinstance(p, str) and mode == "expand" and p in self.approx:
            alias = write(self.approx[p])
            p = self.approx[p]
        z = self.source.composition(p)
        if z is None:
            raise Unsupported("展開できない部品です　" + token)
        h, refs, single = z
        if mode == "same":
            single.fill(-1)
        if mode in ("same", "single"):
            refs[:, 1].fill(0)
        deps = []
        for k, item in enumerate(p[1]):
            if refs[k, :, COUNT].any() or single[k] >= 0:
                continue
            if mode in ("tree", "expand"):
                step = self.expression(item, mode, (*chain, token))
                single[k] = -2
                deps.append((k, step))
            else:
                raise Unsupported("この位置で使える手本がありません　" + write(item))
        return Compiled(
            write(p),
            z,
            deps,
            dict(policy=mode, evidence=self.explain(z), alias=token if alias else None),
        )

    def task(self, word, mode="tree", symbol=None):
        if mode not in MODES:
            raise ValueError("構成方法が不明です")
        if mode == "inverse":
            if symbol is None:
                raise Unsupported("単独の形を推定する文字を指定してください")
            return self.lift(symbol)
        node = parse(word)
        if mode == "backoff":
            try:
                return self.expression(node, "expand")
            except Unsupported:
                if symbol is not None:
                    return self.lift(symbol)
                raise
        return self.expression(node, mode)


def compile_set(engine, rows, mode):
    ids = []
    plans = []
    unknown = {}
    for i, (c, q, _) in enumerate(rows):
        try:
            p = engine.task(q, mode, c)
        except Unsupported as e:
            unknown[c] = str(e)
            continue
        plans.append(p)
        ids.append(i)
    return np.asarray(ids, dtype=np.int32), plans, unknown


class Work:
    """Parallel bottom-up evaluation. Distinct subexpressions are shared."""

    def __init__(self, source, plans):
        self.source = source
        self.device = source.device
        unique = {}

        def index(item):
            key = item.identity()
            if key in unique:
                return
            for _, child in item.steps:
                index(child)
            unique[key] = item

        for v in plans:
            index(v)
        self.units = sorted(unique.values(), key=lambda p: p.depth)
        key = {p.identity(): j for j, p in enumerate(self.units)}
        self.index = np.array([key[p.identity()] for p in plans], np.int32)
        self.levels = Counter(p.depth for p in self.units)
        self.signals = source.materialize([p.signals for p in self.units]) if plans else None
        self.dep = {
            i: [(j, key[child.identity()]) for j, child in parent.steps]
            for i, parent in enumerate(self.units)
            if parent.steps
        }

    @torch.inference_mode()
    def run(self, net, grids=None, batch=24):
        if self.signals is None:
            return torch.empty(0, 2, 128, 128)
        grids = grids if grids is not None else warp_grids(net.bounds.cpu()).to(self.device)
        n = len(self.units)
        prediction = torch.empty(n, 2, 128, 128, device=self.device)
        start = 0
        for depth, size in sorted(self.levels.items()):
            for lo in range(start, start + size, batch):
                hi = min(lo + batch, start + size)
                extra = None
                if depth > 1:
                    extra = torch.zeros(hi - lo, MAX, 4, 64, 64, device=self.device)
                    row, pos, where = zip(
                        *[(i - lo, j, k) for i in range(lo, hi) for j, k in self.dep[i]],
                        strict=True,
                    )
                    assert all(k < lo for k in where)
                    extra[list(row), list(pos)] = compress(prediction[list(where)])
                args = self.source.fetch(*(x[lo:hi] for x in self.signals), extra=extra)
                prediction[lo:hi] = net(*args, grids)
                pace(self.device)
            start += size
        return prediction


class Pen:
    def __init__(self, root, device="cpu", folder=None):
        self.net, self.config = read_model(root, device, folder)
        self.source = Tables(root, device)
        self.assembler = Algebra(root, self.source)
        self.grid = warp_grids(self.net.bounds.cpu()).to(device)

    @torch.inference_mode()
    def execute(self, plans, batch=20):
        if not plans:
            raise ValueError("構成式がありません")
        request = Work(self.source, plans)
        y = request.run(self.net, self.grid, batch)
        raw = (255.0 * ink(y)).round().to(torch.uint8).cpu().numpy()
        return raw[request.index], request, raw
