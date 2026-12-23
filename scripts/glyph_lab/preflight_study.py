"""Build a fine-grid proof with targeted corrections for raster overflow."""

import argparse
from pathlib import Path

import freetype as ft
import numpy as np
from adaptive_study import acquire
from canvas_fit import SIZES as BROWSER
from canvas_fit import grade, images, measure
from canvas_study import UNSEEN
from comparison import read
from continuum_data import EXTERNAL, cohort
from cross_size import more_sizes
from dense_fit import BINARY
from dense_study import DENSE
from editions import FOLDERS, PRINT, WEB
from highres import ACGJM, IPAMJ
from metrics import save_json
from native_study import analyze
from preflight import CHECK, HEIGHT, LENGTH, LIMIT, fix
from prepare import digest
from quality import compare
from scale_collect import PANELS
from screen_study import read_path


def plan(root, label, *, create=False, full=False):
    key = PRINT[label]
    base = root / FOLDERS[key] / "selection.json"
    path = root / label / "selection.json"
    if path.exists() and not create:
        full = read(path)["full"]
    expected = {
        "parent": digest(base),
        "winner": label,
        "source": key,
        "full": full,
        "grid": DENSE,
        "tool": digest(BINARY),
        "library": list(ft.version()),
        "screen": list(CHECK),
        "limit": LIMIT,
        "span": LENGTH,
        "height": HEIGHT,
        "inputs": list(PANELS),
        "canvas_inputs": list(BROWSER) if label in WEB else [],
    }
    if create and not path.exists():
        path.parent.mkdir(exist_ok=True)
        save_json(path, expected)
    if read(path) != expected:
        raise ValueError("inconsistent large display profile")
    return expected, digest(path)


def apply(root, label, batch, obs, web=None, *, directory=None):
    params, _ = plan(root, label)
    if bool(web) != (label in WEB):
        raise ValueError("wrong image source")
    identity = None
    dest = None
    if directory:
        from hashlib import sha256

        from canvas_fit import raw_font

        dest = directory / "screen"
        identity = sha256(raw_font(batch)).hexdigest()
    return fix(batch, obs, web=web, full=params["full"], dest=dest, identity=identity)


def run(root, label, part, full):
    row, teacher, order = cohort(root, part)
    target = root / label / part
    params, token = plan(root, label, create=True, full=full)
    key = PRINT[label]
    base = root / FOLDERS[key] / part
    batch = read_path(base, key, order, params["parent"])
    trace = read(base / f"{key}-moves.json")
    ref = acquire(teacher, {s: np.arange(len(row)) for s in PANELS})
    web = None
    if label in WEB:
        web, over = images(teacher, part)
        if any(over.values()):
            raise ValueError("cropped browser evidence")
    result, events = apply(root, label, batch, ref, web, directory=target)
    record = {
        "correction": [
            24000 if i in events else c for i, c in enumerate(trace["correction"])
        ],
        "edits": events,
        "initial": trace["paths"],
    }
    font = target / f"{label}.otf"
    report = analyze(
        target,
        label,
        ACGJM if part.endswith("gj") else IPAMJ,
        row,
        teacher,
        order,
        ref,
        result,
        record,
        token,
        grid=DENSE,
    )
    earlier = read(base / f"{key}-summary.json")
    if report["display_failures"] or not set(report["acquisition_misses"]) <= set(
        earlier["acquisition_misses"]
    ):
        raise ValueError("structural regression")
    extra = more_sizes(teacher, font, teacher.ids, EXTERNAL)
    save_json(target / f"{label}-external.json", extra)
    print(label, "repairs", len(events), "external", extra["passed"], flush=True)
    if web is not None:
        for levels, name in ((BROWSER, "browser"), (UNSEEN, "browser-other")):
            view = web if levels == BROWSER else images(teacher, part, levels)[0]
            actual, clip = measure(result, levels)
            audit = compare(view, actual, clip, teacher.ids)
            save_json(target / f"{name}.json", audit)
            if levels == BROWSER and np.any(
                grade(view, actual, clip)[0] > grade(view, *measure(batch))[0]
            ):
                raise ValueError("browser regression in print")
            print(label, name, audit["passed"], flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("label", choices=PRINT)
    p.add_argument("part", choices=("cal_test", "view_gj", "gj"))
    p.add_argument("--full", action="store_true")
    a = p.parse_args()
    run(a.root, a.label, a.part, a.full)
