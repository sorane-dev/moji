"""Set the built-in print example with the same browser engine as the editor."""

from argparse import ArgumentParser
from pathlib import Path
from shutil import which
from playwright.sync_api import sync_playwright
from tip_web import OUT

# A comparative specimen, rendered from actual saved Béziers. Do not
# replace visually difficult examples with hand retouching.
SHEET = """
async()=>{
  const work=await loadPrinted(null,[],0,tipsData.papers[0].rows);
  const letters="木小三森寺風";
  const title=(a,b)=>'<section><strong>'+a+'</strong><br>'+b+'</section>';
  let out='<div class="top"><b>moji　／　筆端の実験室</b><span>輪郭から作字　　　明朝体</span></div>'+
    '<h1>つながった線のどこを、どう描き直すか。</h1>'+
    '<p>原稿は Noto 明朝。字の輪郭だけを読み、手本16字で仕上げを変える。</p>';
  const styles=[null,"HinaMincho-Regular","KaiseiOpti-Regular"];
  for(const key of styles){
    const h=pen.hands.get(key);
    out+='<div class="line">'+(h?title(h.name,"の筆端を手本に"):title("Noto 明朝","元の輪郭"));
    for(const c of letters){
      const raw=work.files.get(c).row[0];
      if(!h){
        out+=svgBox(inkPath(raw[0].map(p=>p.full)));
      }else{
        const joins=intrinsicallySmooth(h)?1.01:.57;
        const plan=designSlots(pen,h,raw,[],joins);
        keepContacts(plan,pen,h,raw,{threshold:joins});
        out+=hero(plan,()=>true,"red");
      }
    }
    out+="</div>";
  }
  out+='<div class="notes"><span><i></i>生成した部分</span><p>「木」は一本の輪郭から鱗と左右の払いを検出。<br>「風」は内外の異なる左払いを検出。「森」の上の鱗は拾えていない。</p></div>';
  return out;
}
"""
STYLE = """
body{margin:0;background:#faf9f5;color:#172e2a;font:17px/1.63 "Noto Sans CJK JP",sans-serif}
main{padding:40px 56px 33px;width:1120px;box-sizing:border-box}
.top,.line,.notes{display:flex;gap:13px;align-items:center;border-bottom:1px solid #c6cdc2}
.top{justify-content:space-between;padding:0 0 16px;letter-spacing:.07em;font-size:15px}
.top b{color:#a63826}
.line{padding:20px 0 18px}
section{width:155px;flex:none;font-size:15px;color:#53645d}
section strong{font-size:19px;color:#18302c}
p{margin:0}
main>p{color:#53645d;margin-bottom:20px}
h1{font:600 36px/1.48 "Noto Serif CJK JP",serif;margin:21px 0 5px}
svg{display:block;width:128px;height:128px;--red:#b03e2a}
.notes{font-size:15px;padding-top:22px;border:0;line-height:1.8}
.notes span{width:155px;flex:none;font-weight:600;color:#a63826}
.notes i{display:inline-block;width:12px;height:12px;margin:0 8px 0 0;background:#b03e2a}
"""


def run(o):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=o.browser, args=["--disable-gpu"])
        try:
            q = browser.new_page(viewport={"width": 1150, "height": 1040}, device_scale_factor=1.5)
            q.goto(o.page.resolve().as_uri())
            q.wait_for_selector("#workspace")
            proof = q.evaluate(SHEET)
            assert proof.count("<svg") == 18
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
    p.add_argument("--out", type=Path, default=OUT.with_name("nibs-prints.png"))
    run(p.parse_args())
