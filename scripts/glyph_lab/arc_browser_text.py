"""Compare the two Duo builds through the browser's own text renderer.

Run against the actual v0.11.0 files, with no system font installation.
The browser chooses its own rendering defaults. The WASM sampler in the
specimen is not involved in these tests.
"""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from arc_duo_study import DUO
from compact_collection import inspect
from fit_roster import require
from fontTools.ttLib import TTFont
from pan_plan import digest, reach, store
from playwright.sync_api import sync_playwright

LOAD = """async () => {
  const files = Array.from(document.querySelector('input').files);
  for (const [i, file] of files.entries()) {
    const face = new FontFace(i ? 'TrialScreen' : 'TrialCompact',
      await file.arrayBuffer(), {weight:'300 700'});
    document.fonts.add(await face.load());
  }
  await document.fonts.ready;
  return [...document.fonts].map(f => [f.family, f.status]);
}"""

MEASURE = """({codes, px, weight}) => {
  const side = px * 2, columns = 16, rows = 12, n = columns * rows;
  const buffer = ['TrialCompact', 'TrialScreen'].map(name => {
    const canvas = document.createElement('canvas');
    canvas.width = columns * side;
    canvas.height = rows * side;
    const context = canvas.getContext('2d', {willReadFrequently:true, alpha:false});
    context.font = weight+' '+px+'px '+name;
    context.textBaseline = 'alphabetic';
    return context;
  });
  const count = {total:codes.length, compared:0, blank:0, differs:0,
    binary:0, max:0, sumAbs:0, inkCompact:0, inkScreen:0, first:null,
    clipped:0, nonGray:0};
  for(let k=0; k<codes.length; k+=n) {
    const limit=Math.min(codes.length-k,n);
    const [left,right] = buffer.map(ctx => {
      const {width,height}=ctx.canvas;
      ctx.fillStyle='#fff';
      ctx.fillRect(0,0,width,height);
      ctx.fillStyle='#000';
      for(let i=0; i<limit; i++) {
        ctx.fillText(String.fromCodePoint(codes[k+i]),(i%columns)*side+px/2,
           Math.floor(i/columns)*side+Math.round(1.375*px));
      }
      return ctx.getImageData(0,0,width,height).data;
    });
    for(let i=0; i<limit; i++) {
      const top=Math.floor(i/columns)*side, start=(i%columns)*side;
      let peak=0, first=0, second=0, binary=false, diff=0, edge=false;
      for(let r=0; r<side; r++) {
        let p=4*((top+r)*columns*side+start);
        for(let c=0; c<side; c++, p+=4) {
          const x=255-left[p], y=255-right[p];
          if(left[p+3]!==255 ||right[p+3]!==255) throw Error('nonopaque canvas');
          if(left[p]!==left[p+1]||left[p]!==left[p+2]||right[p]!==right[p+1]||right[p]!==right[p+2])
            count.nonGray++;
          if(!x&&!y&&left[p+1]===255&&right[p+1]===255&&left[p+2]===255&&right[p+2]===255)
            continue;
          if(!c||!r||r===side-1||c===side-1)edge=true;
          first+=x; second+=y;
          const amount=Math.max(Math.abs(x-y),Math.abs(left[p+1]-right[p+1]),Math.abs(left[p+2]-right[p+2]));
          peak=Math.max(peak,amount);
          binary=binary||((x>=128)!==(y>=128));
          diff+=amount;
        }
      }
      if(!first||!second) {count.blank++;continue;}
      if(edge) {count.clipped++;continue;}
      count.compared++;
      count.inkCompact+=first;
      count.inkScreen+=second;
      count.sumAbs+=diff;
      count.max=Math.max(peak,count.max);
      if(peak) {
        count.differs++;
        if(count.first===null)count.first=codes[k+i];
      }
      if(binary)count.binary++;
    }
  }
  return count;
}"""


def roster(font, i):
    with TTFont(font, fontNumber=i, lazy=True) as f:
        seq = reach(f)
    out = {}
    for s, gid in sorted(seq.items()):
        if len(s) != 1 or not gid:
            continue
        c = s[0]
        if (i == 0 and (0x3400 <= c <= 0x9FFF or 0x20000 <= c < 0x40000)) or (i == 1 and gid >= 2):
            out.setdefault(gid, c)
    return [out[k] for k in sorted(out)]


def load(page, root, face):
    page.set_content('<!DOCTYPE html><html lang="ja"><body><input type=file multiple hidden></body></html>')
    page.locator("input").set_input_files([root / name / str(face) for name in DUO])
    loaded = page.evaluate(LOAD)
    require(loaded == [["TrialCompact", "loaded"], ["TrialScreen", "loaded"]], "font load failure")


def css_sample(browser, root, face, codes):
    """At four device scale factors compare a whole block of actual DOM text.
    Verify a fallback font would give a different image at each resolution.
    """
    sample = [codes[i * len(codes) // 96] for i in range(96)]
    rows = []
    for ratio in (1, 1.5, 2, 3):
        page = browser.new_page(
            locale="ja-JP", viewport=dict(width=320, height=576), device_scale_factor=ratio
        )
        load(page, root, face)
        page.evaluate(
            """codes=>{
          document.body.style.cssText='margin:0;color:black;background:white;font-size:16px;line-height:24px;font-synthesis:none;';
          for (const w of [300,400,473,700]){
            const block=document.createElement('div');
            block.style.cssText='font-weight:'+w+';font-variation-settings:"wght" '+w+';white-space:pre;';
            const lines=[];
            for(let i=0;i<codes.length;i+=16)lines.push(String.fromCodePoint(...codes.slice(i,i+16)));
            block.textContent=lines.join('\\n');
            document.body.append(block);
          }
        }""",
            sample,
        )

        def shot(family):
            page.evaluate(
                """async name=>{
               document.body.style.fontFamily=name;
               await document.fonts.ready;
               await new Promise(requestAnimationFrame);
            }""",
                family,
            )
            return page.screenshot(animations="disabled")

        compact, screen, other = (shot(f) for f in ("TrialCompact", "TrialScreen", "serif"))
        require(compact != other and screen != other, "fallback control matched, check font loading")
        rows.append(
            dict(
                css_px=16,
                dpr=ratio,
                samples=len(sample),
                weights=[300, 400, 473, 700],
                matches=compact == screen,
                different_from_fallback=True,
            )
        )
        page.close()
    return rows


def trial(compact, screen, output, executable=None, limit=0, engine="chromium"):
    files = (compact, screen)
    require([digest(f) for f in files] == list(DUO.values()), "expected the two v0.11.0 Duo collections")
    result = dict(sha256=DUO, faces={}, css={}, limit=limit, channels="RGB", ink_channel="R")
    with TemporaryDirectory() as trial_dir, sync_playwright() as playwright:
        root = Path(trial_dir)
        for name, font in zip(DUO, files, strict=True):
            folder = root / name
            folder.mkdir()
            inspect(font, split=folder)
        browser = getattr(playwright, engine).launch(executable_path=executable)
        result["engine"] = engine
        result["browser"] = browser.version
        for i, g in enumerate(("GJ", "MJ")):
            face = 1 - i
            codes = roster(compact, face)
            require(
                codes == roster(screen, face) and len(codes) == (9420, 52504)[i], "different code point set"
            )
            if limit:
                codes = codes[:limit]
            result["faces"][g] = samples = []
            page = browser.new_page(locale="ja-JP")
            load(page, root, face)
            result["css"][g] = css_sample(browser, root, face, codes)
            print(g, "DOM", result["css"][g], flush=True)
            for px in (16, 24, 32, 48):
                for w in (300, 400, 473, 700):
                    data = page.evaluate(MEASURE, dict(codes=codes, px=px, weight=w))
                    require(data["compared"] == len(codes), "blank or clipped glyph")
                    print(
                        g,
                        px,
                        w,
                        data["differs"],
                        data["binary"],
                        data["max"],
                        data["inkCompact"],
                        data["inkScreen"],
                        flush=True,
                    )
                    samples.append(dict(px=px, weight=w, **data))
                group = samples[-4:]
                for k in ("inkCompact", "inkScreen"):
                    require(group[0][k] < group[-1][k], "motion not visible")
            page.close()
        browser.close()
    store(output, result)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("compact", "screen", "output"):
        p.add_argument(name, type=Path)
    p.add_argument("--executable")
    p.add_argument("--engine", choices=("chromium", "firefox", "webkit"), default="chromium")
    p.add_argument("--limit", type=int, default=0)
    trial(**vars(p.parse_args()))
