"""Preserve smooth joins and intentional corners through CFF serialization.

Snap absolute controls on the sub-grid allowed by Type 2. Read the actual
fonts back and recheck directions, ink and topology at several sizes.
"""

from argparse import ArgumentParser
from pathlib import Path
from time import monotonic

import numpy as np
import pathops

from air_book import Layout
from atlas_notice import copy
from cubic import build_otf, draw
from elastic_curves import Contours
from kana_data import PANEL, QUERY, read, positions, index
from kana_fit import cubic, KANA
from kana_master import paths
from kana_space import version
from panel_context import PLATES, write, read_json
from print_data import Face
from shape_guard import counts
from sources import ROOT, hash_of
from structure import rings

SETTINGS = {
    "grid": (False, 0),
    "precise": (False, 16),
    "align": (True, 0),
    "sub": (True, 4),
    "exact": (True, 16),
}


def smooth_indices(item):
    indices = np.arange(sum(item["lengths"]))
    prev = np.concatenate(
        [np.roll(k, 1) for k in np.split(indices, np.cumsum(item["lengths"])[:-1])]
    )
    use = np.delete(indices, item["corners"])
    return use, prev[use]


def angles(x, item):
    i, j = smooth_indices(item)
    u = x[i, 0] - x[j, 2]
    v = x[i, 1] - x[i, 0]
    cross = u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]
    dot = (u * v).sum(1)
    # Coincident handles lack a well-defined direction for this test.
    return np.where((cross == 0) & (dot == 0), 180.0, np.degrees(np.abs(np.arctan2(cross, dot))))


def align(x, item):
    # Orthogonal least squares on the two vectors incident to each smooth
    # knot. The principal direction of their 2x2 Gram matrix is a line.
    i, j = smooth_indices(item)
    u = x[i, 0] - x[j, 2]
    v = x[i, 1] - x[i, 0]
    sums = u * u + v * v
    twice = 2 * (u[:, 0] * u[:, 1] + v[:, 0] * v[:, 1])
    phi = np.arctan2(twice, sums[:, 0] - sums[:, 1]) * 0.5
    n = np.column_stack((np.cos(phi), np.sin(phi)))
    a, b = [n * (z * n).sum(1, keepdims=True) for z in [u, v]]
    ok = (a * b).sum(1) > 1.0e-7
    y = x.copy()
    y[i[ok], 1] = x[i[ok], 0] + b[ok]
    y[j[ok], 2] = x[i[ok], 0] - a[ok]
    return y


def valid(p, item, bits):
    shape = pathops.Path()
    draw(paths(p, item["lengths"]), shape.getPen(), True, True, bits)
    try:
        loops = rings(shape)
    except pathops.PathOpsError:
        return False
    n = sum(q[0] for q in loops)
    return [n, len(loops) - n] == item["signature"]


def nearest(x, bits):
    unit = 1000.0 / 128 * (1 << bits)
    return np.rint(x * unit) / unit


def collect(root, split, plate, kind):
    start = monotonic()
    dest = root / ("panel-" + split) / (plate + "-grid")
    dest.mkdir(exist_ok=True, parents=True)
    credit = copy(root, dest)
    src = read(root)
    refs = PLATES[plate]
    models = Layout(root)
    modes = ("raw", "project", *SETTINGS)
    errors = {m: [] for m in modes}
    measures = {m: [] for m in SETTINGS}
    generated = {m: [] for m in SETTINGS}
    fallback = []
    for t, i in enumerate(positions(split)):
        g, b, w = models.plan(refs, src[i, index(refs)])
        rows = {}
        expected = []
        for c in QUERY:
            j = KANA.index(c)
            p, n = models.fit(c, g[j], b[j], w, kind)
            item = models.library.forms[c][n["mode"] - 1]
            x, k = cubic(p)
            assert k == item["lengths"]
            y = align(x, item)
            if not models.press.apply(y, k, item["signature"][0], mode=6) or not valid(y, item, 16):
                fallback.append([t, c])
                y = x
            rows[c] = x, y, item
            expected.append(item["signature"])
            errors["raw"].extend(angles(x, item))
            errors["project"].extend(angles(y, item))
        base = None
        old = None
        for m, (heal, bits) in SETTINGS.items():
            table = {ord(c): paths(data[int(heal)], data[2]["lengths"]) for c, data in rows.items()}
            name = f"{plate}-{m}-{t:02}"
            out = dest / (name + ".otf")
            out.write_bytes(
                build_otf(table, "Ink Lab Joins " + name, credit, preserve=True, fraction_bits=bits)
            )
            generated[m].append({"file": out.name, "sha": hash_of(out)})
            face = Contours(out)
            maximum = 0.0
            try:
                for c in QUERY:
                    q = rows[c]
                    v, k = cubic(face.get(c))
                    assert k == q[2]["lengths"]
                    errors[m].extend(angles(v, q[2]))
                    maximum = max(maximum, np.abs(v - nearest(q[int(heal)], bits)).max())
            finally:
                face.close()
            assert maximum < 1.0e-8
            printer = Face(out, 384)
            curr = np.stack([printer.draw(c) for c in QUERY]).astype(float) / 255.0
            actual = counts(out, QUERY, [64, 128, 256])
            if base is None:
                base = curr
                old = actual
            mismatch = {k: int((a != expected).any(-1).sum()) for k, a in actual.items()}
            change = {k: int((a != old[k]).any(-1).sum()) for k, a in actual.items()}
            measures[m].append(
                dict(
                    size=out.stat().st_size,
                    grid=maximum,
                    mismatch=mismatch,
                    change=change,
                    mass=float(np.abs(curr.mean((1, 2)) - base.mean((1, 2))).mean()),
                    area=float(np.abs(curr - base).mean()),
                )
            )
        print(split, plate, t, len(fallback), round(monotonic() - start, 1), flush=True)
    np.savez_compressed(
        dest / "angles.npz", **{k: np.array(v, dtype="float32") for k, v in errors.items()}
    )
    meta = dict(
        labels=PANEL[split],
        plate=plate,
        refs=refs,
        query=QUERY,
        settings=SETTINGS,
        fallback=fallback,
        mode=kind,
        study=models.stamp([kind]),
        engine=version(),
        library=models.library.stamp,
        results=measures,
        files=generated,
        angles=hash_of(dest / "angles.npz"),
    )
    write(dest / "report.json", meta)


def report(root, split):
    parts = [root / ("panel-" + split) / (r + "-grid") for r in PLATES]
    meta = [read_json(p / "report.json") for p in parts]
    assert all(
        v["labels"] == PANEL[split] and v["query"] == QUERY and v["engine"] == version()
        for v in meta
    )
    assert all(v["angles"] == hash_of(p / "angles.npz") for p, v in zip(parts, meta, strict=True))
    metrics = {}
    cases = sum(len(m["labels"]) for m in meta) * len(QUERY)
    for name in ("raw", "project", *SETTINGS):
        v = np.concatenate([np.load(p / "angles.npz")[name] for p in parts])
        fields = dict(
            joints=len(v),
            degrees=np.percentile(v, [50, 95, 99, 99.9, 100]).tolist(),
            over1=int((v > 1).sum()),
            over5=int((v > 5).sum()),
            over10=int((v > 10).sum()),
        )
        if name in SETTINGS:
            s = [r for m in meta for r in m["results"][name]]
            fields.update({k: float(np.mean([r[k] for r in s])) for k in ("size", "area", "mass")})
            fields["delta"] = float(max(r["grid"] for r in s))
            for cond in ("mismatch", "change"):
                fields[cond] = {k: sum(t[cond][k] for t in s) for k in s[0][cond]}
        print(name, fields, flush=True)
        metrics[name] = fields
    write(
        root / ("panel-" + split) / "join-check.json",
        dict(
            engine=version(),
            reports={p.name: hash_of(p / "report.json") for p in parts},
            metrics=metrics,
            cases=cases,
            fallback=sum(len(m["fallback"]) for m in meta),
            mode=meta[0]["mode"],
        ),
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--split", choices=["val", "test", "final"], nargs="+", default=["val"])
    p.add_argument("--refs", choices=list(PLATES), nargs="+", default=[])
    p.add_argument("--report", action="store_true")
    a = p.parse_args()
    for split in a.split:
        for ref in a.refs:
            collect(a.root, split, ref, "rooms")
        if a.report:
            report(a.root, split)
