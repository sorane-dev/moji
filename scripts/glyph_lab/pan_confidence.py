"""Study per-glyph attenuation of the frozen KAGE motion field.

Only KAGE maps, point motion and translation consistency are model inputs.
Noto is used for training labels and evaluation. The test set is disjoint
from the earlier experiment, and remains unopened until a policy is frozen.
"""

import argparse
import random
from pathlib import Path

import cv2
import freetype as ft
import numpy as np
from motion_data import curves
from outline import set_origin
from pan_codec import mini
from pan_flow_eval import predict
from pan_flow_font import ink, interpolate
from pan_full import selection, verified_base
from pan_open import CANDIDATE, verified
from pan_plan import digest, read, store
from pan_refine import select
from pan_refine_eval import overlaps
from pan_shapes import pack
from pan_teacher import faces
from pan_transform import structure
from prepare import render

SIZES = {"train": 5376, "validation": 1024, "test": 2048}
SHIFTS = ((2, 0), (-2, 0), (0, 2), (0, -2))
SIDES = (128, 24)
SEED = 20261224
PART = "calibration"
FRACTIONS = (0.0, 0.5, 1.0)


def edition(root):
    original, info, _, _, _ = verified_base(root / "kage")
    new = root / "flow/pan/Mincho/fonts" / original.name
    meta = read(new.with_suffix(".json"))
    index = root / "flow/pan/Mincho/MJ/flow/index.json"
    motions = read(index)
    out = root / "pan/refinement"
    cfg = selection(root)
    export = out / "export"
    src = read(export / "pairs.json")
    target = verified(root / "libre", CANDIDATE)["serif"]
    path = export / f"warp-{cfg['epoch']:03}.f32"
    if (
        info["sha"] != motions["config"]["source"]
        or digest(new) != meta["sha"]
        or meta["edits"]["flow"] != digest(index)
        or digest(path) != motions["config"]["field"]
        or digest(export / "pairs.json") != motions["config"]["input"]
        or digest(export / "src.raw") != src["src"]
        or cfg["checkpoint"] != motions["config"]["checkpoint"]
    ):
        raise ValueError("stale trial input")
    refs = dict(
        before=info["sha"],
        after=meta["sha"],
        target=digest(target),
        model=cfg["checkpoint"],
        field=motions["config"]["field"],
        splits={part: digest(out / part / "pairs.json") for part in SIZES},
    )
    index = {v: i for i, v in enumerate(src["ids"])}
    if len(index) != len(src["ids"]) or not all(int(i) in index for i in motions["changed"]):
        raise ValueError("unexpected motion index")
    return (
        refs,
        ft.Face(str(original)),
        ft.Face(str(new)),
        faces(target, "Mincho")[400],
        motions["changed"],
        index,
        path,
    )


def partition(selected, known):
    result = {}
    for part, n in SIZES.items():
        if not {q["gid"] for q in known[part]} <= {q["gid"] for q in selected[part]}:
            raise ValueError("inconsistent radical holdout")
        if part == "validation":
            candidates = known[part].copy()
        else:
            used = {q["gid"] for q in known[part]}
            candidates = [q for q in selected[part] if q["gid"] not in used]
            random.Random(SEED).shuffle(candidates)
        if len(candidates) < n:
            raise ValueError("insufficient independent samples")
        result[part] = candidates
    for k in ("cp", "radical", "noto", "gid"):
        sets = [{q[k] for q in v} for v in result.values()]
        if len(set.union(*sets)) != sum(map(len, sets)):
            raise ValueError("overlapping " + k)
    return result


def reserve(root, radicals):
    out = root / "pan/refinement"
    refs, a, b, t, changes, index, _ = edition(root)
    selected = select(root / "libre", radicals)
    known = {k: read(out / k / "pairs.json")["records"] for k in SIZES}
    available = partition(selected, known)
    for part, n in SIZES.items():
        records = []
        for row in available[part]:
            i = row["gid"]
            if a.get_char_index(row["cp"]) != i or b.get_char_index(row["cp"]) != i:
                raise ValueError("wrong glyph")
            overflow = []
            for face, gid in ((a, i), (b, i), (t, row["noto"])):
                for s in SIDES:
                    set_origin(face, s)
                    if not render(face, gid, s, overflow).any():
                        raise ValueError("empty glyph")
            if overflow:
                continue
            records.append(row)
            if len(records) == n:
                break
        if len(records) != n:
            raise ValueError(f"{part}: {len(records)} clean glyphs")
        folder = out / PART / part
        folder.mkdir(parents=True, exist_ok=True)
        dest = folder / "reserve.json"
        result = dict(refs=refs, part=part, records=records)
        if dest.exists() and read(dest) != result:
            raise ValueError("reserve changed")
        store(dest, result)
        print(
            part,
            len(records),
            len({r["radical"] for r in records}),
            sum(str(r["gid"]) in changes for r in records),
            flush=True,
        )


def translated(img, dx, dy):
    size = img.shape[0]
    output = np.zeros_like(img)
    x, y = max(0, dx), max(0, dy)
    w, h = size - abs(dx), size - abs(dy)
    output[y : y + h, x : x + w] = img[y - dy : y - dy + h, x - dx : x - dx + w]
    return output


def jitter(root, part):
    out = root / "pan/refinement"
    where = out / PART / part
    refs, _, _, _, changes, index, _ = edition(root)
    meta = read(where / "reserve.json")
    if meta["refs"] != refs or meta["part"] != part:
        raise ValueError("wrong calibration data")
    ids = [r["gid"] for r in meta["records"] if str(r["gid"]) in changes]
    src = np.memmap(out / "export/src.raw", np.uint8, "r", shape=(len(index), 128, 128))
    path = where / "shifts.raw"
    with path.open("wb") as f:
        for i in ids:
            for dx, dy in SHIFTS:
                f.write(translated(src[index[i]], dx, dy).tobytes())
    cfg = selection(root)
    field = predict(out, PART + "/" + part, cfg["epoch"], source=path)
    store(
        where / "input.json",
        dict(
            ids=ids,
            reserve=digest(where / "reserve.json"),
            shifts=SHIFTS,
            path=digest(path),
            fields=len(field),
        ),
    )
    print("translation checks", part, len(field), flush=True)


GRID = np.indices((32, 32), np.float32)[::-1].transpose(1, 2, 0).copy()


def field_features(field, jitters, mask):
    base = field.transpose(1, 2, 0)
    on = cv2.resize(mask, (32, 32), interpolation=cv2.INTER_AREA) > 10
    if not on.any():
        raise ValueError("no visible ink")
    values = base[on]
    v = values[:, :2]
    out = []
    for z in [
        v[:, 0],
        v[:, 1],
        values[:, 2],
        np.linalg.norm(v, axis=1),
        np.linalg.norm((v - v.mean(0)), axis=1),
        np.hypot(*np.gradient(base[:, :, 0]))[on],
        np.hypot(*np.gradient(base[:, :, 1]))[on],
    ]:
        out.extend([z.mean(), z.std(), np.abs(z).max(), np.abs(z).mean()])
    shifted = np.stack(
        [
            cv2.remap(
                t.transpose(1, 2, 0),
                GRID + np.float32([x, y]) / 4,
                None,
                cv2.INTER_LINEAR,
                borderMode=cv2.BORDER_REPLICATE,
            )[on]
            for t, (x, y) in zip(jitters, SHIFTS, strict=True)
        ]
    )
    err = shifted - values
    dist = np.linalg.norm(err[:, :, :2], axis=2)
    local = np.linalg.norm(v, axis=1) + 0.3
    consistency = np.mean(np.sum(shifted[:, :, :2] * v, axis=2) < 0)
    for a in [dist, dist / local, abs(err[:, :, 2]), np.linalg.norm(err.mean(0)[:, :2], axis=1)]:
        out.extend([a.mean(), a.std(), a.max()])
    out.extend([consistency, dist.mean() / local.mean(), local.mean()])
    return out


def mask_features(src, dst):
    x, y, w, h = cv2.boundingRect(src)
    u, v, p, q = cv2.boundingRect(dst)
    a, b = src.astype(np.float32) / 255, dst.astype(np.float32) / 255
    area = a.sum()
    delta = b - a
    diff = np.abs(delta)
    d = diff.sum()
    f = [
        x,
        y,
        w,
        h,
        128 - x - w,
        128 - y - h,
        w / h,
        area,
        area / (w * h),
        u - x,
        v - y,
        p - w,
        q - h,
        delta.sum() / area,
        d / area,
    ]
    for axis in (0, 1):
        m = a.sum(axis)
        n = b.sum(axis)
        center = np.arange(128) @ (m / area)
        other = np.arange(128) @ (n / n.sum())
        f.extend(
            [
                center,
                other - center,
                abs(other - center),
                m.std(),
                m.max(),
                abs(m - n).sum() / area,
                abs(np.diff(a, axis=axis)).sum() / area,
                cv2.resize(a, (4, 4), interpolation=cv2.INTER_AREA).mean(axis).std(),
            ]
        )
    for im in (src, dst):
        _, labels, stats, _ = cv2.connectedComponentsWithStats((im >= 128).astype(np.uint8))
        mass = stats[1:, 4]
        if not len(mass):
            raise ValueError("empty outline")
        f.extend([len(mass), np.sum(mass > 25), mass.max() / area])
    # Local displacement concentration and imbalance by quadrant.
    for t in (a, delta, diff):
        low = cv2.resize(t, (8, 8), interpolation=cv2.INTER_AREA)
        f.extend([low.min(), low.max(), low.std()])
        small = cv2.resize(t, (2, 2), interpolation=cv2.INTER_AREA).ravel()
        f.extend(small)
    return f


def half_trials(src, final, gids, base):
    # Use outlines from the frozen CFFs, never a pixel blend.
    middle = {}
    for j, g in enumerate(gids):
        shape = interpolate(pack(curves(src, g)), pack(curves(final, g)), 0.5)
        if shape is not None:
            middle[j] = shape
    clean = np.zeros(len(gids), bool)
    masks = {s: base[s].copy() for s in SIDES}
    if middle:
        face, ids = mini(list(middle.values()))
        for j, g in zip(middle, ids, strict=True):
            overflow = []
            for s in SIDES:
                set_origin(face, s)
                tile = render(face, g, s, overflow)
                if overflow or structure(base[s][j], tile):
                    break
                masks[s][j] = tile
            else:
                clean[j] = True
    for s in SIDES:
        masks[s][~clean] = base[s][~clean]
    return clean, masks


def observations(root, part):
    out = root / "pan/refinement"
    where = out / PART / part
    if part == "test":
        frozen(where.parent)
    refs, src, final, teacher, changes, index, f = edition(root)
    reservation = read(where / "reserve.json")
    rows = reservation["records"]
    inputs = read(where / "input.json")
    eligible = [q["gid"] for q in rows if str(q["gid"]) in changes]
    file = where / f.name
    meta = read(file.with_suffix(".json"))
    if (
        reservation["part"] != part
        or reservation["refs"] != refs
        or len(rows) != SIZES[part]
        or inputs["ids"] != eligible
        or inputs["reserve"] != digest(where / "reserve.json")
        or inputs["shifts"] != [list(t) for t in SHIFTS]
        or meta["sha"] != digest(file)
        or meta["config"]["model"] != refs["model"]
        or meta["config"]["image"] != inputs["path"]
    ):
        raise ValueError("invalid calibration data")
    offset = {i: j for j, i in enumerate(eligible)}
    field = np.memmap(f, "<f4", "r", shape=(len(index), 3, 32, 32))
    shifted = np.memmap(file, "<f4", "r", shape=(len(offset), 4, 3, 32, 32))
    feature = {}
    scores = np.zeros((len(rows), len(FRACTIONS), len(SIDES)))
    clean = np.zeros(len(rows), bool)
    active = np.zeros(len(rows), bool)
    for k in range(0, len(rows), 128):
        batch = rows[k : k + 128]
        ids = [q["gid"] for q in batch]
        t = [q["noto"] for q in batch]
        take = [i for i, v in enumerate(ids) if v in offset]
        selected = [ids[j] for j in take]
        base = {s: ink(src, ids, s) for s in SIDES}
        trial = {s: ink(final, ids, s) for s in SIDES}
        valid, middle = half_trials(src, final, selected, {s: base[s][take] for s in SIDES})
        pos = np.asarray(take, int) + k
        clean[pos] = valid
        active[pos] = True
        for j in take:
            g = ids[j]
            feature[k + j] = [
                changes[str(g)],
                *mask_features(base[128][j], trial[128][j]),
                *field_features(field[index[g]], shifted[offset[g]], base[128][j]),
            ]
        for j, s in enumerate(SIDES):
            target = ink(teacher, t, s)
            dst = scores[k : k + len(batch), :, j]
            dst[:, 0] = overlaps(base[s], target)
            dst[:, 1] = dst[:, 0]
            if take:
                dst[take, 1] = overlaps(middle[s], target[take])
            dst[:, 2] = overlaps(trial[s], target)
        if k % 1024 == 0:
            print(part, k, len(rows), flush=True)
    if not np.all(scores[~active] == scores[~active, 0:1]) or not np.isfinite(scores).all():
        raise ValueError("unexpected change to excluded glyph")
    features = np.zeros((len(rows), len(next(iter(feature.values())))), float)
    for i, row in feature.items():
        features[i] = row
    if not np.isfinite(features).all() or not np.all(clean <= active):
        raise ValueError("bad predictors")
    result = where / "observations.npz"
    np.savez(
        result,
        x=features,
        y=scores,
        half=clean,
        active=active,
        radical=[q["radical"] for q in rows],
        gid=[q["gid"] for q in rows],
    )
    store(
        result.with_suffix(".json"), dict(sha=digest(result), source=inputs["reserve"], field=meta["sha"])
    )
    print("measured", part, len(rows), features.shape, int(clean.sum()), flush=True)


def observed(where, part):
    if part == "test":
        frozen(where)
    path = where / part / "observations.npz"
    meta = read(path.with_suffix(".json"))
    reserve = path.parent / "reserve.json"
    if meta["sha"] != digest(path) or meta["source"] != digest(reserve):
        raise ValueError("stale observations")
    with np.load(path, allow_pickle=False) as batch:
        arrays = dict(batch)
    if list(arrays["gid"]) != [q["gid"] for q in read(reserve)["records"]]:
        raise ValueError("reordered observation")
    return arrays


def weighted(y):
    return (2 * y[..., 0] + y[..., 1]) / 3


def evaluate(data, chosen):
    all_scores = data["y"]
    if (
        np.any((chosen == 1) & ~data["half"])
        or np.any((chosen != 0) & ~data["active"])
        or not np.isin(chosen, [0, 1, 2]).all()
    ):
        raise ValueError("invalid correction")
    pred = all_scores[np.arange(len(chosen)), chosen]
    delta = pred - all_scores[:, 0]
    diff = pred - all_scores[:, 2]
    return dict(
        fractions=np.bincount(chosen, minlength=3).tolist(),
        avg=pred.mean(0).tolist(),
        up=(delta > 1e-6).sum(0).tolist(),
        down=(delta < -1e-6).sum(0).tolist(),
        bad=(delta < -0.05).sum(0).tolist(),
        loss=np.maximum(-delta, 0).mean(0).tolist(),
        regret=float(weighted(np.maximum(-delta, 0)).mean()),
        gain=float(weighted(diff).mean()),
        vs_flow=dict(up=(diff > 1e-6).sum(0).tolist(), down=(diff < -1e-6).sum(0).tolist()),
    )


def regress(data, target, model):
    # Learn one conditional model per allowed strength from the same source features.
    # No cp, glyph ID, radical, reference measurements or file paths in x.
    from sklearn.ensemble import ExtraTreesRegressor, HistGradientBoostingRegressor

    outputs = np.zeros((len(target["x"]), 3, 3))
    for j in [1, 2]:
        use = data["half"] if j == 1 else data["active"]
        delta = data["y"][use, j] - data["y"][use, 0]
        d = weighted(delta)
        harmful = weighted(np.maximum(-delta, 0.0))
        large = weighted((delta < -0.05).astype(float))
        labels = np.column_stack([d, harmful, large * 0.05])
        x = data["x"][use]
        y = target["x"]
        if model == "forest":
            fit = ExtraTreesRegressor(
                n_estimators=144, min_samples_leaf=10, max_features=0.52, random_state=SEED, n_jobs=3
            )
            outputs[:, j] = fit.fit(x, labels).predict(y)
        elif model == "boost":
            for m, val in enumerate(labels.T):
                fit = HistGradientBoostingRegressor(
                    max_iter=72,
                    max_leaf_nodes=9,
                    max_depth=4,
                    learning_rate=0.065,
                    min_samples_leaf=50,
                    l2_regularization=2,
                    early_stopping=False,
                    random_state=SEED,
                )
                outputs[:, j, m] = fit.fit(x, val).predict(y)
        else:
            raise ValueError("unknown model")
    outputs[:, :, 1:] = np.maximum(0, outputs[:, :, 1:])
    return outputs


def choose(pred, half, active, risk, tail):
    utility = pred[:, :, 0] - risk * pred[:, :, 1] - tail * pred[:, :, 2]
    utility[~half, 1] = -np.inf
    utility[~active, 2] = -np.inf
    return np.argmax(utility, axis=1)


def alternatives(data):
    yield "kage", np.zeros(len(data["active"]), int)
    yield "half", np.where(data["half"], 1, data["active"] * 2)
    yield "flow", data["active"] * 2


def summarize(data):
    return {k: evaluate(data, chosen) for k, chosen in alternatives(data)}


def admissible(q, control):
    # Accept at most 0.05 percentage points of average IoU cost at either size.
    return (
        min(a - b for a, b in zip(q["avg"], control["avg"], strict=True)) >= -0.0005
        and all(a <= b for k in ["bad", "down"] for a, b in zip(q[k], control[k], strict=True))
        and q["regret"] < control["regret"]
    )


def fingerprints(where):
    from sklearn import __version__

    return dict(
        version=__version__,
        seed=SEED,
        observations={s: digest(where / s / "observations.npz") for s in ("train", "validation")},
        reserved={s: digest(where / s / "reserve.json") for s in SIZES},
    )


def calibrate(where):
    if (where / "decision.json").exists():
        raise ValueError("a decision is already frozen")
    batch = observed(where, "train")
    val = observed(where, "validation")
    base = summarize(val)
    out = {}
    preds = {s: regress(batch, val, s) for s in ("boost", "forest")}
    preds["mean"] = (preds["boost"] + preds["forest"]) / 2
    for key, pred in preds.items():
        for risk in (0, 1, 2, 4, 6, 8, 12):
            for tail in (0, 2, 6, 12):
                rule = dict(model=key, risk=risk, tail=tail)
                decision = choose(pred, val["half"], val["active"], risk, tail)
                trial = evaluate(val, decision)
                out[f"{key}-{risk}-{tail}"] = dict(
                    params=rule, metrics=trial, admissible=admissible(trial, base["flow"])
                )
    path = where / "validation.json"
    store(path, dict(fixed=base, policies=out))
    preferred = [k for k, v in out.items() if v["admissible"]]
    # If the baseline wins, still measure the closest challenger in the independent test.
    if preferred:
        selected = min(
            preferred, key=lambda k: (out[k]["metrics"]["regret"], -out[k]["metrics"]["gain"], k)
        )
    else:
        selected = max(out, key=lambda k: out[k]["metrics"]["gain"] - 2 * out[k]["metrics"]["regret"])
    store(
        where / "decision.json",
        dict(config=fingerprints(where), ranking=digest(path), selected=selected, passed=bool(preferred)),
    )
    print("validation", len(preferred), selected, base["flow"], out[selected], flush=True)


def frozen(where):
    lock = read(where / "decision.json")
    path = where / "validation.json"
    if lock["config"] != fingerprints(where) or lock["ranking"] != digest(path):
        raise ValueError("cannot change the fitted policy after opening the holdout")
    return read(path)["policies"][lock["selected"]]


def intervals(data, choice):
    # Cluster bootstrap because components within a radical can correlate.
    y = data["y"]
    alt = y[np.arange(len(choice)), choice]
    cost = np.maximum(0, y[:, 0] - alt) - np.maximum(0, y[:, 0] - y[:, 2])
    comparisons = np.column_stack([alt - y[:, 2], weighted(cost)])
    radicals = data["radical"]
    groups = np.unique(radicals)
    sizes = np.asarray([(radicals == r).sum() for r in groups])
    sums = np.stack([comparisons[radicals == r].sum(0) for r in groups])
    index = np.random.default_rng(SEED).integers(len(groups), size=(10000, len(groups)))
    draws = sums[index].sum(1) / sizes[index].sum(1, keepdims=True)
    return dict(
        zip(
            ("change128", "change24", "change_mean_negative_part"),
            np.percentile(draws, [2.5, 97.5], axis=0).T.tolist(),
            strict=True,
        )
    )


def test(where):
    best = frozen(where)
    params = best["params"]
    batch = observed(where, "train")
    data = observed(where, "test")
    if np.intersect1d(batch["radical"], data["radical"]).size:
        raise ValueError("radical leak")
    models = ("boost", "forest") if params["model"] == "mean" else [params["model"]]
    pred = np.mean([regress(batch, data, m) for m in models], 0)
    choice = choose(pred, data["half"], data["active"], params["risk"], params["tail"])
    scores = evaluate(data, choice)
    base = summarize(data)
    ci = intervals(data, choice)
    passes = best["admissible"] and admissible(scores, base["flow"])
    report = dict(
        decision=digest(where / "decision.json"),
        holdout=digest(where / "test/observations.npz"),
        params=params,
        fixed=base,
        adaptive=scores,
        admissible=passes,
        cluster_ci95=ci,
        convincing=passes and ci["change_mean_negative_part"][1] < 0,
        count=len(choice),
        radicals=len(np.unique(data["radical"])),
    )
    store(where / "test/report.json", report)
    store(
        where / "test/choices.json",
        {str(g): FRACTIONS[c] for g, c in zip(data["gid"], choice, strict=True)},
    )
    print("holdout", report, flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("action", choices=["reserve", "jitter", "measure", "select", "test"])
    p.add_argument("--radicals", type=Path, default=Path("work/issue-133/inverse/radicals.tsv"))
    args = p.parse_args()
    cv2.setNumThreads(1)
    root = args.root
    where = root / "pan/refinement" / PART
    if args.action == "reserve":
        reserve(root, args.radicals)
    elif args.action == "jitter":
        for part in SIZES:
            jitter(root, part)
    elif args.action == "measure":
        for part in ["validation", "train"]:
            observations(root, part)
    elif args.action == "select":
        calibrate(where)
    elif args.action == "test":
        observations(root, "test")
        test(where)


if __name__ == "__main__":
    main()
