"""Combine candidate pools. Record the byte/fidelity trade-off, then emit
the complete three editable master streams. Estimate without rounding to
MiB, and check the actual compiled file independently.
"""

import argparse
from collections import Counter
from pathlib import Path

import numpy as np
from arc_build import LIMIT, SOURCE, UPM
from arc_select import optimize, pools
from fit_roster import require
from pan_plan import digest, store

# Geometry-independent tables, directory and up to 3 padding bytes per
# table. The builder independently counts bytes after serialization.
OVERHEAD = {"Mincho": 1_045_000, "Gothic": 1_146_000}


def prepare(root, style, tags, rejected=None):
    data = pools(root, style, tags)
    for g, p in data.items():
        for j, b in enumerate(p.banks):
            require(b.units == UPM, "unexpected grid")
            scan = np.loadtxt(b.directory / "sweep.tsv", skiprows=1, dtype=int, usecols=(0, 1), ndmin=2)
            require(np.array_equal(scan[:, 0], np.arange(len(b.gid))), "unaligned sweep")
            invalid = scan[:, 1] != 0
            path = b.directory / "counters.tsv"
            if path.exists():
                raw = np.loadtxt(path, skiprows=1, dtype=int, ndmin=2)
                require(np.array_equal(raw[:, 0], b.gid), "unaligned counters")
                h = np.abs(raw[:, 1:])
                # Treat a changed inner space as a reason to prefer an
                # equally accurate alternative. Threshold changes are not
                # reliable enough to replace geometric contact testing.
                p.error[j, b.gid] += 8 * h.sum(1) + 22 * np.maximum(h.max(1) - 1, 0)
            else:
                # Reserve ordinary unpolished candidates for exceptional
                # glyphs and avoid rewarding unknown small-gap behaviour.
                p.error[j, b.gid] += 1000
            p.error[j, b.gid[invalid]] = np.inf
        if rejected:
            for label, gid in rejected.get(g, []):
                require(label in tags, "bad rejection")
                p.error[tags.index(label), gid] = np.inf
    return data


def report(style, ps, selected):
    states = {}
    scores = []
    total = OVERHEAD[style]
    for g, p in ps.items():
        take = selected[g]
        quality = p.score[take, p.ids]
        missing = p.misses()
        scores.append(quality[~missing])
        counts = Counter(take.tolist())
        size = int(p.usage(take))
        states[g] = dict(
            bytes=size,
            banks={bank.directory.parent.name: counts[j] for j, bank in enumerate(p.banks)},
            midpoints=int(p.keep[take, p.ids].sum()),
            unresolved=int(missing.sum()),
        )
        total += size
    a = np.vstack(scores) / 65534
    return dict(
        estimate=total,
        mean=float(a.mean()),
        averages=a.mean(0).tolist(),
        min=float(a.min()),
        worstMean=float(a.min(1).mean()),
        p01=float(np.percentile(a.min(1), 1)),
        groups=states,
    )


def curve(data, style, rates):
    for v in rates:
        result = report(style, data, {g: p.select(v) for g, p in data.items()})
        print(
            f"{v:5.2f} {result['estimate'] / 1e6:7.3f} MB  {result['mean']:.7f}  {result['worstMean']:.7f}  min {result['min']:.6f}   p01 {result['p01']:.6f}"
        )


def select(data, style, out, budget):
    require(0 < budget <= LIMIT, "budget")
    for g, p in data.items():
        missing = p.gids[p.misses()]
        require(not len(missing), f"{g} missing {len(missing)} glyphs {missing[:8]}")
    chosen, usage, penalty = optimize(data, budget - OVERHEAD[style])
    record = report(style, data, chosen)
    require(record["estimate"] == usage + OVERHEAD[style], "unexpected table budget")
    record.update(rate=penalty, style=style, budget=budget)
    for g, p in data.items():
        target = out / g
        p.write(chosen[g], target)
        record["groups"][g]["inputs"] = [b.directory.parent.name for b in p.banks]
        record["groups"][g]["hashes"] = {
            k: digest(target / k) for k in ("source.bgv", "mid.keep", "choice.tsv")
        }
    store(out / "assembly.json", record)
    return record


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root", type=Path)
    ap.add_argument("style", choices=SOURCE)
    ap.add_argument("tags", nargs="+")
    ap.add_argument("--output", type=Path)
    ap.add_argument("--budget", type=int, default=126_000_000)
    opts = ap.parse_args()
    data = prepare(opts.root, opts.style, opts.tags)
    for g, p in data.items():
        misses = p.gids[p.misses()]
        print(g, "missing", len(misses), misses[:8])
    if opts.output:
        print(select(data, opts.style, opts.output, opts.budget))
    else:
        curve(
            data,
            opts.style,
            [0, 0.20, 0.35, 0.45, 0.55, 0.70, 0.85, 1.0, 1.2, 1.4, 1.6, 1.8, 2.0, 2.5, 3.0],
        )
