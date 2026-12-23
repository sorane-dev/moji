"""End-to-end tests of the local, installation-free Duo specimen."""

import argparse
import hashlib
from pathlib import Path

from playwright.sync_api import sync_playwright

from fit_roster import require
from pan_plan import digest, store


def check(bundle, maps, output, executable=None):
    failures = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=executable)
        page = browser.new_page(viewport={"width": 1250, "height": 940}, locale="ja-JP")
        page.on("pageerror", lambda error: failures.append(str(error)))
        page.on(
            "request", lambda req: failures.append(req.url) if not req.url.startswith("file:") else None
        )
        page.goto((bundle / "specimen.html").resolve().as_uri())
        el = page.locator
        report = dict(browser=browser.version, html=digest(bundle / "specimen.html"), renderings={})

        def load(file, variant):
            el("#fontFile").set_input_files(file)
            el("#fontFile:enabled").wait_for()
            require(el("#status").get_attribute("data-mode") == variant, el("#status").text_content())

        def change(name, v):
            el("#" + name).evaluate("""(e,v)=>{e.value=v;e.dispatchEvent(new Event('input'))}""", v)

        require(el("#editor").is_hidden(), "editor must wait for font")
        bad = {"name": "bad.otc", "mimeType": "application/octet-stream", "buffer": b"ttcf"}
        load(bad, "error")
        for variant in ("Compact", "Screen"):
            load(bundle / f"BunsenMincho-Duo-{variant}-VF.otc", variant)
            require(
                page.evaluate("[...document.fonts].map(f=>f.status)") == ["loaded", "loaded"],
                "missing face",
            )
            require(el("#mj button").count() == el("#gj button").count() == 6, "test set")
            if variant == "Compact":
                el("summary").click()
                el("#maps").set_input_files([maps / g / "sources.tsv" for g in ("MJ", "GJ")])
                el("#loaded").filter(has_text="MJ・GJ").wait_for()
                for key, seq in [("mj059399", "博\U000e010a"), ("GJ9419", "\U0010fffd")]:
                    el("#number").fill(key)
                    el("#sequence").select_option(seq)
                    el("#insert").click()
                    require(seq in el("#sample").input_value(), "failed IVS / PUA insertion")
                el("summary").click()
                original = el("#sample").input_value()
            require(original == el("#sample").input_value(), "sample reset on switch")
            images = {}
            for weight in [300, 400, 473, 500, 600, 700]:
                change("weight", weight)
                require(
                    el("#sample").evaluate("e=>getComputedStyle(e).fontWeight") == str(weight), "slider"
                )
                images[weight] = [
                    hashlib.sha256(el("#" + g).screenshot()).hexdigest() for g in ("mj", "gj")
                ]
            for v in zip(*images.values(), strict=True):
                require(len(set(v)) == len(images), "unchanged variable-weight text")
            report["renderings"][variant] = images
            for px in (10, 16, 24, 32, 128):
                change("size", px)
                require(el("#sample").evaluate("e=>getComputedStyle(e).fontSize") == f"{px}px", "size")
            load(bad, "error")
            require(
                el("#editor").is_visible() and "前の書体" in el("#status").text_content(),
                "lost active font",
            )
        el("#reset").click()
        page.set_viewport_size({"width": 390, "height": 844})
        require(page.evaluate("document.documentElement.scrollWidth<=innerWidth"), "mobile overflow")
        require(not failures, str(failures))
        browser.close()
        store(output, report)
        print("Verified", list(report["renderings"]), report["browser"])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("bundle", "maps", "output"):
        p.add_argument(name, type=Path)
    p.add_argument("--executable")
    check(**vars(p.parse_args()))
