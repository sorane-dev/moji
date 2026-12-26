"""Exercise the published or offline articles and the local-only font specimen."""

import argparse
from pathlib import Path
from urllib.parse import urlsplit

from bunsen_families import EDITIONS
from bunsen_jis2013_pup import VERSION
from duo_otc import require


def width(page, w):
    page.set_viewport_size({"width": w, "height": 865})
    actual = page.evaluate("document.documentElement.scrollWidth")
    require(actual <= w, f"horizontal overflow at {w} in {page.url}: {actual}")


def routes(page, base):
    def visit(folder):
        if isinstance(base, Path):
            page.goto((base / folder / "index.html").resolve().as_uri())
        else:
            path = f"{folder}/" if folder else ""
            response = page.goto(f"{base}/bunsen/{path}")
            require(response and response.ok, f"cannot open {page.url}")
            require(
                "script-src 'self'"
                in response.headers.get("content-security-policy", ""),
                "article CSP",
            )
            require(
                "no-transform" in response.headers.get("cache-control", ""),
                f"missing no-transform on {page.url}",
            )
        for w in [320, 375, 768, 1200]:
            width(page, w)

    el = page.locator
    visit("")
    require(el(".sheet").count() == 3, "specimen panels")
    el('a[href="#downloads"]').click()
    links = el("#downloads .downloads a").evaluate_all("links => links.map(a => a.href)")
    prefix = f"https://github.com/sorane-dev/moji/releases/download/bunsen-v{VERSION}/"
    require(
        links == [prefix + f"{e.stem}-v{VERSION}.zip" for e in EDITIONS],
        "wrong font downloads",
    )
    require(
        page.evaluate(
            "[...document.querySelectorAll('.sheet img')].every(i=>i.naturalWidth===1344)"
        ),
        "title strips",
    )
    positions = set()
    for button in el("#book-weight button").all():
        button.click()
        positions.add(
            el(".typebook").evaluate(
                "e=>getComputedStyle(e).getPropertyValue('--weight-row')"
            )
        )
    require(len(positions) == 5, "title weights")

    visit("weights")

    def wait():
        page.wait_for_selector('#glyphs[aria-busy="false"]')

    wait()
    require("106.7" in el("#glyphs small").first.inner_text(), "700 stroke")

    def pixels():
        canvas = el("#glyphs canvas").first
        # Screenshots inject a temporary stylesheet on WebKit. Read same-origin
        # pixels directly on the web and keep screenshot support for file URLs.
        if isinstance(base, Path):
            return canvas.screenshot()
        return canvas.evaluate("c => c.toDataURL()")

    initial = pixels()
    el("#difference").click()
    wait()
    require(initial != pixels(), "unchanged overlay")
    for i, letter in enumerate("口永葛齋"):
        el("#letter button").nth(i).click()
        for w in [300, 347, 348, 400, 473, 500, 600, 683, 684, 700]:
            el("#w").fill(str(w))
            wait()
            require(not el("#problem").text_content(), "missing plate")
            require(
                f"「{letter}」 太さ{w}"
                in el("#glyphs canvas").first.get_attribute("aria-label"),
                "stale weight",
            )
    page.wait_for_selector('#tracking[aria-busy="false"]')
    for w, expected in [(473, "1550, 197"), (400, "1563, 198"), (700, "1503, 191")]:
        el("#probe-w").fill(str(w))
        page.wait_for_selector('#tracking[aria-busy="false"]')
        require(
            expected in el("#coords").text_content() and el("#marker").is_visible(),
            "final point",
        )
    print("title strips, 40 weight selections, overlay and gvar OK", flush=True)

    visit("compact")
    for size in el("#pixels button").all():
        size.click()
        for weight in el("#weights button").all():
            weight.click()
            # A cold image fetch may need polling. Playwright's JS polling
            # can use eval, which is forbidden by the article's CSP.
            score = el("#score").filter(has_not_text="…")
            score.wait_for()
            require(not el("#error").text_content(), "missing comparison plate")
            require(0.9 < float(score.inner_text()) <= 1, "invalid overlap")
    print("24 size/weight comparisons OK", flush=True)

    visit("hints")

    def result():
        page.wait_for_selector('#pair[aria-busy="false"]')
        return el("#result").inner_text()

    for button in el("#pairs button").all():
        button.click()
        require("全画素が一致" in result(), "12 px collision")
        el("#pixels button").nth(2).click()
        require("違いが残ります" in result(), "16 px separation")
        el("#pixels button").first.click()
    el("#pairs button").first.click()
    el("#weight").select_option("500")
    require("116" in result(), "weight change")
    el("#binary").click()
    require("全画素が一致" in result(), "threshold")
    el("#binary").click()
    el("#weight").select_option("400")
    for i, peak in enumerate([119, 192, 0]):
        el("#modes button").nth(i).click()
        require(f"最大濃度差は{peak}（" in result(), "hint mode")
    print("four pairs, hinting and threshold OK", flush=True)


def specimen(page, html, work, sources):
    page.set_default_timeout(60000)
    page.goto(html.resolve().as_uri())
    el = page.locator

    def load(path, version):
        el("#fontFile").set_input_files(str(path.resolve()))
        page.wait_for_function("!document.querySelector('#fontFile').disabled")
        require(
            el("#status").get_attribute("data-mode") == "normal",
            el("#status").text_content(),
        )
        require(version in el("#rubric").inner_text(), "wrong version")

    def font(i):
        return work / "fonts" / EDITIONS[i].filename

    def insert(value):
        el("#lookup").fill(value)
        el("#lookup").press("Enter")
        return el("#result").text_content()

    load(font(1), VERSION)
    require(el("#title").inner_text() == EDITIONS[1].label, "screen only")
    load(font(0), VERSION)
    require(el("#compare").get_attribute("aria-pressed") == "true", "paired hints")
    require("sources.tsv" in insert("MJ059399"), "missing index")
    el("#mjFile").set_input_files(str(sources.resolve()))
    page.wait_for_function(
        "document.getElementById('mjStatus').textContent.includes('件')"
    )
    require("U+535A U+E010A" in insert("MJ059399"), "preferred alias")
    require(el("#sequence option").count() == 2, "alternate sequences")
    el("#sequence").select_option(label="U+2B9E4 U+E0100")
    el("#search button").click()
    require("U+2B9E4 U+E0100" in el("#result").text_content(), "selected alias")
    require("U+10A3AE" in insert("GJ005213"), "GJ insertion")
    el("#w").fill("473")
    el("#vertical").click()
    width(page, 375)
    el("#vertical").click()
    width(page, 1250)
    for i in [2, 3]:
        load(font(i), VERSION)
    for i in [0, 2, 3]:
        e = EDITIONS[i]
        el("#" + e.style).click()
        require(
            el("#title").inner_text() == e.label
            and el("#weight").inner_text() == "473",
            "style switch",
        )
        require(el(".glyphs").count() == len(e.groups), "face count")
        load(work / "before" / e.source, e.previous.split("-v")[-1])
        load(font(i), VERSION)
    require(page.evaluate("document.fonts.size") == 10, "duplicate or missing faces")
    el("#fontFile").set_input_files(str(html.resolve()))
    page.wait_for_function("document.querySelector('#status').dataset.mode === 'error'")
    require(page.evaluate("document.fonts.size") == 10, "failed load cleared faces")
    print("all families, legacy reload, lookup and bad input OK", flush=True)


def run(args):
    from playwright.sync_api import sync_playwright

    errors = []
    with sync_playwright() as pw:
        browser = getattr(pw, args.browser).launch(executable_path=args.executable)
        print(args.browser, browser.version, flush=True)
        page = browser.new_page(viewport={"width": 1200, "height": 845}, locale="ja-JP")
        page.on("pageerror", lambda e: errors.append(str(e)))

        def check_request(request):
            if request.url.startswith(("http:", "https:")) and (
                not args.site or not request.url.startswith(args.site + "/")
            ):
                errors.append(request.url)

        page.on("request", check_request)
        if args.site:
            page.on(
                "response",
                lambda r: (
                    errors.append(f"{r.status} {r.url}") if r.status >= 400 else None
                ),
            )
            page.on(
                "console",
                lambda msg: errors.append(msg.text) if msg.type == "error" else None,
            )
            # The homepage has its own analytics policy. Check the static links
            # without executing any scripts outside the article collection.
            home = browser.new_page(java_script_enabled=False)
            response = home.goto(args.site + "/")
            require(response and response.ok, "cannot open homepage")
            for path in ["", "weights/", "compact/", "hints/"]:
                link = f"/bunsen/{path}"
                require(home.locator(f'a[href="{link}"]').count(), f"missing {link}")
            home.close()
        if args.articles or args.site:
            routes(page, args.articles or args.site)
        if args.specimen:
            specimen(page, args.specimen, args.work, args.sources)
        browser.close()
    require(not errors, str(errors))


def arguments(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--site",
        help="HTTP(S) site origin for the published articles, e.g. https://moji.sorane.dev",
    )
    p.add_argument(
        "--articles", type=Path, help="site/public/bunsen or extracted articles folder"
    )
    p.add_argument(
        "--specimen", type=Path, help="specimen.html from a release candidate"
    )
    p.add_argument("--work", type=Path, help="folder containing before/ and fonts/")
    p.add_argument("--sources", type=Path, help="MJ/sources.tsv from Bunsen Mincho")
    p.add_argument(
        "--browser", choices=("chromium", "firefox", "webkit"), default="chromium"
    )
    p.add_argument(
        "--executable", help="browser executable if using a custom installation"
    )
    args = p.parse_args(argv)
    if args.site:
        url = urlsplit(args.site)
        if (
            url.scheme not in ("http", "https")
            or not url.netloc
            or url.path not in ("", "/")
            or url.query
            or url.fragment
            or url.username is not None
        ):
            p.error("--site must be an HTTP(S) origin")
        if args.articles or args.specimen or args.work or args.sources:
            p.error("--site is separate from local article and font checks")
        args.site = args.site.rstrip("/")
    elif not args.articles and not args.specimen:
        p.error("select --articles, --site or --specimen")
    if args.specimen and not (args.sources and args.work):
        p.error("--specimen also needs --work and --sources")
    return args


if __name__ == "__main__":
    run(arguments())
