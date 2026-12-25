"""Build an independent learned MJ edition from the verified KAGE proof.

Only KAGE masks, anatomy (on/off-curve points) and the learned field
reach the deformation routine. Noto is a training and benchmark reference.
No evaluation-target lookups or IPAmj data participate in export.
"""

import argparse
from collections import Counter
from itertools import groupby
from pathlib import Path
from time import monotonic

import cv2
import freetype as ft
import numpy as np
from motion_geometry import ContourSet
from outline import set_origin
from pan_direct import GID
from pan_fix import validate
from pan_flow_eval import predict
from pan_flow_font import displace, ink, protect
from pan_font import prefix, records
from pan_guard import defects
from pan_open import KAGE, verified
from pan_package import check_policy
from pan_plan import digest, read, store
from pan_refine import RADICALS
from pan_shapes import WIDTH, chunk_read, chunk_write, unpack
from prepare import render

GROUP = "MJ"
STYLE = "Mincho"
EDIT = "flow"
PART = "export"
TOTAL = 65471


def verified_base(base):
    spec = base / "pan/plan-MJ.json"
    plan = read(spec)
    if check_policy(plan, digest(spec)) != KAGE:
        raise ValueError("not the KAGE edition")
    files = verified(base, KAGE)
    regular = base / "pan/Mincho/fonts" / (prefix(STYLE, GROUP) + ".otf")
    info = read(regular.with_suffix(".json"))
    if (
        info["sha"] != digest(regular)
        or info["plan"] != digest(spec)
        or info["edition"] != KAGE
        or list(info["edits"]) != ["direct"]
        or info["count"] != TOTAL
        or info["sample"]
    ):
        raise ValueError("unverified base")
    variants = read(regular.with_suffix(".variants.json"))
    if variants["font"] != info["sha"] or variants["collapsed"]:
        raise ValueError("invalid base variants")
    return regular, info, files, plan, variants


def prepare(root, radicals):
    base = root / "kage"
    directory = root / "pan/refinement" / PART
    directory.mkdir(exist_ok=True, parents=True)
    regular, info, files, plan, variants = verified_base(base)
    if digest(radicals) != RADICALS:
        raise ValueError("wrong radical data")
    allowed = {int(t.split()[0], 16) for t in radicals.read_text().splitlines() if t}
    protected = {u for pair in variants["same128"] for u in pair}
    protected.update(range(GID - 2, GID + 2))
    release = ft.Face(str(files["release"]), index=0)
    actual = ft.Face(str(regular))
    set_origin(release, 128)
    set_origin(actual, 128)
    output = directory / "src.raw"
    tmp = output.with_suffix(".tmp")
    selected = []
    skipped = Counter()
    with tmp.open("wb") as stream:
        for row in plan["rows"]:
            i = row["gid"]
            if not i or row["source"] == "space":
                skipped["blank_or_notdef"] += 1
            elif i in protected:
                skipped["variant"] += 1
            elif not any(q[0] in allowed for q in row["codes"]):
                skipped["not_ideograph"] += 1
            else:
                overflow = []
                src = render(release, i, 128, overflow)
                current = render(actual, i, 128, overflow)
                if overflow or min(src.max(), current.max()) < 192:
                    skipped["overflow"] += 1
                    continue
                selected.append(i)
                stream.write(src.tobytes())
    if len(selected) < 60000 or len(selected) + sum(skipped.values()) != TOTAL:
        raise ValueError("partial eligibility map")
    tmp.replace(output)
    store(
        directory / "pairs.json",
        dict(
            plan=info["plan"],
            regular=info["sha"],
            source=digest(files["release"]),
            radicals=RADICALS,
            ids=selected,
            exclude=skipped,
            src=digest(output),
        ),
    )
    print(len(selected), dict(skipped), flush=True)


def selection(root):
    model = root / "pan/refinement"
    record = read(model / "font-selection.json")
    epoch = record["epoch"]
    checkpoint = model / f"warp/epoch-{epoch:03}.bpk"
    validation = model / f"validation/protected-{epoch:03}-1024"
    choice = read(validation / "measured.json")
    matches = [k for k, v in choice.items() if v == record]
    if (
        len(matches) != 1
        or not record["validation"]
        or not record["n"] == 1024
        or digest(validation / (matches[0] + ".otf")) != record["font"]
        or any(s["structure"] != {"same": 1024} for s in record["results"])
    ):
        raise ValueError("improper model selection")
    return dict(
        epoch=epoch,
        checkpoint=digest(checkpoint),
        options=record["params"],
        selection=digest(model / "font-selection.json"),
    )


def estimates(root):
    config = selection(root)
    out = root / "pan/refinement"
    batch = read(out / PART / "pairs.json")
    if batch["src"] != digest(out / PART / "src.raw"):
        raise ValueError("stale KAGE tiles")
    fields = predict(out, PART, config["epoch"])
    if len(fields) != len(batch["ids"]):
        raise ValueError("lost predictions")
    print("estimated", len(fields), config, flush=True)


def initialize(root):
    base = root / "kage"
    trial = root / "flow"
    reg, info, files, plan, variants = verified_base(base)
    vf = reg.with_stem(reg.stem + "-VF")
    meta = read(vf.with_suffix(".json"))
    if meta["sha"] != digest(vf) or list(meta["edits"]) != ["direct", "fixed"]:
        raise ValueError("wait for repaired KAGE axis")
    for name in (
        "base",
        "pan/plan-MJ.json",
        "pan/pan_verify",
        "pan/shape-env",
        "pan/Mincho/MJ/regular",
        "pan/Mincho/MJ/axis",
        "pan/Mincho/MJ/direct",
    ):
        src = (base / name).resolve(strict=True)
        dest = trial / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            dest.symlink_to(src, target_is_directory=src.is_dir())
        if dest.resolve() != src:
            raise ValueError("not the expected trial directory")
    out = root / "pan/refinement" / PART
    batch = read(out / "pairs.json")
    if batch["regular"] != info["sha"] or batch["plan"] != meta["plan"]:
        raise ValueError("changed base")
    cfg = selection(root)
    predicted = out / f"warp-{cfg['epoch']:03}.f32"
    index = read(predicted.with_suffix(".json"))
    if (
        index["config"]["model"] != cfg["checkpoint"]
        or index["sha"] != digest(predicted)
        or index["config"]["image"] != batch["src"]
    ):
        raise ValueError("mismatched motion prediction")
    folder = trial / "pan/Mincho/MJ" / EDIT
    folder.mkdir(parents=True, exist_ok=True)
    cfg.update(
        style=STYLE,
        group=GROUP,
        source=info["sha"],
        axis=meta["sha"],
        plan=meta["plan"],
        input=digest(out / "pairs.json"),
        field=index["sha"],
        base_edits=meta["edits"],
        verifier=digest(base / "pan/pan_verify"),
        recipe=1,
    )
    store(folder / "input.json", cfg)
    print("ready", cfg["epoch"], cfg["options"], flush=True)


def paths(root):
    return root / "pan/refinement" / PART, root / "flow/pan/Mincho/MJ" / EDIT


def context(root):
    directory, dest = paths(root)
    base = root / "kage"
    cfg = read(dest / "input.json")
    pairs = directory / "pairs.json"
    field = directory / f"warp-{cfg['epoch']:03}.f32"
    if (
        digest(pairs) != cfg["input"]
        or digest(field) != cfg["field"]
        or cfg["verifier"] != digest(base / "pan/pan_verify")
        or digest(base / "pan/Mincho/fonts/BunsenMinchoStudy-MJ.otf") != cfg["source"]
        or any(
            digest(base / "pan/Mincho/MJ" / folder / "index.json") != sha
            for folder, sha in cfg["base_edits"].items()
        )
    ):
        raise ValueError("stale trial configuration")
    positions = {gid: i for i, gid in enumerate(read(pairs)["ids"])}
    if len(positions) * 3 * 32 * 32 * 4 != field.stat().st_size or GID in positions:
        raise ValueError("invalid field mapping")
    return dest, cfg, positions, field


def guarded(camera, ids, shapes, candidates):
    """Fall back only for the affected glyph if a tile extends beyond the em."""
    try:
        baseline = {s: ink(camera, ids, s) for s in (24, 128)}
        result, amounts = protect(shapes, candidates, baseline)
        return list(zip(result, amounts, strict=True))
    except ValueError as exc:
        if not str(exc).startswith("unexpected overflow"):
            raise
        if len(ids) == 1:
            return [(shapes[0], -1.0)]
        k = len(ids) // 2
        return guarded(camera, ids[:k], shapes[:k], candidates[:k]) + guarded(
            camera, ids[k:], shapes[k:], candidates[k:]
        )


def process(base, camera, rows, positions, pred, cfg):
    from pan_axis import check

    current = {
        row["gid"]: dict(row, moves=m) for row, m in rows if row["kind"] == "kage" and row["gid"] != GID
    }
    ids = [i for i in current if i in positions]
    # Carry the audited motion repairs even where the default was not changed.
    output = {
        row["gid"]: current[row["gid"]] for row, m in rows if "moves" in row and row["gid"] in current
    }
    changed = {}
    skipped = {}
    if not ids:
        return output, changed, skipped
    shapes = [current[i]["loops"] for i in ids]
    candidates = [
        displace(s, pred[positions[i]], *cfg["options"])[0] for i, s in zip(ids, shapes, strict=True)
    ]
    pending = []
    results = guarded(camera, ids, shapes, candidates)
    for gid, (shape, amount), old, proposed in zip(ids, results, shapes, candidates, strict=True):
        if amount <= 0 or shape == old:
            skipped[gid] = "overflow" if amount < 0 else "geometry" if proposed == old else "structure"
            continue
        motion = np.asarray(current[gid]["moves"], np.int64)
        item = ContourSet.read(unpack(shape))
        reason, validated = check(item, motion, (300, 500, 700), steps=32)
        if reason:
            skipped[gid] = "motion_" + reason
            continue
        moves, _ = validated
        pending.append((dict(current[gid], loops=shape, moves=moves.tolist(), flow=amount), moves))
    if pending:
        for (row, _), result in zip(pending, validate(base, pending), strict=True):
            gid = row["gid"]
            errors = list(defects(result))
            if errors:
                skipped[gid] = "variable_" + errors[0]
            else:
                output[gid] = row
                changed[gid] = row["flow"]
    if set(changed) & set(skipped) or set(ids) != set(changed) | set(skipped):
        raise ValueError("missing glyph decision")
    return output, changed, skipped


def cached(dest, start, cfg):
    data = dest / f"{start:05}.json.gz"
    path = dest / f"{start:05}.json"
    if not path.is_file():
        return None
    report = read(path)
    if report["config"] != cfg or report["start"] != start or digest(data) != report["sha"]:
        raise ValueError("different pipeline or corrupt block " + data.name)
    return report


def run(root, lane, lanes, begin, end):
    if not (0 <= lane < lanes and 0 <= begin < end <= TOTAL):
        raise ValueError("invalid lane or range")
    dest, cfg, positions, field = context(root)
    base = root / "kage"
    camera = ft.Face(str(base / "pan/Mincho/fonts/BunsenMinchoStudy-MJ.otf"))
    pred = np.memmap(field, dtype="<f4", mode="r", shape=(len(positions), 3, 32, 32))
    selected = {
        pos
        for pos in range(lane * WIDTH, TOTAL, lanes * WIDTH)
        if begin <= pos < end and not cached(dest, pos, cfg)
    }
    clock = monotonic()
    stream = records(base, STYLE, GROUP, TOTAL, True, cfg["base_edits"], slices=selected)
    for start, items in groupby(stream, lambda pair: pair[0]["gid"] // WIDTH * WIDTH):
        selected.remove(start)
        rows = list(items)
        if len(rows) != min(WIDTH, TOTAL - start):
            raise ValueError("incomplete input")
        updates, changed, skipped = process(base, camera, rows, positions, pred, cfg)
        data = dest / f"{start:05}.json.gz"
        chunk_write(data, cfg, [updates[i] for i in sorted(updates)])
        store(
            dest / f"{start:05}.json",
            dict(config=cfg, sha=digest(data), start=start, changed=changed, skipped=skipped),
        )
        print(
            start, len(changed), dict(Counter(skipped.values())), round(monotonic() - clock, 1), flush=True
        )
    if selected:
        raise ValueError("missing input blocks")


def merge(root):
    dest, cfg, positions, _ = context(root)
    fixed = root / "kage/pan/Mincho/MJ/fixed"
    repairs = {
        row["gid"]
        for name in read(fixed / "index.json")["files"]
        for row in chunk_read(fixed / name)["rows"]
    }
    files = {}
    changed = {}
    skipped = {}
    for start in range(0, TOTAL, WIDTH):
        rec = cached(dest, start, cfg)
        if not rec:
            raise ValueError(f"unfinished block {start}")
        data = dest / f"{start:05}.json.gz"
        doc = chunk_read(data)
        ids = {int(k) for k in rec["changed"]}
        expected = ids | {gid for gid in repairs if start <= gid < start + WIDTH}
        if (
            doc["config"] != cfg
            or [row["gid"] for row in doc["rows"]] != sorted(expected)
            or any(row.get("flow") != rec["changed"].get(str(row["gid"])) for row in doc["rows"])
            or not all(start <= i < start + WIDTH for i in ids)
        ):
            raise ValueError("unverified output or missing axis repair")
        if expected:
            files[data.name] = rec["sha"]
        changed.update(rec["changed"])
        skipped.update(rec["skipped"])
    if set(changed) & set(skipped) or sorted(map(int, set(changed) | set(skipped))) != sorted(positions):
        raise ValueError("incomplete or overlapping trial sets")
    summary = dict(
        eligible=len(positions),
        changed=len(changed),
        strength=Counter(changed.values()),
        skipped=Counter(skipped.values()),
        inherited=len(repairs),
    )
    store(
        dest / "index.json",
        dict(config=cfg, files=files, changed=changed, skipped=skipped, summary=summary),
    )
    print(summary, flush=True)


if __name__ == "__main__":
    cv2.setNumThreads(1)
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("action", choices=["prepare", "estimate", "initialize", "run", "merge"])
    p.add_argument("--radicals", type=Path)
    p.add_argument("--lane", type=int, default=0)
    p.add_argument("--lanes", type=int, default=1)
    p.add_argument("--start", type=int, default=0)
    p.add_argument("--stop", type=int, default=TOTAL)
    args = p.parse_args()
    if args.action == "prepare":
        if not args.radicals:
            p.error("prepare requires --radicals")
        prepare(args.root, args.radicals)
    elif args.action == "estimate":
        estimates(args.root)
    elif args.action == "initialize":
        initialize(args.root)
    elif args.action == "run":
        run(args.root, args.lane, args.lanes, args.start, args.stop)
    else:
        merge(args.root)
