"""Release gates for the decoded three-member OTC and the 401-weight scan.

A pixel overlap is measured on gray coverage, at the actual glyph origin.
It is not a perceptual score. A change in white-component count alone is
not a geometric crossing. Report these measurements separately.
"""

import argparse
from pathlib import Path

import freetype as ft
import numpy as np
from arc_alias import verify_aliases
from arc_build import COUNTS, GROUPS, LIMIT, PEAK, SOURCE, UPM, VERSION
from compact_choose import WEIGHTS, measurements
from compact_report import axes, parameters
from fit_roster import require
from pan_plan import digest, read, store

SIZES = (16, 24, 32, 48, 128)
VISIBLE = (65467, 9420, 51001)
STEPS = 401
MARGIN = 1 / 32


def raster_row(z, ids):
    require(len(z) == len(ids) > 0 and not np.any(z["blank"] & 3), "missing ink")
    iou = z["iou"][:, 0].astype(float) / 65534
    require(np.all((iou > 0) & (iou <= 1)), "missing raster measurement")
    worst = np.argmin(iou)
    delta = z["holes"][:, 0].astype(int) - z["holes"][:, 1]
    ink = z["ink"][:, 0].astype(float) / z["ink"][:, 1]
    return dict(
        n=len(ids),
        mean=float(iou.mean()),
        p01=float(np.percentile(iou, 1)),
        median=float(np.median(iou)),
        minimum=float(iou[worst]),
        worst_gid=int(ids[worst]),
        same=int((z["same"] & 1).sum()),
        ink_ratio_mean=float(ink.mean()),
        ink_ratio_p01=float(np.percentile(ink, 1)),
        ink_ratio_p99=float(np.percentile(ink, 99)),
        fewer_counters=int((delta < 0).sum()),
        more_counters=int((delta > 0).sum()),
        counter_delta_ge_2=int((abs(delta) >= 2).sum()),
    )


def bitmaps(path, visible, totals):
    a = measurements(path)
    require(a.shape == (len(WEIGHTS), len(visible)), "incomplete raster comparison")
    require(np.all((a["blank"] & 1) == ((a["blank"] >> 1) & 1)), "new blank or changed space")
    ids = np.flatnonzero(visible)
    z = a[:, ids]
    ink = z["ink"][:, :, 0].astype(float)
    falls = np.diff(ink, axis=0) < -0.02 * ink[:-1]
    rows = {w: raster_row(t, ids) for w, t in zip(WEIGHTS, z, strict=True)}
    totals.append(z)
    return dict(by_weight=rows, ink_drop_over_2pct=int(falls.any(0).sum()), new_blanks=0)


def metadata(folder, style, old):
    file = folder / "fonts" / f"Bunsen{style}-PanCJK-Compact-VF.otc"
    info = read(file.with_suffix(".json"))
    sha = digest(file)
    require(sha == info["sha256"] and file.stat().st_size == info["bytes"] <= LIMIT, "font digest or size")
    require(
        info["style"] == style and info["version"] == VERSION and digest(old) == SOURCE[style],
        "wrong build",
    )
    layout = read(folder / "qa/layout.json")
    require(
        layout["sha256"] == sha
        and layout["source"] == SOURCE[style]
        and layout["weights"] == list(WEIGHTS)
        and len(layout["faces"]) == 3,
        "layout does not match this build",
    )
    return file, dict(
        version=VERSION,
        style=style,
        file=file.name,
        sha256=sha,
        bytes=file.stat().st_size,
        source_sha256=SOURCE[style],
        source_bytes=old.stat().st_size,
        saved=old.stat().st_size - file.stat().st_size,
        upm=UPM,
        peak=PEAK[style],
        faces={},
        freetype=".".join(map(str, ft.version())),
        harfbuzz=layout["harfbuzz"],
        weights=WEIGHTS,
        px=SIZES,
        geometry_weights=STEPS,
        margin_funits=MARGIN,
    )


def scan_face(folder, g, index, visible):
    qa = folder / "qa"
    axis = qa / (g + "-axis.tsv")
    evidence = read(qa / (g + "-checks.json"))
    require(
        evidence["step"] == evidence["geometry_step"] == 1 and evidence["samples"] == len(visible) * STEPS,
        "not a full axis scan",
    )
    for name in [
        g + "-sweep.tsv",
        g + "-screen.bin",
        axis.name,
        axis.name + ".pairs",
        *(f"{g}-{px}.bin" for px in SIZES),
    ]:
        require(evidence["files"][name] == digest(qa / name), "measurement changed: " + name)
    require((qa / (axis.name + ".pairs")).stat().st_size == 0, "unresolved contact")
    result = axes(axis, visible)
    require(
        result["default_contacts"] == 0 and result["visible"] == VISIBLE[index],
        "population or default contact",
    )
    sweep = np.loadtxt(qa / (g + "-sweep.tsv"), skiprows=1, dtype=int, usecols=(0, 1), ndmin=2)
    require(
        evidence["margin"] == MARGIN
        and np.array_equal(sweep[:, 0], np.arange(COUNTS[index]))
        and not np.any(sweep[:, 1]),
        "uncertain continuous interval",
    )
    result.update(samples=evidence["samples"], uncertain_intervals=0)
    return result


def review(folder, style, old):
    file, result = metadata(folder, style, old)
    qa = folder / "qa"
    aliases = read(file.with_suffix(".json"))["aliases"]
    result["alias_samples"] = verify_aliases(file)
    aggregate = {px: [] for px in SIZES}
    for idx, g in enumerate(GROUPS):
        meta = read(qa / (g + "-checks.json"))
        require(
            meta["sha256"] == result["sha256"]
            and meta["source"] == SOURCE[style]
            and meta["face"] == idx
            and meta["weights"] == list(WEIGHTS),
            "stale checks",
        )
        stage = folder / "masters" / g
        for k in ("source.bgv", "mid.keep"):
            require(digest(stage / k) == meta["masters"][k], "different masters")
        mask = np.fromfile(stage / "mid.keep", dtype="u1")
        require(mask.size == COUNTS[idx] and mask.max() <= 1, "bad midpoint decisions")
        before = parameters(old, idx)
        after = parameters(file, idx, aliases=aliases[g]["pairs"])
        after["aliases"] = len(aliases[g]["pairs"])
        after["alias_bytes_saved"] = aliases[g]["saved"]
        require(
            before["glyphs"] == after["glyphs"] == COUNTS[idx] and before["contours"] == after["contours"],
            "lost contour or glyph",
        )
        require(
            after["instruction_bytes"] == 0 and after["units"] == UPM, "unexpected instructions or grid"
        )
        require(before["sequences"] == after["sequences"] and before["ivs"] == after["ivs"], "coverage")
        active = measurements(qa / f"{g}-128.bin")[1]["ink"][:, 1] > 0
        active[0] = False
        checks = scan_face(folder, g, idx, active)
        checks["midpoints"] = int(mask.sum())
        pixels = {px: bitmaps(qa / f"{g}-{px}.bin", active, aggregate[px]) for px in SIZES}
        result["faces"][g] = dict(before=before, after=after, geometry=checks, pixels=pixels)
        print(
            style,
            g,
            checks["visible"],
            "mean points",
            round(after["mean_points"], 3),
            "mid",
            checks["midpoints"],
        )
    result["overall"] = {}
    for px, samples in aggregate.items():
        z = np.concatenate(samples, axis=1)
        values = z["iou"][:, :, 0].astype(float) / 65534
        require(values.shape == (len(WEIGHTS), sum(VISIBLE)), "missing face")
        result["overall"][px] = dict(
            mean=float(values.mean()),
            by_weight=dict(zip(WEIGHTS, values.mean(axis=1).tolist(), strict=True)),
            minimum=float(values.min()),
            p01=float(np.percentile(values, 1)),
            samples=values.size,
        )
        print(style, px, "mean %.7f min %.7f" % (values.mean(), values.min()))
        if px == 128:
            require(
                values.min() > 0.975 and values.mean() > (0.994 if style == "Mincho" else 0.9965),
                "128px accuracy",
            )
    result["geometry_samples"] = sum(COUNTS) * STEPS
    result["raster_samples"] = sum(VISIBLE) * len(WEIGHTS) * len(SIZES)
    store(qa / "quality.json", result)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("style", choices=SOURCE)
    p.add_argument("old", type=Path)
    review(**vars(p.parse_args()))
