"""Label the fixed comparison grids and collect measurements for later runs."""

import argparse
import json
from pathlib import Path

from metrics import save_json
from PIL import Image, ImageDraw, ImageFont
from prepare import SOURCES


def sheet(path, title, ids, columns):
    face = str(SOURCES / "fonts/NotoSansCJK-Regular.ttc")
    text = ImageFont.truetype(face, 15)
    small = ImageFont.truetype(face, 13)
    heading = ImageFont.truetype(face, 23)
    with Image.open(path) as grid:
        if grid.size != (128 * len(columns), 128 * len(ids)):
            raise ValueError("grid and labels do not match")
        img = Image.new(
            "RGB", (140 + 150 * len(columns), 104 + 146 * len(ids)), "white"
        )
        pen = ImageDraw.Draw(img)
        pen.rectangle((0, 0, img.width, 54), fill="#152b42")
        pen.text((18, 10), title, font=heading, fill="white")
        for i, name in enumerate(columns):
            pen.text((193 + 150 * i, 77), name, font=text, anchor="mm", fill="#194b64")
        for j, name in enumerate(ids):
            y = 100 + 146 * j
            pen.line((10, y - 5, img.width - 10, y - 5), fill="#c2d5df")
            pen.text(
                (15, y + 64), name.upper(), anchor="lm", font=small, fill="#335970"
            )
            for i in range(len(columns)):
                img.paste(
                    grid.crop((i * 128, j * 128, i * 128 + 128, j * 128 + 128)),
                    (129 + i * 150, y),
                )
        img.save(path.with_name("comparison.png"))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    root = p.parse_args().root
    result = {}
    for task, title in [("noto", "Noto CJK JP"), ("mj", "文選")]:
        path = root / f"{task}-eval"
        data = json.loads((path / "test.json").read_text())
        rows = data.pop("rows")
        names = {
            "control": "線幅調整",
            "base": "Noto 学習",
            "mj-ink": "文選 濃淡",
            "mj-sdf": "文選 距離場",
            "noto-sdf": "距離場",
            "phases": "4 位置平均",
        }
        labels = (
            ["入力明朝"] + [names.get(k, k) for k in data["methods"]] + ["目標ゴシック"]
        )
        sheet(
            path / "test.png",
            title + "　明朝からゴシックへの変換",
            [r["id"] for r in rows[:8]],
            labels,
        )
        data["wins_over_control"] = sum(
            r[data["winner"]]["iou"] > r["control"]["iou"] for r in rows
        )
        result[task] = data
    gj = json.loads((root / "gj/transfer.json").read_text())
    sheet(
        root / "gj/transfer.png",
        "GJ　文選ゴシックとの比較",
        gj["examples"],
        ["文選明朝", "左から生成", "acgjm", "左から生成", "現行ゴシック"],
    )
    result["gj_transfer"] = gj["metrics"]
    result["external_validation"] = json.loads((root / "external.json").read_text())
    for s in [128, 256]:
        data = json.loads((root / f"gj/outline-{s}-2.json").read_text())
        passed = [r for r in data.pop("rows") if r["preserved"]]
        data["passed"] = len(passed)
        data["passed_cursive"] = sum(r["cursive"] for r in passed)
        result[f"gj_trace_{s}"] = data
    save_json(root / "summary.json", result)


if __name__ == "__main__":
    main()
