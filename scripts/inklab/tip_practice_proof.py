"""Same scale, same role, four median improvements in the bold Mincho."""

from argparse import ArgumentParser
from pathlib import Path
from shutil import which

from playwright.sync_api import sync_playwright
from tip_web import OUT

SHEET = """async()=>{
  const {records}=await practiceGallery();
  const name="BIZUDMincho-Bold",keys=records.filter(d=>d.face===name&&d.quantile===50);
  const sheet=await Promise.all(keys.map(actualCuts));
  const bar=s=>'<div class="line">'+s+'</div>';
  let result='<header><b>moji　／　筆端の実験室</b><span>BIZ UD明朝　太字　　・　　改善幅の中央値付近</span></header>'+
    '<h1>試し書きで、どこまで筆端が変わるか。</h1>'+
    '<p>鱗は16字、払いとはねは32字で練習。比較する字の活字は、生成が終わってから使った。</p>'+
    bar('<div>赤い部分を比較</div><b>元の KAGE</b><b>手本を移す</b><b class="focus">試し書きで補正</b><b>実際の活字</b>');
  for(const {items,record:r} of sheet){
    const box=frame(bounds(items.map(t=>registerTwin(t.end)),16),1.34);
    const head='<div class="label"><strong>'+KINDS[r.role]+'</strong><span>「'+r.c+'」</span>'+
      '<small>'+r.rank.toLocaleString("ja-JP")+' / '+r.total.toLocaleString("ja-JP")+' か所</small></div>';
    const cells=items.map((t,j)=>{
      const paths=t.parts.map(({main,end},k)=>joined(main,k===t.layer?t.end:end));
      const full=svgBox(inkPath(paths)+inkPath([t.end],"var(--red)"));
      const end=svgBox(inkPath([registerTwin(t.end)],"var(--red)"),box);
      return '<div class="cell"><div>'+full+end+'</div><span>'+(j===3?"基準":"ずれ　"+r.scores[j].toFixed(1))+'</span></div>';
    });
    result+=bar(head+cells.join(""));
  }
  return result+'<footer><b>読み方</b><div>各画種で補正による改善幅が中央に近い例。ずれは筆端の輪郭の平均距離。全角1,000で小さいほど近い。<br>赤い一か所だけを交換した。拡大図は各行で同じ倍率。実物と原稿では線の太さや長さも異なる。</div></footer>';
}"""

STYLE = """
body{margin:0;background:#faf9f5;color:#172e2a;font:16px/1.6 "Noto Sans CJK JP",sans-serif}
main{padding:35px 47px 30px;width:1220px;box-sizing:border-box;font-variant-numeric:tabular-nums}
header,footer{display:flex;align-items:center;justify-content:space-between}
header{padding-bottom:14px;border-bottom:1px solid #98a9a1;letter-spacing:.06em;font-size:15px}
header b,.focus,footer b{color:#a83826}
h1{font:600 36px/1.45 "Noto Serif CJK JP",serif;margin:20px 0 6px}
p{margin:0 0 20px;color:#50675d}
.line{display:grid;grid-template-columns:148px repeat(4,1fr);align-items:center;gap:10px;
      text-align:center;border-bottom:1px solid #c5cfc8;padding:14px 0}
.line:first-of-type{padding:9px 0;font-size:16px;background:#e9eee8;border:0}
.line:first-of-type>div{font-size:14px}
.label{text-align:left;padding-left:14px}
strong{font-size:20px;display:block}
small,.label span{display:block;color:#526760}
small{margin-top:8px}
.cell>div{display:flex;gap:10px;justify-content:center;align-items:center}
.cell span{display:block;margin-top:4px;color:#526760;font-size:14px}
svg{width:102px;display:block;--red:#af3d29}
svg+svg{width:112px;background:#f0efe9}
footer{padding:19px 0 0 14px;font-size:14px;justify-content:flex-start;gap:20px;color:#526760}
footer b{width:123px}
"""


def run(o):
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=o.browser, args=["--disable-gpu"])
        try:
            q = browser.new_page(viewport={"width": 1280, "height": 1020}, device_scale_factor=1.5)
            q.goto(o.page.resolve().as_uri())
            q.wait_for_selector("#workspace")
            proof = q.evaluate(SHEET)
            assert proof.count("<svg") == 32
            q.set_content(
                '<!doctype html><html lang="ja"><meta charset="utf-8"><style>'
                + STYLE
                + "</style><main>"
                + proof
                + "</main></html>"
            )
            q.locator("main").screenshot(path=o.out)
        finally:
            browser.close()


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--browser", default=which("google-chrome") or which("chromium"))
    p.add_argument("--page", type=Path, default=OUT)
    p.add_argument("--out", type=Path, default=OUT.with_name("nibs-practice.png"))
    run(p.parse_args())
