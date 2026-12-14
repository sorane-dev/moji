"""Reference-free measurements on a set of printed proposals.

No Unicode code point, reference font, or correct-glyph raster is accepted by
the feature API. The two expected fields are from *other training compounds*.
"""

from functools import lru_cache
import json
import numpy as np

from ink_events import GRID, Events, descriptor, orient, structure
from role_data import Lexicon
from sources import hash_of


def blocks(image):
    n = image.shape[-1] // GRID
    return image.reshape(*image.shape[:-2], GRID, n, GRID, n).mean((-3, -1), dtype=np.float32)


def sections(a):
    # Bands match sections.bands. The use of adjacent differences makes a
    # horizontal and vertical crossing count insensitive to subpixel offsets.
    p = np.pad(a, ((0, 0), (0, 0), (1, 1)))
    d = abs(np.diff(p, axis=-1))
    w = (d[:, :, :128] + d[:, :, 1:]).reshape(len(a), 32, 4, 4, 32).sum((2, 4)) * 0.0625
    w[:, :, [0, -1]] += d[:, :, [0, -1]].reshape(len(a), 32, 4, 2).sum(2) * 0.0625
    return w


def neighborhood(a):
    b = np.pad(a, [(0, 0)] * (a.ndim - 2) + [(1, 1), (1, 1)])
    u = 0.25 * (b[..., 2:, :] + 2 * b[..., 1:-1, :] + b[..., :-2, :])
    return 0.25 * (u[..., 2:] + 2 * u[..., 1:-1] + u[..., :-2])


def orthogonal(a):
    return np.stack([sections(a), sections(a.swapaxes(-1, -2))], axis=1)


def local_runs(delta):
    # Project the broad section counts back into their rough location.
    r = delta.reshape(len(delta), 2, GRID, 4, 4).mean(-2).repeat(2, -1)
    return 0.5 * (r[:, 0] + r[:, 1].transpose(0, 2, 1))


def map_events(e):
    v = e.mean(1)
    return v[:, 0], v[:, 1]


class Expectations:
    def __init__(self, root, lex=None):
        self.lex = lex if lex is not None else Lexicon(root)
        self.event = Events(root, self.lex)
        with np.load(root / "role-sections/table.npz") as z:
            self.section = z["effects"].astype("float32")
        self.signature = dict(
            role=self.lex.version,
            events=self.event.version,
            section=json.loads((root / "role-sections/config.json").read_text())["version"],
        )

    def lookup(self, q, k):
        e, n, std = self.event.predict([q], k)
        z = list(self.lex.ids(q))
        runs = self.section[z, k].sum(0)
        return e[0], n[0], std[0], runs


@lru_cache(maxsize=2)
def cached(root, digest):
    return Expectations(root)


def expected(root):
    return cached(
        root,
        tuple(
            hash_of(root / name / "config.json")
            for name in ["role-data", "role-sections", "role-events"]
        ),
    )


def measure(row, k, expected):
    q = row["ids"]
    event_goal, number, spread, runs = expected.lookup(q, k)
    plans = row["candidates"]
    m = len(plans)
    cache = {}
    tiles = {}

    def add(group, name, v):
        cache[group + "_" + name] = np.broadcast_to(np.asarray(v, np.float32), (m,))

    def image(name, v):
        a = np.broadcast_to(v, (m, GRID, GRID)).astype("float32")
        tiles[name] = a

    def aggregate(group, key, d):
        d = d.reshape(m, -1)
        add(group, key, d.mean(1))
        add(group, key + "_peak", d.max(1))

    ink = np.stack([entry["ink"] for entry in plans])
    a = ink.astype(np.float32) / 255
    field = row["field"].astype(np.float32) / 255
    add("context", "vertical", float(q[0] == "⿱"))
    add("context", "serif", k)
    add("context", "sparse", 1.0 / min(row["count"]))
    add("context", "support", np.mean(np.log1p(row["count"])))
    add("context", "scale", np.mean(row["sd"]))
    add("context", "extent", np.max(row["sd"]))
    add("context", "alternatives", len(plans))
    for key in ("quality", "confidence", "traced", "raster_error", "agreement", "rank"):
        x = np.asarray([[src[key] for src in p["sources"]] for p in plans])
        f = np.max if key in ("traced", "raster_error", "rank") else np.min
        add("source", key, f(x, 1))
    stretch = []
    for entry in plans:
        src = np.array([s["original_box"] for s in entry["sources"]])
        dst = np.array([s["to_box"] for s in entry["sources"]])
        stretch.append(
            np.abs(np.log((dst[:, 2:] - dst[:, :2]) / (src[:, 2:] - src[:, :2]).clip(0.5))).max()
        )
    add("source", "stretch", stretch)
    add("source", "shift", [p["shift"] for p in plans])
    add("source", "other", [sum(p["picks"]) for p in plans])
    for opt in ("raw", "axes", "pressure", "restraint"):
        add("source", opt, [p["mode"] == opt for p in plans])

    mu = a.mean(0)
    uncertainty = a.std(0)
    add("field", "density", a.mean((1, 2)))
    add("field", "uncertain", np.mean(field * (1.0 - field)))
    add("field", "black", a.mean((1, 2)) - field.mean())
    add("field", "deviation", abs(a.mean((1, 2)) - field.mean()))
    for name, x in [
        ("extra", (a - field).clip(0)),
        ("absent", (field - a).clip(0)),
        ("varied", abs(a - mu)),
    ]:
        value = blocks(x)
        image(name, value)
        aggregate("field", name, value)
    image("gray", blocks(field * (1.0 - field)))
    image("dispersion", blocks(uncertainty))
    image("ink", blocks(a))
    image("boundary", blocks(4.0 * a * (1.0 - a)))
    for name, x in [("pred", field), ("panel", mu)]:
        add("field", name + "overlap", np.minimum(x, a).sum((1, 2)) / np.maximum(x, a).sum((1, 2)))

    actual = orthogonal(a)
    d = actual - runs
    err = abs(d)
    add("lines", "complex", runs.clip(0).mean())
    add("lines", "bias", d.mean((1, 2, 3)))
    aggregate("lines", "local", err)
    aggregate("lines", "span", abs(d.sum(-1)))
    aggregate("lines", "missing", (-d.sum(-1)).clip(min=0))
    aggregate("lines", "excess", d.sum(-1).clip(min=0))
    image("lines_under", local_runs((-d).clip(0)))
    image("lines_over", local_runs(d.clip(0)))
    image("lines_var", local_runs(np.broadcast_to(actual.std(0), d.shape)))

    n = np.stack([structure(v) for v in ink])
    for j, key in enumerate(("islands", "holes")):
        numbers = n[:, :, j]
        mid = numbers[:, 1]
        target = number[1, j]
        delta = mid - target
        add("loops", key + "_prior", target)
        add("loops", key + "_sd", spread[1, j])
        add("loops", key + "_round", abs(target - round(float(target))))
        add("loops", key + "_level", abs(delta))
        add("loops", key + "_error", abs(numbers - number[None, :, j]).mean(1))
        add("loops", key + "_bias", delta)
        add("loops", key + "_discrete", np.rint(target) != mid)
        add("loops", key + "_fragile", np.ptp(numbers, axis=1))
        add("loops", key + "_disagree", np.mean(mid[:, None] != mid[None, :], 1))
        add("loops", key + "_variability", mid.std())

    v = descriptor(ink)
    net = v[:, :, 0] - v[:, :, 1]
    e = v - event_goal
    a_positive, b_negative = map_events(v)
    h, g = map_events(abs(e))
    image("event_new", a_positive)
    image("event_join", b_negative)
    image("event_error_new", h)
    image("event_error_join", g)
    image("event_signed", abs(e[:, :, 0] - e[:, :, 1]).mean(1))
    image("event_var", net.std(0).mean(0))
    image("event_mean", abs(net - net.mean(0)).mean(1))
    image("event_smoothed", abs(neighborhood(e)).mean((1, 2)))
    # Sensitivity to coverage threshold on adjacent antialiased pixels.
    hard = descriptor((ink >= 128).astype(np.uint8) * 255)
    image("event_unstable", abs(v - hard).mean((1, 2)))
    image("event_hard", abs(hard - event_goal).mean((1, 2)))
    for key in [
        "event_error_new",
        "event_error_join",
        "event_signed",
        "event_var",
        "event_smoothed",
        "event_unstable",
        "event_hard",
        "event_mean",
    ]:
        aggregate("events", key[6:], tiles[key])
    aggregate("events", "direction", abs(e.sum((-1, -2))))
    aggregate("events", "direction_stability", abs((v - hard).sum((-1, -2))))
    filtered = e[:, :, 0] - e[:, :, 1]
    partial = np.stack([orient(filtered[:, j], j).sum(-1).cumsum(-1) for j in range(8)], axis=1)
    aggregate("events", "prefix", abs(partial))
    aggregate("events", "prefix_net", abs(partial[:, :, -1]))
    for key in ("extra", "absent", "dispersion", "gray", "ink", "event_signed", "event_unstable"):
        image(key + "_neighbors", neighborhood(tiles[key]))
    table = np.stack(list(cache.values()), -1)
    maps = np.stack(list(tiles.values()), -1)
    if not np.isfinite(table).all() or not np.isfinite(maps).all():
        raise ValueError("校正特徴が不正です")
    return dict(
        x=table, tiles=maps, names=list(cache), bands=list(tiles), expected=number[:, :], observed=n
    )
