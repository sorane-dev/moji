"""Read four rendered columns and export the interactive editor's 64-letter kits."""

from argparse import ArgumentParser
from io import BytesIO
import json
from pathlib import Path
from shutil import which
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from playwright.sync_api import sync_playwright
from tip_verify import inspect_font, download
from tip_web import OUT
from tip_wide import FONTS

LETTERS = "木林森水永心思花息悲回泳氷小月寺払鱗点雫泉飛電見光札巴女夜沐魚清夕愛志気視菜空読浪録紙和田旅行遠間窓景雪印刷活字明書体聱艗東京風"
assert len(LETTERS) == len(set(LETTERS)) == 64
FOLDERS = ["mincho", "gothic", "mincho-heavy", "gothic-heavy"]
LABELS = ["明朝 標準", "ゴシック 標準", "明朝 太字", "ゴシック 太字"]
DRAW = """async ([id,label])=>{
  const cells=[["木","横画の右端",0],["水","左払い",1],["永","縦のはね",3],["心","上はねと点",-1]];
  const line="木林森水永心思花息悲回泳",letters=Array.from(line);
  if(letters.some(c=>tipsData.craft.letters.includes(c)))throw Error("a demonstration on the card");
  await galleryHand(id);
  const h=pen.hands.get(id);
  const first=await preparePress(h,letters,100,new Map(),true);
  const newSet=await preparePress(h,letters,100,new Map(),"craft");
  const items=letters.map((c,j)=>craftPlate(c,h,first[j],newSet[j]));
  const real=await printedProofs(h);
  const paths=items.map(r=>[r.base,r.first,r.last,real[r.c].map(openArc)]);
  const title=h.sans?"ゴシックの横画、払い、はね":"明朝の鱗、払い、はね";
  const names=["KAGE","前版","新しい仕上げ","比較用の活字"];
  const head="<header><b>moji　／　筆端の実験室</b><span>手本　BIZ UD"+label+"</span></header>"+
    "<h1>"+title+"</h1>"+
    "<p>同じ原稿から、画の間隔や太さ、筆端の形を調整しました。作字を終えてから、右端に比較用の活字を並べました。</p>";
  const guide='<div class="head band"><span>全体と部分</span>'+names.map(n=>"<b>"+n+"</b>").join("")+"</div>";
  const grid=cells.map(([c,caption,k],i)=>{
    const j=line.indexOf(c),r=items[j],scopes=craftAreas(r);
    const index=k<0?0:r.stats.risers.length+r.fresh.cuts.findIndex(u=>u.kind===k);
    const rect=scopes[index];
    if(!rect||!rect.label.startsWith(k<0?"上はね":k===0&&h.sans?"横画":KINDS[k]))throw Error("missing detail "+c);
    const [x,y,w,g]=rect.box.split(" ").map(Number);
    const source='<rect x="'+x+'" y="'+y+'" width="'+w+'" height="'+g+'" fill="none" stroke="#b64126" stroke-width="9"/>';
    const pad=12+Math.ceil(Math.max(0,-x,-y,x+w-1000,y+g-1000));
    const square=[-pad,-pad,1000+pad*2,1000+pad*2].join(" ");
    const boards=paths[j].map(p=>'<div class="cell">'+svgBox(inkPath(p)+source,square)+
       svgBox(inkPath(p),rect.box)+"</div>").join("");
    return '<div class="band"><div class="tag"><b>0'+(i+1)+'</b><br>'+caption+'</div>'+boards+"</div>";
  }).join("");
  const strip='<div class="reading">'+names.map((title,i)=>'<div><span>'+title+'</span>'+
       paths.map(a=>svgBox(inkPath(a[i]))).join("")+"</div>").join("")+"</div>";
  return head+guide+grid+'<footer>'+strip+
    '<div><b>見るところ</b><p>朱の枠は各列で同じ位置です。拡大図で形を、小さな組み見本で黒みと余白を見比べてください。</p>'+
    '<p>手本は最大64字。ここに示した12字は、その手本に含みません。美しさの評価はこれからです。</p></div></footer>';
}"""
STYLE = """
*{box-sizing:border-box}
body{margin:0;color:#182e2b;background:#fffef8;font:17px/1.65 'Noto Sans CJK JP',sans-serif}
main{padding:42px 52px 34px;width:1360px}
header{display:flex;justify-content:space-between;letter-spacing:.08em;padding-bottom:13px;border-bottom:2px solid #204941}
header b,.tag b{color:#9d3928}header span{font-weight:500}
h1{font:600 44px/1.2 'Noto Serif CJK JP',serif;letter-spacing:.045em;margin:26px 0 10px}
p{margin:0}.band{display:grid;grid-template-columns:114px repeat(4,1fr);border-top:1px solid #c4cfc7}
.head{margin-top:28px;font-size:16px;font-weight:500}
.head b,.head span{padding:11px 0;text-align:center}.head span{text-align:left}
.band>*:nth-child(4){background:#e8f0e7;color:#173c34}
.tag{font-size:16px;align-self:center;white-space:nowrap}.tag b{font:600 14px monospace;letter-spacing:.06em}
.cell{display:flex;align-items:center;justify-content:space-evenly;padding:16px 6px;border-left:1px solid #d8dfd8;gap:9px}
svg{display:block;width:120px;height:120px;color:#172624}
.cell svg+svg{width:132px;height:132px;background:#f7f5eb}
footer{display:grid;grid-template-columns:1.42fr 1fr;gap:54px;padding:20px 0 0;border-top:2px solid #204941;align-items:center}
footer p{font-size:16px;margin-top:7px}
.reading>div{display:flex;align-items:center;gap:2px;padding:5px 0}
.reading>div:nth-child(3){font-weight:bold}.reading span{width:160px;font-size:15px}
.reading svg{height:36px;width:36px}
"""


def archive(out, materials, page):
    rows = [
        "moji　筆端の実験室　／　64字の組み見本",
        "",
        LETTERS,
        "",
        "各フォルダのOTFはブラウザで作字した試作です。比較用の活字は含みません。",
        "字ごとのSVGと、同じ版の実験室で開ける編集記録 nibs.json を添えました。",
        "手本の64字と、試作に収録した64字には重複がありません。",
        "縦組み、ヒンティング、画の重なりは未調整です。出典と利用条件は各フォルダのREADMEとnoticesをご覧ください。",
        "",
        *["  " + k + "　" + v for k, v in zip(FOLDERS, LABELS, strict=True)],
        "",
        "仕上げのモデル　" + page,
    ]

    def put(z, name, body):
        info = ZipInfo(name)
        info.external_attr = 0o100644 << 16
        z.writestr(info, body, compress_type=ZIP_DEFLATED, compresslevel=8)

    with ZipFile(out, "w") as z:
        put(z, "README.txt", "\n".join(rows) + "\n")
        for key, file in zip(FOLDERS, materials, strict=True):
            with ZipFile(BytesIO(file)) as src:
                for name in sorted(src.namelist()):
                    put(z, key + "/" + name, src.read(name))


def run(o):
    samples = []
    charts = {}
    identities = set()
    with sync_playwright() as p:
        engine = p.chromium.launch(executable_path=o.browser, args=["--disable-gpu"])
        try:
            page = engine.new_page(
                viewport={"width": 1360, "height": 1200}, device_scale_factor=o.scale
            )
            page.set_default_timeout(90000)
            page.goto(o.page.resolve().as_uri())
            page.wait_for_selector("#workspace")
            assert not set(LETTERS).intersection(page.evaluate("tipsData.craft.letters"))
            stamp = page.evaluate("tipsData.craft.sha")
            for j, (name, _) in enumerate(FONTS[:4]):
                if o.kit:
                    page.evaluate("()=>craftDialog(true)")
                    page.wait_for_selector("#craftView")
                    page.locator("#craftStyle").select_option(name)
                    page.locator("#craftText").fill(LETTERS)
                    page.locator("#craftRun").click()
                    page.wait_for_function(
                        '()=>document.querySelectorAll("#craftNav button").length===64&&!$("craftView").hidden'
                    )
                    page.locator("#craftAll").click()
                    page.locator("#save").click()
                    body = download(page, "#zip")
                    page.locator("#closePopup").click()
                    with ZipFile(BytesIO(body)) as z:
                        assert z.testzip() is None
                        project = json.loads(z.read("nibs.json"))
                        assert (
                            project["style"] == name
                            and project["press"]["craft"]["model"] == stamp
                        )
                        assert project["press"]["rows"] == [[c, 100, "craft"] for c in LETTERS]
                        font = next(n for n in z.namelist() if n.endswith(".otf"))
                        assert font not in identities
                        identities.add(font)
                        inspect_font(z.read(font), LETTERS)
                        samples.append(body)
                        print(name, font, len(body), flush=True)
                if j in [1, 2]:
                    charts[j] = page.evaluate(DRAW, [name, LABELS[j]])
            if o.kit:
                archive(o.kit, samples, stamp)
            for j, chart in charts.items():
                assert chart.count("<svg") == 80
                page.set_content(
                    '<!doctype html><html lang="ja"><meta charset="utf-8"><style>'
                    + STYLE
                    + "</style><main>"
                    + chart
                    + "</main></html>"
                )
                page.locator("main").screenshot(
                    path=o.out.with_name(o.out.stem + "-gothic.png") if j == 1 else o.out
                )
        finally:
            engine.close()


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--browser", default=which("google-chrome") or which("chromium"))
    p.add_argument("--page", type=Path, default=OUT)
    p.add_argument("--out", type=Path, default=OUT.with_name("nibs-craft.png"))
    p.add_argument("--kit", type=Path)
    p.add_argument("--scale", type=float, default=1)
    run(p.parse_args())
