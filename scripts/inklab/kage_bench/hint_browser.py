"""Program-preserving subsets in local headless Chrome, 1 device pixel per CSS px."""

import argparse
from base64 import b64decode
from io import BytesIO
import logging
import json
from shutil import which

from fontTools import subset
from fontTools.ttLib import TTFont
import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright

from .hint_read import HOME, METHODS, paths, SIZES

PRINT = "日目言書田回朝鬱驚鑑譲水小心永森"
SIDE = 32
assert len(PRINT) == 16
TEST = """async({sizes,chars,methods,side,cff})=>{
    const frames=[];
    const c=document.querySelector("canvas");
    c.width=side*chars.length;c.height=side*sizes.length;
    for(const style of methods){
        const name="Trial"+style;
        const face=new FontFace(name,'url("/'+style+(cff.includes(style)?'.otf':'.ttf')+'")',{style:'normal',weight:'400'});
        document.fonts.add(face);
        await face.load();
        const cx=c.getContext("2d",{willReadFrequently:true});
        cx.fillStyle="#fff";cx.fillRect(0,0,c.width,c.height);
        cx.fillStyle="#000";cx.textBaseline="alphabetic";
        for(const [j,size]of sizes.entries()){
            cx.font=size+"px "+name;cx.fontKerning="none";
            if(!document.fonts.check(cx.font,chars))throw Error("load");
            for(const [i,ch] of chars.split("").entries()){
                const w=cx.measureText(ch).width;
                if(Math.abs(w-size)>.1)throw Error("advance "+w);
                cx.fillText(ch,i*side+6,j*side+22);
            }
        }
        frames.push(c.toDataURL());
        const block=document.createElement("div");
        block.id=style;block.style.cssText="position:relative;background:white;width:"+c.width+"px;height:"+c.height+"px";
        for(const [j,size] of sizes.entries())for(const [i,ch]of chars.split("").entries()){
            const one=document.createElement("span");
            one.style.cssText="position:absolute;display:block;left:"+(i*side+6)+"px;top:"+(j*side)+"px;line-height:"+side+"px;font-size:"+size+"px";
            one.style.fontFamily=name;one.textContent=ch;block.append(one);
        }
        document.body.append(block);
    }
    return frames
}"""


def shrink(src, target):
    o = subset.Options()
    o.hinting = True
    o.glyph_names = True
    o.recalc_timestamp = False
    with TTFont(src, recalcTimestamp=False) as font:
        base = font.getBestCmap()
        codes = [base[ord(c)] for c in PRINT]
        before = [
            (font["glyf"][n].getCoordinates(font["glyf"]), font["glyf"][n].program.getBytecode())
            for n in codes
        ]
        ss = subset.Subsetter(options=o)
        ss.populate(unicodes=[ord(c) for c in PRINT])
        ss.subset(font)
        font.save(target)
    with TTFont(target) as ready:
        for ch, (geometry, ops) in zip(PRINT, before, strict=True):
            name = ready.getBestCmap()[ord(ch)]
            glyph = ready["glyf"][name]
            assert (
                geometry == glyph.getCoordinates(ready["glyf"])
                and glyph.program.getBytecode() == ops
            )


def render(browser, folder, label, tag, methods, *, cff=()):
    page = browser.new_page(viewport={"width": 800, "height": 600}, device_scale_factor=1)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))

    def respond(route):
        url = route.request.url
        if url == "https://trial.test/":
            route.fulfill(status=200, content_type="text/html", body="<canvas></canvas>")
        elif url in ["https://trial.test/" + m + (".otf" if m in cff else ".ttf") for m in methods]:
            file = folder / url.split("/")[-1]
            route.fulfill(status=200, content_type="font/" + file.suffix[1:], path=file)
        else:
            route.abort()

    page.route("**/*", respond)
    page.goto("https://trial.test/")
    a = page.evaluate(TEST, dict(sizes=SIZES, chars=PRINT, methods=methods, side=SIDE, cff=list(cff)))
    assert not errors
    screenshots = []
    for method in methods:
        data = page.locator("#" + method).screenshot()
        (folder / (tag + "-dom-" + method + ".png")).write_bytes(data)
        screenshots.append(np.asarray(Image.open(BytesIO(data)).convert("L")))
    page.close()
    stages = []
    for method, img in zip(methods, a, strict=True):
        data = b64decode(img.split(",")[1])
        (folder / (tag + "-" + method + ".png")).write_bytes(data)
        stages.append(np.asarray(Image.open(BytesIO(data)).convert("L")))
    images = (
        np.stack(stages)
        .reshape(len(methods), len(SIZES), SIDE, len(PRINT), SIDE)
        .transpose(0, 1, 3, 2, 4)
    )
    delta = np.abs(images.astype(int) - images[:1])
    assert (images.min(axis=(3, 4)) < 200).all()
    dom = (
        np.stack(screenshots)
        .reshape(len(methods), len(SIZES), SIDE, len(PRINT), SIDE)
        .transpose(0, 1, 3, 2, 4)
    )
    gap = np.abs(dom.astype(int) - dom[:1])
    assert (dom.min(axis=(3, 4)) < 200).all()
    assert (gap[-1].sum(axis=(2, 3)) > 0).sum() > 140 and (
        delta[-1].sum(axis=(2, 3)) > 0
    ).sum() > 140
    return dict(
        changed=(delta.sum(axis=(3, 4)) > 0).sum(axis=(1, 2)).tolist(),
        domChanged=(gap.sum(axis=(3, 4)) > 0).sum(axis=(1, 2)).tolist(),
        peak=delta.max(axis=(1, 2, 3, 4)).tolist(),
        grid=delta.sum(axis=(3, 4)).tolist(),
    )


def run(exe, labels, methods):
    logging.getLogger("fontTools").setLevel(logging.ERROR)
    for label in labels:
        dest = HOME / label / "browser"
        dest.mkdir(exist_ok=True)
        for path, name in zip(paths(label), methods, strict=True):
            shrink(path, dest / (name + ".ttf"))
        control = paths("regular" if label == "gothic" else "gothic")[0]
        shrink(control, dest / "other.ttf")
    methods = [*methods, "other"]
    reports = {q: dict(glyphs=PRINT, sizes=SIZES, methods=methods, dpr=1) for q in labels}
    with sync_playwright() as p:
        for tag, config in [
            ("default", []),
            ("full", ["--font-render-hinting=full"]),
            ("none", ["--font-render-hinting=none"]),
        ]:
            b = p.chromium.launch(executable_path=exe, args=["--disable-gpu", *config])
            try:
                for label in labels:
                    reports[label]["browser"] = b.version
                    doc = render(b, HOME / label / "browser", label, tag, methods)
                    reports[label][tag] = doc
                    print(tag, label, doc["changed"], doc["domChanged"], doc["peak"], flush=True)
            finally:
                b.close()
    for key, doc in reports.items():
        (HOME / key / "browser.json").write_text(json.dumps(doc, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--browser", default=which("google-chrome") or which("chromium"))
    p.add_argument("--labels", nargs="+", default=["regular", "gothic"])
    o = p.parse_args()
    run(o.browser, o.labels, METHODS)
