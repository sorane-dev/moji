"""Compare the same four letter ends as the previous proof, plus common text."""

from argparse import ArgumentParser
from pathlib import Path
from shutil import which
from io import BytesIO
from zipfile import ZipFile
import json

from playwright.sync_api import sync_playwright
from tip_web import OUT
from tip_verify import inspect_font, download

PROOF = """async ([line,edge])=>{
  const face="BIZUDMincho-Bold";
  await galleryHand(face);
  const h=pen.hands.get(face), letters=Array.from(line);
  const output=await preparePress(h,letters,100,personal,edge);
  const ink=letters.map((c,j)=>({
    before:edge?setPrintFrame(pressDefault(output[j].tool.firstProof,h,output[j].row)):
      pressDefault(practiceTool,h,editingRaw(c,h.sans)),
    after:setPrintFrame(pressDefault(output[j].tool,h,output[j].row))
  }));
  if(edge)for(const item of ink)item.before.placement=item.after.placement;
  // All decisions are complete before the two historical galleries open.
  const printed=await printedProofs(h);
  const {records}=await practiceGallery();
  function band(html,extra=""){return '<div class="line '+extra+'">'+html+'</div>'}
  const heading='<header><b>moji　／　筆端の実験室</b><span>手本　　BIZ UD明朝　太字</span></header>'+
    (edge?'<h1>鱗の角、払いの切り口、はねの内側。</h1>'+
    '<p>同じ太さの原稿で、筆端を二通りに描いた。新しい方法では、手本の32字から角の並びと曲線のつなぎ方を学ぶ。</p>'+
    band('<div>朱の部分を拡大</div><b>太さを調整した原稿</b><b>前の生成案</b><b class="mark">角と曲線を学んだ案</b><b>実際の活字</b>',"heading"):
    '<h1>払いの太さと、はねのふところ。</h1>'+
    '<p>同じ骨格から、まず筆端を描き替えた。次に、各画の太さと位置も学習して筆端を引き直した。</p>'+
    band('<div>朱の部分を拡大</div><b>元の KAGE</b><b>筆端だけ</b><b class="mark">太さと筆端</b><b>実際の活字</b>',"heading"));
  let rows="";
  for(const c of "藿柗煐擋"){
    const r=records.find(t=>t.face===face&&t.c===c&&t.quantile===50);
    const {before,after}=ink[letters.indexOf(c)];
    const control=before.cuts.find(t=>t.layer===r.layer&&t.kind===r.role);
    const test=after.cuts.find(t=>t.stroke===control.stroke&&t.kind===r.role);
    const end=t=>t.ok?t.alt:t.end;
    const marks=[edge?inFrame(before,control.end):control.end,edge?inFrame(before,end(control)):end(control),
      inFrame(after,end(test)),contours([r.master])[r.part].end];
    const show=edge?placedPaths:strokePaths;
    const paths=[show(before,()=>false),show(before,()=>true),
      placedPaths(after,()=>true), printed[c].map(openArc)];
    const close=marks.map(registerTwin),box=frame(bounds(close,13),1.44);
    const cells=paths.map((p,i)=>{
      const full=svgBox(inkPath(p)+inkPath([marks[i]],"var(--red)"));
      const zoom=svgBox(inkPath([close[i]],"var(--red)"),box);
      return '<div class="cell">'+full+zoom+'</div>';
    });
    const name='<div class="label"><strong>'+KINDS[r.role]+'</strong><span>「'+c+'」</span></div>';
    rows+=band(name+cells.join(""));
  }
  for(const [text,size] of [["木水寺永","large"],["印刷活字明朝書体","small"]]){
    const whole=[[],[],[],[]];
    for(const c of text){
      const {before,after}=ink[letters.indexOf(c)];
      whole[0].push(pressPainting(before,false));
      whole[1].push(pressPainting(before,true));
      whole[2].push(pressPainting(after,true));
      whole[3].push(printedProof(printed[c]));
    }
    const note=size==="large"?"試し刷り":"本文の大きさ";
    rows+=band('<div class="label">'+note+'</div>'+whole.map(x=>'<div class="type">'+x.join("")+'</div>').join(""),size);
  }
  const note=edge?'<footer><b>見どころ</b><span>「藿」の小さな鱗と「柗」の左払いに注目。右端は同じ場所を活字から取り出したもの。<br>拡大の倍率は行ごとに共通。上の4字は前回と同じ例で、下の2行は字面を比べるための試し刷り。</span></footer>':
    '<footer><b>見どころ</b><span>「擋」は、はねの内側にどれだけ白が残るか。「藿」は、狭い雨冠の中に鱗がどう収まるか。<br>上の4字は前回と同じ例。朱は一か所を示す。字全体では他の筆端も生成した。拡大図の倍率は行ごとに共通。</span></footer>';
  return heading+rows+note;
}"""
CSS = """
body{margin:0;background:#fbfaf6;color:#162e2a;font:16px/1.65 "Noto Sans CJK JP",sans-serif;--red:#ab422e}
main{width:1230px;box-sizing:border-box;padding:32px 44px 26px}
header,footer,.cell,.type{display:flex;align-items:center}
header{justify-content:space-between;border-bottom:1px solid #8da299;letter-spacing:.045em;font-size:15px;padding:0 0 11px}
footer,header b,.mark{color:var(--red)}
h1{font:600 37px/1.45 "Noto Serif CJK JP",serif;margin:17px 0 7px}
p,footer span,.label span{color:#4d635a}
p{margin:0 0 17px}
.line{display:grid;grid-template-columns:134px repeat(4,minmax(0,1fr));align-items:center;
  text-align:center;border-bottom:1px solid #cdd6d0}
.line>div{padding:13px 4px}
.line:not(.heading)>div:nth-child(4){background:#eaf0e9}
.heading{background:#e1e8e2;border-bottom:none}
.heading>div{padding-block:9px;font-size:14px}
.cell{justify-content:center;gap:9px}
.label{text-align:left;padding-left:16px!important;font-size:15px}
.label strong{display:block;font-size:20px;margin-bottom:4px}
.cell svg{width:108px}
.cell svg+svg{width:121px;background:#f1efe8}
.type{justify-content:center}
.large .type svg{width:52px}
.small .type svg{width:24px}
footer{margin-top:16px;font-size:14px}
footer b{padding-left:16px;width:118px}
"""


def run(o):
    line = "木水寺永林森藿柗煐擋印刷活字明朝書体"
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=o.browser, args=["--disable-gpu"])
        try:
            q = b.new_page(viewport=dict(width=1280, height=1000), device_scale_factor=o.scale)
            q.goto(o.page.resolve().as_uri())
            q.wait_for_selector("#workspace")
            drawing = q.evaluate(PROOF, [line, o.edge])
            assert drawing.count("<svg") == 80
            if o.kit:
                q.evaluate("edge=>pressDialog(true,edge)", o.edge)
                q.wait_for_selector("#fitGoal svg")
                q.locator("#fitText").fill(line)
                q.locator("#fitRun").click()
                q.wait_for_function("n=>$('fitProofs').childElementCount===n", arg=len(line))
                q.locator("#fitAll").click()
                q.locator("#save").click()
                body = download(q, "#zip")
                with ZipFile(BytesIO(body)) as zipfile:
                    assert zipfile.testzip() is None
                    doc = json.loads(zipfile.read("nibs.json"))
                    assert doc["press"]["rows"] == [
                        [c, 100, "edge"] if o.edge else [c, 100] for c in line
                    ]
                    assert doc["style"] == "BIZUDMincho-Bold"
                    inspect_font(
                        zipfile.read(next(k for k in zipfile.namelist() if k.endswith(".otf"))),
                        line,
                    )
                o.kit.write_bytes(body)
            q.set_content(
                '<!doctype html><html lang="ja"><meta charset="utf-8"><style>'
                + CSS
                + "</style><main>"
                + drawing
                + "</main></html>"
            )
            q.locator("main").screenshot(path=o.out)
        finally:
            b.close()


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--browser", default=which("google-chrome") or which("chromium"))
    p.add_argument("--page", type=Path, default=OUT)
    p.add_argument("--out", type=Path, default=OUT.with_name("nibs-pressure.png"))
    p.add_argument("--kit", type=Path)
    p.add_argument("--edge", action="store_true")
    p.add_argument("--scale", type=float, default=1.5)
    run(p.parse_args())
