"""A short Japanese briefing. All figures are original proof curves.
No reference fonts or network requests during PDF production.
"""

import json
import re
from argparse import ArgumentParser
from hashlib import sha256
from html import escape
from pathlib import Path
from unicodedata import normalize

from playwright.sync_api import sync_playwright
from pypdf import PdfReader

BASE = Path("presets/ink-lab")
INK = "#122326"
TEAL = "#0b6265"
RED = "#a03e22"
REPO = "https://github.com/sorane-dev/moji/"
RESEARCH = REPO + "blob/feat/ink-lab/docs/ink-lab-"
WEIGHTS = REPO + "blob/feat/mincho-static-weights/docs/static-weights.md"
PROOF = REPO + "blob/feat/kage-proof/docs/terminal-review.md"


def read(name):
    return json.loads((BASE / name).read_bytes())


def check(ok, why):
    if not ok:
        raise ValueError(why)


def ink(paths, box=(0, 0, 200, 200), color=INK, transform="", mark=None, css=""):
    body = ""
    for part in paths:
        face, d = part if isinstance(part, tuple) else (color, part)
        check(
            re.fullmatch(r"[MmLlHhVvQqTtCcSsZz0-9eE.+, -]+", d), "unexpected path data"
        )
        body += f'<path d="{d}" fill="{face}" transform="{transform}"/>'
    if mark:
        x, y, w, h = mark
        body += f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="none" stroke="{RED}" stroke-width="1.1"/>'
    rect = " ".join(map(str, box))
    return f'<svg class="{css}" viewBox="{rect}" xmlns="http://www.w3.org/2000/svg">{body}</svg>'


def font(item, **kw):
    em, asc, d = item
    return ink([d], transform=f"scale({200 / em}) translate(0 {asc}) scale(1 -1)", **kw)


def drawings(data, ch, method, only=None):
    strokes = data["strokes"][ch]
    lines = list(strokes["paths"])
    for i, _, fixed, generated in strokes["cuts"]:
        if method and (only is None or only == i):
            lines[i] = (fixed if method == 1 else generated) or lines[i]
    return lines


def page(i, label, header, body, links):
    refs = "".join(f'<a href="{url}">{escape(t)}</a>' for t, url in links)
    return f"""<article class="{label}">
      <header><span>文選明朝　／　作字研究</span><small>{header}</small></header>
      <main>{body}</main>
      <footer><div>{refs}</div><div class="num">2026.12.16　　 {i:02d}　/　05</div></footer>
    </article>"""


def cover(data):
    panels = ""
    for method, label in [(0, "従来の描画"), (2, "周囲を読んで筆端を生成")]:
        paths = drawings(data, "永", method)
        crop = (52, 167, 68, 29)
        title = "good" if method else ""
        panels += f"""<figure>
        <div class="label {title}">{label}</div>
        {ink(paths, mark=crop, css="big")}
        {ink([paths[2]], box=crop, css="zoom")}
        </figure>"""
    return page(
        1,
        "cover",
        "KAGE　×　機械学習",
        f"""
        <div class="kicker">研究報告　｜　結論</div>
        <h1>同じ「永」に、違うはねを。</h1>
        <p class="lead">KAGEの原稿を保ち、周囲の画に合わせて鱗・払い・はねを描き分けられました。いま役立つのは、作字者に直す場所と選べる案を返す機能です。</p>
        <div class="block">{panels}</div>
        <p class="note">上は同じ原稿「永」を明朝で描いたもの。下は縦画の終わりを同じ倍率で拡大しました。輪郭の一部を学習した曲線に替え、ほかの画にぶつかる場合は元の形を残します。</p>
        <section>
        <div class="section"><i>01</i><b>原稿を起こす</b><p>一字の印字から二つの部品を選び、位置を決めます。既存の外字を直すときは、元の画を残し、違いのある一画を提案します。</p></div>
        <div class="section"><i>02</i><b>筆端を描く</b><p>学習から外した611字の筆端2,384か所で手本との差を測りました。効果が大きいのははね、課題が多いのは左払いです。</p></div>
        <div class="section"><i>03</i><b>出力して確かめる</b><p>3ウェイトを実装し、太さの順序や異体字の違いを検査しました。人が美しいと感じるか、本文で読みやすいかは未確認です。</p></div>
        </section>
        """,
        [
            ("筆端の試し刷り", RESEARCH + "finish.md"),
            ("KAGEへの応用", RESEARCH + "frame.md"),
        ],
    )


def manuscript(data):
    out = ""
    for mode, label in [
        ("adaptive", "接触を推定して配置"),
        ("guarded", "すき間を優先して配置"),
    ]:
        p = data["pair"][mode]
        color = ink(list(zip([RED, TEAL], p["components"], strict=True)))
        out += f"""<figure><div class="label">{label}</div>
          <div class="row">{color}{ink([p["gothic"]])}</div>
          <figcaption>明朝　／　ゴシック</figcaption></figure>"""
    q = data["proposal"]
    l, t, w = q["box"]
    close = ""
    for name, note in [("before", "原稿"), ("after", "修正案")]:
        close += f"""<figure>{font(q[name], box=(l, t, w, w))}<figcaption>{note}</figcaption></figure>"""
    air = read("parts/extra-air.json")["matched"]
    diff = air["paired"]["guardedToAdaptive"]["anyMismatch"]
    base = air["paired"]["adaptive"]["anyMismatch"]
    g = read("frame/grafts.json")
    return page(
        2,
        "draft",
        "01　／　KAGE定義の生成と校正",
        f"""
       <div class="kicker">定義　｜　部品と画の位置</div>
       <h2>「排」の手偏は、どこまで寄せるか。</h2>
       <p class="lead">印字を左右に分け、約3万の候補から「扌」と「非」を選びました。部品は同じでも、枠の置き方で手偏の右端が横画と重なります。明朝とゴシックで見比べてください。</p>
       <div class="duo">{out}</div>
       <p class="note">左は元の原稿にあった接触を再現した案。右は両書体で離した案です。朱と青緑は部品の区別です。採用した枠と部品名を、編集できるKAGEの2行に戻せます。</p>
       <h3>接するか、離れるかを学習する</h3>
       <p>追加検査の{air["n"]:,}字で、接触の有無が元の原稿と食い違った字は、初案で{base["before"]:,}字、すき間優先で{diff["before"]:,}字、接触を学習した配置で{diff["after"]:,}字でした。すき間優先に比べて{diff["removed"]}字の食い違いが消え、別の{diff["appeared"]}字に生じました。元の原稿が最適とは限らないので、両案を残します。</p>
       <h3>すでに原稿がある字なら、一画に絞る</h3>
       <div class="cut">{close}
         <div class="blurb"><strong>外字 {q["id"]} の{q["stroke"]}画目</strong><br>
         ゴシックで横画の端に小さな白が残ります。部品から推定した横画を接続形にします。<br>
         <span class="edit">{escape(q["old"])}<br>{escape(q["new"])}</span></div>
       </div>
       <section><aside>警告のある外字{g["figures"]}字で{g["proposed"]:,}案を調べ、書体に出力しても改善したのは{g["stable"]["figures"]}字{g["stable"]["candidates"]}案。別の端点探索を加え、重複を除くと<strong>{g["union"]["figures"]}字{g["union"]["candidates"]}案が校正候補</strong>になりました。自動での置換や承認はしていません。</aside></section>""",
        [
            ("「排」を比べる", RESEARCH + "read.md"),
            ("外字の校正", RESEARCH + "proof.md"),
            ("作字台のコード", REPO + "tree/feat/kage-proof/experiments/part-reader"),
        ],
    )


def terminals(data):
    t = read("frame/separate.json")["results"]["test"]["terminals"]
    specifications = [
        ("三", 0, "scale", "鱗", (145, 9, 66, 49)),
        ("永", 2, "hook", "はね", (48, 155, 77, 53)),
        ("文", 2, "left", "左払い", (-2, 145, 76, 59)),
        ("永", 6, "right", "右払い", (136, 137, 72, 58)),
    ]
    examples = ""
    for ch, index, key, label, box in specifications:
        stats = t["perRole"][key]
        example = "".join(
            ink([drawings(data, ch, j)[index]], box=box) for j in range(3)
        )
        a, b, c = stats["means"]
        examples += f"""<div class="termline"><div class="role">{ch}　{label}<small>{stats["sites"]:,}か所</small>
        <small>{a:.2f} › {b:.2f} › <b class="good">{c:.2f}</b></small></div>{example}</div>"""
    a, b, c = t["macro"]
    lo, hi = t["fixedMinusContext95"]
    return page(
        3,
        "tips",
        "02　／　描画エンジン",
        f"""
      <div class="kicker">筆端　｜　形を決める手掛かり</div>
      <h2>一つの見本で、どこまで描けるか。</h2>
      <p class="lead">学習した形を一律に当てる案と、画の向きや太さ、周囲の余白に応じて曲線を生成する案を比べました。いずれも元の線に接続し、衝突などで保留した部分は従来のままです。</p>
      <div class="termline termhead"><div>手本との差</div><div>従来の描画</div><div>固定形</div><div class="good">周囲に応じて生成</div></div>
      {examples}
      <p class="note">図は実際に描いた同じ一画の先端。各行の数値はその種類全体での輪郭の平均距離です。全角を1,000とした値で、小さいほど手本に近くなります。固定形は学習例の中央値です。</p>
      <section><aside><strong>4種類を同じ重みで比べると、{a:.2f} → {b:.2f} → {c:.2f}。</strong><br>
      学習に含めない{t["characters"]}字の{t["sites"]:,}か所で検査しました。固定形からの改善は{b - c:.2f}で、字単位で繰り返し抽出した95%区間は{lo:.2f}〜{hi:.2f}です。手本はNoto Serif JPです。</aside></section>
      <div class="termnote"><p><strong>描き分けが効いたのは、はね</strong>固定形からさらに差が縮みました。右払いは、固定形に替えた段階で大きく改善しています。</p>
      <p><strong>左払いにはまだ迷いがある</strong>従来より手本との差が広がった77か所中、62か所は左払いです。細り方と、払う方向を分けて検証しています。</p></div>""",
        [
            ("筆端と囲みの測定", RESEARCH + "frame.md"),
            (
                "測定の内訳",
                REPO + "blob/feat/ink-lab/presets/ink-lab/frame/separate.json",
            ),
        ],
    )


def decision(data):
    prior = read("frame/selection.json")
    examples = ""
    box = (59.5 * 200 / 128, 87.5 * 200 / 128, 47 * 200 / 128, 16 * 200 / 128)
    for item, title in zip(
        data["amount"], ["変更を一緒に保留", "囲みの足だけ採用"], strict=True
    ):
        examples += f"""<figure><div class="label">{title}</div>
        {font(item, mark=box, css="big")}
        {font(item, box=box, css="zoom")}</figure>"""
    report = prior["measurements"]
    rows = ""
    for j, name in enumerate(["従来", "併用するか両方を保留", "片方だけも選べる"]):
        tr = report["ttf"][j]
        ot = report["otf"][j]
        n = sum(prior["counts"][j].values())
        rows += f"<tr><td>{name}</td><td>{n:,}</td><td>{tr['with_regions']:,}</td><td>{ot['with_regions']:,}</td></tr>"
    note = """128pxで消えた警告が、別の大きさや印字位置でも消えるとは限りません。太さや異体字の組を含めて再度試し刷りを行い、新しい警告が出た組は採用を保留します。"""
    return page(
        4,
        "print",
        "03　／　書体の出力と検査",
        f"""
      <div class="kicker">出力　｜　従来の線を選べるようにする</div>
      <h2>「量」の白を、足の長さで守る。</h2>
      <p class="lead">「里」の右端を拡大しました。左は縦画の足が、その下にある鱗に迫っています。輪郭の間に白は残っていますが、128pxで刷ると接触の警告が出ます。</p>
      <div class="duo amount">{examples}</div>
      <p class="note">右は、囲みの左右の足だけを学習した形に替えた案。横画の鱗も、KAGE定義もそのままです。図はTTFの輪郭を拡大しており、判定に使った画素より細かいところが見えます。</p>
      <h3>一緒に採用できないときに、片方を試す</h3>
      <table><thead><tr><th>標準ウェイト、70,203字</th><th>形の変化</th><th>警告あり TTF</th><th>同 CFF</th></tr></thead><tbody>{rows}</tbody></table>
      <p class="note">画の欠けや、開いていた白が閉じた箇所などを参照書体と比べました。この検査で方式も選んでいます。両形式とも警告が消えたMJの基本字は{prior["cleared"]}字。このうち{prior["byPen"]["BookFrame"]}字は囲みだけを採用しました。</p>
      <section><aside><strong>大きさが変わったら、もう一度確認する。</strong><br>{note}</aside></section>""",
        [
            (
                "警告の位置と71字の一覧",
                REPO + "blob/feat/ink-lab/presets/ink-lab/frame/selection.json",
            ),
            ("出力の手順", PROOF),
        ],
    )


def integration(data):
    rows = details = ""
    for name, label, w in (
        ("light", "Light", 300),
        ("current", "Regular", 400),
        ("medium", "Medium", 500),
    ):
        face = data["family"][name]
        samples = "".join(font(face["specimen"][c]) for c in "十丁永鬱")
        rows += (
            f'<div class="weights"><div>{label}<small>{w}</small></div>{samples}</div>'
        )
        d = face["dense"]
        n = face["ivs"]["mincho_collapsed_count"]
        details += f"""<tr><td>{label}</td><td>{d["mincho_mean_ink"]:.1%}</td><td>{d["topo_error_glyphs"]:,}</td>
        <td>{d["t_junction_gap_glyphs"]:,}</td><td>{n}</td></tr>"""
    return page(
        5,
        "closing",
        "04　／　実装の優先順位",
        f"""
       <div class="kicker">ISSUE 62　｜　文選明朝の3ウェイト</div>
       <h2>同じ原稿で、どこまで太くできるか。</h2>
       <p class="lead">Light・Regular・Mediumを同じKAGEから出力しました。標準ウェイトのフォントは従来版とバイト単位で一致します。ここでは、前のページまでの試験的な筆端生成を外しています。</p>
       <div>{rows}</div>
       <h3>太くなると、接続は増え、白は減る</h3>
       <table><thead><tr><th>TTF</th><th>墨の割合</th><th>形の警告</th><th>接続のすき間</th><th>異体字の区別が弱い組</th></tr></thead><tbody>{details}</tbody></table>
       <p class="note">左の3項目は25画以上の6,429字、右端は異体字8,261組の検査。TTFとCFFの両方で、空白を除く70,203字を24・192・512pxで刷り、ウェイト間で墨の総量が逆転した字は0字でした。同量の字はあります。</p>
       <section><aside><strong>本流への提案</strong><br>
       まず3ウェイトの出力と検査を独立して取り込み、次に定義生成へ一画の修正と取り消しを加える案です。筆端の生成は作字者が試せる選択肢として残し、本文での読みやすさと好みを比較してから標準にするか判断します。</aside></section>
       <p class="credits">使用資料　GlyphWiki、デジタル庁の行政事務標準文字、IPAmj明朝、Noto Serif JP、しっぽり明朝ほか。<br>図は研究版が出力した輪郭です。公開書体への反映や、行政手続で使える字体の認定を示すものではありません。</p>
       """,
        [
            ("Issue #62", REPO + "issues/62"),
            ("3ウェイトの実装と全検査", WEIGHTS),
            ("書体の研究記録", RESEARCH + "kage.md"),
        ],
    )


def html():
    data = read("frame/report-ink.json")
    for key, sig in data["measurements"].items():
        check(
            sha256((BASE / key).read_bytes()).hexdigest() == sig,
            "stale measurements " + key,
        )
    css = Path(__file__).with_suffix(".css").read_text()
    body = "".join(
        f(data) for f in (cover, manuscript, terminals, decision, integration)
    )
    return f"""<!doctype html><html lang="ja"><meta charset="UTF-8"><title>KAGEの原稿から活字を描く　文選明朝・作字研究</title><style>{css}</style><body>{body}</body></html>"""


def build(pdf, browser, debug):
    source = html()
    pdf.parent.mkdir(parents=True, exist_ok=True)
    if debug:
        debug.mkdir(parents=True, exist_ok=True)
        (debug / "briefing.html").write_text(source)
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path=browser, args=["--disable-gpu"])
        page = b.new_page(
            offline=True, viewport={"width": 800, "height": 1124}, locale="ja-JP"
        )
        page.emulate_media(media="print")
        page.set_content(source)
        page.evaluate("document.fonts.ready")
        sizes = page.evaluate("""() => [...document.querySelectorAll("article")].map(a=>{
           const box=e=>e.getBoundingClientRect(),area=box(a),bottom=box(a.querySelector("main")).bottom;
           const footer=box(a.querySelector("footer"));
           return [Math.round(footer.top-bottom),Math.round(area.bottom-footer.bottom),a.scrollWidth-a.clientWidth];
        })""")
        print("spacing", sizes, flush=True)
        page.pdf(
            path=pdf,
            print_background=True,
            prefer_css_page_size=True,
            tagged=True,
            outline=True,
        )
        b.close()
    reader = PdfReader(str(pdf))
    check(len(reader.pages) == 5, "pagination")
    for i, (page, marker) in enumerate(
        zip(reader.pages, ("同じ", "手偏", "手本", "量", "Light"), strict=True)
    ):
        content = re.sub(r"\s", "", normalize("NFKC", page.extract_text()))
        check(marker in content, (i, content[:60]))
        check(len(page.get("/Annots", [])) >= 2, "missing links")
    check(
        all(g >= 8 and spare >= 29 and wide == 0 for g, spare, wide in sizes),
        "page overflow",
    )
    print(pdf, pdf.stat().st_size, len(reader.pages), "pages")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--browser", default="/usr/bin/google-chrome")
    p.add_argument("--pdf", type=Path, default=Path("output/pdf/kage-proof.pdf"))
    p.add_argument("--debug", type=Path)
    options = p.parse_args()
    build(options.pdf, options.browser, options.debug)
