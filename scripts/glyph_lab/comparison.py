"""Paired, size-aware comparisons. No evaluation labels enter model selection."""

import argparse
import json
from pathlib import Path

import numpy as np
from metrics import save_json
from quality import SIZES, aggregate


def read(path):
    return json.loads(path.read_text())


def passed(row, strict):
    if strict:
        return row["pass"]
    return all(
        not row[str(s)][key] for s in SIZES for key in ("lost", "overflow", "topology")
    )


def by_size(rows):
    sizes = {}
    for s in SIZES:
        vals = [r[str(s)] for r in rows]
        sizes[str(s)] = {
            **aggregate(vals),
            "overflow": sum(v["overflow"] for v in vals),
        }
    return sizes


def totals(rows):
    return {
        "sizes": by_size(rows),
        "n": len(rows),
        "counts_ok": sum(passed(r, False) for r in rows),
        "passed": sum(passed(r, True) for r in rows),
    }


def interval(rows, deltas, n=10000):
    """Paired cluster bootstrap, resampling entire primary radicals."""
    labels, idx = np.unique([row["radical"] for row in rows], return_inverse=True)
    group_size = np.bincount(idx)
    sums = np.stack([np.bincount(idx, weights=d) for d in deltas.values()], axis=1)
    rng = np.random.default_rng(133)
    pick = rng.integers(len(labels), size=(n, len(labels)))
    draws = sums[pick].sum(axis=1) / group_size[pick].sum(axis=1, keepdims=True)
    intervals = np.quantile(draws, [0.025, 0.975], axis=0)
    return {
        "clusters": len(labels),
        "draws": n,
        "effects": {
            key: {"estimate": float(np.mean(values)), "ci95": intervals[:, i].tolist()}
            for i, (key, values) in enumerate(deltas.items())
        },
    }


def paired(meta, previous, method):
    ids = [r["id"] for r in meta]
    if (
        not ids
        or len(ids) != len(set(ids))
        or not all([r["id"] for r in source] == ids for source in (previous, method))
    ):
        raise ValueError("comparison requires identical unique ordered rows")
    deltas = {}
    result = {"n": len(meta)}
    for label, strict in (("strict", True), ("counts", False)):
        before = np.array([int(passed(r, strict)) for r in previous])
        after = np.array([int(passed(r, strict)) for r in method])
        change = after - before
        result[label] = {
            "before": int(before.sum()),
            "after": int(after.sum()),
            "gained": int(np.sum(change > 0)),
            "regressed": int(np.sum(change < 0)),
        }
        deltas[label] = change
    for s in SIZES:
        diff = {}
        for kind in ("iou", "changed", "topology", "lost"):
            delta = np.array(
                [
                    b[str(s)][kind] - a[str(s)][kind]
                    for a, b in zip(previous, method, strict=True)
                ]
            )
            diff[kind] = {
                "delta": float(delta.mean()),
                "increased": int(np.sum(delta > 0)),
                "decreased": int(np.sum(delta < 0)),
            }
            if s == 128 or (s == 24 and kind == "lost"):
                deltas[f"{kind}{s}"] = delta
        result[str(s)] = diff
    if "radical" in meta[0]:
        result["paired_cluster_bootstrap"] = interval(meta, deltas)
    return result


def groups(meta):
    subsets = {"all": list(range(len(meta)))}
    if "strokes" in meta[0]:
        subsets["dense"] = [i for i, r in enumerate(meta) if r["strokes"] >= 24]
        subsets["under24"] = [i for i, r in enumerate(meta) if r["strokes"] < 24]
    if "cursive" in meta[0]:
        subsets["cursive"] = [i for i, r in enumerate(meta) if r["cursive"]]
        subsets["regular"] = [i for i, r in enumerate(meta) if not r["cursive"]]
    return {k: v for k, v in subsets.items() if v}


def assemble(meta, sources, previous, selected):
    result = {"methods": {}, "paired": {}, "winner": selected}

    def subset(rows, ids):
        return [rows[i] for i in ids]

    for name, record in sources.items():
        if len(record["rows"]) != len(meta):
            raise ValueError("unexpected batch length")
        result["methods"][name] = {"bytes": record["bytes"]}
        for group, idx in groups(meta).items():
            result["methods"][name][group] = totals(subset(record["rows"], idx))
        all_rows = result["methods"][name]["all"]
        if (
            all_rows["passed"] != record["passed"]
            or all_rows["sizes"] != record["sizes"]
        ):
            raise ValueError("inconsistent metrics")
    for name in previous:
        result["paired"][name] = {
            group: paired(
                subset(meta, idx),
                subset(sources[name]["rows"], idx),
                subset(sources[selected]["rows"], idx),
            )
            for group, idx in groups(meta).items()
        }
    return result


def direct(root, part, legacy):
    meta = read(root / part / "manifest.json")["rows"]
    sources = {
        name: read(root / "fidelity" / part / f"256-{name}.json")
        for name in ("previous", "cubic8", "direct-ttf")
    }
    sources.update(
        {
            name: read(root / "projection" / part / f"{name}.json")
            for name in ("single", "chosen")
        }
    )
    result = assemble(meta, sources, ["previous", "cubic8", "single"], "chosen")
    if part == "gj":
        prior = read(legacy / "gj/outline-256-2.json")["rows"]
        if [r["id"] for r in prior] != [r["id"] for r in meta]:
            raise ValueError("different GJ sample")
        for name, record in sources.items():
            preserved = []
            for row, base in zip(record["rows"], prior, strict=True):
                yes = passed(row, False) and all(
                    row[str(s)]["iou"] >= base[f"bunsen{s}"]["iou"] for s in SIZES
                )
                if name == "previous" and yes != base["preserved"]:
                    raise ValueError("different legacy comparison")
                preserved.append(yes)
            result["methods"][name]["at_least_catalogue"] = {
                g: sum(preserved[i] for i in idx) for g, idx in groups(meta).items()
            }
    for name, record in sources.items():
        result["methods"][name]["pixel_exact"] = sum(
            all(r[str(s)]["iou"] == 1 for s in SIZES) for r in record["rows"]
        )
    save_json(root / "projection" / part / "summary.json", result)
    print(part, result["paired"]["previous"]["all"]["strict"])
    return result


def style(root, part, label):
    meta = read(root / part / "manifest.json")["rows"]
    plan = read(root / label / "selection.json")
    where = root / label / part
    controls = ["previous"]
    if label == "external":
        controls.append("mj-external")
    elif root.name in ("biz", "ipa"):
        controls.append("noto-detail-008-precise")
    sources = {
        name: read(where / f"{name}.json") for name in [*controls, plan["winner"]]
    }
    for name, record in sources.items():
        if record["spec"] != plan["methods"][name]["spec"]:
            raise ValueError("style control does not match the frozen selection")
    result = assemble(meta, sources, controls, plan["winner"])
    save_json(where / "summary.json", result)
    print(part, result["paired"]["previous"]["all"]["strict"])
    return result


def repaired(root, part, legacy):
    if part not in ("gj", "confirm"):
        raise ValueError("use the independent confirmation sample or GJ")
    base = root if part == "gj" else root / "qa"
    rows = read(base / part / "manifest.json")["rows"]
    folder = root / "repair" / part
    method = read(folder.parent / "selection.json")["winner"]
    reports = {
        name: read(base / "fidelity" / part / f"256-{name}.json")
        for name in ("previous", "cubic8", "direct-ttf")
    }
    reports.update(
        {name: read(folder / f"{name}.json") for name in ("projection", "qa", method)}
    )
    controls = ["previous", "cubic8", "projection", "qa"]
    if part == "gj":
        from fidelity import Master
        from highres import ACGJM
        from quality import compare
        from weight import reference

        legacy_audit = read(legacy / "gj/outline-256-2.json")
        master = Master(ACGJM, rows)
        targets = {s: master.images(s) for s in SIZES}
        original, over = reference(root, part, 400)
        current = compare(targets, original, over, master.ids)
        for before, now in zip(legacy_audit["rows"], current["rows"], strict=True):
            if any(before[f"bunsen{s}"]["iou"] != now[str(s)]["iou"] for s in SIZES):
                raise ValueError("incompatible catalogue reference")
        current["bytes"] = legacy_audit["base_bytes"]
        save_json(folder / "catalogue.json", current)
        for side, masks in original.items():
            masks.tofile(folder / f"catalogue-{side}.raw")
        controls.append("catalogue")
        reports["catalogue"] = current
    summary = assemble(rows, reports, controls, method)
    summary["coverage"] = reports[method]["coverage"]
    if part == "gj":
        baseline = legacy_audit["rows"]
        if [r["id"] for r in rows] != [r["id"] for r in baseline]:
            raise ValueError("different GJ sample")
        for name, report in reports.items():
            flags = [
                passed(row, False)
                and all(row[str(s)]["iou"] >= ref[f"bunsen{s}"]["iou"] for s in SIZES)
                for row, ref in zip(report["rows"], baseline, strict=True)
            ]
            summary["methods"][name]["at_least_catalogue"] = {
                g: sum(flags[i] for i in idx) for g, idx in groups(rows).items()
            }
        if (
            reports["projection"]["rows"]
            != read(root / "projection/gj/chosen.json")["rows"]
        ):
            raise ValueError("earlier GJ results changed")
    save_json(folder / "summary.json", summary)
    print(part, method, summary["paired"]["previous"]["all"]["strict"])
    return summary


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("part", choices=["test", "gj", "confirm"])
    p.add_argument("--previous", type=Path, default=Path("work/issue-133/lab"))
    p.add_argument("--label", default="projection")
    args = p.parse_args()
    if args.label == "projection":
        direct(args.root, args.part, args.previous)
    elif args.label == "repair":
        repaired(args.root, args.part, args.previous)
    else:
        style(args.root, args.part, args.label)
