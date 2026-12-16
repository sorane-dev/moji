"""Check all 888 marked disks against the native report, then move the points."""

import argparse
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

from .plates import HOME, check, read

SWEEP = """([key,n])=>{
 const trigger=(name,k)=>document.querySelector('#'+name+' [data-value="'+k+'"]').click();
 const read=(id)=>document.getElementById(id);
 const select=read("glyph");
 select.value=key;
 select.dispatchEvent(new Event("change"));
 const out=[];
 for(let i=0;i<n;i++){
   if(i>0)trigger("points",i);
   for(const fmt of ["ttf","otf"]){
     if(!document.querySelector('#forms [data-value="'+fmt+'"][aria-pressed="true"]'))trigger("forms",fmt);
     if(read("matrix").hidden)throw Error(key+' '+read("delta").textContent);
     const table=Array.from(read("matrix").children,b=>[b.dataset.value,b.querySelector("strong").textContent]);
     out.push([i,fmt,table,read("oldVal").textContent,read("newVal").textContent,
      read("new").querySelector("path").getAttribute("d")]);
   }
 }
 return out;
}"""


def walk(page, proof, quick):
    n = 0
    for key, rec in proof["cases"].items():
        if quick and key not in ("u91cf", "u8f29", "u571b", "u2752b", "u21215"):
            continue
        values = page.evaluate(SWEEP, [key, len(rec["sites"])])
        check(len(values) == 2 * len(rec["sites"]), key)
        for i, fmt, table, a, b, d in values:
            results = rec["sites"][i]["volumes"]
            check(len(table) == 3, "cut count")
            for cut, text in table:
                pair = results[cut + "/" + fmt]
                # Allow number formatting to round halfway values according to JS.
                actual = [x.strip() for x in text.split("→")]
                for value, measured in zip(actual, pair, strict=True):
                    near = (
                        measured["limit"] == "neck"
                        and measured["diameter"] <= proof["tolerance"] * 2
                    )
                    check(
                        value == "接触付近"
                        if near
                        else abs(float(value) - measured["diameter"]) < 0.005001,
                        repr((key, fmt, cut, text, measured)),
                    )
                    n += 1
                if cut == "Regular":
                    check(
                        a + " → " + b == text
                        and d == rec["paths"]["Regular/" + fmt][1][2],
                        "different displayed outline",
                    )
    check(n == (72 if quick else 888), str(n))
    return n


def hit(page, group, value):
    page.locator(f'#{group} button[data-value="{value}"]').click()


def test_points(page, root):
    # WebKit injects an inline style for each Playwright screenshot.
    # Keep the hosted CSP strict. Capture only in the other two browsers.
    capture = page.context.browser.browser_type.name != "webkit"
    page.select_option("#glyph", "u91cf")
    hit(page, "forms", "ttf")
    check(page.inner_text("#newVal") == "18.15", "wrong mark")
    if capture:
        page.screenshot(caret="initial", path=root / "volume.png")
    if capture:
        page.locator("#view").screenshot(caret="initial", path=root / "gap.png")
    hit(page, "picks", "u571b")
    check(
        page.inner_text("#oldVal") == "0.00" and page.inner_text("#newVal") == "11.74",
        "enclosure",
    )
    if capture:
        page.locator("#view").screenshot(caret="initial", path=root / "inside.png")
    hit(page, "cuts", "Medium")
    check(page.inner_text("#newVal") == "0.00", "cut control")
    hit(page, "cuts", "Regular")
    hit(page, "modes", "outside")
    check(page.inner_text("#newVal") == "0.00", "exterior")
    hit(page, "modes", "pair")
    check(page.inner_text("#newVal") == "11.74", "restore second point")
    hit(page, "picks", "u2752b")
    hit(page, "scales", "micro")
    check(
        page.inner_text("#oldVal") == page.inner_text("#newVal") == "0.49", "unchanged"
    )
    if capture:
        page.locator("#view").screenshot(caret="initial", path=root / "touch.png")
    hit(page, "forms", "otf")
    check(
        page.inner_text("#oldVal") == page.inner_text("#newVal") == "1.00", "CFF change"
    )
    page.click("#overlay")
    check(not page.locator(".pad .map").count(), "hide marks")
    page.click("#reset")
    page.locator("#old .map").click()
    page.fill("#sx", "1400")
    page.click("#apply")
    check("1,100" in page.inner_text("#msg"), "invalid point")
    page.fill("#sx", "500")
    page.fill("#sy", "450")
    page.click("#apply")
    check("墨" in page.inner_text("#oldVal"), "point on ink")
    page.click("#reset")
    hit(page, "picks", "u91cf")
    hit(page, "modes", "pair")
    check("終点を選ぶまで" in page.inner_text("#delta"), "new pair")
    canvas = page.locator("#new > svg")
    dims = canvas.bounding_box()
    canvas.click(position={"x": dims["width"] * 0.05, "y": dims["height"] * 0.05})
    check(page.input_value("#ex") and page.is_visible("#ey"), "point input")
    check("墨" not in page.inner_text("#newVal"), "external target")
    coords = [page.input_value(x) for x in ("#ex", "#ey", "#sx", "#sy")]
    link = page.url
    check(len(link.split("/")) and "," in link, "custom coordinates")
    page.reload()
    page.wait_for_selector("#new > svg")
    check([page.input_value(x) for x in ("#ex", "#ey", "#sx", "#sy")] == coords, "link")
    page.click("#reset")
    hit(page, "forms", "ttf")
    page.set_viewport_size({"width": 385, "height": 865})
    hit(page, "scales", "letter")
    page.evaluate("window.scrollTo(0,0)")
    if capture:
        page.screenshot(caret="initial", path=root / "mobile.png")
    hit(page, "all", "u21215")
    hit(page, "points", "1")
    check(
        page.locator('#points button[aria-pressed="true"]').text_content() == "印 2",
        "second mark",
    )
    for width in (320, 360, 385, 414, 680, 780, 1024, 1440):
        page.set_viewport_size({"width": width, "height": 860})
        check(
            page.evaluate("document.documentElement.scrollWidth<=window.innerWidth"),
            "overflow at " + str(width),
        )


def run(url, data, dest, browser, quick):
    parsed = urlsplit(url)
    check(
        parsed.scheme == "file" or parsed.hostname in ("127.0.0.1", "localhost"),
        "local only",
    )
    root = f"{parsed.scheme}://{parsed.netloc}/"
    errors = []

    def route(req):
        if req.request.method == "GET" and req.request.url.startswith(root):
            req.continue_()
        else:
            errors.append(req.request.url[:100])
            req.abort()

    with sync_playwright() as p:
        opts = (
            {"executable_path": "/usr/bin/google-chrome", "args": ["--disable-gpu"]}
            if browser == "chromium"
            else {}
        )
        b = getattr(p, browser).launch(**opts)
        page = b.new_page(locale="ja-JP", viewport={"width": 1200, "height": 1080})
        page.route("**/*", route)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on(
            "console",
            lambda m: errors.append(m.text[:280]) if m.type == "error" else None,
        )
        page.goto(url.split("#")[0] + "#u91cf")
        page.wait_for_selector("#new > svg")
        check(page.locator("#all button").count() == 71, "index")
        n = walk(page, read(data), quick)
        print(browser, b.version, n, "diameters")
        dest.mkdir(exist_ok=True, parents=True)
        test_points(page, dest)
        b.close()
    check(not errors, repr(errors))
    print("Controls, measurement, zoom, restoration and responsive widths OK")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--url", default=(HOME / "export/white.html").resolve().as_uri())
    p.add_argument("--proof", type=Path, default=HOME / "export/passages-press.json")
    p.add_argument("--out", type=Path, default=HOME / "white")
    p.add_argument(
        "--browser", choices=("chromium", "firefox", "webkit"), default="chromium"
    )
    p.add_argument("--quick", action="store_true")
    a = p.parse_args()
    run(a.url, a.proof, a.out, a.browser, a.quick)
