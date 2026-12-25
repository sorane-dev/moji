"""Separate single-pixel events from larger missing connected regions."""

import argparse
from pathlib import Path

import numpy as np
from comparison import read
from gallery import FACE, difference, sources
from metrics import components, save_json
from PIL import Image, ImageDraw, ImageFont
from quality import SIZES, metrics


def lost_components(truth, tile):
    labels, n, _ = components(truth)
    missed = set(range(1, n + 1)) - set(np.unique(labels[tile >= 128]))
    result = []
    for label in sorted(missed):
        i, j = np.nonzero(labels == label)
        peak = int(np.argmax(truth[i, j]))
        result.append(
            {
                "area": len(i),
                "max_reference": int(truth[i, j].max()),
                "max_output": int(tile[i, j].max()),
                "row": int(i[peak]),
                "column": int(j[peak]),
            }
        )
    return result


def details(a, b, lost):
    delta = (a >= 128) != (b >= 128)
    # A diagnostic only. Do not change inference, masks or primary reports.
    stable = []
    for level in (112, 144):
        stable.append(
            bool(
                metrics(
                    (a >= level).astype(np.uint8) * 255,
                    (b >= level).astype(np.uint8) * 255,
                )["changed"]
            )
        )
    missing = lost_components(a, b) if lost else []
    if bool(missing) != bool(lost):
        raise ValueError("component audit mismatch")
    return {
        "crossings": int(delta.sum()),
        "also_at_112_and_144": all(stable),
        "max_delta": int(np.abs(a[delta].astype(int) - b[delta]).max(initial=0)),
        "missing": missing,
    }


def draw(path, info, truth, previous, current):
    idx = [i for i, r in enumerate(info) if r["24"][3]]
    for test in (
        lambda r: r["group"] == "崩し字候補" and r["24"][2] and not r["24"][5],
        lambda r: r["group"] == "崩し字候補" and not r["24"][2] and r["24"][5],
        lambda r: not r["24"][2] and r["24"][5],
    ):
        candidates = [i for i, r in enumerate(info) if i not in idx and test(r)]
        if candidates:
            idx.append(candidates[0])
    w = 166
    n = min(8, len(idx))
    image = Image.new("RGB", (220 + 4 * w, 116 + n * w), "white")
    pen = ImageDraw.Draw(image)
    title = ImageFont.truetype(FACE, 22)
    font = ImageFont.truetype(FACE, 15)
    small = ImageFont.truetype(FACE, 13)
    pen.rectangle((0, 0, image.width, 43), fill="#14344b")
    pen.text((17, 5), "GJ　24 px での変化", font=title, fill="white")
    pen.text(
        (16, 50),
        "各画素を6倍に拡大。赤は墨の不足、青は余分な墨。消失時は原字と今回の該当画素を橙の枠で表示。",
        font=small,
        fill="#23465e",
    )
    for j, c in enumerate(["6候補選択", "今回", "原字", "差分"]):
        pen.text((220 + w * j + w // 2, 89), c, font=font, anchor="mm", fill="#184859")
    for row, i in enumerate(idx[:n]):
        y = 112 + row * w
        a, b = truth[24][i], current[24][i]
        label = info[i]
        missing = lost_components(a, b)
        pen.line((14, y - 6, image.width - 14, y - 6), fill="#d8e5e9")
        pen.text(
            (17, y + 14), label["id"] + "　" + label["group"], font=font, fill="#14344b"
        )
        if missing:
            m = missing[0]
            pen.text(
                (17, y + 48),
                f"独立した {m['area']} 画素が消失",
                font=font,
                fill="#9d391e",
            )
            pen.text(
                (17, y + 80),
                f"濃度　{m['max_reference']} → {m['max_output']}",
                font=small,
                fill="#395b70",
            )
            pen.text((17, y + 109), "2値化の閾値は128", font=small, fill="#395b70")
        else:
            pen.text(
                (17, y + 48),
                "今回、構造差あり" if label["24"][2] else "今回、構造が一致",
                font=font,
                fill="#9d391e" if label["24"][2] else "#006d59",
            )
        for j, pixels in enumerate(
            [255 - previous[24][i], 255 - b, 255 - a, difference(a, b)]
        ):
            x = 220 + w * j + 11
            image.paste(
                Image.fromarray(pixels).resize((144, 144), Image.Resampling.NEAREST),
                (x, y + 4),
            )
            if j in (1, 2):
                for m in missing:
                    dx = x + 6 * m["column"]
                    dy = y + 4 + 6 * m["row"]
                    pen.rectangle(
                        (dx - 3, dy - 3, dx + 8, dy + 8), outline="#eb7406", width=2
                    )
    image.save(path)


def run(root, part, label):
    folder = root / label / part
    compare_to = (
        "projection" if label in ("repair", "phase") and part == "gj" else "previous"
    )
    info, _, prior, masks, targets, _, method = sources(root, part, label, compare_to)
    report = read(folder / (method + ".json"))
    data = {}
    for s in SIZES:
        k = str(s)
        problems = {}
        for i, r in enumerate(report["rows"]):
            if r[k]["changed"]:
                problems[r["id"]] = details(targets[s][i], masks[s][i], r[k]["lost"])
        counts = {
            "changed": len(problems),
            "also_at_112_and_144": sum(
                r["also_at_112_and_144"] for r in problems.values()
            ),
            "single_flip": sum(r["crossings"] == 1 for r in problems.values()),
            "lost": sum(bool(r["missing"]) for r in problems.values()),
            "lost_above_one_pixel": sum(
                any(region["area"] > 1 for region in r["missing"])
                for r in problems.values()
            ),
        }
        regions = {
            label: max((r["area"] for r in event["missing"]), default=0)
            for label, event in problems.items()
        }
        counts["lost_above_four_pixels"] = sum(area > 4 for area in regions.values())
        counts["largest_missing"] = max(regions.values(), default=0)
        if "reference_overflow" in report:
            counts["reference_clipped"] = len(report["reference_overflow"][k])
        data[k] = {"counts": counts, "details": problems}
        print(label, part, s, counts, flush=True)
    save_json(folder / "diagnostics.json", data)
    if label in ("repair", "phase") and part == "gj":
        draw(folder / "details-24.png", info, targets, prior, masks)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("part", choices=["confirm", "test", "gj", "novel", "raster"])
    p.add_argument("--label", default="repair")
    args = p.parse_args()
    run(args.root, args.part, args.label)
