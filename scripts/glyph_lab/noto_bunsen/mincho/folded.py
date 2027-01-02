"""The doubled crosses and the open bend beside them in 𤕦 and 𧞻."""

from .alternates import remap
from .fragments import fit, solid
from .singles import ink


def folded(s, x, b, r, t):
    """己 with 工 in the top space. Leave all four horizontal strokes apart."""
    h = t - b
    w = 46 if r - x < 330 else 57
    a = r - w - 31
    high = t - 47
    mid = b + max(104, round(h * (0.41 if h > 416 else 0.33)))
    pitch = (high - mid) / 3
    assert pitch >= 47
    y = high - round(pitch * 2)
    z = high - round(pitch)
    u = round((x + a) / 2) - w // 2
    size = min(0.52, pitch / 154)

    def short(left, right, k):
        p = s.cross(left, right, k - 30, size)
        if h <= 345:
            p = remap(p, lambda i, j: (i, k + round((j - k) * 0.83)))
        return p

    side = x + 24
    post = s.post(side, b, mid - 1, w, True)
    if pitch < 72:
        post = remap(post, lambda i, j: (i, min(j, mid + 14)))
    return [
        s.bend(x, a, mid - 39, high, w),
        short(x + 24, a - 33, z),
        short(x + 9, a - 23, y),
        solid(u, y - 16, u + w, z - 8),
        post,
        solid(side + 5, mid - 26, a + 12, mid),
        short(side + 9, r + 1, b + (47 if h < 390 else 68)),
    ]


def strikes(s, x, b, r, t):
    """The two crosses have the same shape in 𧞻."""
    half = (t - b) // 2
    p = s.glyph("爻", 25658)[1]
    if half > 112:
        p = remap(
            p,
            lambda i, j: (
                i,
                j + max(0, round((440 - i) * (0.21 if j > 620 else -0.13))),
            ),
        )
    return [ink(fit([p], x, y + 5, r, y + half - 8), 8, 7) for y in (b, b + half)]


def cloak(s, x):
    whole = x == 0
    a = 49 if whole else x
    b = 518
    d = 426 if whole else x + 248
    foot = ink(s.part("𧘇", 61028, a - 14, -72, 968, 149), 1 if whole else 5, 6)[0]
    del foot[4]
    return [
        s.part("襄", 37135, a, b, 965, 839, keep=(0, 5, 6, 7, 8)),
        *folded(s, a + 9, 173, d + 43, b - 15),
        *strikes(s, d + 83, 166, 954, b - 15),
        foot,
    ]
