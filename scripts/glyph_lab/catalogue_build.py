"""Verify the strongest independent KAGE candidates together in complete fonts.

No production catalogue is written. A candidate must survive a combined
rebuild, including all unchanged CFF programs and the exact GJ audit cohort.
"""

import argparse
from collections import Counter
from pathlib import Path

from catalogue_pool import SCALES, VIEW, decide, entries, settings, style_id
from catalogue_quality import (
    FACES,
    LINKS,
    TYPES,
    aggregate,
    baseline,
    differences,
    execute,
)
from comparison import read
from edit_proof import book
from fidelity import Master
from metrics import save_json
from prepare import digest
from quality import SIZES
from scale_data import teach
from style_review import STYLES
from terminal_data import source
from terminal_review import generate

LABELS = {
    "terminal": "終端の形",
    "entry": "始筆の形",
    "group": "筆画の組み直し",
    "stem": "縦画の傾き",
    "extent": "端点の位置",
    "append": "一画の復元",
    "join": "画の接続",
    "width": "画の太さ",
    "widths": "複数の画の太さ",
    "continuation": "画の延長",
    "gesture": "点と曲線の復元",
}


def rank(r):
    d = r["variation"]["legacy"]
    return (
        -d["p1_count"],
        -d["joins"] - d["breaks"],
        min(r["independent"]["400"]["deltas"].values()),
        d["iou"],
        r["kind"],
    )


def repair(r):
    """Require matching locations, including on every changed web view."""
    flags = r["gates"]
    if (
        flags["invariant"]
        or not r["qualified"]
        or not all(flags[k] for k in ("all", "identity", "transfer"))
    ):
        return False
    tests = r["independent"].values()
    if any(row["unsupported"] for row in tests):
        return False
    return any(row["restored"] for row in tests) or any(
        r["variation"][f][k] < 0 for f in FACES for k in (*TYPES, *LINKS)
    )


def repair_rank(r):
    return tuple(
        -sum(r["variation"][f][k] for k in terms)
        for terms in (TYPES, LINKS)
        for f in ("mincho", "legacy", "gothic")
    ) + rank(r)


def counter_review(records):
    """Diagnostic only. Include unsupported local changes to expose tradeoffs."""
    winners = {}

    def score(r):
        checks = r["independent"]
        missed = [len(d["unsupported"]) for d in checks.values()]
        return (
            -len(checks["400"]["unsupported"])
            - len(checks["chrome_400"]["unsupported"]),
            -sum(missed),
            r["qualified"],
            repair_rank(r),
        )

    for r in records:
        flags = decide(r)
        if flags != r["gates"] or r["approved"]:
            raise ValueError("changed diagnostic data")
        if (
            r["cursive"]
            or not all(flags[k] for k in ("all", "identity", "transfer"))
            or not any(r["variation"]["mincho"][k] < 0 for k in TYPES)
        ):
            continue
        key = r["id"]
        if key not in winners or score(r) > score(winners[key]):
            winners[key] = r
    return sorted(winners.values(), key=score, reverse=True)


def shortlist(records, *, recovery=False):
    score = repair_rank if recovery else rank
    winners = {}
    for r in records:
        flags = decide(r)
        if flags != r["gates"] or r["approved"]:
            raise ValueError("changed acceptance criteria")
        eligible = repair(r) if recovery else flags["retained"]
        if recovery and "evidence" in r and eligible != r["evidence"]["review"]:
            raise ValueError("different recovery criteria")
        if not eligible:
            continue
        if r["id"] not in winners or score(r) > score(winners[r["id"]]):
            winners[r["id"]] = r
    return sorted(winners.values(), key=score, reverse=True)


def joint(doc, items):
    proposals = {r["id"]: r for r in items}
    if len(proposals) != len(items):
        raise ValueError("multiple edits of one definition")
    lines = [
        (r["id"], proposals.get(r["id"], {}).get("candidate", r["program"]))
        for r in doc["rows"]
    ]
    new = execute(lines, intrinsic=True)
    for a, b in zip(doc["rows"], new["rows"], strict=True):
        if a["id"] not in proposals:
            if a != b:
                raise ValueError(f"unexpected change to {a['id']}")
            continue
        item = proposals[a["id"]]
        if a["program"] != item["original"] or differences(a, b) != item["variation"]:
            raise ValueError("combined edit differs from the isolated proposal")
        caption = LABELS[item["kind"]]
        if "pen" in item:
            caption = f"{item['pen'] + 1}画目　{caption}"
        if "pens" in item:
            caption = "、".join(str(k + 1) for k in item["pens"]) + "画目　" + caption
        if item.get("diagnostic"):
            bad = sum(len(v["unsupported"]) for v in item["independent"].values())
            caption += f"　領域の対応に懸念 {bad} 条件"
        item.update(
            before=a["legacy"]["naturalness"],
            after=b["legacy"]["naturalness"],
            group="stable" if item["gates"]["invariant"] else "changes",
            caption=caption,
        )
    if any(n["target_count"] != len(lines) for n in new["intrinsic"].values()):
        raise ValueError("wrong audit cohort")
    before, after = aggregate(doc), aggregate(new)
    if before["cursive"] != after["cursive"]:
        raise ValueError("a cursive glyph was edited")
    for face in FACES:
        a, b = before["all"][face], after["all"][face]
        if b["p0_count"] or any(
            b[k] > a[k]
            for k in (
                "p1_count",
                "missing_marks",
                "new_counters",
                "opened_counters",
                "breaks",
                "joins",
            )
        ):
            raise ValueError("structural regression in combined font")
        if face != "gothic" and b["iou"] < a["iou"]:
            raise ValueError("lower reference agreement")
    return new, {"before": before, "after": after}


def pool_items(root,name,*,width=False,extended=False):
    directory = root / "catalogue" / name
    path = directory / "controls.json"
    doc = read(path)
    groups = list(doc["inputs"]["sources"])
    if doc["inputs"] != settings(root, groups):
        raise ValueError("stale measurements")
    for row, check in zip(doc["cases"], entries(root, groups), strict=True):
        if any(row[k] != v for k, v in check.items()):
            raise ValueError("changed proposal")
    records = list(doc["cases"])
    sources = {"controls": digest(path)}
    if width or extended:
        from weight_controls import GROUP, read_all

        records.extend(read_all(root))
        sources["width"] = digest(root / GROUP / "controls/audit.json")
    if extended:
        from additional import TARGETS, all_checks

        for k in TARGETS:
            records.extend(all_checks(root, k))
            sources[k] = digest(root / k / "controls/audit.json")
    return path,records,sources


def run(root, name, *, width=False, recovery=False, extended=False, diagnostic=False):
    path,records,sources=pool_items(root,name,width=width,extended=extended)
    directory=path.parent
    if (recovery or extended) and name != "complete":
        raise ValueError("structural review requires regional comparisons")
    if diagnostic:
        if not extended or recovery:
            raise ValueError("expected --extended with the counter diagnostic")
        items = counter_review(records)
        for item in items:
            item["diagnostic"] = True
    elif extended:
        # Prioritise a proven repair when two different safe candidates
        # compete for the same glyph. Never combine untested edit strings.
        pool = shortlist(records, recovery=True)
        fixed = {r["id"] for r in pool}
        items = pool + [r for r in shortlist(records) if r["id"] not in fixed]
    else:
        items = shortlist(records, recovery=recovery)
    if not items:
        raise ValueError("no candidates passed")
    folder = directory / (
        "counters"
        if diagnostic
        else "extended"
        if extended
        else "repairs"
        if recovery
        else "ranked"
        if width
        else "draft"
    )
    publish_local(root,folder,items,path,sources,recovery=recovery,extended=extended,diagnostic=diagnostic)


def publish_local(root,folder,items,path,sources,*,recovery=False,extended=False,diagnostic=False,note="",heading=None):
    if not items:
        raise ValueError("no proposals to include")
    folder.mkdir(exist_ok=False)
    rows, original, deps, ref = source(root, "gj")
    teacher = Master(ref, [rows[r["master"]] for r in items])
    changed = list(original)
    for r in items:
        j = r["master"]
        if (
            r["id"] != rows[j]["id"]
            or original[j] != r["original"]
            or original[j] == r["candidate"]
        ):
            raise ValueError("incorrect substitution")
        changed[j] = r["candidate"]
    print("draft", len(items), Counter(r["kind"] for r in items), flush=True)
    result, audit = joint(baseline(root), items)
    save_json(folder / "report.json", result)
    save_json(folder / "summary.json", audit)
    print("joint", audit["after"]["all"]["legacy"], flush=True)
    fonts = {}
    for style in STYLES:
        key = style_id(style)
        old = [r["transfer"][key] for r in items]
        masks, fonts[key] = generate(
            folder, items, original, changed, deps, style, teacher
        )
        if old != [r["transfer"][key] for r in items]:
            raise ValueError("unexpected change at a transfer size")
        if key == "400":
            preview = masks
    save_json(
        folder / "proposals.json",
        {
            "inputs": digest(path),
            "sources": sources,
            "glyphs": len(rows),
            "ids": [r["id"] for r in rows],
            "items": items,
            "groups": dict(Counter(r["group"] for r in items)),
            "fonts": fonts,
            "audit": digest(folder / "report.json"),
            "summary": digest(folder / "summary.json"),
        },
    )
    intro = (
        f"FreeType {len(SCALES)} サイズと Chrome {len(VIEW)} サイズで4書体の構造を比較。"
        "各候補を全字フォントに戻し、他の字の輪郭も検査しました。採否は未決定です。"
    )
    if recovery or extended and not diagnostic:
        intro += " 原字と比べて領域の対応が保たれる変更を抽出しました。接続や穴の変化には確認が必要です。"
    title = "文選の接続・穴の修正候補" if recovery else "文選の修正候補"
    if diagnostic:
        title = "文選明朝の穴の変化を調べる試験"
        intro += " 明朝の穴の監査値が改善した例です。領域の対応やモデルの判定に懸念が残る案を含み、採用対象からは分離しています。"
    book(folder, items, preview, {s: teach(teacher, s) for s in SIZES}, heading or title, intro+note)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("name", choices=("first", "lines", "all", "recheck", "complete"))
    p.add_argument("--width", action="store_true")
    p.add_argument("--recovery", action="store_true")
    p.add_argument("--extended", action="store_true")
    p.add_argument("--diagnostic", action="store_true")
    a = p.parse_args()
    run(
        a.root,
        a.name,
        width=a.width,
        recovery=a.recovery,
        extended=a.extended,
        diagnostic=a.diagnostic,
    )
