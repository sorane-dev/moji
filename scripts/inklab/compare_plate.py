"""Print a compact cross-section with both improvements and regressions.

Use the unrounded 256-tone artifacts. The two cuts and eight characters are
purposive examples. The header numbers cover all four cuts, not this selection.
"""

from argparse import ArgumentParser
from base64 import b64encode
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image

from compare_book import PAGE, CASES, SLICES
from compose_proof import read
from sources import ROOT, hash_of
from verify_field import browser

EXAMPLES = (
    ("BIZUDMincho-Regular", "明朝", "申臣杜声"),
    ("BIZUDGothic-Regular", "ゴシック", "巫桜些岩"),
)
LABELS = [
    ("kage", "旧試作", "KAGE による記述"),
    ("before", "復元前", "組んだ原稿を変換"),
    ("draw", "新案", "復元も使って変換"),
    ("target", "実物", "BIZ UD 標準"),
]


def picture(v):
    buf = BytesIO()
    Image.fromarray(v).save(buf, "PNG")
    return '<img src="data:image/png;base64,' + b64encode(buf.getvalue()).decode() + '">'


def render(root, chrome, dest):
    entries = {tag: (loc, method) for tag, loc, method in SLICES}
    data = read(root / "comparison/photos.json")
    assert data["chars"] == CASES and round(data["total"]["draw"]["iou"], 4) == 0.7103
    body = []
    body.append("""<div class="title">
      <div><div class="upper">作字実験室　／　固定した16字からの書体設計</div>
      <h1>ほかの字に入る前の姿を探す</h1>
      <p>手本は一三川井口日中土大山青春海朝語機。試験した633字から、改善と失敗の双方を選んだ。</p></div>
      <div class="summary">全4書体・延べ2,532字　重なりの平均
      <div class="score">0.631 <span>→</span> <strong>0.710</strong></div>
      <div>旧試作　　　　　新案</div></div>
      </div>
      <div class="grid cap"><div>8字の例</div><h2>明朝　／　標準</h2><h2>ゴシック　／　標準</h2></div>""")
    pixels = {}
    for key, _, _ in LABELS:
        folder, method = entries[key]
        for face, _, chars in EXAMPLES:
            ids = [CASES.index(c) for c in chars]
            path = root / folder / face / ("score-" + method + ".npz")
            with np.load(path) as z:
                pixels[key, face] = (z["ink"][ids], z["iou"][ids])
    for k, (key, label, note) in enumerate(LABELS):
        body.append(
            f'<div class="grid {key}"><div class="label"><b>{label}</b><small>{note}</small></div>'
        )
        for face, _, chars in EXAMPLES:
            imgs, scores = pixels[key, face]
            for j, c in enumerate(chars):
                patch = picture(255 - imgs[j])
                if key == "target":
                    detail = c
                elif key == "draw":
                    diff = scores[j] - pixels["kage", face][1][j]
                    shade = "up" if diff >= 0 else "down"
                    detail = f'{scores[j]:.3f} <i class="{shade}">{diff:+.3f}</i>'
                else:
                    detail = f"{scores[j]:.3f}"
                body.append(f'<div class="cell">{patch}<div>{detail}</div></div>')
        body.append("</div>")
    check = next(x for x in data["faces"] if x["name"] == "BIZUDGothic-Regular")
    assert check["rows"]["draw"]["label"][CASES.index("岩")] == "宕"
    body.append("""<div class="foot"><div><b>「申」の縦画</b>　「眒」「呻」などの中の形から、中心を通る縦画を復元した。</div>
      <div><b>「声」の欠け</b>　復元すると下が消えた。「岩」は実物も「宕」と照合された。</div></div>
      <div class="note">数字は実物との重なり（IoU）。色付きは旧試作との差。原資料　GlyphWiki Project、Noto CJK、BabelStone IDS、BIZ UD 明朝・ゴシック</div>""")
    css = """
    *{box-sizing:border-box}body{margin:0;color:#223336;background:#f4f2ec;font:21px/1.5 'Noto Sans CJK JP',sans-serif}
    main{width:1512px;padding:38px 46px 28px}
    .title,.foot{display:flex;align-items:center;justify-content:space-between}
    .title{border-bottom:2px solid #233635;padding-bottom:22px}
    .upper{font-size:19px;font-weight:600;letter-spacing:.11em;color:#006a5d}
    h1{font:600 45px/1.5 'Noto Serif CJK JP',serif;margin:8px 0;letter-spacing:.05em}
    p{margin:0;color:#526567;font-size:19px}
    .summary{text-align:center;font-size:18px;background:#fffefa;border:1px solid #cfd9d3;padding:13px 20px;border-radius:6px}
    .score{font:bold 40px/1.55 monospace}.score span{font-weight:400;color:#708b83}
    .grid{display:grid;grid-template-columns:180px repeat(8,1fr);border-bottom:1px solid #d5d8d1;background:white}
    .cap{font-size:17px;align-items:center;background:transparent;text-align:center;color:#46605a}
    .cap h2{margin:0;padding:9px;grid-column:span 4;font-size:22px;letter-spacing:.18em}
    .cap h2:last-child,.cell:nth-child(6){border-left:2px solid #c5d2cb}
    .cell{padding:6px 3px 7px;text-align:center;font:18px/1.45 'Noto Sans CJK JP',monospace;font-variant-numeric:tabular-nums;color:#4d6360}
    .cell img{height:128px;width:128px;display:block;margin:auto}
    .label{display:flex;flex-direction:column;align-items:start;justify-content:center;padding-left:17px;background:#fcfbf7}
    .label b{font-size:27px}.label small{font-size:16px;color:#556765}.draw .label{border-left:6px solid #007668;background:#e2f0eb;padding-left:11px;color:#006a5d}
    i{font-style:normal;font-weight:600;font-size:17px}.up,strong{color:#007162}.down{color:#b84d2c}
    .draw .cell{background:linear-gradient(to top,#eef7f3 32px,white 32px)}
    .target .cell{font-size:18px;color:#6b7976}
    .foot{font-size:18px;padding:18px 12px 13px 0;gap:18px}.foot div:first-child b{color:#006a5d}.foot div:last-child b{color:#a84b32}
    .note{font-size:16px;color:#526567;padding-top:11px;border-top:1px solid #c5d2cb}
    """
    with browser(chrome) as b:
        ctx = b.new_context(viewport=dict(width=1512, height=1400))
        ctx.set_offline(True)
        q = ctx.new_page()
        q.set_content(
            "<!doctype html><html lang=ja><meta charset=utf-8><style>"
            + css
            + "</style><main>"
            + "".join(body)
            + "</main>"
        )
        q.evaluate("document.fonts.ready")
        assert q.locator("img").count() == 32
        assert q.evaluate("[...document.images].every(x=>x.complete&&x.naturalWidth==128)")
        assert q.evaluate("document.body.scrollWidth===1512")
        q.locator("main").screenshot(path=dest)
    print(dest, dest.stat().st_size, hash_of(dest))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path, default=PAGE.with_suffix(".png"))
    p.add_argument("--chrome", default="/usr/bin/google-chrome")
    a = p.parse_args()
    render(a.root, a.chrome, a.out)
