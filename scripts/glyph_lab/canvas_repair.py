"""Closed-loop alternatives for Chrome observations, protected by a second renderer.

Try exact cubic subdivision before deforming the path. A discrete improvement in
one measured renderer must never remove a component or create a new topology
failure at any previously passing size in either renderer.
"""

from time import monotonic

import numpy as np
from canvas_fit import DENSE, LIMIT, SIZES, WIDTHS, grade, measure, required
from dense_fit import emit
from joint_fit import solver, take
from polish import likeness, update
from precision import SIZE, pieces
from quality import metrics
from scale_collect import PANELS, necessary_pixels

NATIVE = 512
MODES = ("split", "move", "both")
PROPOSALS = ((0.0, 0.15, 4.0), (6.0, 0.22, 6.0), (3.0, 0.34, 12.0), (1.5, 0.40, 12.0))
CHUNK = 36
CAP = 1600


def compare(before, after):
    if before.shape != after.shape or before.ndim != 2 or (after < 0).any():
        raise ValueError("unaligned browser scores")
    return (after <= before).all(1) & (after < before).any(1)


def protect(before, after, base_quality, candidate_quality):
    return compare(before, after) & (candidate_quality >= base_quality)


def normal_step(batch, target, masks, pins, limit, margin, *, observed=None, ft=None):
    n = len(batch["paths"])
    if any(x.shape != (n, s, s) for s, x in target.items()) or set(target) != set(
        SIZES
    ):
        raise ValueError("incompatible browser planes")
    fields = {NATIVE: (1.0, np.zeros((n, NATIVE, NATIVE), np.float32))}
    canvas = {}
    for s in SIZES:
        a = np.full((n, s, s), np.nan, np.float32)
        for j in range(n):
            for row, col in pins[j].get(s, []):
                sign = 1.0 if target[s][j, row, col] >= 128 else -1.0
                gap = (127.5 - float(masks[s][j, row, col])) * sign
                a[j, row, col] = sign * max(0.0, gap + margin) / 255
        canvas[s] = (260.0 * (256 / s) ** 2, a)
    if observed is not None:
        for s in PANELS:
            a = (
                np.full((n, s, s), np.nan, np.float32)
                if s != NATIVE
                else fields[NATIVE][1]
            )
            if ft is None:
                raise ValueError("missing FreeType constraint")
            active = False
            for j in range(n):
                x, y = ft[s][j], observed[s][j]
                if np.array_equal(x >= 128, y >= 128) or not metrics(y, x)["changed"]:
                    continue
                for row, col in necessary_pixels(y, x):
                    sign = 1.0 if y[row, col] >= 128 else -1.0
                    gap = (127.5 - float(x[row, col])) * sign
                    a[j, row, col] = (
                        sign
                        * max(0.0, gap + 0.8)
                        / 255.0
                        * (4.0 if s == NATIVE else 1.0)
                    )
                    active = True
            if active and s != NATIVE:
                fields[s] = (900.0 * (256 / s) ** 2, a)
    return update(
        batch,
        DENSE,
        fields,
        canvas=canvas,
        binary=solver(),
        damping=0.09,
        step=0.95,
        limit=limit,
        smoothing=0.18,
        iterations=26,
    )


def variants(batch, target, trial, ids, mode):
    if mode not in MODES:
        raise ValueError("unknown browser variant")
    source = [batch["paths"][j] for j in ids]
    sites = [required(target, trial, j) for j in ids]
    pins = [
        {s: [(y, x) for k, y, x in terms if k == s] for s in SIZES} for terms in sites
    ]
    if any(not q for q in sites):
        raise ValueError("no local cause of the browser mismatch")

    def divide(span):
        return (
            [
                pieces(path, SIZE, span, where)
                for path, where in zip(source, sites, strict=True)
            ]
            if span
            else source
        )

    if mode != "move":
        for k, span in enumerate(WIDTHS):
            yield k + 1, divide(span)
    if mode != "split":
        for k, (span, limit, margin) in enumerate(PROPOSALS):
            seeds = divide(span)
            paths = []
            for i in range(0, len(ids), CHUNK):
                sl = slice(i, i + CHUNK)
                group = ids[sl]
                subset = {"side": SIZE, "paths": seeds[sl]}
                moved = normal_step(
                    subset,
                    take(target, group),
                    take(trial, group),
                    pins[sl],
                    limit,
                    margin,
                )
                paths.extend(moved["paths"])
            yield 10 + k, paths


def init(base, obs, target):
    n = len(base["paths"])
    if (
        not n
        or base["side"] != SIZE
        or set(obs) != set(PANELS)
        or set(target) != set(SIZES)
        or any(
            x.dtype != np.uint8 or x.shape != (n, s, s)
            for fields in [obs, target]
            for s, x in fields.items()
        )
    ):
        raise ValueError("expected supplied browser and aligned FreeType ink only")
    answers, clips = measure(base)
    flags, quality = grade(target, answers, clips)
    ready = []
    native = []
    for k in range(0, n, CHUNK):
        sl = slice(k, k + CHUNK)
        tiles, _, bounds = emit(
            {"side": SIZE, "paths": base["paths"][sl]}, PANELS, DENSE, False
        )
        scores, _ = grade(take(obs, sl), tiles, bounds)
        ready.append((scores == 0).all(1))
        native.append(likeness(obs[NATIVE][sl], tiles[NATIVE]))
    eligible = np.concatenate(ready) & (flags.sum(1) > 0) & (flags.max(1) < 1024)
    return answers, flags, quality, np.concatenate(native), eligible


def verified(candidates, indices, obs, native):
    mask = np.zeros(len(indices), bool)
    similarity = np.zeros(len(indices))
    for k in range(0, len(indices), CHUNK):
        sl = slice(k, k + CHUNK)
        positions = indices[sl]
        trial = {"side": SIZE, "paths": candidates[sl]}
        tiles, _, outside = emit(trial, PANELS, DENSE, False)
        scores, _ = grade(take(obs, positions), tiles, outside)
        similarity[sl] = likeness(obs[NATIVE][positions], tiles[NATIVE])
        mask[sl] = (scores == 0).all(1) & (similarity[sl] + LIMIT >= native[positions])
    return mask, similarity


def search(base, obs, target, mode):
    start = monotonic()
    trial, before, quality, native, eligible = init(base, obs, target)
    indices = np.flatnonzero(eligible)
    candidates = [[] for _ in before]
    stats = {}
    print(
        "eligible",
        len(indices),
        len(before),
        "initial",
        int((before.sum(1) == 0).sum()),
        round(monotonic() - start, 1),
        flush=True,
    )
    for offset in range(0, len(indices), CAP):
        ids = indices[offset : offset + CAP]
        for code, paths in variants(base, target, trial, ids, mode):
            subset = {"side": SIZE, "paths": paths}
            masks, over = measure(subset)
            scores, sim = grade(take(target, ids), masks, over)
            useful = compare(before[ids], scores)
            active = np.flatnonzero(useful)
            ok, fine = verified([paths[q] for q in active], ids[active], obs, native)
            sizes = np.zeros(4, int)
            sizes[:2] = [len(active), ok.sum()]
            for j in np.flatnonzero(ok):
                k = active[j]
                row = ids[k]
                preserve = sim[k] >= quality[row]
                sizes[2] += int(preserve)
                sizes[3] += int(preserve and not scores[k].sum())
                candidates[row].append(
                    {
                        "id": int(row),
                        "path": paths[k],
                        "action": code,
                        "flags": scores[k].tolist(),
                        "score": float(sim[k]),
                        "delta": float(sim[k] - quality[row]),
                        "change": float(fine[j] - native[row]),
                    }
                )
            stats[code] = (np.array(stats.get(code, [0] * 4)) + sizes).tolist()
            print(
                "tested",
                offset,
                code,
                sizes.tolist(),
                round(monotonic() - start, 1),
                flush=True,
            )
    return {
        "flags": before.tolist(),
        "quality": quality.tolist(),
        "eligible": indices.tolist(),
        "statistics": {str(k): v for k, v in stats.items()},
        "candidates": candidates,
    }


def select(base, cases, mode, allowance):
    if not np.isfinite(allowance) or not 0 <= allowance <= 0.005 or mode not in MODES:
        raise ValueError("invalid selection rule")
    paths = list(base["paths"])
    flags = np.asarray(cases["flags"]).copy()
    actions = np.zeros(len(paths), int)
    change = np.zeros(len(paths))
    delta = np.zeros(len(paths))
    if len(flags) != len(paths) or len(cases["candidates"]) != len(paths):
        raise ValueError("unaligned candidates")
    for i, items in enumerate(cases["candidates"]):
        allowed = [
            r
            for r in items
            if r["delta"] >= -allowance
            and (mode == "both" or (r["action"] >= 10) == (mode == "move"))
        ]
        if not allowed:
            continue
        best = min(
            allowed,
            key=lambda r: (
                sum(r["flags"]),
                -r["score"] - 0.6 * r["change"],
                r["action"],
            ),
        )
        if (
            best["id"] != i
            or not compare(flags[i : i + 1], np.asarray([best["flags"]]))[0]
        ):
            raise ValueError("unsafe or displaced browser edit")
        flags[i] = best["flags"]
        paths[i] = best["path"]
        delta[i] = best["delta"]
        actions[i] = best["action"]
        change[i] = best["change"]
    summary = {
        "n": len(paths),
        "passed": int((flags.sum(1) == 0).sum()),
        "modified": int((actions != 0).sum()),
        "gain": float(delta.mean()),
        "native": float(change.mean()),
        "losses": int((flags // 8).sum()),
        "errors": int(flags.sum()),
    }
    return {"side": SIZE, "paths": paths}, flags, actions, summary


def protected(base, cases, mode, allowance):
    """Try the next eligible variant if a large display raster fails.

    The high-resolution check never sees the reference. Each failure removes
    exactly one glyph/action pair, so the retry is finite. The caller also
    checks the final complete font.
    """
    from dense_study import failures

    updated = [list(q) for q in cases["candidates"]]
    trials = {**cases, "candidates": updated}
    checked = set()
    rejected = []
    while True:
        proposal, flags, actions, summary = select(base, trials, mode, allowance)
        ids = [
            int(j)
            for j in np.flatnonzero(actions)
            if (int(j), int(actions[j])) not in checked
        ]
        if not ids:
            summary["display_rollback"] = rejected
            return proposal, flags, actions, summary
        bad = failures([proposal["paths"][j] for j in ids], SIZE)
        for i, j in enumerate(ids):
            action = int(actions[j])
            if i in bad:
                rejected.append({"index": j, "action": action, "sizes": bad[i]})
                updated[j] = [v for v in updated[j] if v["action"] != action]
            else:
                checked.add((j, action))
