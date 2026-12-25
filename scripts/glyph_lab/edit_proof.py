"""Private, reproducible screening of single-glyph KAGE proposals.

Local reference evidence, structural preservation and counterfactual
confidence are separate quantities. The shortlist does not imply approval.
"""

from collections import Counter
from time import monotonic

import numpy as np
from comparison import read
from fidelity import Master
from highres import ACGJM
from join_proof import classify
from metrics import save_json
from outline import compile_otf
from prepare import CATALOG, ROOT, digest
from quality import SIZES
from review_board import atlas, write
from scale_data import INTERMEDIATE, teach
from style_review import AUDITOR, STYLES, audit
from terminal_data import SCALES, source
from terminal_review import gain, generate, retains, stable

CHUNK = 96
GROUPS = (
    ("stable", "構造を維持"),
    ("changes", "つながりが変化"),
    ("transfer", "追加検査で差"),
    ("low", "探索候補"),
    ("cursive", "崩し字候補"),
)


def materials():
    return {
        "catalogue": digest(CATALOG),
        "guide": digest(ACGJM),
        "auditor": digest(AUDITOR),
        "compiler": digest(ROOT / "target/release/examples/glyph_lab_otf"),
        "styles": [
            digest(ROOT / f"presets/{x}.json")
            for x in ("mincho-v10-bunsen", "gothic-v7-bunsen")
        ],
        "sizes": list(SIZES),
        "transfer": list(INTERMEDIATE),
    }


def local(a, b, guide, region):
    """Improvement restricted to the disputed portion of the stroke."""
    out = []
    for s in SCALES:
        original = a[s].astype(np.float32)
        changed = b[s].astype(np.float32)
        reference = guide[s].astype(np.float32)
        roi = region(s)
        if (
            original.shape != changed.shape
            or original.shape != reference.shape
            or original.shape != roi.shape
        ):
            raise ValueError("misaligned local reference")
        amount = (roi * np.abs(changed - original)).sum((1, 2))
        delta = (
            roi * (np.abs(original - reference) - np.abs(changed - reference))
        ).sum((1, 2))
        out.append(np.where(amount >= 127.5, delta / np.maximum(amount, 1), -1.0))
    return np.column_stack(out)


def qualify(original, changed, flags):
    primary = flags["faces"]["400"]["sizes"]
    if original == changed:
        return False
    return all(
        x["missing"] <= 0 and (x["before"] or not x["after"]) for x in primary.values()
    )


def screen(root, folder, proposals, config, mask):
    started = monotonic()
    rows, original, deps, ref = source(root, "gj")
    if any(
        r["original"] != original[r["master"]] or r["id"] != rows[r["master"]]["id"]
        for r in proposals
    ):
        raise ValueError("unexpected input identity")
    folder.mkdir(parents=True, exist_ok=False)
    reports = []
    for i in range(0, len(proposals), CHUNK):
        batch = proposals[i : i + CHUNK]
        teacher = Master(ref, [rows[r["master"]] for r in batch])
        guide = {s: teach(teacher, s) for s in SIZES}
        flat = [p for r in batch for p in (r["original"], r["candidate"])]
        ink, _, _ = compile_otf(
            {"glyphs": flat, "dependencies": deps, "weight": 400}, SIZES
        )
        a = {s: v[::2] for s, v in ink.items()}
        b = {s: v[1::2] for s, v in ink.items()}
        merits = local(a, b, guide, lambda s, batch=batch: mask(batch, s))
        # Only materialize the expensive full audit for positive local and
        # global evidence at both primary text and display sizes.
        active = merits.min(1) > 0
        for s in SIZES:
            for polar in (False, True):
                v, u, y = (z[s] >= 128 if polar else z[s] for z in (a, b, guide))

                def sim(t, y=y):
                    return np.minimum(y, t).sum((1, 2)) / np.maximum(
                        1, np.maximum(y, t).sum((1, 2))
                    )

                active &= sim(u) + 1e-12 >= sim(v)
        selected = np.flatnonzero(active)
        if len(selected):
            picked = [batch[k] for k in selected]
            pairs = [[r["original"], r["candidate"]] for r in picked]
            full = audit(pairs, deps, {s: v[selected] for s, v in guide.items()})
            for k, z, t in zip(selected, picked, full, strict=True):
                result = classify({**z, "agreement": merits[k].tolist(), **t})
                if result["primary"] and not qualify(
                    z["original"], z["candidate"], result
                ):
                    raise ValueError("unexpected loss in primary measurements")
                reports.append(result)
        if i % (4 * CHUNK) == 0 or i + len(batch) == len(proposals):
            print(
                folder.name,
                i + len(batch),
                len(proposals),
                len(reports),
                sum(r["primary"] for r in reports),
                round(monotonic() - started, 2),
                flush=True,
            )
    summary = Counter(
        k
        for r in reports
        for k in ("grammar", "safe", "primary", "stable", "preserve")
        if r[k]
    )
    save_json(
        folder / "safeguards.json",
        {
            "config": config,
            "sources": materials(),
            "tests": len(proposals),
            "eligible": len({r["trial"] for r in proposals}),
            "counts": dict(summary),
            "rows": reports,
        },
    )


def rank(r):
    improved = r["before"]["p1_count"] - r["after"]["p1_count"]
    return (
        r["strong"],
        r["stable"],
        improved,
        min(gain(r, s) for s in SCALES),
        r["score"],
    )


def tab(r):
    if r["cursive"]:
        return "cursive"
    if not r["strong"]:
        return "low"
    if not retains(r) or any(f["clipped"] or f["lost"] for f in r["transfer"].values()):
        return "transfer"
    return "stable" if r["stable"] and stable(r) else "changes"


def describe(r, i):
    extra = sorted(
        {v for f in r["transfer"].values() for v in f["lost"] + f["clipped"]}
    )
    msg = "追加9サイズの濃淡IoUを維持" if retains(r) else "追加サイズで濃淡IoUが低下"
    if extra:
        msg += "。部分消失または枠外 " + ", ".join(map(str, extra)) + " px"
    before = " ／ ".join(r["prior"])
    return {
        "index": i,
        "id": r["id"].upper(),
        "caption": r["caption"],
        "cursive": r["cursive"],
        "status": f"256px 濃淡IoU　+{100 * gain(r, 256):.3f} ポイント",
        "note": f"{msg}。変更前 {before}　変更後 {r['new']}。",
    }


def book(folder, items, preview, guide, title, intro):
    dest = folder / "review"
    dest.mkdir()
    groups = {}
    for key, heading in GROUPS:
        idx = [j for j, r in enumerate(items) if r["group"] == key]
        if not idx:
            continue
        group = [items[k] for k in idx]
        for s in SIZES:
            atlas(
                dest, key, 0, s, preview[0][s][idx], preview[1][s][idx], guide[s][idx]
            )
        reduction = sum(r["before"]["p1_count"] - r["after"]["p1_count"] for r in group)
        groups[key] = {
            "title": heading,
            "known": False,
            "rows": [describe(r, i) for i, r in enumerate(group)],
            "intro": intro,
            "labels": ["現行・明朝400", "修正案", "濃淡差", "原字 acgjm"],
            "stats": [
                ["候補", f"{len(group)} 字"],
                ["追加9サイズで一致度維持", f"{sum(map(retains, group))} 字"],
                ["P1の減少", f"{reduction} 件"],
                [
                    "平均濃淡IoUの差・256px",
                    f"+{100 * np.mean([gain(r, 256) for r in group]):.3f} pt",
                ],
            ],
            "foot": "明朝300・400・700とゴシック400で検査。追加検査は "
            + "、".join(map(str, INTERMEDIATE))
            + " px。探索候補はモデルの判定基準を緩めたものです。",
        }
    write(
        dest,
        {"title": title, "model": "terminal", "groups": groups},
        digest(folder / "proposals.json"),
    )


def build(root, folder, config, title, intro):
    report = read(folder / "safeguards.json")
    if report["config"] != config or report["sources"] != materials():
        raise ValueError("changed screening protocol")
    rows, original, deps, ref = source(root, "gj")
    pool = {}
    for r in report["rows"]:
        if r["primary"]:
            pool.setdefault(r["id"], []).append(r)
    items = sorted((max(v, key=rank) for v in pool.values()), key=rank, reverse=True)
    if not items:
        print("No eligible candidates", flush=True)
        return
    teacher = Master(ref, [rows[r["master"]] for r in items])
    changed = list(original)
    for r in items:
        if r["original"] != original[r["master"]] or r["id"] != rows[r["master"]]["id"]:
            raise ValueError("changed intervention identity")
        changed[r["master"]] = r["candidate"]
    fonts = {}
    for style in STYLES:
        face = "gothic" if style[1] else str(style[0])
        view, fonts[face] = generate(
            folder, items, original, changed, deps, style, teacher
        )
        if face == "400":
            preview = view
    for r in items:
        r["group"] = tab(r)
    groups = dict(Counter(r["group"] for r in items))
    save_json(
        folder / "proposals.json",
        {
            "inputs": digest(folder / "safeguards.json"),
            "glyphs": len(rows),
            "ids": [r["id"] for r in rows],
            "items": items,
            "groups": groups,
            "fonts": fonts,
        },
    )
    print(groups, flush=True)
    book(folder, items, preview, {s: teach(teacher, s) for s in SIZES}, title, intro)
