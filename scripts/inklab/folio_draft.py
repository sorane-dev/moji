"""Transfer the traits of a sheet of labeled examples to a new set of letters.

Each book is represented by its examples only. Reference book names and
target glyphs in the book are never passed to the estimator or generator.
"""

from dataclasses import replace
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from crops import crop
from folio_basis import Brush
from folio_controls import PRESETS, induced, warp
from folio_data import SUPPORT, alphabet, ids, load
from historical_type import emit, SOURCE
from mask_vector import image64
from sources import hash_of

TITLES = {
    "100249371": "鼎左秘録",
    "200003803": "源氏物語",
    "200014740": "雨月物語",
    "200020019": "竹斎",
    "200021660": "養蚕秘録",
    "200021869": "料理方心得之事",
    "umgy00000": "春色梅児与美",
}
METHODS = {
    "panel": "手本の集合から学習",
    "panel_pick": "集合から学習 ＋ 配置選択",
    "palette": "学習した本の書風を配合",
    "choice": "配置選択のみ",
    "both": "配合 ＋ 配置選択",
    "invert": "手本に合わせて反復推定",
    "fitted": "反復推定 ＋ 配置選択",
    "geometry": "横幅・高さ・傾き・墨量のみ",
    "neutral": "共通の条件",
}
BOOK = "200014740"
SEED = 10618
ACK = (
    SOURCE
    + "　訓練画像は Kotomiya07/kuzushiji-dataset-coco 版を利用。https://huggingface.co/datasets/Kotomiya07/kuzushiji-dataset-coco"
)


@lru_cache(maxsize=2)
def pages(root):
    data, meta = load(root, "test")
    assert meta["support"] == SUPPORT
    return {name: panel for name, panel in zip(meta["books"], data["x"], strict=True)}, data[
        "order"
    ]


def inventory(root):
    refs, order = pages(root)
    return dict(
        books=[
            dict(id=k, name=TITLES[k], images=[image64(ink) for ink in v]) for k, v in refs.items()
        ],
        order=order.tolist(),
        support=SUPPORT,
        letters="".join(map(chr, alphabet(root))),
        methods=METHODS,
        seed=SEED,
        book=BOOK,
        source=ACK,
        benchmark=(root / "books.html").is_file(),
    )


def grid(file, n, columns):
    if columns > n or not 1 <= columns <= 16:
        raise ValueError("手本の一段の字数を確認してください")
    with Image.open(file) as f:
        if f.width * f.height > 16_000_000:
            raise ValueError("手本は1600万画素までです")
        layer = ImageOps.exif_transpose(f).convert("RGBA")
        frame = Image.new("RGBA", layer.size, "white")
        frame.alpha_composite(layer)
        mat = np.asarray(frame.convert("L"))
    labels = []
    rows = (n + columns - 1) // columns
    x = np.linspace(0, mat.shape[1], columns + 1).round().astype(int)
    y = np.linspace(0, mat.shape[0], rows + 1).round().astype(int)
    for j in range(n):
        r, c = divmod(j, columns)
        cell = mat[y[r] : y[r + 1], x[c] : x[c + 1]]
        val = crop(cell, (0, 0, cell.shape[1], cell.shape[0]), False, 0)
        if val is None:
            raise ValueError(
                f"{j + 1}字目を読み取れません。白地に黒い字を揃え、各升目に一字ずつ配置してください"
            )
        labels.append(val[0])
    return np.stack(labels)


def checked(text, codes):
    bad = "".join(dict.fromkeys(c for c in text if ord(c) not in codes))
    if not text or bad:
        raise ValueError("対応する文字で入力してください　" + bad)
    return ids(text, codes)


def reference(a, name, codes, custom):
    if custom:
        from scribe_draft import source_image

        if name or bool(a.sheet) == bool(a.refs) or not 1 <= len(a.labels) <= 16:
            raise ValueError("手本は書名か、1〜16字の読みと画像の組で指定してください")
        labels = a.labels
        checked(labels, codes)
        if a.sheet:
            x = grid(a.sheet, len(labels), a.columns or min(4, len(labels)))
        elif len(a.refs) == len(labels):
            x = np.stack([source_image(p) for p in a.refs])
        else:
            raise ValueError("手本画像の数と読みの長さを揃えてください")
        keys = np.arange(len(labels))
    else:
        refs, order = pages(a.root)
        if name not in refs:
            raise ValueError("手本に使う資料を選んでください")
        x = refs[name]
        keys = order if 0 < a.take < 16 else np.arange(16)
        labels = SUPPORT
    if a.take:
        if not 1 <= a.take <= len(labels):
            raise ValueError("手本の字数が不足しています")
        keys = keys[: a.take]
    x = x[keys].copy()
    text = "".join(labels[i] for i in keys)
    record = dict(
        id=name or None,
        title=TITLES.get(name, "持ち込み"),
        labels=text,
        digest=sha256(x.tobytes()).hexdigest(),
        overlap="".join(dict.fromkeys(c for c in a.text if c in text)),
    )
    return x, checked(text, codes), record


@lru_cache(maxsize=2)
def engine(root, device):
    return Brush(root, device)


@lru_cache(maxsize=2)
def trained(root, device):
    from folio_model import restore

    return restore(root / "folio-flow", device)


def draw(a):
    if not 0 <= a.seed <= 10**12 or not 1 <= a.count <= 8:
        raise ValueError("乱数か候補数の範囲外です")
    if not 4 <= a.steps <= 48 or not 0 <= a.guide <= 3.5 or not 1 <= a.rounds <= 300:
        raise ValueError("誘導か反復回数の範囲を確認してください")
    if not 0 <= a.amount <= 1.8 or not 0 <= a.take <= 16 or not 0 <= a.between <= 3:
        raise ValueError("手本の強さ、字数、中間の段数を確認してください")
    if a.between and not a.other:
        raise ValueError("中間を試す場合は、比較する本を指定してください")
    custom = bool(a.sheet or a.refs or a.labels)
    codes = alphabet(a.root)
    chars = "".join(dict.fromkeys(a.text))
    y = checked(chars, codes)
    refs = [reference(a, a.book or ("" if custom else BOOK), codes, custom)]
    if a.other:
        refs.append(reference(a, a.other, codes, False))
    positions = np.linspace(0, 1, 2 + a.between) if a.other else np.zeros(1)
    if len(positions) * a.count > 20 or len(positions) * a.count * len(y) > 560:
        raise ValueError("一字につき20案、全体で560案までです")
    spec = replace(PRESETS[a.method], amount=a.amount)
    if a.favor is not None:
        if not 0 <= a.favor <= 1:
            raise ValueError("配置を選ぶ強さは0〜1です")
        spec = replace(spec, ratio=a.favor)
    if spec.geometric and spec.ratio:
        raise ValueError("幾何変換の対照は共通の配置を使います")
    brush = engine(a.root, a.device)
    net = trained(a.root, a.device) if spec.estimator == "trained" else None
    tables = []
    for x, sy, _ in refs:
        flow, info = induced(brush, spec, x[None], sy, a.rounds, net)
        tables.append(info)

    def mix(key):
        v = np.stack([d[key][0] for d in tables])
        return ((1 - positions[:, None]) * v[0] + positions[:, None] * v[-1]).astype(np.float32)

    groups = np.tile(np.repeat(np.arange(len(positions)), len(y)), a.count)
    repeat = np.repeat(np.arange(a.count), len(positions) * len(y))
    labels = np.tile(y, len(positions) * a.count)
    seeds = a.seed + labels * 100 + repeat
    modes = brush.layout.select(labels, seeds, mix("weight")[groups], spec.ratio)
    ink = brush.predict(flow, labels, seeds, modes, mix("code")[groups], a.steps, a.guide)
    if spec.geometric:
        identity = np.asarray([1, 1, 0, 1], np.float32)
        controls = identity + a.amount * (mix("controls") - identity)
        ink = np.stack([warp(pic, ctrl) for pic, ctrl in zip(ink, controls[groups], strict=True)])
    rows = []
    for j, img in enumerate(ink):
        label = chr(codes[labels[j] - 1])
        pos = groups[j]
        rows.append(
            dict(
                char=label,
                code=f"U+{ord(label):04X}",
                seed=int(seeds[j]),
                layout=int(modes[j]),
                ink=img,
                rep=int(repeat[j]),
                group=int(pos),
                fraction=float(positions[pos]),
            )
        )
    return rows, dict(
        references=[r for x, sy, r in refs],
        forms=chars,
        method=a.method,
        amount=a.amount,
        favor=spec.ratio,
        between=a.between,
        positions=positions.tolist(),
        take=a.take,
        steps=a.steps,
        guide=a.guide,
        rounds=a.rounds,
        seed=a.seed,
        count=a.count,
        columns=a.columns,
        model=hash_of(a.root / ("folio-flow" if net else "modes") / "model.safetensors"),
        bank=hash_of(a.root / "modes/bank.npz"),
        palette=hash_of(a.root / "folio/palette.npz"),
    )


def run(a):
    from draft import sheet

    rows, params = draw(a)
    credit = (
        ACK
        + "　手本　"
        + "、".join(
            p["title"]
            + (
                (" https://codh.rois.ac.jp/char-shape/book/" + p["id"] + "/")
                if p["id"]
                else "（利用条件は入力者に確認）"
            )
            for p in params["references"]
        )
    )
    report = emit(a.out, rows, "Ink Lab Folio", credit, a.detail, a.threshold)
    sheet(a.out, "series", [item["ink"] for item in rows], len(params["forms"]))
    return report | params | dict(kind="folio", text=a.text)


def arguments(p):
    p.add_argument("text", help="例　あいの春山人")
    p.add_argument("--book", default="", help="一冊目の資料番号。省略時は雨月物語")
    p.add_argument("--other", default="", help="比較する本の資料番号")
    p.add_argument("--between", type=int, default=0, help="書風を混ぜた中間の試し刷り数")
    p.add_argument("--labels", default="", help="画像の読み。1〜16字")
    p.add_argument("--refs", type=Path, nargs="+", default=[])
    p.add_argument("--sheet", type=Path)
    p.add_argument("--columns", type=int, default=0)
    p.add_argument("--take", type=int, default=0)
    p.add_argument("--method", choices=list(METHODS), default="panel")
    p.add_argument("--amount", type=float, default=1.0)
    p.add_argument("--favor", type=float)
    p.add_argument("--count", type=int, default=1)
    p.add_argument("--guide", type=float, default=1.55)
    p.add_argument("--steps", type=int, default=18)
    p.add_argument("--rounds", type=int, default=144)
    p.add_argument("--seed", type=int, default=SEED)
    p.add_argument("--threshold", type=int, default=112)
    p.add_argument("--detail", type=float, default=1.0)
    p.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
