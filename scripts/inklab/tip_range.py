"""Re-render fixed KAGE inputs under the engine's own parameter knobs.

The first half samples terminal parameters only, the second also varies
stem weight and contrast. Samples are fixed before considering target
outlines. For comparison, register every variant back to the original
engine opening with the same adjustment used for reference transfer.
"""

from argparse import ArgumentParser
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import json
from itertools import batched
import subprocess
from time import monotonic
import numpy as np
import pathops
from scipy.stats import qmc

from sources import HERE, ROOT, hash_of
from tip_engine import load, unpack, hint
from tip_arcs import extract
from tip_kage import build_runner
from tip_exam import adaptive

MINCHO = [
    "uroko_w",
    "uroko_h",
    "uroko_curve",
    "uroko_short_threshold",
    "hook_left_dx",
    "hook_left_dy",
    "hook_left_w",
    "sweep_taper_exp",
    "right_sweep_max_w",
    "right_sweep_start_w",
    "right_sweep_foot_len",
    "right_sweep_foot_drop",
    "sweep_head_ratio",
]
GOTHIC = [
    "open_end_ext",
    "sweep_taper_start",
    "sweep_taper_exp",
    "sweep_tip_w",
    "hook_left_dx",
    "hook_left_dy",
    "hook_left_w",
    "right_sweep_start_w",
    "right_sweep_end_w",
]
WEIGHT = ["vert_half_w", "horiz_half_w", "curve_half_w", "diag_contrast", "cubic_width_ratio"]


def schedule(strokes, power):
    size = max(len(MINCHO), len(GOTHIC)) + len(WEIGHT)
    values = qmc.Sobol(size, seed=79, scramble=True).random_base2(power)
    # A negative coordinate leaves that setting unchanged. Each renderer
    # uses the *same* Sobol points with its own ordering of controls.
    params = {"mincho": MINCHO + WEIGHT, "gothic": GOTHIC + WEIGHT}
    values[: len(values) // 2, len(MINCHO) :] = -1
    return {**params, "samples": values.tolist(), "strokes": strokes}


def run_single(data):
    line, marks, query = data
    c, idx, styles = json.loads(line)
    loc = {j: i for i, j in enumerate(idx)}
    samples = []
    for engine, stroke, k in marks:
        j = loc[stroke]
        s = query[stroke]
        memo = {}
        q = np.full((len(styles), 8 + 194), np.nan, np.float32)
        for i, setting in enumerate(styles):
            path = setting[j][engine]
            if not path:
                continue
            if path not in memo:
                try:
                    ts = extract(unpack(path), [s])
                except pathops.PathOpsError:
                    ts = []
                memo[path] = ts[0] if ts else None
            t = memo[path]
            if t is None:
                continue
            assert t.kind == k
            q[i] = np.r_[t.anchor, t.depth, t.width, t.run.ravel(), t.path.ravel()]
        samples.append(q)
    return c, np.stack(samples)


def collect(a):
    t = monotonic()
    out = a.root / "nibs"
    dst = out / a.out
    dst.mkdir(exist_ok=True)
    raw = load(a.root)
    meta = json.loads((out / "kage.json").read_text())
    with np.load(out / "cast.npz") as z:
        tags = z["tags"]
        feat = z["feat"]
        original = z["original"]
    master = defaultdict(list)
    for i in np.flatnonzero(np.isin(tags[:, 1], a.split)):
        master[chr(tags[i, 0])].append(int(i))
    batch = [[c, sorted(set(tags[indices, 4].tolist()))] for c, indices in master.items()]
    if a.limit:
        batch = batch[: a.limit]
    config = schedule(batch, a.power)
    path = dst / "config.json"
    path.write_text(json.dumps(config, ensure_ascii=False, separators=(",", ":")) + "\n")
    deps = [a.dump, *[a.source / "presets" / (s + ".json") for s in ("mincho-v6", "gothic-v4")]]
    for p in deps:
        assert hash_of(p) == meta[p.name]
    if (
        subprocess.check_output(
            ["git", "-C", str(a.source), "rev-parse", "HEAD"], text=True
        ).strip()
        != meta["revision"]
    ):
        raise ValueError("engine revision differs")
    exe = build_runner(out, a.source, HERE / "tip_range.rs")

    def prepare(line, c, indices):
        rows = [(int(tags[i, 2]), int(tags[i, 4]), int(tags[i, 5])) for i in master[c]]
        marks = {k: hint(raw[c][k], k) for k in indices}
        return line, rows, marks

    keys = []
    records = []
    with subprocess.Popen([str(exe), *map(str, deps), str(path)], stdout=subprocess.PIPE) as proc:
        with ProcessPoolExecutor(max_workers=a.jobs) as pool:
            pairs = (
                prepare(line, c, strokes)
                for (c, strokes), line in zip(batch, proc.stdout, strict=True)
            )
            bounded = (
                result
                for group in batched(pairs, a.jobs * 6)
                for result in pool.map(run_single, group)
            )
            for i, (c, d) in enumerate(bounded):
                keys += master[c]
                records.append(d)
                if len(records) == 24 or i == len(batch) - 1:
                    join = np.concatenate(records)
                    n, m = join.shape[:2]
                    ids = np.array(keys, dtype=int)
                    f = join[:, :, :8].reshape(-1, 8)
                    y = join[:, :, 8:].reshape(-1, 97, 2)
                    base = np.repeat(feat[ids], m, axis=0)
                    aligned = adaptive(y, f, base, None).reshape(n, m, 97, 2)
                    assert np.max(abs(aligned[:, 0] - original[ids])) < 0.01
                    valid = np.isfinite(aligned).all((2, 3))
                    # Fallback means failure to extract a variant cannot
                    # artificially improve any reported comparison.
                    aligned[~valid] = np.broadcast_to(aligned[:, :1], aligned.shape)[~valid]
                    np.savez(dst / f"group-{i:05}.npz", ids=ids, valid=valid, arc=aligned)
                    keys = []
                    records = []
                    print(
                        i + 1,
                        len(batch),
                        round(monotonic() - t, 2),
                        round(valid.mean(), 3),
                        flush=True,
                    )
        if proc.wait():
            raise RuntimeError("engine failed")
    files = {f.name: hash_of(f) for f in sorted(dst.glob("group-*.npz"))}
    (dst / "info.json").write_text(
        json.dumps(
            {
                "config": hash_of(path),
                "engine": meta,
                "power": a.power,
                "split": a.split,
                "files": files,
            },
            indent=1,
        )
        + "\n"
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument(
        "--dump", type=Path, default=Path("work/type-lab/sources/glyphwiki/dump_newest_only.txt")
    )
    p.add_argument("--source", type=Path, default=Path("work/inklab-site"))
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--split", type=int, nargs="+", default=[4, 1, 2, 3])
    p.add_argument("--out", default="range")
    p.add_argument("--power", type=int, default=7)
    p.add_argument("--limit", type=int, default=0)
    collect(p.parse_args())
