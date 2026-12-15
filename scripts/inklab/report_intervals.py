"""Pair letters across methods, cuts and resolutions after the blind trial."""

from argparse import ArgumentParser
import json
from pathlib import Path
import numpy as np

from cut_design import SETS
from sources import ROOT, CHARS, hash_of, fonts
from section_holdout import eligible, location
from section_freeze import selected
from section_reader import CATALOG

DRAWS = 3000
SEED = 331865
STAT = (
    "iou",
    "area_pp",
    "gap_error",
    "merged",
    "split",
    "lost",
    "added",
    "lost_counter",
    "extra_counter",
    "right",
    "robust",
    "retained",
    "accurate",
    "conditional",
    "accurate0",
    "accurate1",
    "link_errors",
    "iou32",
    "gap_error32",
    "iou256",
    "gap_error256",
    "turned",
    "broken",
)
MEASURES = [
    "iou",
    "accurate",
    "gap_error",
    "right",
    "robust",
    "merged",
    "split",
    "lost_counter",
    "extra_counter",
    "area_pp",
    "broken",
    "gap_error32",
    "gap_error256",
]
COMPARE = [
    "freetype",
    "airref",
    "broad",
    "together",
    "blindair",
    "blindwidth",
    "bridgekeep",
    "bridge0",
    "bridgebrush",
    "bridgeflat",
    "bridgelinear",
    "bridgehidden",
    "bridgebase",
    "bridgetie",
]


def get(root, folder, group, split, model, validation, networks):
    base = folder / split / group
    src = base / "manifest.json"
    report = base / "report.json"
    m, d = (json.loads(q.read_text()) for q in (src, report))
    assert d["manifest"] == hash_of(src)
    assert m["split"] == split and m["family"] == group
    assert m["selected"] == model and m["validation"] == validation and m["models"] == networks
    assert m["source"] == hash_of(fonts(root)[m["src"]]) and m["goal"] == hash_of(
        fonts(root)[m["dst"]]
    )
    assert d["reader"] == hash_of(root / "sections-reader/index.json")
    assert hash_of(base / "source.npz") == m["observations"]
    if split == "extra":
        assert m["cache"] == hash_of(location(root, group))
        assert m["chars"] == eligible(root, group)
    else:
        assert m["chars"] == CHARS["test"]
    for k, v in m["methods"].items():
        assert hash_of(base / (k + ".otf")) == v["otf"]
        assert hash_of(base / (k + ".npy")) == v["trace"]
    archive = base / "measures.npz"
    assert hash_of(archive) == d["archive"]
    record = {}
    with np.load(archive) as z:
        for method in d["methods"]:
            cols = []
            for k in STAT:
                name = method + "_" + k
                cols.append(z[name] if name in z else np.full(len(m["chars"]), np.nan))
            score = np.stack(cols, axis=1).astype(float)
            record[method] = score
            for j, key in enumerate(STAT):
                if np.isfinite(score[:, j]).any():
                    assert abs(np.nanmean(score[:, j]) - d["methods"][method][key]) < 1.0e-7
    return dict(
        chars=m["chars"],
        data=record,
        ref=dict(
            n=len(m["chars"]),
            hash=hash_of(report),
            scores=d["methods"],
            edges=d["edges"],
            calls=d["calls"],
        ),
    )


def tabulate(cases, text, model):
    # One multivariate row per unique letter. Preserve dependence across
    # families. Omit unmeasurable widths only for the metrics that need them.
    sample = []
    for row in cases:
        imap = {c: j for j, c in enumerate(row["chars"])}
        sample.append([imap[c] for c in text])
    methods = list(cases[0]["data"])
    grouped = {
        k: np.stack([v["data"][k][ix] for v, ix in zip(cases, sample, strict=True)]).mean(0)
        for k in methods
    }
    summary = {}
    for k, a in grouped.items():
        summary[k] = {
            key: float(np.nanmean(a[:, j]))
            for j, key in enumerate(STAT)
            if np.isfinite(a[:, j]).any()
        }
    delta = {}
    rng = np.random.default_rng(SEED)
    n = len(text)
    weights = rng.multinomial(n, np.full(n, 1.0 / n), DRAWS).astype(np.float32)
    for name in COMPARE:
        if name == model:
            continue
        sub = delta[name] = {}
        columns = [STAT.index(k) for k in MEASURES]
        d = (grouped[model] - grouped[name])[:, columns]
        valid = np.isfinite(d)
        a = weights @ np.nan_to_num(d)
        b = weights @ valid
        interval = np.quantile(a / b.clip(1.0), [0.025, 0.975], axis=0)
        for j, k in enumerate(MEASURES):
            mask = valid[:, j]
            v = d[mask, j]
            if len(v):
                sub[k] = dict(
                    n=len(v), difference=float(v.mean()), interval=interval[:, j].tolist()
                )
    expected = grouped[model]
    old = grouped["airref"]
    loc = STAT.index("gap_error")
    improved = np.logical_and(expected[:, loc] == 0.0, old[:, loc] > 0.0)
    worse = np.logical_and(expected[:, loc] > 0.0, old[:, loc] == 0.0)
    return dict(
        n=n,
        total=n * len(cases),
        methods=summary,
        contrasts=delta,
        comparable=int(np.isfinite(expected[:, STAT.index("accurate")]).sum()),
        corrected="".join(np.array(list(text))[improved][:32]),
        regressed="".join(np.array(list(text))[worse][:32]),
    )


def main(root, folder):
    model, stamp, networks = selected(root)
    faces = SETS["test"]
    report = dict(
        validation=stamp,
        selected=model,
        networks=networks,
        draws=DRAWS,
        seed=SEED,
        reader=hash_of(root / "sections-reader/index.json"),
        count=len(CATALOG),
        sources={},
    )
    for split in ("test", "extra"):
        row = {k: get(root, folder, k, split, model, stamp, networks) for k in faces}
        report["sources"][split] = {k: v["ref"] for k, v in row.items()}
        if split == "test":
            report["test"] = tabulate(list(row.values()), CHARS["test"], model)
        else:
            common = CHARS["extra"]
            for g in ("BIZUDMincho", "BIZUDGothic"):
                assert row[g]["chars"] == common
            text = row["KleeOne"]["chars"]
            report["ud"] = tabulate([row[g] for g in ("BIZUDMincho", "BIZUDGothic")], common, model)
            report["all"] = tabulate(list(row.values()), text, model)
    for key in ("test", "ud", "all"):
        s = report[key]
        print(key, s["n"], s["total"], s["comparable"])
        for k in ["freetype", "airref", "blindair", "together", "bridge0", "bridge"]:
            print(k, *[round(s["methods"][k][name], 5) for name in MEASURES])
    (folder / "summary.json").write_text(
        json.dumps(report, indent=1, allow_nan=False, ensure_ascii=False) + "\n"
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--folder", type=Path)
    a = p.parse_args()
    main(a.root, a.folder or a.root / "section-proof")
