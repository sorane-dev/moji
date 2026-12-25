"""Check the uninstalled specimen in a browser against native FreeType."""

import argparse
import ctypes
from base64 import b64decode
from pathlib import Path

import freetype as ft
from arc_build import SOURCE
from fit_roster import require
from pan_plan import digest, read, store
from playwright.sync_api import sync_playwright


def native(face, gid, w, px, method):
    face.set_var_design_coords([w])
    face.set_pixel_sizes(0, px)
    top = (88 * px + 50) // 100
    delta = (top * 100 - 88 * px) * 64
    y = (abs(delta) + 50) // 100 * (1 if delta >= 0 else -1) if method == "aligned" else 0
    face.set_transform(ft.Matrix(65536, 0, 0, 65536), ft.Vector(0, y))
    flag = {
        "none": ft.FT_LOAD_NO_HINTING,
        "aligned": ft.FT_LOAD_NO_HINTING,
        "native": ft.FT_LOAD_NO_AUTOHINT,
        "normal": ft.FT_LOAD_FORCE_AUTOHINT,
        "light": ft.FT_LOAD_FORCE_AUTOHINT | ft.FT_LOAD_TARGET_LIGHT,
    }[method]
    face.load_glyph(gid, flag | ft.FT_LOAD_NO_BITMAP | ft.FT_LOAD_RENDER)
    g = face.glyph
    b = g.bitmap
    require(b.pitch == b.width and b.pixel_mode == ft.FT_PIXEL_MODE_GRAY, "wrong bitmap")
    return [b.width, b.rows, g.bitmap_left, top - g.bitmap_top], ctypes.string_at(
        b._FT_Bitmap.buffer, b.pitch * b.rows
    )


def run(specimen, new, old, out, executable=None, server=None, duo=None, engine="chromium"):
    out.mkdir(parents=True, exist_ok=True)
    errors = []
    with sync_playwright() as pw:
        browser = getattr(pw, engine).launch(executable_path=executable)
        report = dict(
            engine=engine,
            browser=browser.version,
            html=digest(specimen),
            freetype=list(ft.version()),
            styles={},
        )
        page = browser.new_page(viewport={"width": 1330, "height": 968}, locale="ja-JP")
        page.set_default_timeout(90000)
        page.on("pageerror", lambda error: errors.append(str(error)))

        def offline(r):
            if not r.url.startswith("file:"):
                errors.append(r.url)

        page.on("request", offline)
        loc = page.locator
        ev = page.evaluate
        page.goto(specimen.resolve().as_uri())

        def load(path, valid=True):
            loc("#fontFile").set_input_files(str(path.resolve()))
            page.wait_for_function('!document.querySelector("#fontFile").disabled')
            ok = loc("#status").get_attribute("data-mode") != "error"
            require(ok == valid, loc("#status").inner_text())

        def pick(char):
            loc("#focusChar").fill(char)
            require(
                "IoU" in loc("#measure").inner_text() and loc("#difference").is_visible(),
                "failed to find " + char,
            )

        def number(code):
            loc("#lookup").fill(code)
            loc("#lookup").press("Enter")
            require(code in loc("#measure").inner_text(), "GJ lookup")

        def weight(w):
            loc("#w").evaluate('(e,w)=>{e.value=w;e.dispatchEvent(new Event("input"))}', w)
            require(loc("#weight").inner_text() == str(w), "weight UI")

        def snap(tag):
            page.screenshot(path=out / (tag + ".png"))

        def fits():
            require(ev("document.documentElement.scrollWidth<=innerWidth"), "page overflow")

        load(specimen, False)
        files = {}
        for style in SOURCE:
            x = new / style / "fonts" / f"Bunsen{style}-PanCJK-Compact-VF.otc"
            y = old / style / f"Bunsen{style}-PanCJK-VF.otc"
            require(digest(y) == SOURCE[style], "comparison reference")
            files[style] = [x, y]
            load(x)
            require(loc("#workspace").is_visible(), "no proof")
            weight(300)
            a = loc(".copy").screenshot()
            weight(700)
            b = loc(".copy").screenshot()
            require(a != b, "unchanged CSS raster")
            loc("#vertical").click()
            require(
                ev('getComputedStyle(document.querySelector(".copy")).writingMode') == "vertical-rl",
                "vertical",
            )
            loc("#reset").click()
            fits()
            snap(style + "-text")
        require(ev("[...document.fonts].map(f=>f.status)") == ["loaded"] * 6, "missing faces")
        for style, paths in files.items():
            loc("#" + style).click()
            cache = {}

            def verify_pixels(group, methods):
                record = ev("""()=>{
                  const {g,glyph}=comparison.lookup(Array.from(element('focusChar').value,c=>c.codePointAt(0)));
                  const w=+element('w').value,sz=+element('proofSize').value;
                  return [g,glyph,w,sz,[0,1].map(k=>{
                    const m=comparison.render(2*g+k,glyph,w,sz);
                    return [[m.width,m.height,m.x,m.y],btoa(String.fromCharCode(...m.ink))];
                  })];
                }""")
                g, gid, w, px, rows = record
                require(g == group and gid != 0, f"wrong face {g} {gid}")
                for k, (method, (bounds, ink)) in enumerate(zip(methods, rows, strict=True)):
                    file = paths[k if method in ("aligned", "native") else 0]
                    if (file, g) not in cache:
                        cache[file, g] = ft.Face(str(file), index=g)
                    bbox, data = native(cache[file, g], gid, w, px, method)
                    require(
                        bbox == bounds and data == b64decode(ink),
                        f"pixel mismatch {style} {g} {gid} {w} {px} {method}",
                    )

            def check_guide(duo_loaded=False):
                if not ev("!!guideData[style]"):
                    require(loc("#guide").is_hidden(), "empty study table")
                    return 0
                pick("齋")
                weight(473)
                loc("#guide summary").click()
                require(loc("#guideRows tr").count() == 5, "incomplete weight study")
                require(
                    loc("#guideRows button").count() == (15 if duo_loaded else 10), "wrong guide columns"
                )
                seen = 0
                for size, method in [(24, "light"), (16, "normal")] + (
                    [(32, "native")] if duo_loaded else []
                ):
                    b = loc(f'#guideRows button[data-px="{size}"][data-policy="{method}"]')
                    b.click()
                    require(
                        "GJ005213" in loc("#measure").inner_text()
                        and b.get_attribute("aria-pressed") == "true",
                        "wrong GJ example",
                    )
                    require(
                        loc("#proofSize").input_value() == str(size)
                        and loc("#weight").inner_text() == "400",
                        "weight change",
                    )
                    verify_pixels(1, ["none", method])
                    seen += 2
                page.set_viewport_size({"width": 375, "height": 1024})
                fits()
                loc("#guide").screenshot(path=out / (style + "-study.png"))
                page.set_viewport_size({"width": 1330, "height": 968})
                loc("#guide summary").click()
                pick("齋")
                return seen

            def check_extremes():
                summary = new / style / "qa" / "gj.json"
                independent = read(summary)["sizes"] if summary.is_file() else None
                groups = read(new / style / "qa" / "examples.json")["groups"]
                for group, label in [("GJ2706", "fit_gap"), ("GJ", "all")]:
                    loc("#sampleGroup").select_option(group)
                    for px in (24, 128):
                        loc("#worst" + str(px)).click()
                        first = groups[group]
                        score, w, gid = min(
                            (v, t, id) for t in range(300, 701) for id, _, v in first[f"old-{px}-{t}"]
                        )
                        if independent is not None:
                            data = independent[str(px)][label]
                            expected = (
                                round(data["minimum"] * 65534),
                                data["worst_wght"],
                                data["worst_gid"],
                            )
                            require((score, w, gid) == expected, "ranked result differs from full GJ scan")
                        require(
                            loc("#proofSize").input_value() == str(px)
                            and loc("#w").input_value() == str(w),
                            "GJ size and weight",
                        )
                        require(f"GID {gid}　" in loc("#measure").inner_text(), "GJ minimum lookup")
                        require(
                            loc("#ranked button").first.get_attribute("data-gid") == str(gid),
                            "GJ minimum ranking",
                        )
                        verify_pixels(1, ["aligned", "aligned"])
                loc("#sampleGroup").select_option("EX")
                require(loc("#axisExamples").is_hidden(), "unavailable axis measurement")
                loc("#sampleGroup").select_option("GJ")

            def check_ranked(mode):
                loc("#proofSize").select_option("48")
                weight(426)
                loc("#review summary").click()
                require(loc("#sampleDefault").is_visible(), "must identify conditions with no measurement")
                loc("#sampleDefault").click()
                require(
                    loc("#w").input_value() == "400" and loc("#proofSize").input_value() == "24",
                    "example settings",
                )
                if mode == "old":
                    check_extremes()
                    loc("#proofSize").select_option("24")
                    weight(426)
                else:
                    require(loc("#axisExamples").is_hidden(), "no full-axis hint measurements")
                if mode == "old":
                    loc("#sampleGroup").select_option("GJ2706")
                    require(loc("#ranked button").count() == 8, "priority list missing at wght 426")
                    loc("#ranked button").first.click()
                    require("wght 426" in loc("#measure").inner_text(), "wrong priority instance")
                    weight(400)
                    loc("#sampleGroup").select_option("GJ")
                button = loc("#ranked button").first
                gid = button.get_attribute("data-gid")
                button.click()
                require("GID " + gid + "　" in loc("#measure").inner_text(), "wrong ranked glyph")
                if mode == "normal":
                    snap(style + "-ranked")
                    page.set_viewport_size({"width": 390, "height": 1024})
                    fits()
                    page.set_viewport_size({"width": 1330, "height": 968})
                loc("#review summary").click()
                return ev(
                    """mode=>{
                  let count=0;
                  for(const [face,examples] of Object.entries(measured[style])){
                    for(const [key,samples] of Object.entries(examples)){
                      const [m,pix,weight]=key.split('-');
                      if(mode!==m)continue;
                      for(const [gid,codes,score] of samples){
                        const {g,glyph}=comparison.lookup(codes);
                        if(groups[g]!== (face==='GJ2706'?'GJ':face)||glyph!==gid)throw Error([style,key,face,gid,'mapping']);
                        const a=comparison.render(2*g,gid,+weight,+pix);
                        const b=comparison.render(2*g+1,gid,+weight,+pix);
                        let value;
                        if(mode==='old'){
                          let common=0;
                          for(let j=0;j<a.height;j++)for(let i=0;i<a.width;i++){
                            common+=Math.min(a.ink[j*a.width+i],b.at(i+a.x,j+a.y));
                          }
                          const sum=f=>f.ink.reduce((n,v)=>n+v,0);
                          value=Math.round(65534*common/(sum(a)+sum(b)-common));
                        }else value=enclosed(b)-enclosed(a);
                        if(value!==score)throw Error([style,key,face,gid,value,score]);
                        count++;
                      }
                    }
                  }
                  return count;
                }""",
                    mode,
                )

            n = 0
            checked = 0
            loc("#hint").click()
            n += check_guide()
            for mode in ("normal", "light"):
                loc("#hintStyle").select_option(mode)
                checked += check_ranked(mode)
                if mode == "normal":
                    loc("#px").evaluate('(e)=>{e.value=23;e.dispatchEvent(new Event("input"))}')
                    loc("#matchPx").click()
                    require(loc("#proofSize").input_value() == "23", "physical size")
                    pick("齋")
                    verify_pixels(0, ["none", "normal"])
                    n += 2
                loc("#twins > summary").click()
                loc("#pairA").click()
                require(loc(".twinLine").count() == 2, "missing variant comparison")
                require(loc("#rightVar option").count() >= 2, "unselectable variants")
                loc("#browserTwins > summary").click()
                loc("#browserTwinRows canvas").nth(1).wait_for()
                require(loc("#browserTwinRows canvas").count() == 2, "browser variant comparison")
                loc("#browserTwins > summary").click()
                loc("#rightVar").select_option(loc("#leftVar").input_value())
                require(loc(".twinLine").count() == 0, "stale variant comparison")
                loc("#pairB").click()
                require(loc(".twinLine").count() == 2, "different variant group")
                loc("#twins > summary").click()
                for px, w in [
                    (12, 300),
                    (14, 576),
                    (16, 473),
                    (18, 425),
                    (20, 672),
                    (24, 400),
                    (28, 441),
                    (32, 500),
                    (40, 550),
                    (48, 700),
                    (64, 350),
                    (96, 510),
                    (128, 600),
                ]:
                    loc("#proofSize").select_option(str(px))
                    weight(w)
                    for g, ch in enumerate(["齋", None, chr(0x235D7)]):
                        if ch:
                            pick(ch)
                        else:
                            number("GJ005213")
                        verify_pixels(g, ["none", mode])
                        n += 2
                    require(loc("#bodyProof").is_visible() == (px < 128), "actual size sample")
                    if px == 24:
                        loc("#text").fill("齋葛行田")
                        require(
                            ev('document.querySelector("#bodyProof canvas").width') == 104, "line width"
                        )
                        loc("#bodyProof canvas").first.click(position={"x": 39, "y": 12})
                        require(loc("#focusChar").input_value() == "葛", "line lookup")
                    if w == 400:
                        pick("齋")
                        snap(style + "-" + mode)
            loc("#hint").click()
            load(paths[1])
            require(loc("#compare").get_attribute("aria-pressed") == "true", "no comparison")
            checked += check_ranked("old")
            n += 8
            for px, w in [(16, 300), (24, 400), (32, 473), (128, 700)]:
                weight(w)
                loc("#proofSize").select_option(str(px))
                for g, ch in enumerate(["博" + chr(0xE010A), None, chr(0x235D7)]):
                    if ch:
                        pick(ch)
                    else:
                        number("GJ000557")
                    verify_pixels(g, ["aligned", "aligned"])
                    n += 2
            loc("#focusChar").fill(chr(0x10FFFF))
            require(not loc("#difference").is_visible(), "stale glyph")
            pick("葛" + chr(0xE0101))
            snap(style + "-pair")
            page.set_viewport_size({"width": 390, "height": 1024})
            fits()
            snap(style + "-mobile")
            page.set_viewport_size({"width": 1330, "height": 968})
            loc("#reset").click()
            report["styles"][style] = dict(font=digest(paths[0]), matching_masks=n, ranked_examples=checked)
            print(style, n, flush=True)
        if duo:
            style = "Duo"
            current, screen = [duo / f"BunsenMincho-Duo-{v}-VF.otc" for v in ("Compact", "Screen")]
            n = 0

            def test_duo(mode):
                nonlocal n
                require(
                    loc("#review").is_hidden() and loc(".onlyEx").first.is_hidden(),
                    "Duo control visibility",
                )
                require(
                    loc(".glyphs").count() == 2 and loc("#Duo").get_attribute("aria-pressed") == "true",
                    "Duo cards",
                )
                for px, w in [(12, 300), (16, 473), (24, 400), (32, 500), (48, 600), (128, 700)]:
                    weight(w)
                    loc("#proofSize").select_option(str(px))
                    for g, ch in [(0, "齋"), (0, "博" + chr(0xE010A)), (0, "葛" + chr(0xE0102)), (1, None)]:
                        if ch:
                            pick(ch)
                        else:
                            number("GJ005213")
                        verify_pixels(g, ["none", mode])
                        n += 2
                    if px == 24:
                        pick("齋")
                        snap(style + "-" + mode)

            paths = [screen, screen]
            load(screen)
            require(loc("#browserDuo").is_hidden(), "browser comparison needs both editions")
            test_duo("native")
            paths = [current, screen]
            load(current)
            n += check_guide(True)
            test_duo("native")
            loc("#twins > summary").click()
            loc("#twelve").click()

            def twindata():
                return ev(
                    "[...document.querySelectorAll('.twinLine')].map(e=>[+e.dataset.peak,+e.dataset.binary])"
                )

            require(twindata() == [[119, 3], [0, 0]], "incorrect hinted pair at 12 ppem")
            loc("#twins").scroll_into_view_if_needed()
            snap("Duo-12")
            loc("#browserTwins > summary").click()
            loc("#browserTwinRows canvas").nth(3).wait_for()
            require(loc("#browserTwinRows canvas").count() == 4, "browser pair in both Duo editions")
            loc("#browserDuo > summary").click()
            loc("#browserDuoRows canvas").nth(1).wait_for()
            require("12実ピクセル" in loc("#browserDuoNote").inner_text(), "browser text measurement")
            loc("#browserInput").select_option("focus")
            require(
                ev('document.querySelector("#browserDuoRows canvas").width') == 24,
                "browser glyph comparison",
            )
            browser_example = loc("#browserDuoNote").inner_text()
            browser_variants = loc("#browserTwinRows").inner_text()
            loc("#browserInput").select_option("line")
            loc("#text").fill("齋藤、葛飾、田中、渡邊")
            loc("#browserDuo").scroll_into_view_if_needed()
            snap("Duo-browser")
            page.set_viewport_size({"width": 390, "height": 1024})
            fits()
            page.set_viewport_size({"width": 1330, "height": 968})
            loc("#browserDuo > summary").click()
            loc("#browserTwins > summary").click()
            page.set_viewport_size({"width": 390, "height": 1024})
            fits()
            page.set_viewport_size({"width": 1330, "height": 968})
            loc("#proofSize").select_option("14")
            require(twindata() == [[165, 2], [0, 0]], "incorrect hinted pair at 14 ppem")
            loc("#proofSize").select_option("16")
            require(twindata() == [[112, 2], [255, 12]], "incorrect hinted pair at 16 ppem")
            loc("#hint").click()
            require(
                twindata() == [[112, 2], [232, 1]],
                "auto comparison failed " + str(twindata()) + " " + loc("#twinNote").inner_text(),
            )
            loc("#twins > summary").click()
            for mode in ("normal", "light"):
                loc("#hintStyle").select_option(mode)
                test_duo(mode)
            weight(300)
            a = loc(".copy").screenshot()
            weight(700)
            b = loc(".copy").screenshot()
            require(a != b, "unchanged Duo CSS raster")
            page.set_viewport_size({"width": 390, "height": 1024})
            fits()
            snap(style + "-mobile")
            page.set_viewport_size({"width": 1330, "height": 968})
            loc("#Mincho").click()
            require(
                loc("#review").is_visible() and loc(".onlyEx").first.is_visible(),
                "missing restored controls",
            )
            loc("#Duo").click()
            loc("#compare").click()
            pick("齋")
            report["duo"] = dict(
                compact=digest(current),
                screen=digest(screen),
                matching_masks=n,
                browser_example=browser_example,
                browser_variants=browser_variants,
            )
            print(style, n, flush=True)
        page.remove_listener("request", offline)
        if server:
            for style in SOURCE:
                page.goto(server + f"?style={style}&w=473&hint=light&gj=GJ005213")
                loc("#actualProof").wait_for(state="visible")
                text = loc("#measure").inner_text()
                require("GJ005213" in text and "wght 473" in text and "内白" in text, "preselect GJ")
                require(loc("#hintStyle").input_value() == "light", "policy URL")
                loc("#compare").click()
                page.wait_for_function('!document.querySelector("#fontFile").disabled')
                require(loc("#compare").get_attribute("aria-pressed") == "true", "local v0.10.0")
                pick("葛" + chr(0xE0100))
            if duo:
                page.goto(server + "?style=Duo&old=1&gj=GJ005213&proof=24&w=400")
                loc("#actualProof").wait_for(state="visible")
                note = loc("#measure").inner_text()
                require("GJ005213" in note and "wght 400" in note and "内白" in note, "Duo link")
                require(loc("#compare").get_attribute("aria-pressed") == "true", "local Screen")
                verify_pixels(1, ["none", "native"])
                page.goto(server + "?style=Duo&example=12")
                loc(".twinDetails.duplicate").wait_for(state="visible")
                require(twindata() == [[119, 3], [0, 0]], "incorrect direct link")
            # A CSS pixel may cover multiple physical pixels. Compare at
            # the requested ppem and display each bitmap pixel 1:1.
            densities = []
            for dpr, px in ((1.25, 17), (2, 16), (3, 16)):
                tiny = browser.new_page(
                    viewport={"width": 390, "height": 915}, device_scale_factor=dpr, locale="ja-JP"
                )
                tiny.on("pageerror", lambda error: errors.append(str(error)))
                tiny.set_default_timeout(90000)
                tiny.goto(server + f"?style=Mincho&px={px}&hint=light&gj=GJ005213")
                tiny.locator("#actualProof").wait_for(state="visible")
                ppem = int(px * dpr + 0.5)
                tiny.locator("#matchPx").click()
                require(
                    tiny.locator("#proofSize").input_value() == str(ppem), "incorrect monitor pixel size"
                )
                tiny.locator("#text").fill("齋葛行田")
                line = tiny.locator("#bodyProof canvas").first
                dims = line.evaluate("""el=>[el.width,el.height,el.getBoundingClientRect().width*devicePixelRatio,
                    el.getBoundingClientRect().height*devicePixelRatio]""")
                require(
                    all(abs(a - b) < 0.06 for a, b in zip(dims[:2], dims[2:], strict=True)),
                    "nonphysical display",
                )
                require(
                    dims[0] - dims[1] == 3 * ppem
                    and tiny.evaluate(
                        "document.documentElement.scrollWidth<=document.documentElement.clientWidth"
                    ),
                    "line geometry",
                )
                line.click(position={"x": (dims[1] / 2 + ppem) / dpr, "y": dims[1] / 2 / dpr})
                require(tiny.locator("#focusChar").input_value() == "葛", "DPR lookup")
                tiny.locator("#bodyProof").screenshot(path=out / f"text-{ppem}.png")
                densities.append(dict(dpr=dpr, css=px, ppem=ppem, width=dims[0]))
                tiny.close()
            report["pixel_density"] = densities
            report["loopback"] = True
        browser.close()
    require(not errors, str(errors[:10]))
    store(out / "browser.json", report)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for key in ("specimen", "new", "old", "out"):
        ap.add_argument(key, type=Path)
    ap.add_argument("--executable")
    ap.add_argument("--engine", choices=("chromium", "firefox", "webkit"), default="chromium")
    ap.add_argument("--server")
    ap.add_argument("--duo", type=Path, help="Also verify the optional v0.11.0 reader with both Duo files")
    run(**vars(ap.parse_args()))
