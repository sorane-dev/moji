"""Read sharp joins and continuous arcs directly from printed outlines.

No output paths are used as hints for the primary training or test split.
The separate high-coverage extension labels candidates from KAGE centrelines.
Never put the native outlines or the geometry of individual examples in a kit.
"""

import json
import os
from argparse import ArgumentParser
from collections import Counter

import numpy as np
from elastic_curves import Contours
from sources import CHARS, ROOT, fonts, hash_of
from tip_arcs import FRAME, curves, extract
from tip_edges import corners
from tip_labels import LABELS, hints

from ..probe import LAB
from ..weight.teacher import FACE

HOME = LAB / "ends"
DATA = HOME / "reference"
MODELS = ("noto300", "noto400", "noto500", "biz")
THRESHOLD = 0.39
MAX_KNOTS = 6
STATIONS = 4


def observations():
    (path,) = list((ROOT / "sources/kanjivg").glob("kanjivg-*.xml.gz"))
    cache = DATA / "cues.json"
    version = hash_of(path)
    if not cache.exists():
        data = {"sha": version, "hints": dict(hints(path))}
        tmp = cache.with_suffix(f".{os.getpid()}.pending")
        tmp.write_text(json.dumps(data, ensure_ascii=False))
        tmp.replace(cache)
    info = json.loads(cache.read_text())
    assert info["sha"] == version
    return info


def targets(t, ring):
    # Native tangents on both sides of every genuine corner are retained.
    a = t.before
    b = t.after + (len(ring.lines) if t.after <= a else 0)
    axis = FRAME[t.kind]
    pieces = corners(ring, a, b, axis)
    cuts = [v for v in pieces if abs(v[-1]) > THRESHOLD]
    # Exclude repeated zero-length transitions at composite and TT off-curves.
    kept = []
    for v in cuts:
        p = t.local(ring.at(v[0]))
        if kept and np.linalg.norm(kept[-1][0] - p) < 0.7:
            continue
        if min(np.linalg.norm(p - t.path[0]), np.linalg.norm(p - t.path[-1])) < 1:
            continue
        kept.append((p, v))
    return [(p, *v) for p, v in kept]


def profile(t, ring, junctions):
    # Local frame on each span: start=(0,0), end=(1,0). Preserve corners
    # even where both ink boundaries form a very short flat at the tip.
    m = t.before
    n = t.after + (len(ring.lines) if t.after <= m else 0.0)
    grid = ring.time[:-1]
    shifted = np.where(grid <= m, grid + len(ring.lines), grid)
    use = np.flatnonzero(shifted < n)
    use = use[np.argsort(shifted[use])]
    sample = t.local(ring.points[use])
    times = shifted[use]
    vals = [(m, t.path[0], t.run[0])]
    spans = []
    for p, when, ux, uy, vx, vy, angle in junctions:
        spans.append((vals[-1], (when, p, np.array([ux, uy]))))
        vals.append((when, p, np.array([vx, vy])))
    spans.append((vals[-1], (n, t.path[-1], -t.run[1])))
    # Retain the exact distance where a ruled shank *begins* to curve.
    # There need not be a corner there. Inferring the curve from evenly
    # spaced samples alone leaves a wave in what should be a straight line.
    runs = np.zeros(2)
    for side in (0, 1):
        j = 0 if side == 0 else len(spans) - 1
        a, b = spans[j]
        edge = int(np.floor(m)) if side == 0 else int(np.ceil(n)) - 1
        diff = 1 if side == 0 else -1
        if not ring.lines[edge % len(ring.lines)]:
            continue
        while ring.lines[edge % len(ring.lines)]:
            edge += diff
            if edge < a[0] - 1 or edge > b[0]:
                break
        when = edge if side == 0 else edge + 1
        if not a[0] + 1e-5 < when < b[0] - 1e-5:
            continue
        point = t.local(ring.at(when))
        if not 1.0 < point[0] < t.depth - 3:
            continue
        if min(np.linalg.norm(point - p[1]) for p in (a, b)) < 2:
            continue
        runs[side] = t.depth - point[0]
        if side == 0:
            spans[j] = ((when, point, a[2]), b)
        else:
            spans[j] = (a, (when, point, b[2]))
    design = []
    for (a, p, ts), (b, q, te) in spans:
        v = q - p
        length = np.linalg.norm(v)
        if length < 1 or not np.isfinite(length):
            return
        axis = v / length
        frame = np.array([axis, [-axis[1], axis[0]]]).T
        xy = np.vstack([p, sample[(times > a) & (times < b)], q])
        xy = ((xy - p) @ frame) / length
        arc = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(xy, axis=0), axis=1))]
        if arc[-1] > 3.5 or not np.isfinite(arc[-1]):
            return
        station = np.arange(1, STATIONS) / STATIONS
        # Give the small turn inside a hook a fair share of the stations.
        # The decoder receives their locations, never their sampling times.
        delta = np.diff(xy, axis=0)
        ds = np.diff(arc)
        unit = delta / ds[:, None].clip(1e-6)
        turn = np.linalg.norm(np.diff(unit, axis=0), axis=1)
        turn = np.minimum(turn, 1.0)
        density = ds + 0.16 * (np.r_[0.0, turn] + np.r_[turn, 0.0])
        mass = np.r_[0.0, np.cumsum(density)]
        s = np.interp(station * mass[-1], mass, arc)

        def at(u, arc=arc, xy=xy):
            return np.stack([np.interp(u, arc, w) for w in xy.T], 1)

        mids = at(s)
        tan = at(s + 0.017 * arc[-1]) - at(s - 0.017 * arc[-1])
        tan /= np.linalg.norm(tan, axis=1, keepdims=True).clip(0.0001)
        design.append(
            np.concatenate((mids.ravel(), ts @ frame, tan.ravel(), te @ frame))
        )
    return runs, np.array(design)


def pack(cp, split, t, ring):
    tips = targets(t, ring)
    skeleton = np.zeros((MAX_KNOTS, 3))
    curves = np.zeros((MAX_KNOTS + 1, 4 * STATIONS))
    runs = np.zeros(2)
    count = len(tips)
    if count <= MAX_KNOTS:
        for j, (p, *rest) in enumerate(tips):
            skeleton[j] = [*p, rest[-1]]
        value = profile(t, ring, tips)
        if value is not None:
            runs, spans = value
            curves[: count + 1] = spans
    return (
        [cp, split, t.kind, t.stroke, count],
        [*t.anchor, t.depth, t.width, *t.run.ravel(), t.score],
        skeleton,
        curves,
        t.path,
        runs,
    )


def acquire(label, wide, limit):
    DATA.mkdir(exist_ok=True, parents=True)
    if wide:
        info = json.loads((HOME / "keys.json").read_text())
        extra = set(CHARS["extra"])
        info["hints"] = {k: v for k, v in info["hints"].items() if k in extra}
    else:
        info = observations()
    variable = label.startswith("noto")
    file = FACE if variable else fonts(ROOT)["BIZUDMincho-Regular"]
    face = Contours(file)
    if variable:
        face.glyphs = face.font.getGlyphSet(location={"wght": int(label[-3:])})
    found = []
    for j, (c, (_, marks)) in enumerate(info["hints"].items()):
        if j % 500 == 0:
            print(label, j, len(found), flush=True)
        if j == limit:
            break
        if ord(c) not in face.map:
            continue
        rings = curves(face.get(c))
        for t in extract(rings, marks):
            found.append(pack(ord(c), 5 if wide else LABELS[c], t, rings[t.layer]))
    face.close()
    tag, f, sharp, spans, arc, runs = map(np.stack, zip(*found, strict=True))
    assert all(np.isfinite(a).all() for a in (f, sharp, spans, arc, runs))
    out = DATA / (
        label + ("-extra" if wide else "") + (f"-{limit}" if limit else "") + ".npz"
    )
    np.savez(
        out,
        tag=tag.astype(np.int32),
        feat=f.astype(np.float32),
        sharp=sharp.astype(np.float32),
        spans=spans.astype(np.float32),
        arc=arc.astype(np.float32),
        runs=runs.astype(np.float32),
    )
    meta = {
        "source": hash_of(file),
        "cues": info["sha"],
        "examples": len(tag),
        "sha": hash_of(out),
    }
    out.with_suffix(".json").write_text(json.dumps(meta, indent=1) + "\n")
    print(label, meta)
    for k in range(4):
        take = (tag[:, 2] == k) & (tag[:, 1] == (5 if wide else 0))
        print(label, k, take.sum(), Counter(tag[take, 4].tolist()).most_common(6))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--extra", action="store_true")
    p.add_argument("--limit", type=int)
    p.add_argument("fonts", nargs="+", choices=MODELS)
    o = p.parse_args()
    for label in o.fonts:
        acquire(label, o.extra, o.limit)
