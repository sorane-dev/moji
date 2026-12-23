"""Build a private, offline audit with the actual rasters from each generated font."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from comparison import passed, read
from detail_eval import reference
from fidelity import Master
from highres import ACGJM, IPAMJ, images
from metrics import save_json
from PIL import Image, ImageDraw, ImageFont
from prepare import SOURCES
from quality import SIZES

TEMPLATE = Path(__file__).with_name("gallery.html")
FACE = str(SOURCES / "fonts/NotoSansCJK-Regular.ttc")


def difference(y, x):
    """Colour differences of coverage and highlight binary threshold flips."""
    d = y.astype(np.int16) - x
    miss = np.clip(d * 3, 0, 255)
    extra = np.clip(-d * 3, 0, 255)
    base = 255 - np.minimum(y, x).astype(np.int16) // 4
    color = np.stack([base - extra, base - miss - extra // 2, base - miss], axis=-1)
    color[(y >= 128) & (x < 128)] = [213, 42, 48]
    color[(y < 128) & (x >= 128)] = [0, 102, 190]
    return np.clip(color, 0, 255).astype(np.uint8)


def tiles(path, name, n):
    return {
        s: np.memmap(path / f"{name}-{s}.raw", np.uint8, "r", shape=(n, s, s))
        for s in SIZES
    }


def sources(root, part, label, against="previous"):
    folder = root / label / part
    base = (
        root / "qa"
        if part in ("confirm", "novel", "other_mj", "other_gj", "ivs", "scale_gj")
        else root
    )
    is_master = label.startswith(("master-", "refined-"))
    if is_master:
        base = root
        model = "master/refined" if label.startswith("refined-") else "master"
        folder = root / model / part / label.split("-")[-1]
    is_family = label.startswith(("family-", "routed-"))
    if is_family:
        from family_data import EVAL, open_family
        from family_data import label as name_for
        from family_study import previous as locked

        conditions = {name_for(w): w for w in EVAL}
        if part != "gj" or label[7:] not in conditions:
            raise ValueError("unknown GJ experiment")
        w = conditions[label[7:]]
        folder = (
            root
            / ("paired-family" if label.startswith("routed-") else "family")
            / name_for(w)
        )
    extra = label.startswith("interpolation/")
    if extra:
        folder = root / label
        plan = read(root / "interpolation/selection.json")
        meta = plan["rows"]
    else:
        meta = read(base / part / "manifest.json")["rows"]
    method = read(folder / "summary.json")["winner"]
    if is_family:
        rows, src, _, answers, _, _ = open_family(root)
        if [r["id"] for r in rows] != [r["id"] for r in meta]:
            raise ValueError("different family catalogue")
        baseline, previous = locked(root, w)
        target = answers[w]
        view = "src"
    elif label in ("voting", "cross", "pinned", "scale1", "scale4", "grid1", "grid4"):
        face = Master(ACGJM if part in ("gj", "other_gj", "scale_gj") else IPAMJ, meta)
        target = {s: face.images(s) for s in SIZES}
        src = target[256]
        view = "direct"
        baseline = folder
        previous = "baseline" if label == "voting" else "high"
        if label in ("grid1", "grid4"):
            baseline = root / label.replace("grid", "scale") / part
            previous = read(baseline / "summary.json")["winner"]
        elif label == "scale1":
            baseline = root / "voting" / part
            previous = read(baseline / "summary.json")["winner"]
        elif label == "scale4":
            baseline = root / "scale1" / part
            previous = read(baseline / "summary.json")["winner"]
        elif label == "pinned":
            baseline = root / "cross" / part
            previous = "high"
    elif label in ("projection", "repair", "phase"):
        face = Master(ACGJM if part == "gj" else IPAMJ, meta)
        target = {s: face.images(s) for s in SIZES}
        baseline = base / "fidelity" / part
        previous = "256-previous"
        if against == "projection":
            if part != "gj" or label not in ("repair", "phase"):
                raise ValueError("the projection comparison requires GJ repairs")
            baseline = root / "projection" / part
            previous = "chosen"
        if against == "catalogue":
            if part != "gj" or label not in ("repair", "phase"):
                raise ValueError("expected GJ for the catalogue comparison")
            baseline = root / "repair/gj"
            previous = "catalogue"
        if against == "repair":
            if label != "phase":
                raise ValueError("expected phase study")
            baseline = root / "repair" / part
            previous = "all"
        src = target[256]
        view = "direct"
    elif label.startswith("bridge/"):
        from raster_bridge import data

        _, src, master, _ = data(root, part, label.split("/")[1])
        target = {s: master.images(s) for s in SIZES}
        baseline = folder
        previous = "previous"
        view = "raster"
    elif label.startswith("enhanced/"):
        from enhance_study import dataset

        _, src, master, _ = dataset(root, part, label.split("/")[1])
        target = {s: master.images(s) for s in SIZES}
        baseline = folder
        previous = "refined"
        view = "raster"
    elif label.startswith("restoration/"):
        from restore import inputs

        _, src, master, _ = inputs(root, part, label.split("/")[1])
        target = {s: master.images(s) for s in SIZES}
        baseline = folder
        previous = "native"
        view = "raster"
    elif extra:
        from interpolation import SEMIBOLD
        from prepare import digest
        from weight import actual_master, master_files

        files = {**master_files(root), 600: SEMIBOLD}
        if digest(SEMIBOLD) != plan["semi"]:
            raise ValueError("different Noto master")
        w = int(label.split("/w")[1])
        target = actual_master(files[w], w, meta, SIZES)[0]
        src = actual_master(files[400], 400, meta, [256])[0][256]
        baseline = folder
        previous = "control"
        view = "src"
    elif is_master:
        from master_data import dataset
        from weight import AUDIT

        _, src, _, truth = dataset(root, part)
        slot = AUDIT.index(int(label.split("-")[-1]))
        target = {s: v[:, slot] for s, v in truth.items()}
        view = "src"
        previous = "constrained" if label.startswith("refined-") else "previous"
        baseline = folder
    elif label.startswith("weight-"):
        from weight import reference as targets

        w = int(label[7:])
        plan = read(root / "weights" / "selection.json")["weights"][str(w)]
        target = targets(root, part, w)[0]
        baseline = folder
        previous = "control"
        view = "src"
        src = images(root / part, view, plan["side"])
    else:
        plan = read(root / label / "selection.json")
        target = reference(root, part)[1]
        baseline = folder
        previous = "previous"
        view = plan["view"]
        side = plan["methods"][method]["spec"]["side"]
        src = images(root / part, view, side)
    old = tiles(baseline, previous, len(meta))
    new = tiles(folder, method, len(meta))
    prior = read(baseline / f"{previous}.json")["rows"]
    record = read(folder / f"{method}.json")
    updated = record["rows"]
    costs = record.get("options", {}).get("cost", [0] * len(meta))
    if label in ("repair", "phase", "voting", "scale1", "grid1"):
        limit = read(root / ("qa" if label == "repair" else label) / "selection.json")[
            "thresholds"
        ]["0.97"]
        costs = [int(r > limit) for r in record["risk"]]
        diagnostics = (
            read(folder / "diagnostics.json")
            if (folder / "diagnostics.json").exists()
            else {}
        )
    info = []
    for i, (r, a, b, cost) in enumerate(zip(meta, prior, updated, costs, strict=True)):
        if r["id"] != a["id"] or a["id"] != b["id"]:
            raise ValueError("glyph order mismatch")
        row = {
            "id": r["id"].upper(),
            "group": "崩し字候補"
            if r.get("cursive")
            else "一般"
            if part in ("gj", "other_gj", "scale_gj")
            else f"{r['strokes']}画"
            if "strokes" in r
            else "",
            "before": a["pass"],
            "after": b["pass"],
            "counts": passed(b, False),
            "review": cost > 0,
            "dense": r.get("strokes", 0) >= 24,
            "lost": any(b[str(s)]["lost"] for s in SIZES),
        }
        if label in ("repair", "phase", "voting", "scale1", "grid1"):
            row["corrected"] = bool(record["correction"][i])
            row["risk"] = round(record["risk"][i], 6)
            row["persistent"] = [
                int(s)
                for s, items in diagnostics.items()
                if items["details"].get(r["id"], {}).get("also_at_112_and_144")
            ]
        for s in SIZES:
            k = str(s)
            row[k] = [
                round(a[k]["iou"], 6),
                round(b[k]["iou"], 6),
                b[k]["changed"],
                b[k]["lost"],
                int(b[k]["overflow"]),
                int(a[k]["changed"] or a[k]["overflow"]),
            ]
        info.append(row)
    return info, src, old, new, target, view, method


def atlas(out, src, old, new, truth, i):
    # One image per glyph permits direct file:// use and lazy loading. All
    # four sizes come from the font. Only the difference map adds colour.
    rows = []
    for s in SIZES:
        y, x = truth[s][i], new[s][i]
        strip = np.hstack([255 - old[s][i], 255 - x, 255 - y])
        rows.append(
            np.hstack([np.repeat(strip[:, :, None], 3, axis=2), difference(y, x)])
        )
    canvas = Image.new("RGB", (1280, sum(SIZES)), "white")
    top = 0
    for row in rows:
        canvas.paste(Image.fromarray(row), (0, top))
        top += len(row)
    canvas.paste(Image.fromarray(255 - src[i]), (1024, 0))
    canvas.save(out / f"{i}.png", compress_level=2)


def examples(info):
    """One unfiltered slice, one middle improvement, and diagnosed failures."""
    n = len(info)
    chosen = list(np.linspace(0, n - 1, 4, dtype=int))

    def pick(items):
        items = [i for i in items if i not in chosen]
        if items:
            chosen.append(items[0])

    ordered = sorted(range(n), key=lambda i: info[i]["128"][1] - info[i]["128"][0])
    gains = [i for i in ordered if info[i]["after"] and not info[i]["before"]]
    pick(gains[len(gains) // 2 :])
    pick(i for i in ordered if info[i]["lost"])
    pick(i for i in ordered if info[i]["before"] and not info[i]["after"])
    pick(sorted(range(n), key=lambda i: info[i]["128"][1]))
    for i in ordered:
        if len(chosen) >= 8:
            break
        pick([i])
    return [int(i) for i in chosen]


def sheet(path, title, info, src, old, new, truth, view, idx, baseline="旧方式"):
    direct = view == "direct"
    columns = [baseline, "今回", "原字" if direct else "比較先", "差分"]
    if not direct:
        columns.insert(0, "入力")
    canvas = Image.new("RGB", (168 + len(columns) * 154, 136 + 154 * len(idx)), "white")
    pen = ImageDraw.Draw(canvas)
    heading = ImageFont.truetype(FACE, 21)
    text = ImageFont.truetype(FACE, 15)
    small = ImageFont.truetype(FACE, 13)
    pen.rectangle((0, 0, canvas.width, 48), fill="#14344b")
    pen.text((16, 7), title + "　128 px", font=heading, fill="white")
    pen.text(
        (16, 61),
        "先頭4例は等間隔抽出。後半は改善例や残る課題。",
        font=small,
        fill="#25475d",
    )
    pen.text(
        (canvas.width - 17, 61),
        "赤は墨の不足、青は余分な墨",
        font=small,
        anchor="ra",
        fill="#4f6471",
    )
    for i, c in enumerate(columns):
        pen.text((230 + i * 154, 104), c, font=text, anchor="mm", fill="#173854")
    for r, i in enumerate(idx):
        item = info[i]
        top = 122 + r * 154
        pen.line(
            (15, top - 4, canvas.width - 15, top - 4),
            fill="#c6d5db",
            width=2 if r == 4 else 1,
        )
        pen.text((16, top + 15), item["id"], font=text, fill="#14344b")
        pen.text((16, top + 43), item["group"], font=small, fill="#4e6575")
        a, b = item["128"][:2]
        pen.text((16, top + 68), f"IoU {a:.3f} → {b:.3f}", font=small, fill="#193c58")
        label = (
            "4サイズ一致"
            if item["after"]
            else "領域消失あり"
            if item["lost"]
            else "構造差あり"
        )
        pen.text(
            (16, top + 95),
            label,
            font=small,
            fill="#14785d" if item["after"] else "#b84e34",
        )
        vals = [Image.fromarray(255 - a[128][i]) for a in (old, new, truth)]
        vals.append(Image.fromarray(difference(truth[128][i], new[128][i])))
        if not direct:
            vals.insert(
                0,
                Image.fromarray(255 - src[i]).resize((128, 128), Image.Resampling.BOX),
            )
        for j, tile in enumerate(vals):
            canvas.paste(tile, (166 + 154 * j, top + 9))
    canvas.save(path)


def main(a):
    part = a.part
    info, src, old, new, target, view, method = sources(
        a.root, part, a.label, a.against
    )
    idx = examples(info)
    folder = a.out / a.key
    folder.mkdir(parents=True, exist_ok=True)
    caption = {
        "catalogue": "文選明朝 v10",
        "projection": "6候補選択",
        "repair": "補正前モデル",
    }.get(
        a.against,
        "線幅調整" if a.label.startswith(("weight-", "interpolation/")) else "旧方式",
    )
    if a.label.startswith("restoration/"):
        caption = "入力から直接"
    if a.label.startswith(("enhanced/", "bridge/")):
        caption = "従来の復元"
    if a.label.startswith(("family-", "routed-")):
        caption = "GJ追加学習前"
    if a.label in ("cross", "pinned"):
        caption = "256pxのみ"
    if a.label in ("scale4", "scale1", "voting") or a.label.startswith("master-"):
        caption = {"scale1": "小サイズ予測", "scale4": "1枚からの復元"}.get(
            a.label, "前回の補正"
        )
    sheet(
        folder / "comparison.png",
        a.title,
        info,
        src,
        old,
        new,
        target,
        view,
        idx,
        caption,
    )
    if a.sheet_only:
        return
    else:

        def render(i):
            atlas(folder, src, old, new, target, i)

        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(render, range(len(info))))
    item = {
        "key": a.key,
        "title": a.title,
        "view": view,
        "method": method,
        "inputSide": src.shape[1],
        "label": a.label,
        "against": a.against,
        "baseline": caption,
        "examples": idx,
        "rows": info,
    }
    save_json(folder / "manifest.json", item)
    index(a.out)
    print(a.key, len(info), idx, flush=True)


def index(out):
    reports = [
        read(f)
        for f in sorted(
            out.glob("*/manifest.json"),
            key=lambda p: (
                p.parent.name != "gj-scale4",
                p.parent.name != "gj-scale1",
                p.parent.name != "gj-voting",
                p.parent.name != "gj-phase",
                p.parent.name != "gj-accuracy",
                p.parent.name,
            ),
        )
    ]
    data = json.dumps(
        reports, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).replace("<", "\\u003c")
    functions = TEMPLATE.with_name("gallery_model.mjs").read_text()
    temp = out / "index.tmp"
    links = "　".join(
        f'<a href="../{key}/index.html">{label} ↗</a>'
        for key, label in (
            ("proof-grid1", "1枚入力・丸め補正"),
            ("proof-grid4", "4枚入力・丸め補正"),
            ("proof-thirteen", "13枚入力の見本帳"),
            ("proof-ten", "10枚入力の見本帳"),
            ("proof-scale4", "4枚入力の見本帳"),
            ("proof-scale1", "1枚入力の見本帳"),
            ("proof-voting", "1枚から復元"),
            ("proof-pinned", "4枚から復元"),
            ("proof-cross", "4枚からの初回復元"),
            ("proof-phase", "小サイズ補正版"),
            ("proof-gj", "初回補正版の見本帳"),
        )
        if (out.parent / key / "index.html").is_file()
    )
    temp.write_text(
        TEMPLATE.read_text()
        .replace("<!--PROOFS-->", links)
        .replace("/*MODEL*/", functions)
        .replace("/*REPORT_DATA*/[]", data)
    )
    temp.replace(out / "index.html")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument(
        "part",
        choices=[
            "test",
            "gj",
            "confirm",
            "novel",
            "raster",
            "other_gj",
            "other_mj",
            "ivs",
            "scale_gj",
            "reserve512",
        ],
    )
    p.add_argument("key")
    p.add_argument("title")
    p.add_argument("out", type=Path)
    p.add_argument("--label", default="projection")
    p.add_argument(
        "--against",
        choices=["previous", "projection", "catalogue", "repair"],
        default="previous",
    )
    p.add_argument("--sheet-only", action="store_true")
    main(p.parse_args())
