"""Show the location of a visual distinction without interpreting its meaning."""

import argparse
from pathlib import Path

import numpy as np
from comparison import read
from fidelity import Master
from gallery import FACE, difference, tiles
from highres import ACGJM
from metrics import iou
from PIL import Image, ImageDraw, ImageFont


def focus(a, b, width=36):
    """Find the square carrying the most differing ink, in source coordinates."""
    if a.shape != b.shape or a.ndim != 2 or width < 1 or width > min(a.shape):
        raise ValueError("invalid focus square")
    delta = np.abs(a.astype(np.int16) - b)
    table = np.pad(delta, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    scores = (
        table[width:, width:]
        + table[:-width, :-width]
        - table[:-width, width:]
        - table[width:, :-width]
    )
    y, x = np.nonzero(scores == scores.max())
    # For a narrow difference several squares may be equally informative.
    mid = (x - np.median(x)) ** 2 + (y - np.median(y)) ** 2
    j = mid.argmin()
    return int(x[j]), int(y[j])


def sheet(destination, title, subtitle, rows, images, headers):
    """Every row shows the same frame in all five columns."""
    n = len(rows)
    if not n or len(images) != len(headers) or any(len(col) != n for col in images):
        raise ValueError("missing comparison images")
    bg = "#f8f6f1"
    ink = "#152c3e"
    muted = "#405768"
    shade = "#a23520"
    accent = "#04756d"
    w = 211 * len(headers) + 204
    stripe = 366
    out = Image.new("RGB", (w, 168 + n * stripe + 65), bg)
    draw = ImageDraw.Draw(out)
    fonts = {s: ImageFont.truetype(FACE, s) for s in (15, 16, 17, 20, 23, 30)}

    def write(x, y, label, size=16, paint=ink, align="lm"):
        draw.text((x, y), str(label), font=fonts[size], fill=paint, anchor=align)

    draw.rectangle((26, 20, w - 27, 23), fill=ink)
    write(27, 54, title, 30)
    write(28, 96, subtitle, 17, muted)
    for k, name in enumerate(headers):
        write(268 + k * 211, 142, name, 20, accent if k == 2 else ink, "mm")
    for j, row in enumerate(rows):
        y = 168 + j * stripe
        draw.line((27, y, w - 27, y), fill="#bcc4c4", width=1)
        x0, y0 = focus(images[0][j], images[-2][j], 36)
        write(26, y + 37, row["id"].upper(), 20)
        write(26, y + 71, "比較先", 15, muted)
        write(26, y + 101, row["rival"].upper(), 20)
        for l, (name, gap) in enumerate(row["scores"]):
            write(26, y + 168 + 65 * l, name, 15, muted)
            write(
                26,
                y + 198 + 65 * l,
                f"{gap * 100:+.2f} pt",
                20,
                accent if gap > 0 else shade,
            )
        for i, src in enumerate(images):
            x = 268 + i * 211
            item = src[j]
            image = Image.fromarray(255 - item if item.ndim == 2 else item).convert(
                "RGB"
            )
            area = image.crop((x0, y0, x0 + 36, y0 + 36)).resize(
                (180, 180), Image.Resampling.NEAREST
            )
            mark = ImageDraw.Draw(image)
            mark.rectangle((x0 - 1, y0 - 1, x0 + 36, y0 + 36), outline="#ca7c00")
            out.paste(image, (x - 64, y + 11))
            out.paste(area, (x - 90, y + 153))
    write(
        28,
        out.height - 44,
        "下段は橙枠の5倍拡大。差分の赤は原字だけに、青は比較先だけにある墨を示します。",
        16,
        muted,
    )
    write(
        28,
        out.height - 19,
        "pt は原字への濃淡 IoU から比較先への値を引いた差。字義や筆画の正誤を確定するものではありません。",
        16,
        muted,
    )
    out.save(destination)


def main(root, method):
    base = root / "identity"
    data = read(base / "catalogue-128.json")["rows"]
    where = [i for i, row in enumerate(data) if row["gap"] < 0]
    if not where:
        print("no competing shapes")
        return
    chosen = [data[i] for i in where]
    original = Master(ACGJM, chosen).images(128)
    compare = Master(ACGJM, [{"id": r["rival"]} for r in chosen]).images(128)
    before = tiles(root / "repair/gj", "catalogue", len(data))[128][where]
    name = read(root / method / "selection.json")["winner"]
    after = tiles(root / method / "gj", name, len(data))[128][where]
    for j, row in enumerate(chosen):
        margin = iou(original[j], after[j]) - iou(compare[j], after[j])
        row["scores"] = [("文選明朝", row["gap"]), ("画像から復元", margin)]
    delta = [difference(a, b) for a, b in zip(original, compare, strict=True)]
    sheet(
        base / f"review-{method}.png",
        "よく似たGJの見分けやすさ　｜　128px",
        f"文選明朝の描画が、対応する原字より別の原字に近かった{len(chosen)}字。比較先は原字9,420字から探索しました。",
        chosen,
        [original, before, after, compare, delta],
        ["原字", "文選明朝 v10", "画像から復元", "比較先の原字", "原字間の差分"],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--method", default="phase")
    args = parser.parse_args()
    main(args.root, args.method)
