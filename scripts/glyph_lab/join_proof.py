"""Check GJ line-merge proposals by compiling their full KAGE context.

Merging two strokes can legitimately reconnect two ink islands. Keep such
changes apart from structure-preserving proposals. The restricted comparison
font contains only isolated changes with positive local and global evidence
and no new naturalness findings. No catalogue is written.
"""

import argparse
from collections import Counter
from pathlib import Path
from time import monotonic

import numpy as np
from comparison import read
from fidelity import Master
from join_data import SCALES, crop, dataset, disputed, replace, source
from join_study import RATE, results
from metrics import save_json
from outline import compile_otf
from prepare import CATALOG, digest
from quality import SIZES
from review_board import atlas, write
from scale_data import INTERMEDIATE, teach
from style_review import STYLES, audit
from terminal_proof import hashes
from terminal_review import gain, generate, retains, stable

CHUNK = 128
EXPLORATORY = 0.025


def options(r):
    """Candidate vocabulary only. Acceptance is decided from measured masks."""
    line = r["joined"]
    _a, _b = r["from"]
    parts = line.split(":")
    k = r["axis"]
    styles = (0, 2) if not k else (0, 4)
    ends = list(dict.fromkeys([int(parts[2]), *styles]))
    # Preserve the direct candidate, also try collinear projections of
    # displaced endpoints. Never alter either outer longitudinal coordinate.
    j = 4 - k
    u, v = float(parts[j]), float(parts[j + 2])
    levels = [None]
    if abs(v - u) <= 9 and v != u:
        levels.extend([u, v, (u + v) * 0.5])
    for w in levels:
        for end in ends:
            p = parts.copy()
            p[2] = str(end)
            if w is not None:
                p[j] = p[j + 2] = f"{w:.2f}".rstrip("0").rstrip(".")
            yield ":".join(p)


def agreement(a, b, guide, spans):
    x, y = spans.reshape(-1, 2, 2).mean(1).T
    values = []
    for s in SCALES:
        weight = disputed(spans, s).astype(np.float32) / 255
        src, dst, ref = [crop(t[s], x, y).astype(np.float32) for t in (a, b, guide)]
        normalized = (weight * np.abs(src - dst)).sum((1, 2))
        saved = (weight * (np.abs(src - ref) - np.abs(dst - ref))).sum((1, 2))
        values.append(
            np.where(normalized >= 64, saved / np.maximum(1, normalized), -1.0)
        )
    return np.column_stack(values)


def pool(root, method, expand):
    _, records, ids = dataset(root, "gj")
    data, report = results(root, method)
    scores = data["gj"]
    limits = report["results"]["calibration"]["points"]
    rows, programs, deps, ref = source(root, "gj")
    if ids != [r["id"] for r in rows] or len(records) != len(scores):
        raise ValueError("wrong glyph order")
    candidates = []
    for j, r in enumerate(records):
        if not r["valid"] or scores[j] <= limits[str(EXPLORATORY)]["threshold"]:
            continue
        i = r["master"]
        original = programs[i]
        if [original.split("$")[r[k]] for k in ("i", "j")] != r["from"]:
            raise ValueError("bad pair mapping")
        for line in dict.fromkeys(options(r)) if expand else [r["joined"]]:
            alternative = replace(original, r["i"], r["j"], line)
            candidates.append(
                {
                    "id": ids[i],
                    "master": i,
                    "trial": j,
                    "axis": r["axis"],
                    "cursive": rows[i]["cursive"],
                    "approved": False,
                    "pair": [r["i"], r["j"]],
                    "span": r["span"],
                    "score": float(scores[j]),
                    "prior": r["from"],
                    "new": line,
                    "fixed": line == r["joined"],
                    "original": original,
                    "candidate": alternative,
                    "strong": bool(scores[j] > limits[str(RATE)]["threshold"]),
                }
            )
    return candidates, rows, deps, ref


def gains(r):
    return [gain(r, s) for s in SCALES]


def classify(info):
    area = info["faces"]["400"]["sizes"]
    info["guides"] = bool(min(info["agreement"]) > 0 and min(gains(info)) > 0)
    info["preserve"] = all(
        not s["clipped"] and not s["lost"]
        for f in info["faces"].values()
        for s in f["sizes"].values()
    )
    info["primary"] = bool(
        info["grammar"]
        and info["preserve"]
        and info["pixels"]
        and info["guides"]
        and all(
            s["missing"] <= 0 and (s["before"] or not s["after"]) for s in area.values()
        )
    )
    return info


def config(root, key, expand):
    return {
        "classifier": digest(root / f"joins/{key}.json"),
        "catalog": digest(CATALOG),
        "tools": hashes(root, "trees"),
        "models": key,
        "expanded": expand,
        "rate": RATE,
        "exploratory": EXPLORATORY,
    }


def screen(root, key, expand):
    started = monotonic()
    pool_items, rows, deps, ref = pool(root, key, expand)
    dest = root / f"joins/{key}-{'variants' if expand else 'plain'}"
    dest.mkdir(exist_ok=False)
    reports = []
    for i in range(0, len(pool_items), CHUNK):
        batch = pool_items[i : i + CHUNK]
        source_font = Master(ref, [rows[r["master"]] for r in batch])
        reference = {s: teach(source_font, s) for s in SCALES}
        lines = [p for r in batch for p in (r["original"], r["candidate"])]
        ink, _, _clips = compile_otf(
            {"glyphs": lines, "dependencies": deps, "weight": 400}, SCALES
        )
        score = agreement(
            {s: v[::2] for s, v in ink.items()},
            {s: v[1::2] for s, v in ink.items()},
            reference,
            np.asarray([r["span"] for r in batch]),
        )
        accepted = np.flatnonzero(score.min(1) > 0)
        if not len(accepted):
            continue
        chosen = [batch[j] for j in accepted]
        target = Master(ref, [rows[r["master"]] for r in chosen])
        pairs = [[v["original"], v["candidate"]] for v in chosen]
        guard = audit(pairs, deps, {s: teach(target, s) for s in SIZES})
        for pos, v, t in zip(accepted, chosen, guard, strict=True):
            reports.append(classify({**v, "agreement": score[pos].tolist(), **t}))
        if i % (CHUNK * 4) == 0:
            print(
                key,
                i + len(batch),
                len(pool_items),
                len(reports),
                sum(x["primary"] for x in reports),
                round(monotonic() - started, 1),
                flush=True,
            )
    counts = Counter(
        k
        for r in reports
        for k in ("guides", "grammar", "preserve", "primary", "safe")
        if r[k]
    )
    doc = {
        "config": config(root, key, expand),
        "trials": len({r["trial"] for r in pool_items}),
        "tested": len(pool_items),
        "totals": dict(counts),
        "measured": len(reports),
        "rows": reports,
    }
    save_json(dest / "safeguards.json", doc)
    print(
        key,
        expand,
        len(reports),
        counts,
        len({r["id"] for r in reports if r["primary"]}),
        flush=True,
    )


def select(reports):
    by_id = {}
    for r in reports:
        if r["primary"]:
            by_id.setdefault(r["id"], []).append(r)

    def rank(r):
        return (r["strong"], min(gains(r)), r["stable"], r["fixed"], r["score"])

    return sorted([max(v, key=rank) for v in by_id.values()], key=rank, reverse=True)


def tab(row):
    if row["cursive"]:
        return "cursive"
    if not row["strong"]:
        return "low"
    if not retains(row) or any(
        v["lost"] or v["clipped"] for v in row["transfer"].values()
    ):
        return "transfer"
    return "stable" if row["stable"] and stable(row) else "changes"


def proof(root, key, expand):
    rows, original, deps, ref = source(root, "gj")
    dest = root / f"joins/{key}-{'variants' if expand else 'plain'}"
    doc = read(dest / "safeguards.json")
    if doc["config"] != config(root, key, expand):
        raise ValueError("changed proposals")
    items = select(doc["rows"])
    if not items:
        print("no eligible merges", flush=True)
        return
    teacher = Master(ref, [rows[r["master"]] for r in items])
    guide = {s: teach(teacher, s) for s in SIZES}
    changed = list(original)
    for r in items:
        if original[r["master"]] != r["original"]:
            raise ValueError("changed original")
        changed[r["master"]] = r["candidate"]
    meta = {}
    for style in STYLES:
        tag = "gothic" if style[1] else str(style[0])
        view, meta[tag] = generate(dest, items, original, changed, deps, style, teacher)
        if tag == "400":
            preview = view
    for r in items:
        r["group"] = tab(r)
    file = dest / "proposals.json"
    counts = dict(Counter(r["group"] for r in items))
    save_json(
        file,
        {
            "classifier": key,
            "inputs": digest(dest / "safeguards.json"),
            "glyphs": len(rows),
            "ids": [r["id"] for r in rows],
            "items": items,
            "groups": counts,
            "fonts": meta,
        },
    )
    print(counts, flush=True)
    folder = dest / "review"
    folder.mkdir()
    groups = {}
    for g, title in (
        ("stable", "構造を維持"),
        ("changes", "つながりが変化"),
        ("transfer", "追加検査で差"),
        ("low", "探索候補"),
        ("cursive", "崩し字候補"),
    ):
        positions = [i for i, r in enumerate(items) if tab(r) == g]
        if not positions:
            continue
        for s in SIZES:
            atlas(
                folder,
                g,
                0,
                s,
                preview[0][s][positions],
                preview[1][s][positions],
                guide[s][positions],
            )
        entries = []
        for i, j in enumerate(positions):
            r = items[j]
            k, l = r["pair"]
            tag = "縦画" if r["axis"] else "横画"
            note = (
                "追加9サイズでも原字との濃淡IoUを維持"
                if retains(r)
                else "追加サイズで原字との一致度が低下"
            )
            warning = sorted(
                {s for d in r["transfer"].values() for s in d["lost"] + d["clipped"]}
            )
            if warning:
                note += "。部分消失または枠外 " + ", ".join(map(str, warning)) + " px"
            entries.append(
                {
                    "index": i,
                    "id": r["id"].upper(),
                    "cursive": r["cursive"],
                    "caption": f"{tag}　{k + 1}画目・{l + 1}画目を統合",
                    "status": f"256px 濃淡IoU　+{100 * gain(r, 256):.3f} ポイント",
                    "note": note
                    + "。変更前 "
                    + " ／ ".join(r["prior"])
                    + "　変更後 "
                    + r["new"]
                    + "。",
                }
            )
        group = [items[j] for j in positions]
        summary = sum(r["before"]["p1_count"] - r["after"]["p1_count"] for r in group)
        groups[g] = {
            "title": title,
            "known": False,
            "rows": entries,
            "intro": "2本の線を1本にまとめた未承認の案です。別書体の原字との距離が縮んでも、意図的な切れ目をつないだ可能性があります。公開カタログは変更していません。",
            "labels": ["現行・明朝400", "統合案", "濃淡差", "原字 acgjm"],
            "stats": [
                ["候補", f"{len(entries)} 字"],
                ["追加9サイズで一致度維持", f"{sum(retains(r) for r in group)} 字"],
                ["P1の減少", f"{summary} 件"],
                [
                    "平均濃淡IoUの差・256px",
                    f"+{100 * np.mean([gain(r, 256) for r in group]):.3f} pt",
                ],
            ],
            "foot": "明朝300・400・700とゴシック400で検査しました。追加検査は "
            + "、".join(map(str, INTERMEDIATE))
            + " px。探索候補はモデルの判定基準を緩めたものです。",
        }
    write(
        folder,
        {"title": "文選明朝の分断画を比較する", "model": "terminal", "groups": groups},
        digest(file),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("key", choices=("trees", "paired", "mean"))
    parser.add_argument("--expand", action="store_true")
    parser.add_argument("--proof-only", action="store_true")
    a = parser.parse_args()
    if not a.proof_only:
        screen(a.root, a.key, a.expand)
    proof(a.root, a.key, a.expand)
