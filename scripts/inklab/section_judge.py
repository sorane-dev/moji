"""Only the judge loads the requested full heavy designs."""

from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
from time import monotonic
import numpy as np

from cut_design import SETS
from print_data import Face
from section_reader import Reader
from section_measures import confusion, plane, Stable, count_links
from sources import ROOT, fonts, hash_of
from structure import spatial

SIZES = (128, 32, 256)
AUDIT = ("turned", "unlocked", "erased", "joins", "broken")
OUTLINE = ("tested", "measured", "close", "absolute")


def inspect(x, y):
    a = x >= 128
    b = y >= 128
    mask = spatial(a, b)
    return dict(iou=(a & b).sum() / max((a | b).sum(), 1), **mask)


def run(task):
    root, folder = task
    report = folder / "manifest.json"
    m = json.loads(report.read_text())
    tick = monotonic()
    source = folder / "source.npz"
    assert hash_of(source) == m["observations"]
    with np.load(source) as z:
        sz, regular, links, s, calls = (
            z[k] for k in ("size", "regular", "links", "style", "calls")
        )
    src = fonts(root)[m["src"]]
    dst = fonts(root)[m["dst"]]
    assert hash_of(src) == m["source"] and hash_of(dst) == m["goal"]
    panel = m["chars"]
    assert len(panel) == len(regular) and len(links) == sz.sum()
    methods = list(m["methods"])
    for name in methods:
        q = m["methods"][name]
        assert hash_of(folder / (name + ".otf")) == q["otf"]
        assert hash_of(folder / (name + ".npy")) == q["trace"]
    reader = Reader(root)
    table = {"real": dst, "source": src} | {k: folder / (k + ".otf") for k in methods}
    sheets = {n: {k: Face(v, n=n) for k, v in table.items()} for n in SIZES}
    pairs = links[:, :2].astype(int)
    loc = np.r_[0, sz.cumsum()]
    truth = []
    observed = {k: [] for k in table}
    values = {k: [] for k in table}
    contact = {key: links[:, j + 2] for j, key in enumerate(calls)}
    for start in range(0, len(panel), 160):
        chars = panel[start : start + 160]

        def sheet(name):
            return {n: np.stack([sheets[n][name].draw(c) for c in chars]) for n in SIZES}

        goal = sheet("real")
        orig = regular[start : start + len(chars)]
        sides = [plane(x) for x in orig]
        groups = [pairs[loc[i] : loc[i + 1]] for i in range(start, start + len(chars))]
        bars = [
            [Stable.measure(x, y, j, s) for j in (0, 1)]
            for x, y in zip(orig, goal[128], strict=True)
        ]
        for name in table:
            work = goal if name == "real" else sheet(name)
            top = work[128]
            if any(x is None for x in top):
                raise ValueError((name, start, "missing glyph"))
            ranks = reader.check(chars, top)
            for i, (a, b) in enumerate(zip(top, goal[128], strict=True)):
                y = count_links(sides[i], groups[i], a)
                if name == "real":
                    truth.append(y)
                observed[name].append(y)
                stats = inspect(a, b)
                for n in SIZES[1:]:
                    multi = inspect(work[n][i], goal[n][i])
                    for k in ("iou", "gap_error", "merged", "lost_counter"):
                        stats[k + str(n)] = multi[k]
                stats.update(
                    signed_pp=(a.mean() - b.mean()) / 2.55,
                    area_pp=abs(a.mean() - b.mean()) / 2.55,
                    label=ranks[0, i],
                    right=ranks[1, i],
                    rank=ranks[2, i],
                    robust=bool(ranks[1, i]) and not stats["gap_error"],
                )
                width = np.array([bar.check(a) for bar in bars[i]])
                for j, key in enumerate(OUTLINE):
                    stats[key] = width[:, j].sum()
                    stats[key + "0"], stats[key + "1"] = width[:, j]
                values[name].append(stats)
        print(
            m["split"],
            m["family"],
            min(start + 160, len(panel)),
            round(monotonic() - tick, 1),
            flush=True,
        )
    truth = np.concatenate(truth)
    cfg = dict(
        manifest=hash_of(report),
        n=len(panel),
        reader=hash_of(root / "sections-reader/index.json"),
        edges=len(truth),
        calls=confusion(truth, contact),
        methods={},
    )
    rows = dict(truth=truth, size=sz)
    for name, z in values.items():
        rec = {k: np.array([row[k] for row in z]) for k in z[0]}
        marks = np.concatenate(observed[name])
        rows[name + "_link"] = marks
        rec["link_errors"] = np.bincount(
            np.repeat(np.arange(len(panel)), sz),
            weights=((marks != truth) & (truth >= 0)),
            minlength=len(panel),
        )
        if name in methods:
            path = folder / (name + ".npy")
            rec.update(dict(zip(AUDIT, np.load(path).T, strict=True)))
            for k in ("turned", "unlocked", "erased"):
                rec[k] = rec[k] > 0
        for suffix in ("", "0", "1"):
            n, k, h, e = (rec[method + suffix] for method in OUTLINE)
            for key, x, y in (("accurate", h, n), ("retained", k, n), ("conditional", e, k)):
                rec[key + suffix] = np.where(y > 0, x / y.clip(1), np.nan)
        cfg["methods"][name] = {
            k: float(np.nanmean(v)) for k, v in rec.items() if np.isfinite(v).any()
        }
        rows.update({name + "_" + k: v for k, v in rec.items()})
    file = folder / "measures.npz"
    np.savez_compressed(file, **rows)
    cfg.update(archive=hash_of(file))
    (folder / "report.json").write_text(json.dumps(cfg, indent=1, allow_nan=False) + "\n")
    print(m["family"], m["split"], "done", len(truth), flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--in", dest="folder", type=Path)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument(
        "--split", nargs="+", choices=["verify", "test", "extra"], default=["extra", "test"]
    )
    p.add_argument("--family", nargs="+", choices=SETS["test"])
    a = p.parse_args()
    base = a.folder or a.root / "section-proof"
    tasks = [
        (a.root, base / k / g)
        for k in a.split
        for g in (["MPLUS1p"] if k == "verify" else (a.family or SETS["test"]))
    ]
    with ProcessPoolExecutor(max_workers=a.workers) as pool:
        list(pool.map(run, tasks))
