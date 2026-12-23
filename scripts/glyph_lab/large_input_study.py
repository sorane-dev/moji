"""Hold-out audit at 24–512px with an explicit list of observable planes."""

import argparse
import gzip
import json
import tempfile
from pathlib import Path
from time import monotonic

import torch
from comparison import read
from contours import issue_counts
from cross_size import EXTRA, GRID, more_sizes
from grid_data import UNTOUCHED
from large_input import QUERY, SIDE
from large_input_data import policy
from large_input_fit import (
    BLOCK,
    MODES,
    SHARPEN,
    STEPS,
    TRACE,
    finish,
    initial,
    prepare,
)
from large_input_net import SEEDS, Reader, path_for
from metrics import save_json
from outline import compile_otf
from polish import BINARY
from precision import SIZE, model
from prepare import digest
from qa_data import load
from quality import compare
from scale_collect import LIMIT, SMALL
from scale_data import INTERMEDIATE, teach

GROUPS = (
    "cal_validation",
    "view_test",
    "view_gj",
    "gj",
    "ivs",
    "scale_gj",
    "cal_gj",
    "cal_test",
)
CONTROL = "raw512"


def config(root):
    return {
        "source": policy(root),
        "nets": {str(seed): digest(path_for(root, seed)) for seed in SEEDS},
        "solver": digest(BINARY),
        "renderer": digest(BINARY.with_name("glyph_lab_otf")),
        "winner": "fine1",
        "side": SIZE,
        "grid": GRID,
        "limit": LIMIT,
        "block": BLOCK,
        "profiles": {k: list(v) for k, v in MODES.items()},
        "trace": list(TRACE),
        "sharpen": SHARPEN,
        "steps": STEPS,
        "untrained": list(INTERMEDIATE),
        "untouched": list(UNTOUCHED),
    }


def frozen(root, create=False):
    f = root / "large-input/selection.json"
    cfg = config(root)
    if create and not f.exists():
        save_json(f, cfg)
    if read(f) != cfg:
        raise ValueError("changed 512px model")
    return digest(f)


def candidates(raw, observations, forecasts, params, workers):
    """One common seed and identical frozen sensor probabilities."""
    result = {k: {"side": SIZE, "paths": []} for k in (CONTROL, *MODES)}
    codes = {k: [] for k in result}
    costs = {k: [] for k in result}
    for j in range(0, len(raw), BLOCK):
        sl = slice(j, j + BLOCK)
        seed = initial(raw[sl], params, workers)
        result[CONTROL]["paths"].extend(seed["paths"])
        codes[CONTROL].extend([0] * len(raw[sl]))
        for key, measured in MODES.items():
            targets = {
                s: (observations if s in measured else forecasts)[s][sl] for s in QUERY
            }
            targets[SIDE] = raw[sl]
            revised, edits, risk = finish(seed, targets, measured)
            result[key]["paths"].extend(revised["paths"])
            codes[key].extend(edits.tolist())
            costs[key].extend(risk.tolist())
    return result, codes, costs


def verify(
    root,
    part,
    mode,
    teacher,
    ordering,
    selection,
    batch,
    codes,
    cost,
    primary,
    *,
    group="large-input",
    measured_sizes=None,
    render_domain=None,
):
    dest = root / group / part
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        font = Path(tmp) / "audit.otf"
        if render_domain:
            from single_precision import GRIDS, render

            output_grid = GRIDS[render_domain]
            masks, nbytes, outside = render(batch, render_domain, QUERY, font)
        else:
            output_grid = GRID
            masks, nbytes, outside = compile_otf(
                batch,
                QUERY,
                font_output=font,
                font_args=["--upem", str(GRID), "--no-simplify"],
            )
        report = issue_counts(compare(primary, masks, outside, teacher.ids))
        report.update(
            bytes=nbytes,
            correction=codes,
            ordering=ordering,
            grid=output_grid,
            selection=selection,
            acquired=list(measured_sizes or MODES.get(mode, (SIDE,))),
            proposal_cost=cost,
        )
        extra = more_sizes(teacher, font, teacher.ids, EXTRA)
        low = more_sizes(teacher, font, teacher.ids, SMALL)
        unseen = more_sizes(teacher, font, teacher.ids, INTERMEDIATE)
        reserved = more_sizes(teacher, font, teacher.ids, UNTOUCHED)
        native = set(extra["changed"][str(SIDE)])
        combined = native | {r["id"] for r in report["rows"] if not r["pass"]}
        measured = native | {
            r["id"]
            for r in report["rows"]
            if any(
                r[str(s)]["changed"] or r[str(s)]["overflow"]
                for s in report["acquired"]
                if s != SIDE
            )
        }
        if mode != CONTROL and any(
            k in measured and c < 100 for k, c in zip(teacher.ids, cost, strict=True)
        ):
            raise ValueError("acquired measurements disagree after reload")
        n = len(teacher.ids)
        report.update(
            heldout={
                "extra": extra,
                "low": low,
                "untrained": unseen,
                "untouched": reserved,
            },
            input_passed=n - len(measured),
            five=n - len(combined),
            input_failures=sorted(measured),
        )
        if part == "gj":
            for s, v in masks.items():
                v.tofile(dest / f"{mode}-{s}.raw")
        save_json(dest / f"{mode}.json", report)
        return {
            "n": n,
            "primary": report["passed"],
            "five": report["five"],
            "observed": report["input_passed"],
            "misses": [report["sizes"][str(s)]["changed"] for s in QUERY],
            "lost": [report["sizes"][str(s)]["lost"] for s in QUERY],
            "native": extra["sizes"]["512"]["iou"],
            "untrained": unseen["passed"],
            "untouched": reserved["passed"],
            "low": low["passed"],
            "extra": extra["passed"],
            "bytes": nbytes,
        }


def audit(root, part, workers):
    torch.set_num_threads(1)
    start = monotonic()
    token = frozen(root)
    rows, teacher, order = load(root, part)
    dest = root / "large-input" / part
    dest.mkdir(exist_ok=True)
    raw = teach(teacher, SIDE)
    sensor = Reader(root)
    forecasts = prepare(raw, sensor)
    print(part, "predicted", len(rows), round(monotonic() - start, 1), flush=True)
    # These additional images are only visible to the two controls with
    # measurements. A test of the single-image CLI replays the result alone.
    observations = {s: teacher.images(s) for s in QUERY}
    choices, codes, costs = candidates(
        raw, observations, forecasts, model(root), workers
    )
    for mode, batch in choices.items():
        with gzip.open(dest / f"{mode}.json.gz", "wt", compresslevel=1) as handle:
            json.dump(batch, handle)
    prediction = compare(observations, forecasts, {s: [] for s in QUERY}, teacher.ids)
    save_json(dest / "virtual.json", prediction)
    print(
        part,
        "virtual",
        prediction["passed"],
        "frozen",
        round(monotonic() - start, 1),
        flush=True,
    )
    reports = {}
    for mode, batch in choices.items():
        reports[mode] = verify(
            root,
            part,
            mode,
            teacher,
            order,
            token,
            batch,
            codes[mode],
            costs[mode],
            observations,
        )
        print(part, mode, reports[mode], round(monotonic() - start, 1), flush=True)
        save_json(
            dest / "summary.json",
            {"ordering": order, "selection": token, "results": reports},
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("part", choices=["freeze", *GROUPS])
    p.add_argument("--workers", type=int, default=2)
    a = p.parse_args()
    if a.part == "freeze":
        frozen(a.root, True)
    else:
        audit(a.root, a.part, a.workers)
