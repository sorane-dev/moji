"""Learn from the identity of a KAGE part used in other, unrelated glyphs.

The first half of a real two-component program is rendered with the pressure
of its parent. Both sides are used only if their spatial order is clear.
No GJ catalog entries or reference images go into these examples.
"""

from hashlib import blake2b

import cv2
import numpy as np
from sources import CHARS

from . import HOME
from .library import atlas, symbol

N = 48
EDGE = 2
CODE = {
    c: i
    for i, g in enumerate(("train", "val", "test", "extra", "probes", "show"))
    for c in CHARS[g]
}
cv2.setNumThreads(1)


def bounds(pic):
    x, y, w, h = cv2.boundingRect(np.uint8(pic >= 92))
    return x, y, w, h


def trim(pic, box=None):
    if box is None:
        box = bounds(pic)
    x, y, w, h = box
    m = N - 2 * EDGE
    u = np.zeros((N, N), np.uint8)
    if min(w, h) > 0:
        u[EDGE:-EDGE, EDGE:-EDGE] = cv2.resize(
            pic[y : y + h, x : x + w],
            (m, m),
            interpolation=cv2.INTER_AREA if min(w, h) >= m else cv2.INTER_LINEAR,
        )
    return u


def pair_bound(first, second):
    a, b = bounds(first), bounds(second)
    if min(*a[2:], *b[2:]) < 4:
        return None
    choices = []
    for side in (0, 1):
        ac, bc = a[side], b[side]
        reverse = ac > bc
        u, v = (b, a) if reverse else (a, b)
        gap = v[side] - u[side] - u[side + 2]
        if gap < -min(u[side + 2], v[side + 2]) * 0.24 - 2:
            continue
        r = 1 - side
        common = min(u[r] + u[r + 2], v[r] + v[r + 2]) - max(u[r], v[r])
        if common < min(u[r + 2], v[r + 2]) * 0.42:
            continue
        span = v[side] + v[side + 2] - u[side]
        if span < 52 or min(u[side + 2], v[side + 2]) < span * 0.105:
            continue
        choices.append((side, reverse, u, v, gap))
    return choices[0] if len(choices) == 1 else None


def prepare():
    index, masks, parts = atlas()
    seen = set()
    entries = []
    chips = []
    library = []
    allviews = []
    codes = []
    examples = []
    bars = []
    for j, (name, count, nodes) in enumerate(index):
        pic = masks[j]
        c = symbol(name)
        assert c
        sig = blake2b(pic, digest_size=12).digest()
        if sig in seen:
            continue
        seen.add(sig)
        box = bounds(pic)
        if min(box[2:]) < 2 or box[2] * box[3] < 62:
            continue
        library.append((j, ord(c), count, *box))
        chips.append(trim(pic, box))
        if not nodes:
            continue
        i, (q, r) = nodes
        a, b = symbol(q), symbol(r)
        if not a or not b:
            continue
        first = parts[i]
        second = cv2.subtract(pic, first)
        result = pair_bound(first, second)
        if result is None:
            continue
        axis, rev, u, v, gap = result
        view1, view2 = (second, first) if rev else (first, second)
        k, l = (b, a) if rev else (a, b)
        split = CODE.get(c, 0)
        isbase = name == "u" + format(ord(c), "x")
        entries.append(
            (j, ord(c), axis, rev, ord(k), ord(l), split, isbase, *u, *v, gap)
        )
        examples.append(cv2.resize(pic, (64, 64), interpolation=cv2.INTER_AREA))
        bars.append(cv2.resize(view1, (64, 64), interpolation=cv2.INTER_AREA))
        if not split:
            for token, sub, pos in ((k, view1, u), (l, view2, v)):
                if CODE.get(token, 0) == 0 and min(pos[2:]) >= 10:
                    allviews.append(trim(sub, pos))
                    codes.append(ord(token))
        if len(entries) % 20000 == 0:
            print("pairs", len(entries), flush=True)
    np.savez(
        HOME / "dictionary.npz",
        items=np.asarray(library, np.int32),
        ink=np.stack(chips),
    )
    np.savez(
        HOME / "layout.npz",
        entry=np.array(entries, np.int32),
        src=np.stack(examples),
        first=np.stack(bars),
    )
    sources = []
    for n in ("noto", "sans", "biz"):
        with np.load(HOME / "teachers" / (n + ".npz")) as bank:
            for c, pic in zip(bank["c"], bank["ink"], strict=True):
                if CODE[c] == 0:
                    codes.append(ord(c))
                    allviews.append(trim(pic))
            print(n, len(codes))
            sources.append(bank["hash"].item())
    np.savez(
        HOME / "learn.npz",
        c=np.asarray(codes, np.int32),
        ink=np.stack(allviews),
        sources=sources,
    )
    print(
        "library",
        len(library),
        "pair views",
        len(entries),
        "training",
        len(codes),
        len(set(codes)),
    )


if __name__ == "__main__":
    prepare()
