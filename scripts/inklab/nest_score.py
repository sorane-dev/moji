"""Reopen sealed outlines, typeset each, then read the targets for scoring."""

from collections import Counter
import json

import numpy as np

from identity import Retrieval
from metrics import compare, optical, interval
from nest_print import args, folder
from pieces_data import STYLES
from print_data import ORDER, Face
from sources import hash_of
from structure import spatial
from tree_data import Corpus


def prints(path, style, method):
    file = path / (style + "-" + method)
    seal = json.loads(file.with_suffix(".json").read_text())
    assert seal["style"] == style and seal["method"] == method
    assert seal["otf"] == hash_of(file.with_suffix(".otf"))
    assert seal["drawing"] == hash_of(file.with_suffix(".npz"))
    face = Face(file.with_suffix(".otf"))
    return seal["list"], np.stack([face.draw(row["char"]) for row in seal["list"]])


def measure(text, a, t, reader):
    v = compare(a, t, True) | optical(a, t)
    spatial_errors = [spatial(u >= 128, q >= 128) for u, q in zip(a, t, strict=True)]
    for k in spatial_errors[0]:
        v[k] = np.array([p[k] for p in spatial_errors])
    v["ink_bias"] = (a.mean((1, 2)) - t.mean((1, 2))) / 2.55
    v["soft"] = np.minimum(a, t).sum((1, 2)) / np.maximum(a, t).sum((1, 2))
    if reader is not None:
        ok = np.asarray([c in ORDER for c in text])
        keep = "".join(c for c, v in zip(text, ok) if v)
        if keep:
            z = reader.top(a[ok], keep)
            for k, q in z.items():
                v[k] = np.full(len(text), np.nan)
                v[k][ok] = q
    if v["empty"].any():
        raise ValueError("blank glyph")
    return v


def analyze(c, path, split, method, reader):
    result = {}
    for j, style in enumerate(STYLES):
        meta, x = prints(path, style, method)
        y = c.ink(split)[[m["id"] for m in meta], j, :, :, 0]
        names = "".join(m["char"] for m in meta)
        assert names == "".join(c.rows[split][m["id"]][0] for m in meta)
        values = measure(names, x, y, reader)
        rows = {}
        for i, m in enumerate(meta):
            scores = {k: round(float(q[i]), 7) for k, q in values.items() if np.isfinite(q[i])}
            rows[m["char"]] = {"n": len(m["parts"]), **scores}
        result[style] = rows
    common = sorted(set.intersection(*(set(r) for r in result.values())))
    both = {}
    for ch in common:
        cases = [r[ch] for r in result.values()]
        row = {k: (cases[0][k] + cases[1][k]) * 0.5 for k in cases[0]}
        both[ch] = row
    result["paired"] = both
    (path / (method + "-measures.json")).write_text(json.dumps(result, ensure_ascii=False) + "\n")
    return result


def summarize(rows, scope):
    x = [rows[c] for c in scope if c in rows]
    n = len(x)
    if not n:
        return {}
    out = {"count": n, "hog_n": sum("retrieve" in v for v in x)}
    names = sorted({k for q in x for k in q})
    for k in names:
        out[k] = round(float(np.mean([v[k] for v in x if k in v])), 6)
    return out


def report(c, path, split, methods, reader):
    tests = {m: analyze(c, path, split, m, reader) for m in methods}
    reference = tests[methods[0]]["paired"]
    many = [ch for ch, v in reference.items() if v["n"] >= 3]
    summary = {}
    places = Counter(int(v["n"]) for v in reference.values())
    print("paired", split, len(many), places)
    for m, q in tests.items():
        assert set(reference) == set(q["paired"])
        groups = {"multi": summarize(q["paired"], many)}
        for style in STYLES:
            groups[style] = summarize(q[style], many)
        for k in sorted(places):
            groups[str(k)] = summarize(
                q["paired"], [ch for ch, v in reference.items() if v["n"] == k]
            )
        summary[m] = groups
        x = groups["multi"]
        print(
            m,
            *[
                f"{key} {x[key]:.4f}"
                for key in (
                    "iou",
                    "vertical",
                    "horizontal",
                    "ink_bias",
                    "area_pp",
                    "holes",
                    "merged",
                    "split",
                    "retrieve",
                    "gap_error",
                )
                if key in x
            ],
        )
    delta = {}
    for j, m in enumerate(methods):
        for other in methods[:j]:
            p = tests[m]["paired"]
            q = tests[other]["paired"]
            z = {}
            for k in (
                "iou",
                "vertical",
                "horizontal",
                "area_pp",
                "holes",
                "merged",
                "lost",
                "split",
                "gap_error",
                "retrieve",
            ):
                diff = np.array([p[ch][k] - q[ch][k] for ch in many if k in q[ch]])
                if not len(diff):
                    continue
                z[k] = [round(float(diff.mean()), 6), *interval(diff)]
            delta[m + "-" + other] = z
    doc = {"metrics": summary, "delta": delta}
    (path / "results.json").write_text(json.dumps(doc, indent=1) + "\n")


if __name__ == "__main__":
    opt = args()
    t = Corpus(opt.root)
    reader = Retrieval(opt.root) if "test" in opt.split else None
    for name in opt.split:
        report(
            t,
            folder(opt.root, name, opt.shallow),
            name,
            opt.methods,
            reader if name == "test" else None,
        )
