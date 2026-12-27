"""Place only verified IPAex components into an otherwise unchanged variable proof."""

from __future__ import annotations

import argparse
import itertools
import json
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from fontTools.ttLib import TTFont

if __package__:
    from . import gothic_parts as parts
    from . import gothic_splice as splice
    from .gothic_challenger import contacts_match
    from .gothic_crisp import safe_outline, screen
    from .gothic_data import ROOT, digest
    from .gothic_optical import candidate_faces, fonts, publish_edits, targets
    from .gothic_part_bench import (
        distance,
        divide,
        eligible,
        raw_mask,
        register,
        support,
    )
    from .gothic_priors import style
    from .gothic_quality import (
        compare_components,
        components,
        distant_ink,
        fit_error,
        ink,
        render,
        soft_iou,
        structure_error,
    )
    from .gothic_regular import validate
    from .gothic_screen import WEIGHTS, Enclosures, screen_ids
    from .gothic_sources import Sources
else:
    import gothic_parts as parts
    import gothic_splice as splice
    from gothic_challenger import contacts_match
    from gothic_crisp import safe_outline, screen
    from gothic_data import ROOT, digest
    from gothic_optical import candidate_faces, fonts, publish_edits, targets
    from gothic_part_bench import (
        distance,
        divide,
        eligible,
        raw_mask,
        register,
        support,
    )
    from gothic_priors import style
    from gothic_quality import (
        compare_components,
        components,
        distant_ink,
        fit_error,
        ink,
        render,
        soft_iou,
        structure_error,
    )
    from gothic_regular import validate
    from gothic_screen import WEIGHTS, Enclosures, screen_ids
    from gothic_sources import Sources

MARGINS = (8.0, 11.0, 6.0, 14.0, 4.0)
PLACEMENT = "verified-component"


def raw_guides(args, ids):
    """Read the same unpadded guides that the regular build verifies."""
    want = set(ids)
    found = {}
    source = digest(Sources(args.proto).mj)
    previous = None
    for file in sorted((args.regular / "predictions").glob("general-plain-*.npz")):
        with np.load(file, allow_pickle=False) as z:
            rows = z["gids"]
            positions = [(j, int(i)) for j, i in enumerate(rows) if i in want]
            if not positions:
                continue
            key = json.loads(z["key"].item())
            if (
                key["font"] != source
                or key["padded"]
                or key["domain"] != "general"
                or (previous and key != previous)
            ):
                raise ValueError("Incompatible primary predictions")
            previous = key
            raw = z["pred"]
            if raw.dtype != np.uint8 or raw.shape != (len(rows), 256, 256):
                raise ValueError("Bad raw masks")
            for j, i in positions:
                if i in found:
                    raise ValueError("Duplicate prediction")
                found[i] = raw_mask(raw[j])
    if set(found) != want:
        raise ValueError("Incomplete prediction set")
    return found


def check_body(core, region, target, base, body, keep):
    """Anchor the body to both the original and its own saved fit."""
    error = validate(core, body[400]) or fit_error(target * keep, body[400])
    if error:
        return error
    masked = {w: base[w] * keep for w in WEIGHTS}
    if not contacts_match(core, masked, body):
        return "contact"
    outside = distance(region) > 24
    for w in WEIGHTS:
        d = cv2.absdiff(base[w], body[w])[outside]
        if int(d.sum()) > (0 if w == 400 else 255):
            return "outside"
        if soft_iou(masked[w], body[w]) < 0.98:
            return "overlap"
    return None


def check_full(src, core, teacher, old, body, insert, trial, variant):
    reg = trial[400]
    # The independent Mincho whole-glyph checks still apply. A documented
    # stroke redesign is verified against the paired template, while the
    # six-pixel displacement check stays in force on the retained body.
    error = structure_error(src, reg)
    if error:
        return error
    if compare_components(components(src, True), components(reg, True), True).merged:
        return "merged"
    error = validate(cv2.max(core, insert[400]), reg) or fit_error(
        cv2.max(teacher, insert[400]), reg
    )
    if error:
        return error
    for w in WEIGHTS:
        a, b, c = body[w], insert[w], trial[w]
        if not np.array_equal(cv2.max(a, b), c):
            return "overlap"
        for holes in (False, True):
            if len(components(c, holes)[1]) != len(components(a, holes)[1]) + len(
                components(b, holes)[1]
            ):
                return "joined"
        if not 0.83 <= ink(c) / ink(old[w]) <= 1.1 or soft_iou(c, old[w]) < (
            0.74 if variant else 0.80
        ):
            return "weight"
    return None


def score(a, b):
    # One credit corresponds to a 3 point gain in axial length, one
    # corner per 1000px, or 0.05px less variation in parallel strokes.
    gain = b - a
    if (
        gain[0] < -0.025
        or gain[1] < -0.8
        or gain[2] < -1.3
        or gain[3] > 0.022
        or gain[5] > 0.006
    ):
        return None
    return float(gain[0] / 0.03 + 0.5 * gain[1] + 0.4 * gain[2] - gain[3] / 0.05)


@lru_cache(maxsize=2)
def get_fonts(proto, path):
    original, old, fs = fonts(proto, path)
    return original, old, fs, TTFont(Sources(proto).mj, lazy=True)


def component_inputs(mj, gid, match, source):
    g = mj["glyf"][mj.getGlyphName(gid)]
    ids = match["remove"]
    if parts.sides(g).get(match["side"]) != ids:
        raise ValueError("Different source component")
    region, core = parts.renders([parts.part(g, ids), parts.part(g, ids, other=True)])
    if (
        not np.array_equal(cv2.max(core, region), source)
        or not ink(core)
        or not ink(region)
    ):
        return None
    return region, core


def donor_offset(donor, match, region, core, target, raw):
    """Measure an optional translation without consulting the evaluation teacher."""
    if match["side"] not in ("L", "R") or eligible(match) != "shared":
        return None
    component = splice.selection(donor, match["sans"])
    (insert,) = parts.renders([component.glyph])
    return register(raw, target, divide(region, core), insert, match)


def placed_component(donor, match, offset):
    """Translation affects the base coordinates only. Leave the donor intact."""
    component = splice.selection(donor, match["sans"])
    if offset is not None:
        if match["side"] not in ("L", "R") or eligible(match) != "shared":
            raise ValueError("Expected a shared side component")
        dx, dy = offset
        if type(dx) is not int or type(dy) is not int:
            raise ValueError("Expected an integer component translation")
        if max(abs(dx), abs(dy)) > 5 or not (dx or dy):
            raise ValueError("Invalid component translation")
        # Positive y is down on the guide but up in TrueType coordinates.
        component.glyph.coordinates.translate((dx * 8, -dy * 8))
        component.glyph.recalcBounds(None)
        component.metrics = (component.metrics[0], component.glyph.xMin)
    return component


def prepare(original, donor, match, region, core, target, margin, offset=None):
    keep = divide(region, core)
    component = placed_component(donor, match, offset)
    result = splice.trim(original, target * keep, region, margin)
    if result is None:
        return None
    body, seam = result
    new = splice.combine(component, body)
    if not safe_outline(original.glyph, new.glyph):
        return None
    return new, body, component, seam, keep


def inspect(
    options,
    fs,
    old,
    gid,
    ref,
    src,
    region,
    core,
    target,
    raw,
    variant,
    cache,
    before,
    actual=None,
    offset=None,
):
    new, body, component, seam, keep = options
    small = candidate_faces(old, [(None, new), (None, body), (None, component)])
    base = before
    observed = {w: render(small[w], 1) for w in WEIGHTS}
    if actual is not None:
        for w in WEIGHTS:
            if not np.array_equal(render(actual[w], gid), observed[w]):
                raise ValueError(f"Saved rendering changed at {gid} wght={w}")
    other = {w: render(small[w], 2) for w in WEIGHTS}
    error = check_body(core, region, target, base, other, keep)
    if error:
        return None, "body_" + error
    inserted = {w: render(small[w], 3) for w in WEIGHTS}
    confidence = support(raw, target, keep, inserted[400])
    if offset is not None and (variant or confidence["raw_iou"] < 0.90):
        return None, "shifted"
    if not variant and not confidence["supported"]:
        return None, "unsupported"
    error = check_full(
        src, core, target * keep, base, other, inserted, observed, variant
    )
    if error:
        return None, "full_" + error
    a, b = style(base[400]), style(observed[400])
    gain = score(a, b)
    if gain is None or gain < 0.25:
        return None, "style"
    total, bad = screen(ref, fs, gid, actual or small, gid if actual else 1, cache)
    if bad.any() or (total > 0).any():
        return None, "screen"
    return {
        "score": gain,
        "offset": list(offset) if offset is not None else None,
        **confidence,
        "seam": seam,
        "before": a.tolist(),
        "after": b.tolist(),
        "screen_delta": total.tolist(),
        "full_distance_area": distant_ink(src, observed[400]),
        "mass": [ink(observed[w]) / ink(base[w]) for w in WEIGHTS],
        "body_iou": [soft_iou(other[w], base[w] * keep) for w in WEIGHTS],
        "iou": [soft_iou(observed[w], base[w]) for w in WEIGHTS],
    }, None


def assess(job):
    proto, font, gid, choices, target, raw, align = job
    original, old, fs, mj = get_fonts(proto, font)
    padded = render(original, gid, pad=64)
    src = padded[64:-64, 64:-64]
    ref = Enclosures(padded, 290)
    before = {w: render(fs[w], gid) for w in WEIGHTS}
    if validate(src, before[400]) or fit_error(target, before[400]):
        raise ValueError(f"Unverified original proof at {gid}")
    e = splice.entry(old, gid)
    cache = {}
    hist = Counter()
    # Try every original placement first, including same-base variants.
    for aligned, row in itertools.product(
        (False, True) if align else (False,), choices
    ):
        pieces = component_inputs(mj, gid, row, src)
        if pieces is None:
            hist["source"] += 1
            continue
        region, core = pieces
        donor = splice.entry(old, row["donor"])
        offset = None
        if aligned:
            offset = donor_offset(donor, row, region, core, target, raw)
            if offset is None:
                continue
            hist["supported_offset"] += 1
        prior = set()
        for margin in MARGINS:
            options = prepare(e, donor, row, region, core, target, margin, offset)
            if options is None:
                hist["cut"] += 1
                continue
            new = options[0]
            key = new.glyph.compile(None)
            if key in prior:
                continue
            prior.add(key)
            info, reason = inspect(
                options,
                fs,
                old,
                gid,
                ref,
                src,
                region,
                core,
                target,
                raw,
                eligible(row) == "variant",
                cache,
                before,
                offset=offset,
            )
            if not reason:
                info.update(match=row, margin=margin)
                return gid, new, info, hist
            hist[reason] += 1
    return gid, None, None, hist


def version(args):
    return {
        **parts.signature(args),
        "matches": digest(args.catalog),
        "alignment": args.align_donor,
        "assembly": digest(Path(__file__)),
        "splice": digest(Path(splice.__file__)),
        "criteria": digest(Path(__file__).with_name("gothic_part_bench.py")),
    }


def candidates(args):
    data = json.loads(args.catalog.read_text())
    if data["version"] != parts.signature(args):
        raise ValueError("Different input proof or library")
    by_id = defaultdict(list)
    for match in data["matches"]:
        if eligible(match):
            by_id[match["gid"]].append(match)
    allowed = set(screen_ids(Sources(args.proto).plan()))
    if not set(by_id) <= allowed:
        raise ValueError("Unexpected component GID")
    ids = sorted(by_id)
    if args.gids:
        if len(set(args.gids)) != len(args.gids) or not set(args.gids) <= set(ids):
            raise ValueError("Choose distinct matched GIDs")
        ids = sorted(args.gids)
    if args.limit:
        ids = ids[: args.limit]
    for i in ids:
        by_id[i].sort(
            key=lambda v: (eligible(v) == "variant", v["iou"], v["agreement"]),
            reverse=True,
        )
    return ids, by_id


def build(args):
    key = version(args)
    ids, by_id = candidates(args)
    args.out.mkdir(parents=True, exist_ok=True)
    if any(args.out.iterdir()) or not ids:
        raise ValueError("Use a fresh output and a nonempty selection")
    print("matched", len(ids), flush=True)
    masks = targets(args.regular, ids)
    guides = raw_guides(args, ids)
    edits = {}
    records = {}
    reasons = Counter()
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        jobs = (
            (
                args.proto,
                args.font,
                i,
                by_id[i],
                masks.pop(i),
                guides.pop(i),
                args.align_donor,
            )
            for i in ids
        )
        count = 0
        for block in itertools.batched(jobs, args.workers * 32):
            for gid, e, report, hist in pool.map(assess, block, chunksize=4):
                if gid != ids[count]:
                    raise ValueError("Unexpected GID")
                count += 1
                if e:
                    edits[gid] = e
                    records[gid] = report
                reasons.update(hist)
            print(count, len(edits), flush=True)
    if key != version(args):
        raise ValueError("Changed inlay inputs")
    publish_edits(
        args,
        key["font"],
        edits,
        {
            "version": key,
            "matched": count,
            "records": records,
            "retries": dict(reasons),
        },
        placement=PLACEMENT,
    )


def common(p):
    p.add_argument("font", type=Path)
    p.add_argument("--proto", type=Path, default=ROOT)
    p.add_argument("--data", type=Path, required=True)
    p.add_argument("--regular", type=Path, required=True)
    p.add_argument("--catalog", type=Path, required=True)
    p.add_argument(
        "--align-donor",
        action="store_true",
        help="Retry an unsupported left or right donor after translation",
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    common(p)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--binary", type=Path)
    sel = p.add_mutually_exclusive_group()
    sel.add_argument("--gids", type=int, nargs="+")
    sel.add_argument("--limit", type=int)
    args = p.parse_args()
    if args.workers < 1 or (args.limit is not None and args.limit <= 0):
        p.error("Expected positive workers and limit")
    cv2.setNumThreads(1)
    build(args)


if __name__ == "__main__":
    main()
