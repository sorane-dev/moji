"""A controlled slider moves one *other* KAGE stroke.

Each record is a view AFTER the entire target arc was removed.
No predictions or references are used to make these observations.
"""

from tip_arcs import make_ring
from tip_engine import candidates, load
from tip_harvest import observe
from tip_set import context


def interactions(root):
    data = load(root)
    tests = []
    for c, focus, near in [("言", 3, 2), ("小", 0, 1), ("三", 1, 0)]:
        views = []
        for sans in [False, True]:
            r, t, o = candidates(data[c], sans)
            idx = next(i for i, u in enumerate(t) if o[u.layer] == focus)
            target = t[idx]
            if c == "小":
                moves = [[v, int(round(v * 0.65))] for v in range(0, 201, 10)]
                tick = [v[0] for v in moves]
            else:
                other = next(u for u in t if o[u.layer] == near)
                gap = target.anchor[1] - other.anchor[1]
                tick = sorted(
                    set(
                        [round(gap)]
                        + list(
                            range(84 if sans else 72, 171, 6) if c == "言" else range(88, 306, 12)
                        )
                    )
                )
                moves = [[0, int(round(gap)) - v] for v in tick]
            frames = []
            for step, shift in zip(tick, moves):
                changed = [
                    make_ring(s.controls + shift, s.lines) if owner == near else s
                    for s, owner in zip(r, o)
                ]
                photo, features = observe(changed, target, o)
                ink = context(photo[None])[0]
                frames.append([step, *shift, ink.tobytes().hex()])
            views.append(
                dict(
                    focus=idx,
                    near=near,
                    frames=frames,
                    at=moves.index([0, 0]),
                    measure="hook" if c == "小" else "height",
                )
            )
        tests.append([c, views])
    return dict(tests)
