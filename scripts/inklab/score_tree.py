"""Test IDS composition across the whole held-out repertoire.

The operator grammar never sees the target symbol while composing. Keep
inversion, approximated components, and failures explicitly separated.
Freeze all candidate shapes and re-read them from CFF before scoring.
"""

import argparse
import json
from pathlib import Path
from time import monotonic
from collections import Counter

import numpy as np
from identity import Retrieval
from metrics import interval
from pieces_data import STYLES
from print_data import ORDER
from role_notice import notices
from score_roles import assessment, full
from sources import ROOT, hash_of
from tree_draft import export
from tree_plan import MODES, Pen, compile_set

FEATURES = [
    "iou",
    "area_pp",
    "gap_error",
    "right",
    "right5",
    "robust",
    "margin",
    "lost_counter",
    "extra_counter",
    "lost",
    "added",
    "split",
    "merged",
    "cross_error",
    "shortage",
    "transfer_pp",
    "raw_iou",
]
OLD = ["net", "direct", "extend", "pressure", "routed", "layer", "layer_narrow"]
STANDARD = ["same", "single", "backoff", "inverse"]


def paths(a):
    output = a.out or a.root / ("tree-" + a.split)
    model = a.model or a.root / "tree"
    return output, model


def cohort(engine, rows):
    n = len(rows)
    c = dict(
        chars=np.array([c for c, q, k in rows]),
        ids=np.array([q for c, q, k in rows]),
        regional=np.array([k for c, q, k in rows]),
        first=np.full(n, "missing", dtype="U12"),
    )
    assert len(set(c["chars"])) == n
    bank = {}
    report = {}
    for method in MODES:
        indices, plans, bad = compile_set(engine, rows, method)
        bank[method] = indices, plans
        c[method] = np.zeros(n, bool)
        c[method][indices] = True
        if method != "inverse":
            c["first"][(c["first"] == "missing") & c[method]] = method
        report[method] = dict(
            coverage=len(indices), errors=bad, depths=dict(Counter(p.depth for p in plans))
        )
        if method == "backoff":
            c["depth"] = full(c[method], np.array([p.depth for p in plans], np.int16))
            c["policy"] = full(
                c[method], np.array([p.flags["policy"] for p in plans], dtype="U12"), ""
            )
    c["first"][c["policy"] == "inverse"] = "inverse"
    c["operator"] = np.array([q[0] if len(q) > 1 else "atomic" for q in c["ids"]])
    return c, bank, report


def prepare(a):
    folder, model = paths(a)
    t = monotonic()
    pen = Pen(a.root, a.device, model)
    rows = pen.source.book.rows[a.split][: a.limit or None]
    c, bank, survey = cohort(pen.assembler, rows)
    version = hash_of(model / "model.safetensors")
    folder.mkdir(exist_ok=True, parents=True)
    np.savez(folder / "queries.npz", **c)
    cfg = dict(
        version=version,
        split=a.split,
        count=len(rows),
        sources=pen.source.version,
        detail=a.detail,
        modes=survey,
        methods=a.methods,
    )
    print("cases", len(rows), Counter(c["first"]), flush=True)
    for method in a.methods:
        indices, plans = bank[method]
        if not plans:
            continue
        file = folder / (method + ".npz")
        stamp = folder / (method + ".json")
        signature = [version, pen.source.version, a.split, len(rows), a.detail, method]
        if a.reuse and file.exists() and stamp.exists():
            done = json.loads(stamp.read_text())
            if done["signature"] == signature and done["sha"] == hash_of(file):
                continue
        art, work, raw = pen.execute(plans, a.batch)
        letters = "".join(c["chars"][indices])
        record = dict(
            signature=signature,
            indices=indices.tolist(),
            plans=[v.dump() for v in plans],
            units=[
                dict(recipe=w.recipe, flags=w.flags, sources=work.dep.get(i, []))
                for i, w in enumerate(work.units)
            ],
        )
        result = dict(raw=art, index=work.index, stages=raw)
        for s, style in enumerate(STYLES):
            here = folder / "fonts" / method
            here.mkdir(parents=True, exist_ok=True)
            author = notices(a.root, here)
            out, stats, result[style] = export(
                here, letters, art[:, s], style, author, None, a.detail
            )
            record[style] = dict(sha=hash_of(out), file=str(out.relative_to(folder)), stats=stats)
        np.savez_compressed(file, **result)
        record["sha"] = hash_of(file)
        stamp.write_text(json.dumps(record, ensure_ascii=False) + "\n")
        print(method, len(plans), len(work.units), "units", round(monotonic() - t, 2), flush=True)
    (folder / "ready.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=1) + "\n")


def reference(root, split, style, c, goal):
    old = root / ("roles-" + split) / (style + ".npz")
    if not old.is_file():
        return {}, None
    known = {ch: j for j, ch in enumerate(c["chars"])}
    out = {}
    with np.load(old) as z:
        actual = z["real_ink"]
        source = [
            i
            for i, (ch, formula) in enumerate(zip(z["chars"], z["ids"], strict=True))
            if ch in known and formula == c["ids"][known[ch]]
        ]
        target = np.array([known[ch] for ch in z["chars"][source]], np.int32)
        assert np.array_equal(actual[source], goal[target])
        for method in OLD:
            if method + "_ink" not in z:
                continue
            ink = np.zeros_like(goal)
            ink[target] = z[method + "_ink"][source]
            mask = np.zeros(len(goal), bool)
            mask[target] = z[method + "_valid"][source]
            if not mask.any():
                continue
            fields = {}
            for k in [*FEATURES, "label"]:
                if method + "_" + k not in z:
                    continue
                v = fields[k] = np.full(len(goal), np.nan, np.float32)
                v[target] = z[method + "_" + k][source]
                v[~mask] = np.nan
            out[method] = dict(ink=ink, valid=mask, fields=fields)
    return out, hash_of(old)


def groups(c, stats):
    operator = c["operator"]
    factor = np.isin(operator, ["⿰", "⿱"])
    labels = np.array([letter in ORDER for letter in c["chars"]])
    vals = dict(
        all=np.ones(len(operator), bool),
        catalog=labels,
        standard=factor,
        other=(~factor) & (operator != "atomic"),
        triple=np.isin(operator, ["⿲", "⿳"]),
        enclose=np.isin(operator, list("⿴⿵⿶⿷⿸⿹⿺⿼⿽")),
        overlay=operator == "⿻",
        atomic=operator == "atomic",
        no_approx=c["tree"],
        recursive=c["tree"] & (c["depth"] > 1),
        no_evidence=c["tree"] & ~c["same"],
        at_least_three=c["depth"] >= 3,
    )
    vals.update({"need_" + m: c["first"] == m for m in MODES})
    if "direct" in stats:
        vals["strict"] = np.isfinite(stats["direct"]["iou"])
    if "net" in stats:
        vals["former"] = np.isfinite(stats["net"]["iou"])
    return {k: v for k, v in vals.items() if v.any()}


def average(values, mask):
    out = {}
    for key, x in values.items():
        if key not in FEATURES:
            continue
        ok = np.isfinite(x) & mask
        if ok.any():
            out[key] = round(float(np.mean(x[ok])), 6)
    out["n"] = int((mask & np.isfinite(values["iou"])).sum())
    out["labeled"] = int((mask & np.isfinite(values.get("right", np.nan))).sum())
    return out


def difference(x, y, mask):
    out = {}
    for k in ["iou", "area_pp", "gap_error", "right", "robust", "cross_error"]:
        if k in x and k in y:
            z = (x[k] - y[k])[mask]
            good = z[np.isfinite(z)]
            if not len(good):
                continue
            out[k] = [round(float(good.mean()), 6), *interval(good), len(good)]
    return out


def evaluate(a):
    from tree_data import Corpus

    folder, _ = paths(a)
    cfg = json.loads((folder / "ready.json").read_text())
    with np.load(folder / "queries.npz") as z:
        c = dict(z)
    book = Corpus(a.root)
    n = cfg["count"]
    assert cfg["split"] == a.split and len(c["chars"]) == n
    assert "".join(c["chars"]) == "".join(r[0] for r in book.rows[a.split][:n])
    for method in cfg["methods"]:
        if not c[method].any():
            continue
        p = json.loads((folder / (method + ".json")).read_text())
        assert p["signature"] == [cfg["version"], cfg["sources"], a.split, n, cfg["detail"], method]
        assert p["sha"] == hash_of(folder / (method + ".npz"))
        for s in STYLES:
            assert hash_of(folder / p[s]["file"]) == p[s]["sha"]
    targets = book.ink(a.split)[:n]
    reader = Retrieval(a.root)
    by = {}
    refs = {}
    for s, style in enumerate(STYLES):
        goal = targets[:, s, :, :, 0].copy()
        frozen, refs[style] = reference(a.root, a.split, style, c, goal)
        data = by[style] = {}
        arrays = {}
        for method in [*cfg["methods"], "real", *frozen]:
            if method in frozen:
                item = frozen[method]
                measures = item["fields"]
            else:
                if method == "real":
                    item = dict(ink=goal, valid=np.ones(n, bool))
                else:
                    sel = c[method]
                    if not sel.any():
                        continue
                    with np.load(folder / (method + ".npz")) as z:
                        item = dict(
                            ink=full(sel, z[style]), raw=full(sel, z["raw"][:, s]), valid=sel
                        )
                measures = assessment(c, item, goal, reader)
            data[method] = measures
            for k in ["ink", "valid"]:
                arrays[method + "_" + k] = item[k]
            arrays.update({method + "_" + k: v for k, v in measures.items()})
            print(style, method, average(measures, np.ones(n, bool))["iou"], flush=True)
        np.savez_compressed(folder / (style + ".npz"), **arrays)
    combined = {
        k: {key: np.mean([by[s][k][key] for s in STYLES], 0) for key in values if key in FEATURES}
        for k, values in by[STYLES[0]].items()
    }
    blocks = groups(c, combined)

    def totals(values):
        return {group: {k: average(v, m) for k, v in values.items()} for group, m in blocks.items()}

    comparisons = {}
    for left, right, group in [
        ("backoff", "same", "need_same"),
        ("backoff", "single", "all"),
        ("backoff", "inverse", "all"),
        ("backoff", "net", "former"),
        ("backoff", "extend", "former"),
        *[
            ("backoff", k, "strict")
            for k in ("direct", "routed", "layer", "layer_narrow", "pressure", "net")
        ],
    ]:
        if left in combined and right in combined and group in blocks:
            comparisons[left + "-" + right + "-" + group] = difference(
                combined[left], combined[right], blocks[group]
            )
    summary = dict(
        split=a.split,
        total=n,
        version=cfg["version"],
        reference=refs,
        groups={k: int(v.sum()) for k, v in blocks.items()},
        combined=totals(combined),
        styles={s: totals(by[s]) for s in by},
        contrasts=comparisons,
    )
    (folder / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, allow_nan=False, indent=1) + "\n"
    )
    print("coverage", summary["groups"], flush=True)
    for group, m in summary["combined"].items():
        v = m.get("backoff", {})
        print(group, *(v.get(k) for k in ["n", "iou", "right", "gap_error", "area_pp"]), flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--model", type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    p.add_argument("--methods", nargs="+", choices=MODES, default=STANDARD)
    p.add_argument("--limit", type=int)
    p.add_argument("--split", choices=["val", "test", "gallery"], default="test")
    p.add_argument("--batch", type=int, default=16)
    p.add_argument("--detail", type=float, default=1.25)
    p.add_argument("--reuse", action="store_true")
    p.add_argument("--measure", action="store_true")
    p.add_argument("--prepare", action="store_true")
    a = p.parse_args()
    if (a.limit or a.model) and not a.out:
        p.error("specify --out for a pilot")
    if not a.measure:
        prepare(a)
    if not a.prepare:
        evaluate(a)


if __name__ == "__main__":
    main()
