"""Inspect the most extensive missing regions in the thin weight, at their real size."""

import argparse
from pathlib import Path

from comparison import read
from gallery import FACE, difference, tiles
from master_data import dataset
from PIL import Image, ImageDraw, ImageFont


def location(event, size, width):
    peak = max(event["components"], key=lambda c: c["area"])
    x, y = peak["column"], peak["row"]
    xx = max(0, min(size - width, x - width // 2))
    yy = max(0, min(size - width, y - width // 2))
    return (xx, yy, xx + width, yy + width)


def render(root, refined=False):
    folder = root / ("master/refined" if refined else "master") / "gj/300"
    method = read(folder / "summary.json")["winner"]
    info = read(folder / f"{method}.json")
    meta, source, _, refs = dataset(root, "gj")
    index = {r["id"]: i for i, r in enumerate(meta)}
    before = tiles(
        root / "master/gj/300", "constrained" if refined else "previous", len(meta)
    )
    new = tiles(folder, method, len(meta))
    for s in (24, 256):
        cases = sorted(info["lost"][str(s)]["events"], key=lambda r: -r["max_area"])[:8]
        if not cases:
            continue
        width = min(40, s)
        out = Image.new("RGB", (1148, 150 + len(cases) * 187), "#f6f5f1")
        pen = ImageDraw.Draw(out)

        def text(x, y, label, size=16, color="#183146", pen=pen):
            pen.text(
                (x, y),
                label,
                font=ImageFont.truetype(FACE, size),
                fill=color,
                anchor="lm",
            )

        text(20, 32, f"文選明朝 300　｜　{s}pxで独立した墨が消えた字", 24)
        text(
            20,
            68,
            "消えた領域が大きい順。濃度128を境界に、差分は不足を赤、過剰を青で表示しています。"
            + (
                "入力の赤枠は拡大位置です。"
                if s == 256
                else "目標と出力は24pxの画像を拡大しています。"
            ),
        )
        for j, header in enumerate(
            ["入力 400", "目標 300", "補正前 300", "補正後 300", "目標との差分"]
        ):
            text(193 + j * 190, 108, header, 16, "#0c6866")
        for k, item in enumerate(cases):
            x1, y1, x2, y2 = location(item, s, width)
            z = 133 + k * 187
            i = index[item["id"]]
            text(20, z + 28, item["id"].upper(), 19)
            text(20, z + 65, f"最大 {item['max_area']} px", 16, "#a13328")
            view = (
                Image.fromarray(255 - source[i])
                .resize((132, 132), Image.Resampling.LANCZOS)
                .convert("RGB")
            )
            a = 132 / s
            ImageDraw.Draw(view).rectangle(
                (x1 * a, y1 * a, x2 * a - 1, y2 * a - 1), outline="#bb3219", width=2
            )
            goal = refs[s][i, 0]
            pred = new[s][i]
            samples = [source[i], goal, before[s][i], pred, difference(goal, pred)]
            for col, value in enumerate(samples):
                raster = Image.fromarray(255 - value if value.ndim == 2 else value)
                if col == 0 and s == 256:
                    raster = view
                else:
                    ratio = raster.width / s
                    raster = raster.crop(
                        (x1 * ratio, y1 * ratio, x2 * ratio, y2 * ratio)
                    )
                im = raster.resize(
                    (170, 170),
                    Image.Resampling.LANCZOS if col == 0 else Image.Resampling.NEAREST,
                )
                out.paste(im, (192 + col * 190, z))
        name = folder / f"lost-{s}.png"
        out.save(name)
        print(name, len(cases))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--refined", action="store_true")
    a = p.parse_args()
    render(a.root, a.refined)
