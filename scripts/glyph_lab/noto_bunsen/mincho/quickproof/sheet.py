"""Portable offline proof, with an independent overlay for localizing edits."""

from __future__ import annotations

import base64
from collections import Counter
from html import escape

import cv2
import numpy as np
from noto_parts import check

from ... import figure_checks as checks
from .run import impression

QUEUES = {
    "spill": "指定範囲外の変更",
    "inspect": "差・判別保留",
    "other": "測定値が一致したまま変更",
    "manual": "目視項目",
    "variant": "異体字",
    "control": "前回の比較用",
    "repeat": "変更後に測定値が一致",
    "steady": "変更なし",
}
LEGEND = {**checks.LEGEND, "control": "未生成"}
HEAD = """<!doctype html><html lang="ja">
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>文選明朝 OFL　差分校正</title>
<style>
:root{font:16px/1.65 system-ui,sans-serif;color:#202b29;background:#f4f2ec}
*{box-sizing:border-box}
body{max-width:71rem;padding:1.5rem;margin:auto;overflow-wrap:anywhere}
header{border-top:4px solid #254e45;padding:1.5rem .4rem .4rem}
h1{font:600 clamp(22px,4.5vw,36px)/1.4 serif;letter-spacing:.06em;margin:.4rem 0 .7rem}
h2{font-size:1.15rem;letter-spacing:.03em;margin:0}
h2 small{font-weight:normal;margin-left:.7rem}
p{margin:.4rem 0}
small,summary,figcaption,.meta{font-size:.88rem;color:#53635e}
a{color:#07554d;text-underline-offset:.2em}
nav{position:sticky;top:0;z-index:1;background:#f4f2ecf5;display:flex;gap:.45rem;flex-wrap:wrap;padding:.6rem 0}
button{font:inherit;font-size:.92rem;color:#18483b;background:white;border:1px solid #819c8f;border-radius:.35em;padding:.26em .68em;cursor:pointer}
button[aria-pressed=true]{background:#174f44;color:white}
article{margin:.7rem 0 1.35rem;border:1px solid #cfdbd4;background:white;padding:1rem;border-radius:.45em;scroll-margin-top:8rem}
section{display:flex;align-items:baseline;justify-content:space-between;gap:.5em;flex-wrap:wrap}
mark{background:#e4f0ee;color:#1c493f;padding:.15em .4em;border-radius:4px;font-size:.85rem}
.warn,.first mark{color:#903309;background:#fff0dd}
.old{color:#b54010}.new{color:#086699}
figure{margin:0;min-width:0;text-align:center}
img{max-width:100%;height:auto;display:block;margin:auto}
.grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));margin:.65rem auto;max-width:64rem;gap:.55rem}
details{margin-top:.5rem}
summary{cursor:pointer}
[hidden]{display:none!important}
@media(max-width:680px){body{padding:.65rem}.grid{grid-template-columns:1fr 1fr}nav{position:static;gap:.3rem}article{padding:.7rem}button{font-size:.83rem}}
@media print{body{padding:0;background:white}article{break-inside:avoid}nav{display:none}}
</style>"""
SCRIPT = """
<script>
const cards=[...document.querySelectorAll('article')], buttons=[...document.querySelectorAll('nav button')];
function filter(key) {
  if(!buttons.some(b=>b.value===key)) key="all";
  buttons.forEach(b=>b.setAttribute('aria-pressed',String(b.value===key)));
  for(const card of cards) card.hidden=key!=="all"&&!card.dataset.list.split(" ").includes(key);
}
for(const b of buttons) b.onclick=()=>{
  filter(b.value);
  try { history.replaceState(null,"","#"+b.value); } catch {}
  document.querySelector('article:not([hidden])')?.scrollIntoView();
};
filter(location.hash.slice(1));
</script></html>"""


def overlay(old, new):
    """BGR. Shared ink stays dark, removals are orange and additions blue."""
    a, b = old.astype(np.float32) / 255, new.astype(np.float32) / 255
    image = (1 - np.maximum(a, b))[..., None] * 255
    return np.rint(
        image
        + np.minimum(a, b)[..., None] * [39, 39, 39]
        + np.maximum(a - b, 0)[..., None] * [13, 81, 210]
        + np.maximum(b - a, 0)[..., None] * [188, 108, 0]
    ).astype(np.uint8)


def panel(title, image):
    ok, png = cv2.imencode(".png", image, [cv2.IMWRITE_PNG_COMPRESSION, 2])
    check(ok, "Could not encode proof image")
    data = base64.b64encode(png).decode("ascii")
    return (
        f'<figure><figcaption>{escape(title)}</figcaption><img width="{image.shape[1]}"'
        f' height="{image.shape[0]}" loading="lazy" alt="{escape(title)}"'
        f' src="data:image/png;base64,{data}"></figure>'
    )


def tags(row):
    result = ["all"]
    if row.group:
        result.append("variants")
    if row.tables:
        result.append("changed")
    if row.priority in ("inspect", "spill", "manual"):
        result.append("urgent")
    if row.tables and row.old == row.new == "match":
        result.append("other")
    return result


def card(row, faces, site):
    title = escape(row.figure)
    if site and row.mode != "control":
        title = f'<a href="{escape(site)}#scope=admin&amp;q={title}">{title}</a>'
    first = row.priority in ("spill", "inspect", "other", "manual")
    desc = QUEUES[row.priority]
    if row.group:
        desc += "　" + row.group + " の組"
    state = (
        "変更あり" if row.tables else "比較用" if row.mode == "control" else "変更なし"
    )
    heading = f"{title}<small>{escape(row.sequence)}　{state}</small>"
    reference, old, current = [impression(*face, size=240) for face in faces]
    content = [
        f'<article id="{row.figure}" class="{"first" if first else ""}" data-list="{" ".join(tags(row))}">',
        f"<section><h2>{heading}</h2><mark>{escape(desc)}</mark></section>",
        "<p>"
        + escape(row.expected or "画数、部品の形と配置、余白を目視してください。")
        + "</p>",
        '<div class="grid">',
        panel(
            ("IPAmj" if row.figure.startswith("MJ") else "追加明朝")
            + f"　{row.ref_gid}",
            255 - reference,
        ),
        panel("前回", 255 - old),
    ]
    if row.mode != "control":
        content.extend(
            [
                panel("今回" if row.mode == "otc" else "試し刷り", 255 - current),
                panel("前回・今回の重ね合わせ", overlay(old, current)),
            ]
        )
    content.append("</div>")
    if row.mode == "control":
        content.append(
            "<p>比較用に前回の字形を表示しています。今回は再生成していません。</p>"
        )
    else:
        content.append(
            f'<p class="meta">参照　{LEGEND[row.reference]}　／　前回　{LEGEND[row.old]}　→　今回　{LEGEND[row.new]}</p>'
        )
    detail = (
        f"文選 OFL　{row.figure[:2]}面 GID {row.ofl_gid}　{row.tables}　{row.method} {row.source}"
        f"　{row.probe}　参照 {row.ref_value}　前回 {row.old_value}　今回 {row.new_value}"
    )
    content.append(
        "<details><summary>出典と検査値</summary>"
        + escape(detail)
        + "</details></article>"
    )
    return "\n".join(content)


def render_sheet(out, report, samples, show_all):
    shortlist = [
        pair
        for pair in samples
        if show_all
        or not report["changed"]
        or pair[0].priority != "steady"
        or pair[0].figure in report["figures"]
    ]
    rank = {key: i for i, key in enumerate(QUEUES)}
    grouped = {}
    for row, _ in shortlist:
        if row.group:
            grouped[row.group] = min(
                grouped.get(row.group, rank["variant"]), rank[row.priority]
            )

    def order(pair):
        row = pair[0]
        return (
            grouped.get(row.group, rank[row.priority]),
            row.group or row.figure,
            row.figure,
        )

    totals = Counter(t for row, _ in shortlist for t in tags(row))
    report["shown"] = len(shortlist)
    partial = report["mode"] == "draft"
    message = (
        f"指定した処理で {report['rebuilt']:,} 字形を再生成しました。範囲外の字形と組版は本ビルドで確認してください。"
        if partial
        else f"前回と今回の両面で {report['compared']:,} グリフの輪郭と縦横のメトリクスを照合しました。"
    )
    with (out / "index.html").open("w", encoding="utf8") as f:

        def put(text):
            print(text, file=f)

        put(HEAD)
        put(
            "<header><small>文選明朝 OFL　／　Regular 400　"
            + ("部分試作" if partial else "OTC の比較")
            + "</small>"
        )
        title = (
            f"変更 {report['changed']:,} 字形の校正"
            if report["changed"]
            else "図形番号のある字形に変更なし"
        )
        put(f"<h1>{title}</h1><p>{message}</p>")
        if report.get("unsealed_tables"):
            put(
                '<p class="warn">試作用に変更した表を使用しています。配布前に出典と変更内容を確認してください。</p>'
            )
        if "verified" in report:
            put(
                f"<p>再生成した {report['verified']:,} 字形の輪郭、縦横のメトリクス、160px の表示は照合用の OTC と一致しました。</p>"
            )
        for key, text in (
            ("unmapped", "番号のない変更・追加グリフ"),
            ("not_rebuilt", "照合用 OTC で変わった対象外の字形"),
        ):
            count = report.get(key)
            if count:
                count = len(count) if isinstance(count, list) else count
                put(
                    f'<p class="warn">{text}が {count} 件あります。検査記録を確認してください。</p>'
                )
        put(
            '<p>同じ図形番号で照合しています。重ね合わせの<span class="old">橙は前回のみにある画</span>、<span class="new">青は今回のみにある画</span>です。測定値の一致は指定箇所に限ります。</p>'
        )
        extra = (
            '<a href="other.tsv">番号なし・追加分</a>' if report.get("unmapped") else ""
        )
        put(
            f'<p class="meta">掲載 {len(shortlist):,} 件　／　<a href="proof.tsv">判定表 {len(samples):,} 件</a>　<a href="summary.json">検査記録</a>　{extra}</p></header>'
        )
        put('<nav aria-label="絞り込み">')
        for key, name in [
            ("all", "掲載分"),
            ("urgent", "要確認"),
            ("other", "測定値が同じ変更"),
            ("variants", "異体字の組"),
            ("changed", "変更のみ"),
        ]:
            if totals[key]:
                put(f'<button value="{key}">{name} {totals[key]:,}</button>')
        put("</nav><main>")
        for row, faces in sorted(shortlist, key=order):
            put(card(row, faces, report.get("site")))
        put("</main>" + SCRIPT)
