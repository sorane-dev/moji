"""Integration tests for local output, including native browser downloads."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import sys

from fontTools.ttLib import TTFont
from fontTools.ttLib.sfnt import calcChecksum
import numpy as np
from playwright.sync_api import sync_playwright

from outline_data import get_points
from print_data import Face
from sources import HERE, ROOT


def download(page, key, path):
    with page.expect_download() as event:
        page.locator("#" + key).click()
    event.value.save_as(path)
    assert path.stat().st_size


def check_ttf(file, expected, record=None):
    assert calcChecksum(file.read_bytes()) == 0xB1B0AFBA
    with TTFont(file, checkChecksums=2) as f:
        cm = f.getBestCmap()
        assert len(cm) == expected + 1 and 32 in cm and "fvar" not in f
        for tag in f.keys():
            if tag != "GlyphOrder":
                f[tag]
        if record:
            coords, on, ends = get_points(f.getGlyphSet(), cm[record["cp"]], 1000)
            target = np.asarray(record["xy"]).reshape(-1, 2)
            assert np.max(np.abs(coords - target)) <= 0.501
            assert np.array_equal(np.asarray(record["flags"]), on + 2 * ends)
        face = Face(file)
        assert all(face.draw(chr(cp)) is not None for cp in cm if cp != 32)
    print("verified", file.name, "glyphs", expected, flush=True)


def outline(page, root, tmp):
    page.locator("#controlbox path[d]").wait_for(state="attached")
    page.locator("#query").fill("ぬ")
    page.wait_for_function("document.querySelector('#selection').textContent.includes('ぬ')")
    page.locator("#overlay").click()
    page.get_by_role("button", name="825", exact=True).click()
    board = page.locator("#board")
    board.scroll_into_view_if_needed()
    raw = tmp / "before.json"
    download(page, "json", raw)
    initial = json.loads(raw.read_text())
    assert initial["cp"] == ord("ぬ") and initial["weight"] == 825

    def move():
        board.scroll_into_view_if_needed()
        r = board.bounding_box()
        x, y = initial["xy"][:2]
        u = r["x"] + r["width"] * (50 + x) / 1100.0
        v = r["y"] + r["height"] * (930 - y) / 1100.0
        page.mouse.move(u, v)
        page.mouse.down()
        page.mouse.move(u + 12, v + 6, steps=3)
        page.mouse.up()
        assert page.locator("#result").text_content() == "手修正あり"

    move()
    page.locator("#undo").click()
    assert page.locator("#result").text_content() == "生成候補"
    move()
    page.get_by_role("button", name="700", exact=True).click()
    assert page.locator("#result").text_content() == "生成候補"
    page.get_by_role("button", name="825", exact=True).click()
    assert page.locator("#result").text_content() == "手修正あり"
    download(page, "json", tmp / "edited.json")
    record = json.loads((tmp / "edited.json").read_text())
    assert record["modified"] and record["xy"] != initial["xy"]
    assert sum(x != y for x, y in zip(initial["xy"], record["xy"], strict=True)) == 2
    download(page, "svg", tmp / "edited.svg")
    assert "<path" in (tmp / "edited.svg").read_text()
    for button, k in [("ttf", 1), ("allttf", 673)]:
        file = tmp / (button + ".ttf")
        download(page, button, file)
        check_ttf(file, k, record)
    subprocess.run(
        [
            sys.executable,
            str(HERE / "draft.py"),
            "--root",
            str(root),
            "edit",
            str(tmp / "edited.json"),
            "--out",
            str(tmp / "restored"),
        ],
        check=True,
    )
    check_ttf(tmp / "restored/InkLabRevised.ttf", 1, record)
    # Test OpenType Sanitizer in Chromium and a glyph outside the BMP.
    for j, n in enumerate([673, 673, 555, 58, 274]):
        page.locator("#family").select_option(str(j))
        page.locator("#interactive").wait_for(state="visible")
        page.wait_for_function(
            "j=>document.querySelector('#font').href.includes((j+1)+'-VF.ttf')", arg=j
        )
        download(page, "json", tmp / "current.json")
        r = json.loads((tmp / "current.json").read_text())
        file = tmp / f"set-{j}.ttf"
        download(page, "allttf", file)
        check_ttf(file, n, r)
        import base64

        encoded = base64.b64encode(file.read_bytes()).decode()
        ok = page.evaluate(
            """async base64=>{
           const f=new FontFace('Check',Uint8Array.from(atob(base64),c=>c.charCodeAt(0)).buffer);
           await f.load();return f.status;
        }""",
            encoded,
        )
        assert ok == "loaded"
        assert (root / page.locator("#font").get_attribute("href")).is_file()


def archive(page, name):
    page.locator("#more").click()
    assert page.locator("#grid .row").count() >= 8
    page.locator("#order").select_option("hard")
    page.locator("#next").click()
    page.locator('.cell[data-key="real"]').first.click()
    assert page.locator("#source-ids").text_content()
    if name != "archive":
        page.locator('.cell[data-key="support"]').nth(11).click()
        assert "手本" in page.locator("#context").text_content()
    page.locator("#query").fill("missing")
    assert page.locator("#next").is_disabled()
    page.locator("#query").fill("")


def run(a):
    errors = []
    with TemporaryDirectory() as folder, sync_playwright() as app:
        browser = app.chromium.launch(
            executable_path=a.browser, headless=True, args=["--disable-gpu"]
        )
        for name in a.pages:
            for w in [1280, 390]:
                page = browser.new_page(viewport={"width": w, "height": 900})
                page.set_default_timeout(8000)
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto((a.root / (name + ".html")).resolve().as_uri())
                if name == "outline":
                    page.locator("#interactive").wait_for(state="visible")
                if name == "outline" and w == 1280:
                    outline(page, a.root, Path(folder))
                if name in ("archive", "rare", "few"):
                    archive(page, name)
                if name == "bench":
                    page.locator("#next").click()
                    page.locator("#diff").click()
                    page.locator("#query").fill("missing")
                    assert page.locator("#next").is_disabled()
                page.wait_for_timeout(110)
                assert not errors, errors
                size = page.evaluate("document.documentElement.scrollWidth")
                assert size <= w + 1, (name, w, size)
                if a.capture:
                    a.capture.mkdir(exist_ok=True, parents=True)
                    page.screenshot(path=a.capture / (name + str(w) + ".png"))
                print(name, w, "ok", flush=True)
                page.close()
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--browser", default="/usr/bin/google-chrome")
    parser.add_argument("--capture", type=Path)
    parser.add_argument("pages", nargs="*", default=["outline", "bench", "archive", "rare", "few"])
    run(parser.parse_args())
