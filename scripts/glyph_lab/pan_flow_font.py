"""Project a learned motion field onto KAGE CFF outlines, then re-render.

This independently named probe is for checking the typography of held-out
characters. Never replace either of the candidate editions in this test.
All per-glyph choices are based on the source and predicted displacement.
"""

import argparse
import subprocess
from collections import Counter
from pathlib import Path

import cv2
import freetype as ft
import numpy as np
from fontTools.fontBuilder import FontBuilder
from fontTools.misc.psCharStrings import T2CharString
from motion_data import curves
from motion_geometry import ASCENT, SCALE, UPEM, ContourSet
from motion_regularize import CONFIG, edges, links
from motion_repair import group
from outline import set_origin
from outline_health import valid
from pan_axis import area, normal_field
from pan_codec import program
from pan_flow_eval import predict
from pan_open import CANDIDATE, KAGE, verified
from pan_package import check_policy
from pan_plan import digest, read, store
from pan_refine import data
from pan_refine_eval import gallery, overlaps
from pan_shapes import pack, unpack
from pan_teacher import faces
from pan_transform import structure
from pan_warp import dense
from prepare import render
from scipy.sparse.linalg import spsolve

PITCH = 1000 / 128


def displace(shape, field, scale, width, sigma, profile="aligned"):
    loops = unpack(shape)
    item = ContourSet.read(loops)
    p, adj = edges(loops)
    grid = dense(field, sigma)
    coords = np.ascontiguousarray((p / PITCH - 0.5)[:, None, :], dtype=np.float32)
    values = cv2.remap(grid, coords, None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)[:, 0]
    if not np.isfinite(values).all():
        raise ValueError("invalid offsets")
    delta = values[:, :2] * scale
    delta *= np.minimum(1.0, 4.5 / np.maximum(0.001, np.linalg.norm(delta, axis=1, keepdims=True)))
    normal = normal_field(loops)[:, 1, :] / 3.2
    correction = normal * np.clip(width * values[:, 2:3], -0.63, 0.63)
    pair = np.stack([delta, correction], axis=1) * PITCH
    # Share displacements across collinear edges; keep short handles tied.
    motion = np.stack([spsolve(links(p, adj, k, CONFIG[profile]), pair[:, :, k]) for k in (0, 1)], axis=2)
    motion = group(item, motion, 2.4, cusps=True)
    original = area(item, item.base)
    low = np.minimum(item.base.min(0), [0, ASCENT - UPEM])
    high = np.maximum(item.base.max(0), [UPEM, ASCENT])
    for move, widen in ((1.0, 1.0), (1.0, 0.4), (1.0, 0.0), (0.76, 0.0), (0.45, 0.0)):
        shift = np.rint((motion[:, 0] * move + motion[:, 1] * widen) * [SCALE, -SCALE]).astype(np.int64)
        xy = item.base + item.extend(shift)
        if (xy.max(0) - xy.min(0) > high - low).any():
            continue
        offset = np.clip(np.zeros(2, np.int64), low - xy.min(0), high - xy.max(0))
        if np.max(abs(offset)) > SCALE * 8:
            continue
        xy += offset
        skew = item.skew(xy)
        if len(skew) and np.max(skew) > 0.45:
            continue
        ratio = area(item, xy) / original
        if not 0.86 <= ratio <= 1.13:
            continue
        if not (valid(item.health(xy, 96)) and valid(item.health((item.base + xy) // 2, 48))):
            continue
        blocks = np.split(xy, np.cumsum(item.loop_sizes)[:-1])
        return [[tags, v.tolist()] for (tags, _), v in zip(shape, blocks, strict=True)], (move, widen)
    return shape, (0.0, 0.0)


def face(path, selected, label):
    names = [".notdef"] + [f"g{q['cp']:X}" for q, _ in selected]
    fb = FontBuilder(UPEM, isTTF=False)
    fb.setupGlyphOrder(names)
    fb.setupCharacterMap({row["cp"]: key for (row, _), key in zip(selected, names[1:], strict=True)})
    fb.setupHorizontalMetrics({n: (UPEM, 0) for n in names})
    fb.setupHorizontalHeader(ascent=ASCENT, descent=ASCENT - UPEM)
    ps = "BunsenMinchoFlow" + label
    family = "Bunsen Mincho Flow " + label
    fb.setupNameTable(
        {
            0: "Copyright (c) 2026 moji contributors. Glyph data: Copyright 2009 GlyphWiki Project.",
            1: family,
            2: "Regular",
            3: "0.903;MOJI;" + ps,
            4: family + " Regular",
            5: "Version 0.903",
            6: ps + "-Regular",
            10: "Internal evaluation of a learned KAGE motion field.",
            13: "SIL Open Font License, Version 1.1",
            14: "https://openfontlicense.org/",
        }
    )
    fb.setupOS2(usWeightClass=400, fsType=0)
    fb.setupPost(keepGlyphNames=False)
    chars = {".notdef": T2CharString(bytecode=b"\x0e")}
    for (_, row), name in zip(selected, names[1:], strict=True):
        chars[name] = T2CharString(bytecode=program(row))
    fb.setupCFF(
        ps + "-Regular",
        dict(FamilyName=family, FullName=family + " Regular"),
        chars,
        dict(defaultWidthX=UPEM),
    )
    fb.setupMaxp()
    fb.font.recalcTimestamp = False
    fb.font["head"].created = fb.font["head"].modified = 3849120000
    fb.save(path)


def ink(camera, ids, size):
    set_origin(camera, size)
    over = []
    batch = np.stack([render(camera, i, size, over) for i in ids])
    if over:
        raise ValueError(f"unexpected overflow {over[:4]}")
    return batch


def compare(original, target, result, size):
    before = overlaps(original, target)
    after = overlaps(result, target)
    delta = after - before
    changes = Counter(structure(x, y) or "same" for x, y in zip(original, result, strict=True))
    return dict(
        size=size,
        old=float(before.mean()),
        new=float(after.mean()),
        gain=float(delta.mean()),
        median_gain=float(np.median(delta)),
        better=int((delta > 1e-6).sum()),
        worse=int((delta < -1e-6).sum()),
        loss_over_05=int((delta < -0.05).sum()),
        structure=dict(changes),
        p05=float(np.percentile(after, 5)),
        versus_source=float(overlaps(original, result).mean()),
    ), delta


def sources(root, records):
    original = root / "kage"
    fp = original / "pan/plan-MJ.json"
    if check_policy(read(fp), digest(fp)) != KAGE:
        raise ValueError("not a KAGE source")
    path = original / "pan/Mincho/fonts/BunsenMinchoStudy-MJ.otf"
    info = read(path.with_suffix(".json"))
    if info["sha"] != digest(path) or info["edition"] != KAGE or info["source"]["kage"] != 65467:
        raise ValueError("unexpected source")
    app = ft.Face(str(path))
    inputs = [q["gid"] for q in records]
    if any(q["gid"] != app.get_char_index(q["cp"]) for q in records):
        raise ValueError("unexpected mappings")
    shapes = [pack(curves(app, i)) for i in inputs]
    return app, inputs, shapes, info["sha"]


def interpolate(a, b, amount):
    if amount == 1.0:
        return b
    result = []
    for (t, x), (u, y) in zip(a, b, strict=True):
        if t != u:
            raise ValueError("motion changed point types")
        src = np.asarray(x, np.int64)
        tmp = src + np.rint((np.asarray(y, np.int64) - src) * amount).astype(np.int64)
        result.append([t, tmp.tolist()])
    item = ContourSet.read(unpack(result))
    return result if valid(item.health(item.base, 96)) else None


def protect(shapes, candidates, baseline):
    """Reject bitmap fragmentation of a valid vector at two reading sizes.
    Realign by weakening a deformation only, never using a teacher glyph.
    """
    from pan_codec import mini

    trials = [i for i, (s, t) in enumerate(zip(shapes, candidates, strict=True)) if s != t]
    selected = list(shapes)
    amounts = [0.0] * len(shapes)
    for strength in (1.0, 0.66, 0.36, 0.18):
        if not trials:
            break
        items = []
        for i in trials:
            value = interpolate(shapes[i], candidates[i], strength)
            if value is not None:
                items.append((i, value))
        if not items:
            continue
        f, ids = mini([s for i, s in items])
        to_retry = set()
        for sz in (128, 24):
            rendered = ink(f, ids, sz)
            for (i, _), raster in zip(items, rendered, strict=True):
                if i in to_retry:
                    continue
                src = baseline[sz][i]
                if structure(src, raster):
                    to_retry.add(i)
        for i, block in items:
            if i not in to_retry:
                selected[i] = block
                amounts[i] = strength
        trials = [i for i in trials if amounts[i] == 0]
    return selected, amounts


def project(root, part, epoch, limit, profiles, ots):
    out = root / "pan/refinement"
    if part == "test":
        decision = read(out / "font-selection.json")
        if epoch != decision["epoch"] or profiles != [decision["params"]] or limit:
            raise ValueError("freeze the validation choice before testing")
    records, old, ref = data(out / part)
    fields = predict(out, part, epoch)
    n = limit or len(records)
    records = records[:n]
    fields = fields[:n]
    old = old[:n]
    ref = ref[:n]
    app, ids, shapes, sha = sources(root, records)
    baseline = {s: ink(app, ids, s) for s in (24, 128)}
    # Targets appear only in this evaluation function. The displacement
    # function and the compiler cannot access either of these rasters.
    teacher = faces(verified(root / "libre", CANDIDATE)["serif"], "Mincho")[400]
    truth = {s: ink(teacher, [r["noto"] for r in records], s) for s in (24, 128)}
    if not np.array_equal(ref, truth[128]):
        raise ValueError("registered target accidentally used in evaluation")
    folder = out / part / f"protected-{epoch:03}-{n}"
    folder.mkdir(exist_ok=True)
    index = {}
    views = {"KAGE": baseline[128]}
    for params in profiles:
        scale, width, sigma = params
        key = "P" + "-".join(str(round(100 * z)) for z in params)
        selected = []
        strategies = Counter()
        for r, shape, f in zip(records, shapes, fields, strict=True):
            changed, method = displace(shape, f, scale, width, sigma)
            strategies[str(method)] += 1
            selected.append((r, changed))
        protected, amounts = protect(shapes, [s for q, s in selected], baseline)
        selected = list(zip(records, protected, strict=True))
        font = folder / (key + ".otf")
        face(font, selected, f"E{epoch}" + key)
        subprocess.run([ots, font, folder / (key + ".checked")], check=True)
        current = ft.Face(str(font))
        newids = [current.get_char_index(row["cp"]) for row in records]
        if newids != list(range(1, n + 1)):
            raise ValueError("changed compiled GIDs")
        metrics = []
        sizes = (24, 128)
        for size in sizes:
            candidate = ink(current, newids, size)
            measure, delta = compare(baseline[size], truth[size], candidate, size)
            if measure["structure"] != {"same": n}:
                raise ValueError(f"compiled raster drift at {size}")
            metrics.append(measure)
            if size == 128:
                views[key] = candidate
                order = np.argsort(delta)
                critical = [dict(records[i], gain=float(delta[i])) for i in order[:20]]
        score = sum(w * m["new"] for w, m in zip((0.33, 0.67), metrics, strict=True))
        index[key] = dict(
            params=params,
            epoch=epoch,
            n=n,
            methods=dict(strategies),
            source=sha,
            retained=dict(Counter(amounts)),
            grid=digest(out / part / f"warp-{epoch:03}.f32"),
            validation=part == "validation",
            score=score,
            font=digest(font),
            results=metrics,
            worst=critical,
        )
        print("vector", epoch, n, key, dict(strategies), metrics, flush=True)
    views["Noto"] = truth[128]
    gallery(folder / "proof.png", records, views)
    store(folder / "measured.json", index)
    return index


def decide(root, epochs, ots):
    out = root / "pan/refinement"
    results = []
    for epoch in epochs:
        directory = out / "validation" / f"protected-{epoch:03}-1024"
        entries = read(directory / "measured.json")
        for key, item in entries.items():
            if (
                item["epoch"] != epoch
                or item["n"] != 1024
                or not item["validation"]
                or item["font"] != digest(directory / (key + ".otf"))
            ):
                raise ValueError("invalid candidate measurement")
            results.append(item)

    def rank(q):
        # Favour reliable global choices. The parameter set stays fixed across characters.
        return q["score"] - 0.15 * q["results"][1]["loss_over_05"] / q["n"]

    selected = max(results, key=rank)
    lock = out / "font-selection.json"
    if lock.exists() and read(lock) != selected:
        raise ValueError("a selection was already tested")
    store(lock, selected)
    project(root, "test", selected["epoch"], 0, [selected["params"]], ots)


if __name__ == "__main__":
    cv2.setNumThreads(1)
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("epochs", nargs="+", type=int)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--ots", type=Path, default=Path("ots-sanitize"))
    p.add_argument("--test", action="store_true")
    p.add_argument("--params", nargs=3, type=float, action="append")
    args = p.parse_args()
    if args.test:
        if args.limit or args.params:
            p.error("no tuning in the test run")
        decide(args.root, args.epochs, args.ots)
    else:
        for epoch in args.epochs:
            project(
                args.root,
                "validation",
                epoch,
                args.limit,
                args.params or [[0.7, 0.0, 4.0], [1.0, 0.85, 3.0], [1.15, 1.3, 2.4]],
                args.ots,
            )
