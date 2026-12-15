"""Exercise the actual browser pen and exported proofs using Chromium.

QA answers are synthetic and are neither retained nor analyzed as reader data.
The preview server only runs during a test, on localhost.
"""

import argparse
from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
import tempfile
from threading import Thread
from urllib.parse import urlsplit
from zipfile import ZipFile
import json

from fontTools.ttLib import TTFont
from fontTools.pens.recordingPen import RecordingPen
from PIL import ImageFont
from playwright.sync_api import sync_playwright

from sources import ROOT, fonts
from tip_web import OUT
from tip_reference import main as prepare


@contextmanager
def staged(path):
    csp = (
        (path / "_headers")
        .read_text()
        .split("/ink-lab/*", 1)[1]
        .split("Content-Security-Policy: ", 1)[1]
        .splitlines()[0]
    )

    class Handler(SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def end_headers(self):
            if self.path.startswith("/ink-lab/"):
                self.send_header("Content-Security-Policy", csp)
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Cache-Control", "no-store")
            super().end_headers()

    with ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(path))) as server:
        t = Thread(target=server.serve_forever, daemon=True)
        t.start()
        try:
            yield "http://127.0.0.1:" + str(server.server_port) + "/"
        finally:
            server.shutdown()
            t.join()


def inspect_font(data, expected):
    with TTFont(BytesIO(data), checkChecksums=2) as font:
        assert font["head"].unitsPerEm == 1000
        assert set(font.getBestCmap()) == set(map(ord, expected)) | {32}
        assert font["name"].getDebugName(1).startswith("Moji Nibs ")
        assert "GlyphWiki" in font["name"].getDebugName(0)
        assert "Open Font License" in font["name"].getDebugName(13)
        assert len(font["vmtx"].metrics) == len(expected) + 2
        glyphs = font.getGlyphSet()
        for c in expected:
            key = font.getBestCmap()[ord(c)]
            pen = RecordingPen()
            glyphs[key].draw(pen)
            assert len(pen.value) > 2
            assert glyphs[key].width == 1000
            assert sum(op == "moveTo" for op, _ in pen.value) == sum(
                op == "closePath" for op, _ in pen.value
            )
    proof = ImageFont.truetype(BytesIO(data), 80)
    assert proof.getlength(expected) == len(expected) * 80
    for c in expected:
        assert proof.getmask(c).getbbox()


def download(page, selector):
    with page.expect_download() as info:
        page.locator(selector).click()
    return info.value.path().read_bytes()


def inspect_page(page, source, folder, reference, online=False):
    errors = []
    remote = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on(
        "console",
        lambda m: (
            errors.append(m.text)
            if m.type == "error"
            and "favicon" not in m.text
            and "Failed to load resource" not in m.text
            else None
        ),
    )
    page.on(
        "request",
        lambda req: (
            remote.append(req.url)
            if urlsplit(req.url).scheme in ("http", "https")
            and (urlsplit(req.url).netloc != urlsplit(source).netloc or req.method != "GET")
            else None
        ),
    )
    page.set_default_timeout(10000)
    if online:
        page.goto(source)
        page.locator('a[href="/ink-lab/"]').click()
    else:
        page.goto(source)
    page.wait_for_selector("#workspace", state="visible")
    assert "6,355" in page.inner_text("#coverage")
    assert page.locator("#style option").count() == 11

    def click(i):
        page.locator("#" + i).click()

    def packed():
        return page.evaluate("compound(design.shapes)")

    def pick(value):
        page.locator("#style").select_option(value)

    def open_file(path):
        click("openSource")
        page.locator("#sourceFile").set_input_files(path)
        page.wait_for_selector("#popup", state="hidden")

    def goto(c):
        page.locator("#letter").fill(c)
        page.locator("#letter").press("Enter")

    start = packed()
    click("handInfo")
    assert page.locator("#handset figure").count() == 4
    click("closePopup")
    base = page.locator("#before").inner_html()
    gap = page.inner_text("#height")
    page.locator("#spaceSlide").press("End")
    assert page.inner_text("#height") != gap
    click("spaceReset")
    assert page.inner_text("#height") == gap
    page.locator("[data-space='小']").click()
    page.locator("#spaceSlide").press("End")
    assert "はね" in page.inner_text("#height")
    pick("KaiseiOpti-Regular")
    assert page.locator("#before").inner_html() == base
    assert packed() != start
    page.locator("#slots button").last.click()
    a = page.evaluate("design.shapes.map(p=>svgPath(p))")
    click("variant")
    b = page.evaluate("design.shapes.map(p=>svgPath(p))")
    assert sum(i != j for i, j in zip(a, b, strict=True)) == 1
    final = packed()
    click("original")
    assert packed() != final
    click("back")
    assert packed() == final
    click("forward")
    assert packed() != final
    click("back")
    assert packed() == final
    page.locator("[data-mode=diff]").click()
    assert page.locator("#after mask").count() == 1
    page.locator("[data-mode=black]").click()
    click("save")
    single = download(page, "#svgOnly")
    import xml.etree.ElementTree as ET

    assert len(ET.fromstring(single)) == 4
    body = download(page, "#zip")
    click("closePopup")
    file = folder / "read.json"
    with ZipFile(BytesIO(body)) as archive:
        assert archive.testzip() is None
        assert "notices/GlyphWiki.txt" in archive.namelist()
        assert archive.read("svg/木.svg") == single
        file.write_bytes(archive.read("nibs.json"))
        otf = next(p for p in archive.namelist() if p.endswith(".otf"))
        inspect_font(archive.read(otf), "木立小川水面春風森林活字")
    click("resetGlyph")
    assert packed() != final
    open_file(file)
    assert packed() == final
    goto("山")
    page.wait_for_selector("#noTip", state="visible")
    goto("鱗")
    page.wait_for_selector("#slots button", state="visible")
    assert page.evaluate("state.c") == "鱗"
    pick("BIZUDGothic-Regular")
    assert "ゴシック" in page.inner_text("#engine")
    page.locator("#picks button").first.click()
    if reference:
        open_file(reference)
        assert packed() == start
    pick("ZenMaruGothic-Regular")
    assert not page.is_hidden("#smoothing")
    click("smooth")
    assert not page.is_checked("#smooth")
    pick("NotoSerifCJK-Regular")
    for width in (320, 375, 460, 768, 824, 1024, 1240):
        page.set_viewport_size({"width": width, "height": 815})
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), width
    page.locator("[data-choice]").first.click()
    click("begin")
    for i in range(16):
        if i == 2:
            click("previous")
            page.locator("[data-option='0']").click()
        page.locator("[data-option='" + str(i % 3) + "']").click()
    answer = json.loads(download(page, "#saveAnswers"))
    assert sum(t["small"] for t in answer["items"]) == 8
    assert sum(t["left"] for t in answer["items"]) == 8
    assert len(answer["answers"]) == 16
    assert all(t["px"] > 0 for t in answer["answers"])
    click("blindClose")
    click("credits")
    page.wait_for_selector("#notices pre", state="attached")
    assert "GlyphWiki" in page.inner_text("#notices")
    click("closePopup")
    if online:
        # Exercise every on-demand data path, independent of user input.
        assert (
            page.evaluate("async()=>{await book.need(tipsData.letters);return book.entries.size}")
            == 6355
        )
        page.locator('a[href="report/"]').click()
        page.wait_for_selector("[data-example]")
        page.locator("[data-example]").last.click()
        assert page.locator("#compare>div").last.is_visible()
        page.locator('a[href="../"]').click()
        page.wait_for_selector("#workspace")
    assert not errors, errors[:3]
    assert not remote, remote
    print(
        "pass",
        urlsplit(source).scheme,
        "geometry, narrow layouts, CFF, replay, blind deck",
        "with site blocks and report" if online else "offline",
        flush=True,
    )


def run(a):
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
        folder = Path(tmp)
        sample = None
        if a.sample:
            sample = folder / "probe.json"
            prepare(
                argparse.Namespace(
                    root=folder,
                    font=fonts(ROOT)["NotoSerifCJK-Regular"],
                    output=sample,
                    name="持込確認",
                    gothic=False,
                )
            )
        browser = p.chromium.launch(executable_path=a.browser, args=["--disable-gpu"])
        try:
            if a.page:
                inspect_page(browser.new_page(), a.page.resolve().as_uri(), folder, sample)
            if a.site:
                with staged(a.site) as url:
                    inspect_page(browser.new_page(), url, folder, sample, True)
        finally:
            browser.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--browser", default="/usr/bin/google-chrome")
    p.add_argument("--page", type=Path, default=OUT)
    p.add_argument("--site", type=Path)
    p.add_argument("--sample", action="store_true")
    run(p.parse_args())
