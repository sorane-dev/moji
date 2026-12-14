"""Create an opt-in, vertical OpenType proof from a text and optional jibo."""

from collections import defaultdict
from functools import lru_cache
import json
import numpy as np
from PIL import Image

from kuzu import load_scribe, sample
from mask_vector import svg_document
from sorts import Fount
from sorts_font import font, verify, proof, NOTICE, SOURCE, URL
from sources import ROOT, hash_of


@lru_cache(maxsize=3)
def get(root, device):
    book = Fount(root / "sorts")
    net, config = load_scribe(root / "sorts", device)
    if config["classes"] != book.classes:
        raise ValueError("字母の一覧が学習時と異なります")
    return book, net


@lru_cache(maxsize=2)
def composition(root):
    return Fount(root / "sorts")


def describe(root, text):
    variants = composition(root).variants(text)
    return [dict(jibo=v["jibo"], prob=v["prob"], body=v["body"]) for v in variants]


def parse_extra(entry):
    text, *rest = entry.split("/")
    if len(rest) > 2:
        raise ValueError("追加は 翻字/字母/縦の長さ の形です")
    jibo = rest[0] if rest else ""
    length = int(rest[1]) if len(rest) > 1 and rest[1] else 0
    return text, jibo, length


def requests(book, parts, count, seed):
    result = []
    fallback = []
    for text, jibo, length in parts:
        y, h = book.select(text, jibo, length)
        chosen = book.decode(y)[1]
        for _ in range(count):
            result.append(
                dict(
                    text=text,
                    jibo=chosen,
                    body=h,
                    token=y,
                    seed=seed + len(result),
                    automatic_jibo=not bool(jibo),
                    automatic_body=not bool(length),
                    fallback=False,
                )
            )
        for c in text:
            if c not in fallback:
                fallback.append(c)
    for c in fallback:
        if any(row["text"] == c for row in result):
            continue
        y, h = book.select(c, body=1)
        result.append(
            dict(
                text=c,
                jibo=book.decode(y)[1],
                body=h,
                token=y,
                seed=seed + len(result),
                automatic_jibo=True,
                automatic_body=False,
                fallback=True,
            )
        )
    if len(result) > 96:
        raise ValueError("一度に96ブロックまでです")
    return result


def generate(rows, root=ROOT, device="cpu", steps=22, guide=1.55, mode="joint"):
    if mode not in ("joint", "alone", "plain"):
        raise ValueError("指定できない生成方式です")
    if not 4 <= steps <= 60 or not 0 <= guide <= 3.5:
        raise ValueError("生成回数か誘導の強さが範囲外です")
    book, net = get(root, device)
    chunks = defaultdict(list)
    for row in rows:
        chunks[len(row["text"])].append(row)
    for n, group in chunks.items():
        for j in range(0, len(group), 18):
            batch = group[j : j + 18]
            y = np.asarray([row["token"] for row in batch])
            b = np.asarray([row["body"] - n + 2 for row in batch])
            hints = book.plan(y, b, mode == "alone") if mode != "plain" else None
            ink = sample(
                net, y, b, [row["seed"] for row in batch], steps=steps, guide=guide, charts=hints
            )
            for row, img in zip(batch, ink, strict=True):
                row["ink"] = np.rint(255 * img).astype("uint8")
    return rows


@lru_cache(maxsize=2)
def recurring(root):
    import repeated_ink

    return repeated_ink.load(root)


def retouch(rows, root=ROOT):
    from repeated_ink import clean

    for n in (1, 2, 3):
        group = [r for r in rows if len(r["text"]) == n]
        if not group:
            continue
        values, _ = clean(recurring(root), np.stack([r["ink"] for r in group]))
        for r, v in zip(group, values):
            r["raw"] = r["ink"]
            r["ink"] = v
    return rows


def lineup(layers, width=112):
    size = max(v.shape[0] for v in layers)
    arr = np.zeros((size, len(layers) * (width + 12) - 12), "uint8")
    for j, v in enumerate(layers):
        assert v.shape[1] == width
        x = j * (width + 12)
        arr[: len(v), x : x + width] = v
    return arr


def save_pack(folder, rows, detail=1.0, threshold=106, optical="none"):
    folder.mkdir(exist_ok=True, parents=True)
    dest = folder / "InkLabSorts.ttf"
    blob, fea = font(rows, detail=detail, threshold=threshold)
    audit = verify(blob, rows)
    dest.write_bytes(blob)
    (folder / "layout.fea").write_text(fea)
    (folder / "layout.json").write_text(json.dumps(audit, indent=1, ensure_ascii=False) + "\n")
    (folder / "SOURCE.txt").write_text(SOURCE + "\n" + NOTICE + "\n" + URL + "\n")
    info = []
    first = []
    printed = []
    before = []
    for i, row in enumerate(rows):
        item = {k: v for k, v in row.items() if k not in ("ink", "raw", "svg", "token")}
        name = f"block-{i + 1:02d}"
        item["file"] = name + ".svg"
        info.append(item)
        (folder / item["file"]).write_text(
            svg_document([row["svg"]], row["text"] + "　" + row["jibo"], SOURCE, row["body"] * 1000)
        )
        img = Image.fromarray(255 - row["ink"]).resize(
            (64, 64 * row["body"]), Image.Resampling.LANCZOS
        )
        img.save(folder / ("draft-" + name + ".png"))
        if row["fallback"]:
            continue
        if "raw" in row:
            before.append(
                np.asarray(
                    Image.fromarray(row["raw"]).resize(
                        (112, 112 * row["body"]), Image.Resampling.LANCZOS
                    )
                )
            )
        first.append(proof(blob, row["text"], 112, False))
        printed.append(proof(blob, row["text"], 112, True, row["set"]))
    if before:
        Image.fromarray(255 - lineup(before)).save(folder / "unfiltered.png")
    Image.fromarray(255 - lineup(printed)).save(folder / "ink.png")
    Image.fromarray(255 - lineup(first)).save(folder / "apart.png")
    variable = None
    if optical != "none":
        optfile = folder / "InkLabSortsOptical.ttf"
        optblob, _ = font(rows, detail=detail, threshold=threshold, opsize=optical)
        verify(optblob, rows)
        optfile.write_bytes(optblob)
        variable = dict(
            font=optfile.name,
            sha256=hash_of(optfile),
            method=optical,
            axis="opsz",
            sizes=[12, 18, 48],
            default=18,
            units="pt",
        )
        for px in (16, 24, 64):
            values = []
            plain = []
            for row in rows:
                if row["fallback"]:
                    continue
                args = (row["text"], px, True, row["set"])
                values.append(proof(optblob, *args, opsz=0.75 * px))
                plain.append(proof(blob, *args))
                if px == 64 and abs(values[-1].astype("float32") - plain[-1]).mean() > 0.03:
                    raise ValueError("表示用の原型が一致しません")
            Image.fromarray(255 - lineup(values, px)).save(folder / f"optical-{px}.png")
            Image.fromarray(255 - lineup(plain, px)).save(folder / f"static-{px}.png")
    return dict(
        font=dest.name,
        sha256=hash_of(dest),
        optical=variable,
        blocks=info,
        source=SOURCE,
        notice=NOTICE,
        url=URL,
        test="Each block checked in HarfBuzz with vertical alternates, with and without dlig, and in horizontal text.",
    )


def run(a):
    if not 1 <= a.count <= 8 or not 0 <= a.seed <= 10**12:
        raise ValueError("候補数か開始番号が範囲外です")
    if not 72 <= a.threshold <= 156 or not 0.5 <= a.detail <= 2:
        raise ValueError("輪郭の閾値か精度が範囲外です")
    book = composition(a.root)
    parts = [(a.text, a.jibo, a.body), *map(parse_extra, a.extra)]
    rows = requests(book, parts, a.count, a.seed)
    generate(rows, a.root, a.device, a.steps, a.guide, a.mode)
    if a.polish:
        retouch(rows, a.root)
    report = save_pack(a.out, rows, a.detail, a.threshold, a.optical)
    report.update(
        kind="sorts",
        polish=hash_of(a.root / "recurring/model.safetensors") if a.polish else None,
        text=a.text,
        steps=a.steps,
        guide=a.guide,
        mode=a.mode,
        seed=a.seed,
        threshold=a.threshold,
        detail=a.detail,
        model=hash_of(a.root / "sorts/model.safetensors"),
    )
    return report


def arguments(p):
    p.add_argument("text", help="1〜3字の翻字")
    p.add_argument("--jibo", default="", help="字母列。例　八可利")
    p.add_argument("--body", type=int, default=0, help="縦の送りを全角何字分にするか。0で自動")
    p.add_argument(
        "--extra", nargs="*", default=[], help="追加ブロック。翻字/字母/送り、または翻字のみ"
    )
    p.add_argument("--mode", choices=["joint", "plain", "alone"], default="joint")
    p.add_argument("--count", type=int, default=1)
    p.add_argument("--seed", type=int, default=878221)
    p.add_argument(
        "--optical",
        choices=["none", "fine", "uniform", "balanced"],
        default="none",
        help="小サイズを補正した可変フォントも保存",
    )
    p.add_argument(
        "--polish",
        action="store_true",
        help="ほかの刷りとの共通部分を推定する実験的フィルターをかける",
    )
    p.add_argument("--steps", type=int, default=22)
    p.add_argument("--threshold", type=int, default=106)
    p.add_argument("--detail", type=float, default=1.0)
    p.add_argument("--guide", type=float, default=1.55)
    p.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
