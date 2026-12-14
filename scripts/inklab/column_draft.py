"""Draft a contiguous row and retain every decision needed to revise it."""

import json
from pathlib import Path

import numpy as np
from PIL import Image

from column_bank import AMOUNT, PITCH
from column_ink import load_scroll, arcs
from column_mix import STRATEGIES
from column_clarity import CHOICES
from stitch_net import METHODS as EDGES
from sources import hash_of
from mask_vector import svg_document, vectorize
from score_kuzu import bridge_one
from scribe_draft import NOTICE


def inventory(root):
    folder = root / "column-ink"
    if not (folder / "model.safetensors").exists():
        return None
    info = json.loads((folder / "config.json").read_text())
    with np.load(root / "column-bank/bank.npz") as z:
        counts = z["count"]
    available = (root / "modes/model.safetensors").is_file()
    methods = ["planned"] + (list(STRATEGIES) if available else [])
    if (root / "column-stitches/model.safetensors").is_file():
        methods.extend(EDGES)
    if (root / "column-clarity/estimates.npz").is_file():
        methods.extend(CHOICES)
    return dict(
        books=info["train_books"],
        methods=methods,
        shapes={chr(c): int(np.sum(counts[i] > 0)) for i, c in enumerate(info["classes"], 1)},
        pitch=np.exp(PITCH).round(4).tolist(),
        ink=np.exp(AMOUNT).round(4).tolist(),
    )


def table(images, filename):
    # Reading order of candidates is right to left. Keep each physical advance.
    gap = 20
    w = images[0].shape[1]
    h = max(im.shape[0] for im in images)
    strip = np.zeros((h, (w + gap) * len(images) - gap), np.uint8)
    for j, im in enumerate(images[::-1]):
        x = (w + gap) * j
        strip[: len(im), x : x + w] = im
    Image.fromarray(255 - strip).save(filename)


def read_links(value, n):
    modes = {"auto": "?", "yes": "1", "no": "0"}
    pattern = modes[value] * (n - 1) if value in modes else value
    if len(pattern) != n - 1 or any(c not in "10?" for c in pattern):
        raise ValueError("接続には字間の数だけ 1、0、? を指定してください")
    return [int(c) if c != "?" else -1 for c in pattern]


def run(a):
    if not 0.5 <= a.detail <= 2:
        raise ValueError("輪郭の密度を指定してください")
    if a.manual and isinstance(a.manual, Path):
        try:
            a.manual = json.loads(a.manual.read_text())
        except json.JSONDecodeError as e:
            raise ValueError("一字ごとの条件を JSON で指定してください") from e
    scroll = load_scroll(a.root, a.device)
    links = read_links(a.links, len(a.text))
    ink, pitch, tags, chart = scroll.generate(
        a.text,
        a.book,
        a.seed,
        a.count,
        a.steps,
        a.guide,
        links,
        a.independent,
        a.temp,
        a.amount,
        a.height,
        a.consistency,
        a.manual,
        a.method,
    )
    values = []
    previews = []
    sketches = []
    for i, (im, steps, codes, hint) in enumerate(zip(ink, pitch, tags, chart, strict=True)):
        seed = a.seed + i
        preview, edges = arcs(im, steps, scale=2)
        vec = vectorize(preview, scale=a.detail * 0.66)
        if not vec["d"]:
            raise ValueError("字が出ませんでした。開始番号か濃さを変えてください")
        path = a.out / f"draft-{seed}"
        path.with_suffix(".svg").write_text(svg_document([vec["d"]], a.text, NOTICE, vec["height"]))
        Image.fromarray(255 - preview).save(path.with_suffix(".png"))
        result = [bool(bridge_one(im, 64 * j, 9, 128)) for j in range(1, len(a.text))]
        # The data records do not encode a jibo, or the order of strokes.
        row = codes.tolist()
        row[-1][0] = None
        (a.out / f"decisions-{seed}.json").write_text(json.dumps(row) + "\n")
        values.append(
            dict(
                seed=seed,
                decisions=row,
                crossed=result,
                advances=[round(float(h), 5) for h in steps],
                edges=(edges * 1000 / preview.shape[1]).round(3).tolist(),
                loops=vec["loops"],
                points=vec["points"],
            )
        )
        previews.append(preview)
        field = np.rint(hint * 255).clip(0, 255).astype("uint8")
        sketches.append(arcs(np.repeat(np.repeat(field, 4, axis=0), 4, axis=1), steps, scale=2)[0])
    table(previews, a.out / "ink.png")
    table(sketches, a.out / "choices.png")
    table(ink, a.out / "cells.png")
    (a.out / "SOURCE.txt").write_text(
        NOTICE
        + "\nhttps://doi.org/10.20676/00000340\nhttps://creativecommons.org/licenses/by-sa/4.0/\n"
    )
    checks = scroll.checks.copy()
    if a.method in CHOICES:
        checks["column-clarity"] = scroll.version
    if a.method in STRATEGIES:
        checks["modes"] = hash_of(a.root / "modes/model.safetensors")
    if a.method in ("stroke", "border"):
        checks["column-stitches"] = scroll.seam.hash
    return dict(
        kind="column",
        method=a.method,
        text=a.text,
        notice=NOTICE,
        book=a.book,
        seed=a.seed,
        steps=a.steps,
        guide=a.guide,
        temp=a.temp,
        links=a.links,
        independent=a.independent,
        amount=a.amount,
        height=a.height,
        consistency=a.consistency,
        manual=a.manual,
        detail=a.detail,
        checks=checks,
        indexing=["connection", "shape", "pitch", "amount"],
        candidates=values,
    )


def arguments(p):
    p.add_argument("text")
    p.add_argument("--book", default="")
    p.add_argument("--count", type=int, default=3)
    p.add_argument("--guide", type=float, default=1.55)
    p.add_argument("--seed", type=int, default=188108)
    p.add_argument("--steps", type=int, default=20)
    p.add_argument("--temp", type=float, default=1.0)
    p.add_argument("--amount", type=float, default=0.0)
    p.add_argument("--height", type=float, default=0.0)
    p.add_argument("--consistency", type=float, default=0.0)
    p.add_argument("--detail", type=float, default=1.0)
    p.add_argument(
        "--method",
        choices=["planned", *STRATEGIES, *EDGES, *CHOICES],
        default="planned",
        help="行全体で描くか、単字と行の予測を生成中に混ぜるか",
    )
    p.add_argument(
        "--links", default="auto", help="全てを yes / no / auto、または字間ごとに 1 / 0 / ? で指定"
    )
    p.add_argument("--independent", action="store_true", help="字ごとの分布から独立に計画")
    p.add_argument(
        "--manual",
        type=Path,
        help="一字ずつ接続、字形の群、送り、濃さを指定した配列。未指定の欄は null",
    )
    p.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
