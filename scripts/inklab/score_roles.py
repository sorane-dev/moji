"""Symbol-only IDS generation, explicit limits and comparable baselines.

Cache each treatment separately. Character-level paired intervals use the
mean of the two style-specific differences. A model is evaluated only on
eligible target formulae. Unsupported formulae never count as successes.
"""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import time

import numpy as np
import torch

from cool import pace
from fontout import proof_font
from fragment_print import ALL_METHODS as FRAGMENTS, branch
from identity import Retrieval
from mask_vector import curves, glyph
from metrics import compare, interval, optical
from pieces_data import Pieces, STYLES
from print_data import Face, ORDER, indices
from role_data import Lexicon
from role_lookup import expansion
from role_notice import notices
from sections import bands
from roles import load, model_name
from sources import ROOT, hash_of
from structure import spatial

BASE = ["half", "nudge", "net", "real"]
BASIC = ["direct", "witness", "flow", "reroll", "flow_witness"]
ADDITIONAL = ["counted", "moved", "transport"]
WIDE = ["more", "extend", "affine"]
FIELDS = [
    "iou",
    "area_pp",
    "combined",
    "lost_counter",
    "gap_error",
    "right",
    "margin",
    "robust",
    "transfer_pp",
    "cross_error",
    "shortage",
]
STAGES = ["strict", "more", "other", "single", "absent"]


def cohort(root, rows):
    basic = Lexicon(root)
    extra = expansion(root)
    q = [row[1] for row in rows]
    n = np.stack([basic.support(v) for v in q])
    m = np.stack([extra.bank.support(v) for v in q])
    stages = np.array(["strict" if min(k) else extra.mode(v) for k, v in zip(n, q, strict=True)])
    ans = dict(chars=np.array([row[0] for row in rows]), ids=np.asarray(q), n=n, m=m, regime=stages)
    if (root / "role-sections/table.npz").exists():
        with np.load(root / "role-sections/table.npz") as f:
            coeff = f["effects"].astype("float32")
        comp = np.full((len(n), 2, 2, 32), np.nan, np.float32)
        for i in np.flatnonzero(n.min(1) > 0):
            comp[i] = coeff[list(basic.ids(q[i]))].sum((0, -1))
        ans["estimate"] = comp
    return ans


def include(c, k):
    if k in BASE:
        return np.ones(len(c["n"]), bool)
    if k == "more":
        return c["m"].min(1) > 0
    if k in ("extend", "affine"):
        return c["regime"] != "absent"
    return c["regime"] == "strict"


def reprint(folder, name, letters, ink, credit):
    part = {}
    for c, a in zip(letters, ink, strict=True):
        part[ord(c)] = glyph(curves(a))
    filename = folder / ("InkLabRole-" + name + ".ttf")
    filename.write_bytes(
        proof_font(
            part, "Ink Lab Role " + name.replace("_", " ").replace("-", " ").title(), notice=credit
        )
    )
    face = Face(filename)
    return np.stack([face.draw(c) for c in letters])


def full(mask, values, fill=0):
    out = np.full((len(mask), *values.shape[1:]), fill, dtype=values.dtype)
    out[mask] = values
    return out


def make(a, folder, c, style, name):
    where = include(c, name)
    if name in FRAGMENTS:
        source, variant = branch(name)
        directory = folder if source == "role" else a.root / (source + "-" + a.split)
        path = directory / (style + "-fragments.npz")
        if directory != folder:
            import shutil

            dest = folder / "fonts" / style
            dest.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(
                directory / "fonts" / style / f"InkLabRole-{style}-{variant}.otf",
                dest / f"InkLabRole-{style}-{name}.otf",
            )
        with np.load(path) as z:
            if not np.array_equal(z["formulas"], c["ids"]) or not np.array_equal(z["valid"], where):
                raise ValueError("finished fragment data do not match this split")
            return dict(ink=z[variant], valid=where)
    if name in BASE:
        split = "val" if a.split == "examples" else a.split
        path = a.root / (("cubic-" if name == "nudge" else "assembly-") + split) / (style + ".npz")
        with np.load(path) as z:
            return dict(ink=z[name][c["position"]], valid=where)
    flow = name in ("flow", "reroll", "flow_witness")
    witness = name in ("witness", "flow_witness")
    transform = name if name in ADDITIONAL else ""
    version = model_name(flow, witness, transform)
    directory = a.root / version
    key = (
        "v2",
        version,
        name,
        a.seed,
        a.steps,
        style,
        hash_of(directory / "model.safetensors"),
        hash_of(a.root / "role-more/lexicon.npz") if name in WIDE else "",
        hash_of(a.root / "role-swap/model.safetensors") if name in ("extend", "affine") else "",
    )
    digest = sha256(
        str(key).encode() + c["ids"].tobytes() + c["chars"].tobytes() + where.tobytes()
    ).hexdigest()
    target = folder / f"{style}-{name}.npz"
    if a.reuse and target.exists():
        with np.load(target) as z:
            if z["key"].item() == digest:
                return dict(z)
    unit = load(a.root, a.device, flow, witness, transform)
    method = name if name in WIDE else "strict"
    samples = []
    donors = []
    info = []
    baseline = []
    seed = a.seed + (1_000_000 if name == "reroll" else 0)
    ok = np.flatnonzero(where)
    for start in range(0, len(ok), a.batch):
        idx = ok[start : start + a.batch]
        mask, prior, support, details = unit.generate(
            c["ids"][idx].tolist(), style, seed + idx, a.steps, method, True
        )
        samples.append(mask)
        donors.append(support)
        info.extend(details)
        baseline.append(prior)
        pace(a.device)
    raw = np.concatenate(samples)
    fontdir = folder / "fonts" / style
    fontdir.mkdir(parents=True, exist_ok=True)
    credit = notices(a.root, fontdir)
    ink = reprint(fontdir, style + "-" + name, c["chars"][where], raw, credit)
    parts = dict(
        ink=full(where, ink),
        raw=full(where, raw),
        count=full(where, np.concatenate(donors)),
        valid=where,
        key=digest,
        evidence=full(
            where,
            np.array([json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in info]),
            "",
        ),
    )
    if name == "direct":
        parts["linear"] = full(where, np.concatenate(baseline))
    temp = target.with_suffix(".tmp.npz")
    np.savez_compressed(temp, **parts)
    temp.replace(target)
    return parts


def gather(a, style, folder, c, methods):
    answers = {}
    for method in methods:
        if method == "real":
            continue
        start = time.monotonic()
        ans = make(a, folder, c, style, method)
        answers[method] = ans
        if method == "direct":
            answers["linear"] = dict(ink=ans["linear"], valid=ans["valid"])
        print(
            style, method, int(ans["valid"].sum()), round(time.monotonic() - start, 1), flush=True
        )
    return answers


def assessment(c, ans, goal, reader):
    sel = ans["valid"]
    x = ans["ink"][sel]
    y = goal[sel]
    z = compare(x, y, stem=True) | optical(x, y)

    def profile(img):
        return np.concatenate(
            [
                bands(torch.as_tensor(t).float() / 255).sum(-1).numpy()
                for t in np.array_split(img, len(img) // 48 + 1)
            ]
        )

    r, t = profile(x), profile(y)
    z["cross_error"] = abs(r - t).mean((1, 2))
    z["shortage"] = (t - r).clip(min=0).mean((1, 2))
    layout = [spatial(i >= 128, j >= 128) for i, j in zip(x, y, strict=True)]
    z.update({k: np.array([item[k] for item in layout]) for k in layout[0]})
    # The reader must not see font identity. Retain exact nearest labels
    # including errors and signal if the intended letter is out of vocabulary.
    letters = c["chars"][sel]
    known = np.array([letter in ORDER for letter in letters])
    if known.any():
        q = reader.ranks(x[known], "".join(letters[known]))
        q["right"] = (q["label"] == indices("".join(letters[known]))).astype(float)
        q["right5"] = (q["rank"] <= 5).astype(float)
        q["robust"] = q["right"] * (~z["gap_error"][known])
        z.update({k: full(known, v.astype(np.float32), np.nan) for k, v in q.items()})
    if "raw" in ans:
        field = ans["raw"][sel]
        raw_score = compare(field, y)
        z.update(
            raw_iou=raw_score["iou"],
            raw_combined=raw_score["combined"],
            transfer_pp=abs(x.astype("float32") - field).mean((1, 2)) / 2.55,
        )
    return {k: full(sel, v.astype(np.float32), np.nan) for k, v in z.items()}


def measurements(a, folder, c, style, answers, goal, reader):
    out = dict(c)
    answers["real"] = dict(ink=goal, valid=np.ones(len(goal), bool))
    stats = {}
    for name, ans in answers.items():
        z = assessment(c, ans, goal, reader)
        if "estimate" in c:
            k = STYLES.index(style)
            actual = np.concatenate(
                [
                    bands(torch.as_tensor(t).float() / 255).sum(-1).numpy()
                    for t in np.array_split(ans["ink"], len(goal) // 48 + 1)
                ]
            )
            score = abs(c["estimate"][:, k] - actual).mean((1, 2))
            score[~ans["valid"]] = np.nan
            z["self_mae"] = score
            out[name + "_runs"] = actual
        for k in ("ink", "valid", "evidence"):
            if k in ans:
                out[name + "_" + k] = ans[k]
        for k, v in z.items():
            out[name + "_" + k] = v
        stats[name] = z
        print(
            style,
            name,
            *[
                (k, round(float(np.nanmean(z[k])), 4))
                for k in ("iou", "right", "area_pp", "gap_error", "robust")
                if k in z
            ],
            flush=True,
        )
    np.savez_compressed(folder / (style + ".npz"), **out)
    return stats


def summarize(c, stats):
    scores = {}
    for name in stats[0]:
        pair = {
            key: np.stack([s[name][key] for s in stats])
            for key in stats[0][name]
            if key not in ("label",)
        }
        scores[name] = {k: np.mean(v, 0) for k, v in pair.items()}
    groups = {"all": np.ones(len(c["n"]), bool)}
    least = c["n"].min(1)
    for key in STAGES:
        groups[key] = c["regime"] == key
    groups["shifted"] = np.isin(c["regime"], ["other", "single"])
    for name, lo, hi in [
        ("once", 1, 2),
        ("two_four", 2, 5),
        ("five_nine", 5, 10),
        ("ten_nineteen", 10, 20),
        ("twenty", 20, 1000000),
    ]:
        groups[name] = (least >= lo) & (least < hi)
    for name, op in [("lr", "⿰"), ("tb", "⿱")]:
        groups[name] = (least > 0) & np.array([q[0] == op for q in c["ids"]])

    def mean(rows, mask):
        results = {}
        for k, arr in rows.items():
            sel = mask & np.isfinite(arr)
            if np.any(sel):
                results[k] = round(float(arr[sel].mean()), 6)
        results["n"] = int((np.isfinite(rows["iou"]) & mask).sum())
        return results

    def details(data):
        return {
            g: {k: mean(row, mask) for k, row in data.items()}
            for g, mask in groups.items()
            if mask.any()
        }

    summary = details(scores)
    deltas = {}
    tests = [
        ("direct", "linear", "strict"),
        ("witness", "direct", "strict"),
        ("flow", "direct", "strict"),
        ("reroll", "flow", "strict"),
        ("flow_witness", "flow", "strict"),
        ("flow_witness", "witness", "strict"),
        ("witness", "nudge", "strict"),
        ("witness", "net", "strict"),
        ("direct", "net", "strict"),
        ("extend", "affine", "shifted"),
        ("more", "direct", "strict"),
    ]
    tests.extend(
        [
            ("transport", "witness", "strict"),
            ("transport", "direct", "strict"),
            ("transport", "net", "strict"),
            ("transport", "flow", "strict"),
            ("transport", "moved", "strict"),
            ("transport", "counted", "strict"),
            ("counted", "witness", "strict"),
            ("moved", "witness", "strict"),
        ]
    )
    for u, v in [
        ("context", "stock"),
        ("context", "average"),
        ("matched", "context"),
        ("axes", "matched"),
        ("pressure", "axes"),
        ("air", "pressure"),
        ("open", "pressure"),
        ("narrow", "pressure"),
        ("slide", "pressure"),
    ]:
        tests.append((u, v, "strict"))
    for u in ["axes", "pressure", "air", "open", "narrow", "slide"]:
        for v in ["nudge", "net", "transport", "direct", "flow"]:
            tests.append((u, v, "strict"))
    for key in ("once", "two_four", "five_nine", "ten_nineteen", "twenty", "lr", "tb"):
        tests.append(("witness", "direct", key))
        tests.append(("transport", "witness", key))
        for variant in ("pressure", "air", "open"):
            tests.append((variant, "direct", key))
    for u, v in [
        ("joint", "pressure"),
        ("routed", "joint"),
        ("routed", "pressure"),
        ("layer", "routed"),
        ("routed_narrow", "narrow"),
        ("layer_narrow", "routed_narrow"),
    ]:
        for k in ("strict", "once", "lr", "tb"):
            tests.append((u, v, k))
    for u in ("joint", "routed", "routed_narrow", "layer", "layer_narrow"):
        for v in ("direct", "flow", "nudge", "transport"):
            tests.append((u, v, "strict"))
    for u, v, key in tests:
        if u not in scores or v not in scores:
            continue
        differences = {}
        for k in FIELDS:
            if k not in scores[u] or k not in scores[v]:
                continue
            d = scores[u][k] - scores[v][k]
            z = d[groups[key] & np.isfinite(d)]
            if len(z):
                differences[k] = dict(n=len(z), mean=round(float(z.mean()), 6), ci=interval(z))
        deltas[f"{u}_minus_{v}_{key}"] = differences
    return dict(
        groups={k: int(m.sum()) for k, m in groups.items()},
        styles={s: details(m) for s, m in zip(STYLES, stats, strict=True)},
        both=summary,
        contrasts=deltas,
    )


def run(a):
    torch.set_num_threads(a.threads)
    source = Pieces(a.root)
    folder = a.out or a.root / ("roles-" + a.split)
    folder.mkdir(parents=True, exist_ok=True)
    all_rows = source.rows["val" if a.split == "examples" else a.split]
    rows = [r for r in all_rows if r[0] in "員唄"] if a.split == "examples" else all_rows
    if a.limit:
        if not a.out:
            raise ValueError("please use a separate output directory for small samples")
        rows = rows[: a.limit]
    c = cohort(a.root, rows)
    c["position"] = np.array([all_rows.index(r) for r in rows])
    print(a.split, [(k, int((c["regime"] == k).sum())) for k in STAGES], flush=True)
    by = []
    for style in STYLES:
        by.append(gather(a, style, folder, c, a.methods))
    if a.make_only:
        return
    # Targets are read after every generated outline has been frozen.
    reader = Retrieval(a.root)
    measures = []
    for s, style in enumerate(STYLES):
        goal = np.stack([source.get(s, q)[..., 0] for q in c["chars"]])
        measures.append(measurements(a, folder, c, style, by[s], goal, reader))
    report = summarize(c, measures)
    report.update(
        methods=list(measures[0]), seed=a.seed, steps=a.steps, split=a.split, catalog=len(ORDER)
    )
    print(report["groups"], flush=True)
    for k, v in report["contrasts"].items():
        print(k, v.get("iou"), v.get("right"), flush=True)
    (folder / "summary.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    p.add_argument("--split", choices=["test", "gallery", "val", "examples"], default="test")
    p.add_argument("--steps", type=int, default=18)
    p.add_argument("--seed", type=int, default=541082)
    p.add_argument(
        "--methods",
        choices=BASE + BASIC + WIDE + ADDITIONAL + FRAGMENTS,
        nargs="+",
        default=BASE + BASIC[:-1] + WIDE,
    )
    p.add_argument("--reuse", action="store_true")
    p.add_argument("--make-only", action="store_true")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--threads", type=int, default=3)
    p.add_argument("--batch", type=int, default=24)
    run(p.parse_args())
