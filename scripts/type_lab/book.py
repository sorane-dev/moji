"""Offline proof sheets, typeset from the native drafts and the exported fonts."""

import argparse
import json
import subprocess
from base64 import b64encode
from collections import defaultdict
from html import escape
from io import BytesIO
from pathlib import Path
from urllib.parse import urlencode

from PIL import Image, ImageFont
from prepare import EVAL_FACES, EXE, HERE, LAB, ROOT, digest

PRINT = HERE / "print"
CHARS = "永木森明曜書國橋鬱"
TEXT = "文選明朝活字東京印刷美術研究所"
EXAMPLES = ["⿰木永", "⿱⿰木木心", "⿰氵⿱日月", "⿱雨⿰田永"]
STYLES = {"Mincho": "明朝", "Gothic": "ゴシック"}


def base64(data):
    return b64encode(data).decode("ascii")


def link(c, face, controls=None):
    query = {"glyph": c, "face": face, **(controls or {})}
    return escape("index.html#" + urlencode(query), quote=True)


def write(root, page, title, values, extra=""):
    tpl = (PRINT / f"{page}.html").read_text()
    for key, value in values.items():
        tpl = tpl.replace("{{" + key + "}}", str(value))
    assert "{{" not in tpl
    css = (
        (PRINT / "common.css").read_text() + (PRINT / f"{page}.css").read_text() + extra
    )
    header = f"""<!doctype html><html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; font-src data:; img-src data:">
<title>文選 作字室 ｜ {title}</title><style>{css}</style></head>
<body><header><div><b>文</b>文選<small>MOJI TYPE LAB　/　{title}</small></div>
<nav><a href="specimen.html">作字見本</a><a href="compare.html">二案比較</a><a href="review.html">校正表</a><a class="chip" href="index.html" target="_blank" rel="noopener">作字室を開く ↗</a></nav></header><main>"""
    footer = """</main><footer><p>文選 作字室　試作版　　骨格データ © 2009 GlyphWiki Project</p><span>各ページへの移動には同じフォルダーの HTML ファイルが必要です。</span></footer></body></html>"""
    out = root / (page + ".html")
    out.write_text(header + tpl + footer, encoding="utf8")
    print(out, out.stat().st_size, flush=True)


def render(root, face, label, *, text=None, ids=None, method=None):
    out = root / "specimens" / face / label
    command = [
        EXE,
        "draw",
        "--dict",
        root / "dictionary.json",
        "--face",
        face,
        "--out",
        out,
    ]
    command += ["--ids", ids] if ids else ["--text", text]
    if method:
        command += ["--font-only", "--comparison", method]
    subprocess.run(command, check=True, cwd=ROOT, stdout=subprocess.DEVNULL)
    return out


def specimen(root):
    results = json.loads((root / "results.json").read_text())
    scores = results["optics"]["random"]
    outside = results["external"]["random"]
    css = []

    def font(directory):
        code = f"proof{len(css)}"
        payload = base64((directory / "proof.ttf").read_bytes())
        css.append(
            f"@font-face{{font-family:{code};src:url(data:font/ttf;base64,{payload}) format('truetype')}}"
        )
        return code

    grid = ['<span class="id">IDS</span>'] + [
        f'<span class="id">{ids}</span>' for ids in EXAMPLES
    ]
    lines = []
    comparison = []
    for style, genre in STYLES.items():
        fam = "NotoSerifCJK" if style == "Mincho" else "NotoSansCJK"
        regular, bold = fam + "-Regular", fam + "-Bold"
        directory = render(root, regular, "line", text=TEXT)
        code = font(directory)
        for i in (0, 1):
            lines.append(
                (
                    i,
                    f'<b>{genre}</b><div class="{"small" if i else "large"}" style="font-family:{code}">{TEXT}</div>',
                )
            )
        grid.append(f'<div class="label">{genre}<small>Regular</small></div>')
        for i, ids in enumerate(EXAMPLES):
            item = render(root, regular, f"ids{i}", ids=ids)
            p = json.loads((item / "uE000.json").read_text())
            paths = "".join(p["paths"])
            desc = escape(f"{ids} {genre}　最も狭い部品間の白 {p['clearance']} / 200")
            grid.append(
                f'<a class="glyph" href="{link(ids, regular)}" target="_blank" rel="noopener" title="{desc}"><svg role="img" aria-label="{desc}" viewBox="0 0 200 200"><path d="{paths}"/></svg></a>'
            )
        table = [f"<article><h3>{genre}</h3>"]
        for mode, label in [
            ("standard", "標準 KAGE"),
            ("sampled", "手本16字の採寸と規則"),
            (None, "学習を加えた試作"),
        ]:
            path = render(root, bold, mode or "proposal", text=CHARS, method=mode)
            font_name = font(path)
            ft = ImageFont.truetype(
                path / "proof.ttf", 200, layout_engine=ImageFont.Layout.BASIC
            )
            ink = sum(sum(bytes(ft.getmask(c, mode="L"))) for c in CHARS) / (
                255 * 400 * len(CHARS)
            )
            table.append(
                f'<div class="row"><label>{label}</label><span class="stat">{ink:.1f}%</span></div><div class="example" style="font-family:{font_name}">{CHARS}</div>'
            )
        comparison.append("".join(table) + "</article>")
    readings = "".join(
        f"<div><dt>{title}</dt><dd>{scores['sampled'][k]:.2f} → {scores['flow'][k]:.2f}</dd></div>"
        for k, title in (
            ("ink", "黒み"),
            ("span", "字面の幅と高さ"),
            ("center", "墨の中心"),
            ("gap", "画間の白"),
        )
    )
    write(
        root,
        "specimen",
        "作字見本",
        {
            "n": scores["characters"],
            "cases": format(scores["cases"], ","),
            "glyphs": "".join(grid),
            "lines": "".join(row for _, row in sorted(lines, key=lambda r: r[0])),
            "comparison": "".join(comparison),
            "readings": readings,
            "outside": format(outside["cases"], ","),
            "before": f"{outside['sampled']['ink']:.2f}",
            "after": f"{outside['flow']['ink']:.2f}",
        },
        "".join(css),
    )


def picture(font, c, n):
    mask, (x, y) = font.getmask2(c, mode="L", anchor="ls")
    tile = Image.new("L", (n, n), color=255)
    tile.paste(
        Image.frombytes("L", mask.size, bytes(mask)).point(lambda v: 255 - v),
        (x, y + round(0.88 * n)),
    )
    out = BytesIO()
    tile.save(out, format="PNG")
    return f'<img width="{n}" height="{n}" alt="{c}" src="data:image/png;base64,{base64(out.getvalue())}">'


def review(root):
    audit = root / "fonts/audit.json"
    data = json.loads(audit.read_text())
    suggestions = json.loads((root / "fonts/refine.json").read_text())
    if suggestions["audit"] != digest(audit):
        raise ValueError("rerun refine on these font proofs")
    fonts = {}
    variants = {}
    for style, info in data["fonts"].items():
        path = root / "fonts" / f"MojiDraft-{style}.ttf"
        if info["sha256"] != digest(path):
            raise ValueError(f"rerun audit for {style}")
        alt = root / "refine" / style / "preview.ttf"
        if (
            suggestions["suggestions"].get(style)
            and digest(alt) != suggestions["preview"][style]
        ):
            raise ValueError(f"rerun refine for {style}")
        for px in [16, 24, 48]:
            fonts[style, px] = ImageFont.truetype(
                path, px, layout_engine=ImageFont.Layout.BASIC
            )
            if suggestions["suggestions"].get(style):
                variants[style, px] = ImageFont.truetype(
                    alt, px, layout_engine=ImageFont.Layout.BASIC
                )
    pairs = defaultdict(list)
    for style, c, other, n in data["disagreements"]:
        pairs[style, c, other].append(n)
    blocks = []
    for (style, c, other), sizes in sorted(
        pairs.items(), key=lambda pair: (-len(pair[1]), pair[0][1], pair[0][0])
    ):
        code, guess = [f"U+{ord(s):04X}" for s in (c, other)]
        face = data["fonts"][style]["face"]
        title = STYLES[style]
        size = "/".join(map(str, sorted(sizes)))
        px = min(sizes)

        def img(s, n, style=style):
            return picture(fonts[style, n], s, n)

        originals = "".join(
            f"<span><small>{n}px</small>{img(c, n)}{img(other, n)}</span>"
            for n in sorted(sizes)
        )
        suggestion = suggestions["suggestions"].get(style, {}).get(c)
        option = '<small class="absent">条件を満たす別案なし</small>'
        if suggestion:
            ctl = suggestions["options"][suggestion["index"]]
            changes = []
            if ctl["seed"]:
                changes.append(f"別案 {ctl['seed']}")
            if "aperture" in ctl:
                changes.append(f"ふところ {round(100 * ctl['aperture']):+}")
            for key, term in (
                ("size", "字面"),
                ("horizontal", "横画"),
                ("vertical", "縦画"),
            ):
                if key in ctl:
                    changes.append(f"{term} {round(100 * ctl[key])}%")
            tiles = "".join(
                f"<span><small>{n}px</small>{picture(variants[style, n], c, n)}</span>"
                for n in (16, 24, 48)
            )
            option = f"""<details><summary>別案と見比べる</summary>
<div class="pair"><div><span class="label">初案</span><br>{img(c, px)}</div>
<div><span class="label">別案</span><br>{picture(variants[style, px], c, px)}</div></div>
<div class="sizes">{tiles}</div>
<div class="row"><small>{" ・ ".join(changes)}</small><a href="{link(c, face, ctl)}" target="_blank" rel="noopener">別案を編集 ↗</a></div></details>"""
        blocks.append(f"""<article data-style="{style}" data-name="{title}" data-sizes="{size}" data-keys="{c} {code} {other} {guess}">
<div class="row"><div class="tag">{title}</div><span>{size} px　／　{px} px を拡大</span></div>
<div class="pair"><div><span class="label">入力</span><br>{img(c, px)}<p><strong>{c}</strong><small>{code}</small></p></div>
<div><span class="label">第一候補</span><br>{img(other, px)}<p><strong>{other}</strong><small>{guess}</small></p></div></div>
<div class="sizes">{originals}</div><div class="row bottom">
<select aria-label="{title} {c} の校正"><option>未確認</option><option>要修正</option><option>確認済</option></select>
<a href="{link(c, face)}" target="_blank" rel="noopener">「{c}」の初案を編集 ↗</a></div>{option}</article>""")
    write(
        root,
        "review",
        "校正表",
        {
            "m": data["fonts"]["Mincho"]["flagged"],
            "g": data["fonts"]["Gothic"]["flagged"],
            "alternatives": sum(map(len, suggestions["suggestions"].values())),
            "pairs": "".join(blocks),
        },
    )


def compare(root):
    """Sixteen comparisons. Use the very same full TTFs as the reader test."""
    import random

    reader = root / "reader"
    line_samples = (
        "活版印刷研究資料",
        "東京駅前案内地図",
        "日本文学全集刊行",
        "森林資源保護活動",
        "美術工芸作品展示",
        "東西文化交流事業",
        "新春書道展覧会場",
        "電車運転時刻変更",
    )
    data = json.loads((reader / "results.json").read_text())
    sample = reader / "queries.txt"
    if (
        data["samples"] != digest(sample)
        or data["inventory"] != digest(root / "jis.txt")
        or data["generator"] != digest(ROOT / "presets/type-lab/optics.safetensors")
    ):
        raise ValueError("use the full fonts and evaluation set from reader.py")
    other = random.Random(72107).sample(sample.read_text(), 64)
    cases = []
    for i, face in enumerate(EVAL_FACES):
        title = (
            ("Noto CJK JP" if i < 4 else "BIZ UD")
            + "　"
            + ("ゴシック" if i % 2 else "明朝")
            + " "
            + face.split("-")[-1]
        )
        # The lookup string and all labels are constants or whitelisted kanji.
        for idx, chars in enumerate(
            [line_samples[i], "".join(other[i * 8 : i * 8 + 8])]
        ):
            assert len(chars) == 8 and set(chars) <= set(
                (root / "common.txt").read_text()
            )
            case = {
                "face": title,
                "id": face,
                "text": chars,
                "kind": "見出し" if idx == 0 else "未学習字",
                "images": [],
            }
            for method in ("sampled", "flow"):
                path = reader / face / method / "proof.ttf"
                shipped = "MojiDraft-" + ("Gothic" if i % 2 else "Mincho") + ".ttf"
                if (
                    method == "flow"
                    and i < 2
                    and digest(path) != digest(root / "fonts" / shipped)
                ):
                    raise ValueError("draft TTF and evaluated full font differ")
                images = []
                for n in (64, 24, 16):
                    ft = ImageFont.truetype(
                        path, n, layout_engine=ImageFont.Layout.BASIC
                    )
                    images.append(
                        f'<div class="strike n{n}">'
                        + "".join(picture(ft, c, n) for c in chars)
                        + "</div>"
                    )
                case["images"].append("".join(images))
            cases.append(case)
    write(
        root,
        "compare",
        "二案比較",
        {"cases": json.dumps(cases, ensure_ascii=False, separators=(",", ":"))},
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=LAB)
    args = parser.parse_args()
    specimen(args.root.resolve())
    review(args.root.resolve())
    compare(args.root.resolve())
