"""Draw an unencoded glyph from a set of pen-down paths in a square."""

from functools import lru_cache
import json
from pathlib import Path
import numpy as np

from traces import read, SOURCE_IDS, SPLITS, to_array
from score_nib import simple
from pen_render import generate, layered, METHODS
from penplan import load_plan, plan, normalize_sketch


NOTICE = {
    "hand": "Handwritten Stroke LOD https://strokelod.watneru.com/export (CC BY 4.0, https://creativecommons.org/licenses/by/4.0/). Anonymized, resampled and re-rendered.",
    "tomoe": "tomoe_data by Hiroyuki Komatsu, available at https://github.com/hiroyuki-komatsu/tomoe_data/ (CC BY 4.0, https://creativecommons.org/licenses/by/4.0/). Resampled and re-rendered.",
    "kanjivg": "Stroke paths adapted from KanjiVG by Ulrich Apel and contributors, https://kanjivg.tagaini.net/ (CC BY-SA 3.0, https://creativecommons.org/licenses/by-sa/3.0/). Resampled and re-rendered.",
    "input": "User-supplied pen paths, resampled and re-rendered.",
}


@lru_cache(maxsize=8)
def corpus(root, name, split):
    if name not in SOURCE_IDS or split not in SPLITS:
        raise ValueError("筆跡資料の指定が正しくありません")
    return read(root, name, split)


def reference(root, name, c):
    for part, text in SPLITS.items():
        if c not in text:
            continue
        letters, rows = corpus(root, name, part)
        if c in letters:
            return rows[letters.index(c)].copy(), part
    raise ValueError(f"{name} の試作範囲に「{c}」はありません。ペン入力で直接描けます。")


def decode(sheet):
    if isinstance(sheet, list):
        return to_array(sheet)
    if not isinstance(sheet, dict) or "strokes" not in sheet:
        raise ValueError("座標列 strokes が必要です")
    size = float(sheet.get("width", 128))
    h = float(sheet.get("height", size))
    if not np.isfinite([size, h]).all() or not (1 <= min(size, h) <= max(size, h) <= 100000):
        raise ValueError("用紙の幅と高さは正の数で指定してください")
    return to_array(sheet["strokes"], size, h)


def points(p):
    return dict(
        width=128, height=128, strokes=np.asarray(p).round(4).astype("float64").round(4).tolist()
    )


@lru_cache(maxsize=2)
def regularizer(root):
    return load_plan(root)


def sketch(
    root,
    user,
    rough=True,
    contrast=1.0,
    weight=0.0,
    level=1.0,
    mode=None,
    device="cpu",
    model="nib",
    seed=4182,
    steps=14,
):
    if not 0 <= contrast <= 1 or not -1 <= weight <= 1:
        raise ValueError("明朝の割合は 0〜1、太さは -1〜1 で指定します")
    if mode is None:
        mode = 1.0 if rough else 0.48
    if not 0 <= mode <= 1:
        raise ValueError("筆跡のばらつきは 0〜1 です")
    centers = plan(regularizer(root), user, rough, level)
    before = [normalize_sketch(r) for r in user] if rough else user
    seeds = list(range(seed, seed + len(centers)))
    ink, laws, _ = generate(
        root, centers, [(contrast, weight)], mode, [model], device, seeds, steps
    )
    final = ink[model][:, 0]
    return [
        dict(
            start=simple(x, contrast >= 0.5),
            planned=simple(p, contrast >= 0.5),
            law=laws[i][0] if laws is not None else None,
            pen=points(z),
            positions=points(p),
            alpha=q,
        )
        for i, (z, p, x, q) in enumerate(zip(user, centers, before, final, strict=True))
    ]


def decode_law(spec):
    if spec.get("schema") != "inklab-pen-1":
        raise ValueError("この筆の記録には対応していません")
    law = np.asarray(spec["knots"], dtype="float32")
    if (
        not np.isfinite(law).all()
        or law.ndim != 3
        or law.shape[1:] != (20, 4)
        or not 1 <= len(law) <= 42
    ):
        raise ValueError("各画を20点の x, y, 横の広がり, 縦の広がり で指定してください")
    return law


def recipe_law(law, source, weight, smooth=True):
    return dict(
        schema="inklab-pen-1",
        source=source,
        notice=NOTICE[source],
        weight=weight,
        smooth=smooth,
        units=128,
        fields=["x", "y", "sigma_x", "sigma_y"],
        knots=np.asarray(law, dtype="float64").round(5).tolist(),
    )


def run(a):
    from draft import sheet, proof, unique
    from fontout import proof_font, svg_path
    from mask_vector import curves, glyph, svg_document

    src = getattr(a, "attribution", "input") if a.points else a.source
    if a.law:
        if a.points:
            raise ValueError("--law と --points はどちらか一つを使ってください")
        spec = json.loads(a.law.read_text())
        if not isinstance(spec, dict):
            raise ValueError("筆の記録が必要です")
        law = decode_law(spec)
        src = spec.get("source", "input")
        if src not in NOTICE:
            raise ValueError("出典を確認してください")
        a.weight = float(spec.get("weight", 0))
        if not -1 <= a.weight <= 1:
            raise ValueError("太さが範囲外です")
        a.engine = "curve" if spec.get("smooth", True) else "sweep"
        chars = unique(a.text or "\ue000")
        if len(chars) != 1:
            raise ValueError("一文字を割り当ててください")
        names = ["edited"]
        rough = False
        rows = [dict(law=law)]
    elif a.points:
        chars = unique(a.text or "\ue000")
        if len(chars) != 1:
            raise ValueError("一文字を割り当ててください")
        p = [decode(json.loads(a.points.read_text()))]
        names = ["input"]
        rough = not a.prepared
    else:
        if not a.text:
            raise ValueError("テキストか --points を指定してください")
        chars = unique(a.text)
        p, names = zip(*(reference(a.root, a.source, c) for c in chars))
        rough = a.source == "tomoe" and not a.prepared
    if not a.law:
        rows = sketch(
            a.root,
            p,
            rough,
            a.contrast,
            a.weight,
            a.strength,
            a.variation,
            a.device,
            a.engine,
            a.seed,
            a.steps,
        )
        for frame in ["start", "planned", "alpha"]:
            sheet(a.out, frame, [r[frame] for r in rows])
    recipe = []
    shapes = {}
    for c, r, subset in zip(chars, rows, names, strict=True):
        key = f"u{ord(c):x}"
        note = NOTICE[src]
        if r["law"] is not None:
            from mask_vector import vectorize

            smooth = a.engine != "sweep"
            # Round-trip through the public representation before exporting.
            record = recipe_law(r["law"], src, a.weight, smooth)
            (a.out / (key + "-law.json")).write_text(json.dumps(record, ensure_ascii=False) + "\n")
            layers, alpha = layered(
                decode_law(record), n=256, smooth=smooth, weight=a.weight, factor=6
            )
            ink = [vectorize(im, a.detail)["d"] for im in layers]
            (a.out / (key + "-strokes.svg")).write_text(
                svg_document(
                    ink,
                    c,
                    note
                    + " Stroke layers. The final glyph integrates all strokes before thresholding.",
                )
            )
            if a.engine in ("sweep", "curve"):
                r["alpha"] = alpha
        paths = glyph(curves(r["alpha"], scale=a.detail))
        shapes[ord(c)] = paths
        (a.out / (key + ".svg")).write_text(svg_document([svg_path(*paths)], c, note))
        if not a.law:
            for data in ["pen", "positions"]:
                (a.out / (key + "-" + data + ".json")).write_text(
                    json.dumps(r[data], separators=(",", ":")) + "\n"
                )
        recipe.append(
            dict(
                char=c,
                source=src,
                split=subset,
                strokes=len(r["law"]) if a.law else len(r["pen"]["strokes"]),
                rough=rough,
            )
        )
    dest = a.out / "InkLabPen.ttf"
    blob = proof_font(shapes, "Ink Lab Pen")
    if src != "input":
        from io import BytesIO
        from fontTools.ttLib import TTFont

        with TTFont(BytesIO(blob), recalcTimestamp=False) as font:
            for platform, encoding, language in [(3, 1, 0x409), (1, 0, 0)]:
                font["name"].setName(NOTICE[src], 13, platform, encoding, language)
            font.save(dest)
    else:
        dest.write_bytes(blob)
    proof(a.out, dest, shapes)
    (a.out / "SOURCE.txt").write_text(NOTICE[src] + "\n")
    return dict(
        kind="sketch",
        font=dest.name,
        origin=NOTICE[src],
        values=recipe,
        weight=a.weight,
        contrast=a.contrast,
        strength=a.strength,
        variation=a.variation,
        detail=a.detail,
        engine=a.engine,
        seed=a.seed,
        steps=a.steps,
        edited=bool(a.law),
    )


def arguments(p):
    p.add_argument(
        "text", nargs="?", help="筆跡を読み込む字。--points 使用時は割当先、省略時は U+E000"
    )
    p.add_argument("--source", choices=SOURCE_IDS, default="tomoe")
    p.add_argument("--engine", choices=METHODS, default="nib")
    p.add_argument("--seed", type=int, default=4182)
    p.add_argument("--steps", type=int, default=14)
    p.add_argument("--law", type=Path, help="学習済みの位置と筆幅を編集した *-law.json から再描画")
    p.add_argument(
        "--points", type=Path, help="一画ごとの座標列 JSON。用紙は既定で 128 × 128、左上原点"
    )
    p.add_argument("--contrast", type=float, default=1.0, help="0 でゴシック、1 で明朝")
    p.add_argument("--weight", type=float, default=0.0, help="細字 -1、標準 0、太字 1")
    p.add_argument("--strength", type=float, default=1.0, help="線を整える強さ、0 で移動なし")
    p.add_argument("--variation", type=float, help="ばらつきの目安、通常は筆跡資料から選択")
    p.add_argument("--prepared", action="store_true", help="すでに枠を合わせた精密な入力")
    p.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    p.add_argument("--detail", type=float, default=1.0)
