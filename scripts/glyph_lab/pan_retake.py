"""Reacquire difficult glyphs at other grid resolutions, no reference outlines.

Select from compiled fonts. Check the locked 128/24 px objectives, then report
free-running sizes separately. Only process outliers, never the locked GJ set.
"""

import argparse
import subprocess
from pathlib import Path
from time import monotonic

import freetype as ft
import numpy as np
from pan_fit import EVALUATOR
from pan_plan import digest, read, sources, store
from pan_trace import compile_faces, photo

TRIALS = {
    "native2k": (2048, True, 0.6, 0.15, 128),
    "native4k": (4096, True, 0.6, 0.15, 128),
    "extra3k": (3072, False, 0.65, 0.16, 128),
    "extra4k": (4096, False, 0.68, 0.2, 128),
    "soft2k": (2048, False, 0.65, 0.2, 108),
    "fine2k": (2048, False, 0.65, 0.2, 148),
    "half3k": (1536, False, 0.75, 0.18, 128),
    "smooth2k": (2048, True, 0.9, 0.38, 128),
}


def gap(f, n):
    return abs(f[f"counters_gen_{n}"] - f[f"counters_ref_{n}"])


def audit_rows(directory, group):
    path = directory / "audit-initial" / group
    meta = read(path / "review.json")
    for k in ("fit.json", "pairs.json"):
        if meta["sha256"][k] != digest(path / k):
            raise ValueError("changed audit")
    pairs = read(path / "pairs.json")
    table = read(path / "fit.json")["rows"]
    return {
        pair["generated"]: dict(pair=pair, fit=entry["fit"])
        for pair, entry in zip(pairs, table, strict=True)
    }


def focus(rows, probe):
    cases = []
    for k, r in rows.items():
        f = r["fit"]
        if f["iou"] < 0.95 or gap(f, 24) or gap(f, 128):
            cases.append(k)
    if probe:
        extra = [k for k in cases if rows[k]["fit"]["iou"] >= 0.95]
        rng = np.random.default_rng(95231)
        cases = sorted(
            {k for k in cases if k not in extra}
            | set(rng.choice(extra, min(probe, len(extra)), replace=False).tolist())
        )
    return cases


def trial(teacher, folder, items, config):
    t = monotonic()
    folder.mkdir(exist_ok=True, parents=True)
    ref = ft.Face(str(teacher))
    size, native, alpha, opt, cut = config
    entries = []
    paths = []
    rerun = []
    for pair in items:
        try:
            path = photo(ref, pair["gid"], size, native=native, alpha=alpha, tolerance=opt, cut=cut)
        except ft.FT_Exception as e:
            if e.errcode != 98:
                raise
            rerun.append(pair["id"])
            continue
        paths.append(path)
        entries.append(pair)
        if len(paths) % 512 == 0:
            print(folder.name, "images", len(paths), round(monotonic() - t, 1), flush=True)
    face, gids = compile_faces(paths, size)
    # Reuse the exact output of the contour compiler, including its origins.
    out = folder / "batch.otf"
    out.write_bytes(face._filebodys[0])
    store(folder / "pairs.json", [dict(x, generated=i) for x, i in zip(entries, gids, strict=True)])
    store(
        folder / "map.json",
        dict(
            settings=config,
            keys=[r["generated"] for r in entries],
            source=digest(teacher),
            font=digest(out),
            rerun=rerun,
        ),
    )
    subprocess.run(
        [
            EVALUATOR,
            "--reference",
            teacher,
            "--proof",
            out,
            "--out",
            folder,
            "--pairs",
            folder / "pairs.json",
            "--no-sheets",
        ],
        check=True,
    )
    print(
        folder.name, "compiled", len(entries), "skipped", len(rerun), round(monotonic() - t, 1), flush=True
    )


def load_results(folder):
    doc = read(folder / "map.json")
    if doc["font"] != digest(folder / "batch.otf"):
        raise ValueError("changed trial")
    return {
        k: dict(gid=r["gid"], fit=r["fit"], slot=i + 1)
        for i, (k, r) in enumerate(zip(doc["keys"], read(folder / "fit.json")["rows"], strict=True))
    }


def run(root, group, labels, probe, style):
    dest = root / "pan" / style
    data = audit_rows(dest, group)
    cases = focus(data, probe)
    folder = dest / ("probe-" + str(probe) if probe else "retakes") / group
    if style == "Gothic":
        from pan_targets import noto

        teacher = noto(root)
    else:
        teacher = sources(root)[group.lower()]
    print("target", group, len(cases), flush=True)
    items = [data[k]["pair"] for k in cases]
    for key in labels:
        sub = folder / key
        if not (sub / "fit.json").exists():
            trial(teacher, sub, items, TRIALS[key])
        rows = load_results(sub)
        changed = np.array([(e["fit"]["iou"] - data[k]["fit"]["iou"]) for k, e in rows.items()])
        if any(e["gid"] != data[k]["pair"]["gid"] for k, e in rows.items()):
            raise ValueError("invalid glyph pair")
        print(
            key,
            "higher",
            int((changed > 0).sum()),
            "mean",
            float(changed.mean()),
            "gaps",
            sum(bool(gap(x["fit"], 24)) for x in rows.values()),
            "below",
            sum(x["fit"]["iou"] < 0.95 for x in rows.values()),
            "one",
            round(rows.get(7755, {"fit": {"iou": 0}})["fit"]["iou"], 5),
            flush=True,
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("group", choices=("MJ", "GJ", "EX"))
    p.add_argument("--style", choices=("Mincho", "Gothic"), default="Mincho")
    p.add_argument("--labels", nargs="+", choices=TRIALS, default=list(TRIALS))
    p.add_argument("--probe", type=int, default=0)
    run(**vars(p.parse_args()))
