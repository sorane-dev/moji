"""Layout of intact leaves. Only expand side-by-side and stacked operators."""

import numpy as np
from ids_tree import parse, write

SIMPLE = "⿰⿱⿲⿳"
LIMIT = 6
LEAF = 10


def parts_of(x):
    return [write(v) for v in x[1]]


def is_split(x):
    return not isinstance(x, str) and x[0] in SIMPLE


def recipe(rules, c, deep=True):
    """Expand binary roots by one extra level and stop at explicit triples.

    Where a child is an unsupported IDS expression, use that exact serialized
    expression as *one* token, not its descendants. No symbol normalization.
    """
    t = rules.one(c)
    if not is_split(t):
        return None
    if len(t[1]) == 3 or not deep:
        return t[0], tuple(parts_of(t))
    return t[0], tuple(recipe(rules, v, False) or write(v) for v in t[1])


def explicit(text):
    def emit(node):
        if not is_split(node):
            return write(node)
        return node[0], tuple(emit(child) for child in node[1])

    t = emit(parse(text))
    if not is_split(t):
        raise ValueError(text)
    return t


def slot(op, k):
    assert op in SIMPLE
    return (0, 2, 4, 7)[SIMPLE.index(op)] + k


def axis(op):
    return SIMPLE.index(op) % 2


def internal(t):
    if not isinstance(t, str):
        yield t
        for v in t[1]:
            yield from internal(v)


def role_flags(op, j):
    f = [0] * 4
    if j:
        f[axis(op)] = 1
    if j < len(op_children(op)) - 1:
        f[axis(op) + 2] = 1
    return tuple(f)


def op_children(op):
    return range(2 + int(op in SIMPLE[2:]))


FLAGS = [role_flags(op, j) for op in SIMPLE for j in op_children(op)] + [(0,) * 4]


def borders(bits):
    return sum(int(b) << i for i, b in enumerate(bits))


def plan(t):
    """Yield token, role, whole-expression neighbours, equal split and path."""

    def visit(node, links, box, path):
        if isinstance(node, str):
            yield node, slot(*path[-1]), borders(links), box, path
            return
        op, items = node
        j = axis(op)
        for k, u in enumerate(items):
            flags = FLAGS[slot(op, k)]
            p = list(box)
            size = (box[j + 2] - box[j]) / len(items)
            p[j] += k * size
            p[j + 2] = p[j] + size
            yield from visit(
                u,
                tuple(max(a, b) for a, b in zip(links, flags)),
                tuple(p),
                path + ((op, k),),
            )

    return list(visit(t, (0,) * 4, (0.0, 0.0, 1.0, 1.0), ()))


def geometry(boxes):
    lo, hi = boxes[..., :2], boxes[..., 2:]
    return np.concatenate(((lo + hi) * 0.5, hi - lo), -1)
