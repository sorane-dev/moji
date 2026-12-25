"""Smoke-test actual WASM glyphs, metrics, deep links and filter transitions."""

import argparse
from urllib.parse import parse_qs, urlparse

from fit_roster import require
from playwright.sync_api import sync_playwright


def check(url, executable=None):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=executable)
        page = browser.new_page(viewport={"width": 1360, "height": 970}, locale="ja-JP")
        failures = []
        page.on("pageerror", lambda e: failures.append(str(e)))
        page.on("response", lambda r: failures.append((r.status, r.url)) if r.status >= 400 else None)
        el = page.locator

        def ready():
            el("#drawing[aria-busy=false] #cards canvas").first.wait_for()
            el("#runningText[aria-busy=false] #textRows canvas").first.wait_for()
            el("#table[aria-busy=false] #totals b").first.wait_for()
            require(el("#error").is_hidden(), el("#error").inner_text())

        def verify(id, count, weight):
            ready()
            require(el("#id").inner_text() == id, el("#id").inner_text())
            require(el("#count").inner_text() == f"{count:,} 字形", el("#count").inner_text())
            require(
                el("#weight").input_value() == str(weight) and str(weight) in el("#basis").inner_text(),
                "weight",
            )
            require(el("#samples button").count() == 10, "missing named sample")
            print(id, count, weight, el("#basis").inner_text(), flush=True)

        def change(id, value):
            el("#" + id).select_option(value)
            ready()

        def choose(name):
            el(f".quick button[data-id={name}]").click()
            ready()

        def weight(w):
            el("#number").fill(str(w))
            el("#number").press("Enter")
            ready()

        def narrow():
            page.set_viewport_size({"width": 390, "height": 820})
            require(
                page.evaluate("document.documentElement.scrollWidth<=innerWidth"), "horizontal overflow"
            )
            page.set_viewport_size({"width": 1360, "height": 970})

        for kind in ["compare", "compact"]:
            lite = kind == "compact"
            prefix = url.rstrip("/") + "/" + kind + "/?"
            page.goto(prefix + "key=IPAmj:59731&w=473&px=128")
            verify("MJ059399", 61349 if lite else 60783, 473)
            require(el("#textRows canvas").count() == 2, "missing in-context text")
            require("U+535A U+E010A" in el("#sequences").inner_text(), "IVS alias")
            require("weight=473" in el("#audit").get_attribute("href"), "lost audit weight")
            for v in ["pan", "old", "current"]:
                change("version", v)
                require(el("#cards canvas").count() == 3, "missing paired glyph")
            change("px", "24")
            weight(517)
            el("[data-mode=own]").click()
            ready()
            weight(400)
            require([b.inner_text() for b in el("#totals b").all()] == ["1.0000", "1.0000"], "identity")
            el("[data-mode=pair]").click()
            ready()
            require(el("#totals b").count() == 1 and el("#overlay").is_hidden(), "direct mode")
            change("sort", "counter")
            change("flag", "diff")
            require(el("#entries .marked").count() > 0, "counter filter")
            choose("GJ000557")
            verify("GJ000557", 2706, 400)
            require(el("#version").is_enabled() == lite, "GJ pairing")
            if lite:
                change("version", "old")
                for px in ("16", "32", "24"):
                    change("px", px)
                    require(px + "実ピクセル" in el("#textSize").inner_text(), "wrong pixel size")
            choose("GJ000661")
            verify("GJ000661", 17, 400)
            narrow()
            el("#q").fill("博\U000e010a")
            el("#q").press("Enter")
            verify("MJ059399", 1, 400)
            el("#cards button").first.click()
            require(el("#large").is_visible(), "no zoom")
            page.keyboard.press("Escape")
            page.goto(prefix + "id=MJ059399&w=650&px=24&mode=pair")
            ready()
            el("#other").click()
            ready()
            params = parse_qs(urlparse(page.url).query)
            require(
                all(
                    params.get(k) == [v]
                    for k, v in (("id", "MJ059399"), ("w", "650"), ("px", "24"), ("mode", "pair"))
                ),
                f"lost comparison settings {params}",
            )
        browser.close()
        require(not failures, str(failures))
        print("Both studies verified.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("url", help="base URL of the local fit-gap/ directory")
    p.add_argument("--executable")
    check(**vars(p.parse_args()))
