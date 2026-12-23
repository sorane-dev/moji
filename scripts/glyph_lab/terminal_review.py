"""Rebuild a complete private specimen with at most one terminal change per ID.

Compare actual CFF bytecode and coverage at every original scale. Also retain
negative results at unseen scales, before applying any stricter review filter.
An improved distance to another typeface is not an approval of a glyph.
"""

import argparse
from collections import Counter
from pathlib import Path

import freetype as ft
import numpy as np
from comparison import read
from fidelity import Master
from metrics import iou, save_json
from outline import set_origin
from prepare import CATALOG, digest, render
from quality import SIZES, metrics
from replay_specimen import programs as bytecode
from review_board import atlas, write
from scale_data import INTERMEDIATE, teach
from style_review import STYLES, audit, family
from terminal_data import alternatives, source
from terminal_proof import records


def gain(row, s):
    return row["faces"]["400"]["sizes"][str(s)]["iou"]


def choose(candidates, jitter):
    pools = {}
    for key, records_for_model in candidates.items():
        for row in records_for_model:
            if not row["safe"]:
                continue
            j = row["trial"]
            current = pools.setdefault(
                j, {**row, "models": [], "jitter": bool(jitter[j])}
            )
            if any(
                row[k] != current[k]
                for k in ("id", "prior", "new", "faces", "master", "pen")
            ):
                raise ValueError("mismatched terminal evidence")
            current["models"].append(key)

    def rank(row):
        return (
            -len(row["models"]) - int(row["jitter"]),
            -min(gain(row, 128), gain(row, 256)),
            -min(row["evidence"]),
            row["trial"],
        )

    winners = {}
    for row in sorted(pools.values(), key=rank):
        winners.setdefault(row["id"], row)
    return list(winners.values())


def splice(rows, programs, chosen):
    after = list(programs)
    proposals = []
    for r in chosen:
        i = r["master"]
        k = r["pen"]
        line = programs[i]
        a, b, _ = alternatives(line, k)
        change = b if a == line else a
        if (
            rows[i]["id"] != r["id"]
            or line not in [a, b]
            or line.split("$")[k] != r["prior"]
            or change.split("$")[k] != r["new"]
            or after[i] != line
        ):
            raise ValueError("source terminal has changed")
        after[i] = change
        proposals.append(
            {**r, "original": line, "candidate": change, "approved": False}
        )
    return after, proposals


def capture(face, ids, s):
    set_origin(face, s)
    views = []
    clips = []
    for i in ids:
        outside = []
        raw = render(face, face.get_char_index(0xF0000 + int(i)), s, outside)
        views.append(raw)
        clips.append(bool(outside))
    return np.stack(views), clips


def hold(base, changed, teacher, ids, style, rows):
    a = ft.Face(str(base))
    b = ft.Face(str(changed))
    for row in rows:
        row.setdefault("transfer", {})[style] = {
            "changed": [],
            "lost": [],
            "clipped": [],
            "deltas": [],
        }
    for s in INTERMEDIATE:
        x, u = capture(a, ids, s)
        y, v = capture(b, ids, s)
        ref = teach(teacher, s) if style == "400" else None
        for i, row in enumerate(rows):
            info = row["transfer"][style]
            t = metrics(x[i], y[i])
            for k in ("changed", "lost"):
                if t[k]:
                    info[k].append(s)
            if u[i] or v[i]:
                info["clipped"].append(s)
            if ref is not None:
                info["deltas"].append(iou(ref[i], y[i]) - iou(ref[i], x[i]))


def stable(row):
    return all(not v["changed"] and not v["clipped"] for v in row["transfer"].values())


def retains(row):
    return min(row["transfer"]["400"]["deltas"]) >= 0


def generate(dest, items, original, changed, deps, style, teacher):
    key = "gothic" if style[1] else str(style[0])
    ids = np.array([x["master"] for x in items])
    keep = np.ones(len(original), bool)
    keep[ids] = False
    saved = []
    files = []
    meta = {}
    tiles0 = prior = None
    for tag, lines in (("before", original), ("after", changed)):
        path = dest / f"{key}-{tag}.otf"
        tiles, size, over = family(lines, deps, style, path)
        if any(set(ids + 1) & set(v) for v in over.values()):
            raise ValueError("new clipped candidate")
        info = bytecode(path, range(len(lines)))
        meta[tag] = {"bytes": size, "sha256": digest(path), "clip": over}
        if saved:
            if any(not np.array_equal(tiles[s][keep], tiles0[s][keep]) for s in SIZES):
                raise ValueError("untouched glyph changed raster")
            if meta["before"]["clip"] != over:
                raise ValueError("changed clipping")
            altered = [
                i for i, (a, b) in enumerate(zip(info, prior, strict=True)) if a != b
            ]
            if set(altered) - set(ids) or (key == "400" and set(altered) != set(ids)):
                raise ValueError("unexpected CFF difference")
            meta["different"] = altered
        else:
            prior = info
            tiles0 = tiles
        saved.append({s: tiles[s][ids] for s in SIZES})
        files.append(path)
    hold(*files, teacher, ids, key, items)
    print(key, len(items), len(meta["different"]), flush=True)
    return saved, meta


def tab(row, n):
    if row["cursive"]:
        return "cursive"
    if not stable(row) or not retains(row):
        return "shift"
    if row["jitter"] and len(row["models"]) == n:
        return "agree"
    return "single"


def review(dest, items, preview, ref, order):
    a, b = preview["400"]
    folder = dest / "review"
    folder.mkdir()
    groups = {}
    for key, title in (
        ("agree", "再検査を通過・モデル一致"),
        ("single", "再検査を通過・一部一致"),
        ("shift", "別サイズで変化"),
        ("cursive", "崩し字候補"),
    ):
        idx = [i for i, r in enumerate(items) if r["group"] == key]
        if not idx:
            continue
        for s in SIZES:
            atlas(folder, key, 0, s, a[s][idx], b[s][idx], ref[s][idx])
        entries = []
        for j, i in enumerate(idx):
            r = items[i]
            sizes = sorted(
                {s for v in r["transfer"].values() for s in v["changed"] + v["clipped"]}
            )
            label = "横画の終端" if r["operator"] == "uroko" else "縦画の終端"
            details = (
                "追加の9サイズでも構造維持"
                if not sizes
                else "追加検査で構造変化または枠外 "
                + ", ".join(map(str, sizes))
                + " px"
            )
            if not retains(r):
                details += "　追加サイズで原字との一致度が低下"
            entries.append(
                {
                    "index": j,
                    "cursive": r["cursive"],
                    "id": r["id"].upper(),
                    "caption": f"{label}　{r['pen'] + 1}画目　{r['from']} → {r['to']}",
                    "status": f"256px 濃淡IoU　+{100 * gain(r, 256):.3f} ポイント",
                    "note": f"{details}。変更前 {r['prior']}　変更後 {r['new']}。",
                }
            )
        count = sum(items[i]["jitter"] for i in idx)
        avg = np.mean([gain(items[i], 256) for i in idx])
        groups[key] = {
            "title": title,
            "known": False,
            "rows": entries,
            "stats": [
                ["候補", f"{len(idx)} 字"],
                ["位置ずれ学習でも一致", f"{count} 字"],
                ["4書体 × 4サイズ", "全件で構造維持"],
                ["平均濃淡IoUの差・256px", f"+{100 * avg:.3f} pt"],
            ],
            "labels": ["現行・明朝400", "終端の変更案", "濃淡差", "原字 acgjm"],
            "intro": "現行の文選明朝で、筆画の終端だけを変更した試作です。別書体の原字との距離は字形の正誤やデザインの良否を保証しません。全案未承認です。",
            "foot": "明朝300・400・700とゴシック400で、黒い部分と穴の対応を比較しました。追加検査は "
            + "、".join(map(str, INTERMEDIATE))
            + " px。原字との一致度は明朝400で計測しました。",
        }
    write(
        folder,
        {"title": "文選明朝の終端を比較する", "model": "terminal", "groups": groups},
        order,
    )


def build(root, label, keys):
    dest = root / "terminals" / label
    if not label.isalnum() or not keys or len(set(keys)) != len(keys):
        raise ValueError("invalid model set")
    docs = {k: records(root, k) for k in keys}
    jitter = root / "terminals/jitter.npz"
    if read(jitter.with_suffix(".json"))["scores"] != digest(jitter):
        raise ValueError("changed jitter scores")
    with np.load(jitter, allow_pickle=False) as z:
        selected = choose(
            {k: v["rows"] for k, v in docs.items()}, z["augmented_augmented"]
        )
    if not selected:
        raise ValueError("no candidates")
    rows, lines, deps, font = source(root, "gj")
    changed, items = splice(rows, lines, selected)
    teacher = Master(font, [rows[r["master"]] for r in items])
    guide = {s: teach(teacher, s) for s in SIZES}
    checks = audit([[r["original"], r["candidate"]] for r in items], deps, guide)
    if any(
        not v["safe"] or v["faces"] != r["faces"] or v["after"] != r["after"]
        for r, v in zip(items, checks, strict=True)
    ):
        raise ValueError("stale measurements")
    dest.mkdir(exist_ok=False)
    meta = {}
    preview = {}
    for style in STYLES:
        k = "gothic" if style[1] else str(style[0])
        preview[k], meta[k] = generate(
            dest, items, lines, changed, deps, style, teacher
        )
        a, b = preview[k]
        for i, r in enumerate(items):
            for s in SIZES:
                if metrics(a[s][i], b[s][i])["changed"]:
                    raise ValueError("font structure changed")
                if k == "400" and iou(guide[s][i], b[s][i]) - iou(
                    guide[s][i], a[s][i]
                ) != gain(r, s):
                    raise ValueError("font ink changed")
    for r in items:
        r["group"] = tab(r, len(keys))
    saved = dest / "proposals.json"
    counts = dict(Counter(r["group"] for r in items))
    save_json(
        saved,
        {
            "glyphs": len(lines),
            "ids": [v["id"] for v in rows],
            "models": keys,
            "count": len(items),
            "groups": counts,
            "jitter": digest(jitter),
            "catalog": digest(CATALOG),
            "fonts": meta,
            "measurements": {
                k: digest(root / f"terminals/{k}/safeguards.json") for k in keys
            },
            "additional": list(INTERMEDIATE),
            "stable": sum(stable(v) for v in items),
            "retains": sum(retains(v) for v in items),
            "items": items,
        },
    )
    print(counts, flush=True)
    review(dest, items, preview, guide, digest(saved))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("label")
    p.add_argument(
        "models", nargs="+", choices=("trees", "paired", "second", "context", "guide")
    )
    a = p.parse_args()
    build(a.root, a.label, a.models)
