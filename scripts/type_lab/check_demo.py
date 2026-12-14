"""Smoke-test the real offline WASM UI and its exported documents in Chromium."""

import argparse
import json
import subprocess
import tempfile
from pathlib import Path
from xml.etree import ElementTree

from fontTools.ttLib import TTFont
from playwright.sync_api import expect, sync_playwright
from prepare import EXE, LAB, ROOT


def check_edit(folder, dictionary, file, other, face):
    """A user correction belongs to one code point. General preferences can be reused separately."""

    def run(name, *args, fail=False):
        out = folder / name
        p = subprocess.run(
            [EXE, "draw", "--dict", dictionary, "--out", out, *args],
            cwd=ROOT,
            check=False,
            capture_output=True,
            text=True,
        )
        if fail:
            assert p.returncode != 0 and not (out / "proof.ttf").exists(), args
        else:
            assert p.returncode == 0, p.stderr
        return out

    def glyph(directory, c):
        return json.loads((directory / f"u{ord(c):04X}.json").read_text())["paths"]

    options = ["--text", "永海", "--face", face]
    original = run("initial", *options)
    edited = run("correction", *options, "--edit", file)
    assert glyph(original, "永") != glyph(edited, "永")
    assert glyph(edited, "永") == json.loads(file.read_text())["proof"]["paths"]
    assert glyph(edited, "海") == glyph(original, "海")
    combined = run("pair", *options, "--edit", file, "--edit", other)
    assert glyph(combined, "海") == json.loads(other.read_text())["proof"]["paths"]
    assert glyph(combined, "永") == glyph(edited, "永")
    reusable = run("settings", "--text", "永海", "--settings", other)
    assert glyph(reusable, "海") == glyph(combined, "海")
    assert glyph(reusable, "永") != glyph(original, "永")
    fast = run("fast", *options, "--edit", file, "--font-only")
    assert (fast / "proof.ttf").read_bytes() == (edited / "proof.ttf").read_bytes()
    run("duplicate", *options, "--edit", file, "--edit", file, fail=True)
    run("missing", "--text", "海", "--face", face, "--edit", file, fail=True)
    run(
        "wrong",
        "--text",
        "永",
        "--face",
        "NotoSerifCJK-Bold",
        "--edit",
        file,
        fail=True,
    )
    for key, field in [
        ("proof", "flat_kage"),
        ("versions", "optics"),
        ("request", "kind"),
    ]:
        saved = json.loads(file.read_text())
        saved[key][field] = "stale"
        bad = folder / "outdated.json"
        bad.write_text(json.dumps(saved))
        run("bad-" + field, *options, "--edit", bad, fail=True)


def check(args):
    with sync_playwright() as engine, tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        browser = engine.chromium.launch(
            executable_path=args.browser, headless=True, args=["--disable-gpu"]
        )
        page = browser.new_page(
            viewport={"width": 1360, "height": 900},
            locale="ja-JP",
            accept_downloads=True,
        )
        problems = []
        page.on("pageerror", lambda e: problems.append(str(e)))
        page.on(
            "request",
            lambda r: (
                problems.append(r.url)
                if r.url.startswith(("https:", "http:"))
                else None
            ),
        )
        page.set_default_timeout(7000)
        page.goto(args.file.resolve().as_uri())
        page.wait_for_selector("#lines svg")

        def drawn():
            page.wait_for_selector('#paper[aria-busy="false"]')
            assert not page.locator("#error").is_visible(), page.locator(
                "#error"
            ).text_content()

        def change(id, value):
            page.locator("#" + id).evaluate(
                """(el,value)=>{
                el.value=value;el.dispatchEvent(new Event("input",{bubbles:true}))
            }""",
                str(value),
            )
            drawn()

        def download(key):
            page.click("#export")
            with page.expect_download() as result:
                page.click(f'[data-download="{key}"]')
            target = folder / result.value.suggested_filename
            result.value.save_as(target)
            page.wait_for_selector("#save", state="hidden")
            return target

        def shot(label):
            if args.screens:
                args.screens.mkdir(exist_ok=True, parents=True)
                page.screenshot(path=args.screens / (label + ".png"), full_page=True)

        def paths():
            return page.locator(
                "#draft path[data-index]:not([fill='none'])"
            ).evaluate_all("xs=>xs.map(x=>x.getAttribute('d'))")

        drawn()
        assert page.locator("#codepoint").text_content() == "U+E000"
        shot("desktop")
        initial = paths()
        assert len(initial) == 11
        for direction in ("horiz", "vert"):
            page.click("#" + direction)
            page.click("#fit-line")
            page.wait_for_selector("#apply-fit")
            assert page.locator("#fit-pair figure").count() == 2
            assert page.locator("#fit-pair path").count() == 6
            if direction == "vert":
                shot("fit")
                page.click("#fit-details summary")
                assert page.locator("#fit-overlay path").count() == 4
                shot("fit-detail")
                page.click("#fit-details summary")
            page.click("#apply-fit")
            drawn()
            expect(page.locator("#clear-fit")).to_be_visible()
            assert paths() != initial
            if direction == "horiz":
                fitted = paths()
                spec = download("json")
                saved = json.loads(spec.read_text())
                assert saved["request"]["controls"]["fitting"]["vertical"] is False
                page.click("#clear-fit")
                drawn()
                assert paths() == initial
                expect(page.locator("#clear-fit")).to_be_hidden()
                page.set_input_files("#file", spec)
                expect(page.locator("#clear-fit")).to_be_visible()
                assert paths() == fitted
            page.click("#clear-fit")
            drawn()
            assert paths() == initial
        page.click("#horiz")
        page.fill("#line", "□東京")
        expect(page.locator("#fit-line")).to_be_disabled()
        page.fill("#line", "明朝活字□東京印刷")
        expect(page.locator("#fit-line")).to_be_enabled()
        page.click('[data-example="永"]')
        page.fill("#first", "晴")
        drawn()
        prior = paths()
        page.click("#size-proof")
        page.wait_for_selector("#accept-size")
        assert page.locator("#sizes canvas").count() == 4
        shot("screen")
        page.select_option("#phase", index=1)
        page.uncheck("#spots")
        page.click("#accept-size")
        drawn()
        assert paths() != prior
        page.click("#size-proof")
        page.click("#undo-size")
        drawn()
        assert paths() == prior
        page.click('[data-example="⿰木永"]')
        drawn()
        assert paths() == initial
        page.click('[data-view="compare"]')
        page.check("#bones")
        assert page.locator("#prior").is_visible()
        page.click("#negative")
        page.click('[data-mincho="false"]')
        drawn()
        assert initial != paths()
        page.select_option("#weight", "NotoSansCJK-Bold")
        drawn()
        change("balance", 18)
        page.click("#alternate")
        drawn()
        assert "1" in page.locator("#number").text_content()
        page.click('[data-view="draft"]')
        page.click("#negative")
        page.uncheck("#bones")
        page.click("#detail")
        assert page.locator("#measurements tr").count() == 9
        page.locator("#pressure-list button").nth(3).click()
        assert page.locator("#pressure").is_visible()
        before = paths()
        change("middle", 75)
        assert before != paths()
        change("thickness", 118)
        page.fill("#offset-x", "2.5")
        page.press("#offset-x", "Enter")
        drawn()
        page.click("#vert")
        page.wait_for_selector("#lines.vert")
        shot("edits")
        page.click("#horiz")
        page.wait_for_selector("#lines:not(.vert) svg")
        final = paths()
        design = download("json")
        obj = json.loads(design.read_text())
        assert obj["request"]["controls"]["pressure"][3][1] == 0.75
        assert obj["request"]["controls"]["offsets"][3] == [2.5, 0]
        assert final == obj["proof"]["paths"]
        vector = ElementTree.parse(download("svg"))
        assert [
            el.attrib["d"] for el in vector.findall("{http://www.w3.org/2000/svg}path")
        ] == final
        for which in ["ttf", "line"]:
            with TTFont(download(which)) as font:
                mapping = font.getBestCmap()
                assert 0xE000 in mapping
                assert font["glyf"][mapping[0xE000]].numberOfContours > 0
                assert len(mapping) == (1 if which == "ttf" else 9)
        for which in ["kage", "flat"]:
            value = download(which).read_text().strip()
            assert value == obj["proof"]["kage" if which == "kage" else "flat_kage"]
        page.click('[data-example="書"]')
        drawn()
        assert page.locator("#codepoint").text_content() == "U+66F8"
        page.set_input_files("#file", design)
        expect(page.locator("#codepoint")).to_have_text("U+E000")
        assert paths() == final, "JSON edit round trip changed the outline"
        page.click("#reset-all")
        drawn()
        page.click("#edit-source")
        page.fill("#kage", "1:0:0:18:80:182:80$invalid")
        page.click("#apply")
        page.wait_for_selector("#editor .feedback:not(:empty)")
        assert page.locator("#editor").is_visible()
        page.fill("#kage", "1:0:0:18:80:182:80")
        page.click("#apply")
        page.wait_for_selector("#editor", state="hidden")
        assert len(paths()) == 1
        page.click('[data-example="⿱雨田"]')
        drawn()
        assert len(paths()) > 10
        page.click('[data-example="⿰氵⿱日月"]')
        drawn()
        assert page.locator("#second").input_value() == "⿱日月"
        page.fill("#first", "⿱⿰木火⿰月日")
        drawn()
        assert page.locator("#first").input_value() == "⿰木火"
        assert page.locator("#second").input_value() == "⿰月日"
        assert download("kage").read_text().count("99:0:0:") == 4
        page.fill("#first", "⿰木永")
        drawn()
        assert len(paths()) == 11
        page.click('[data-example="永"]')
        drawn()
        assert page.locator("#codepoint").text_content() == "U+6C38"
        # Drag the middle of the dot in screen coordinates and nudge it
        # with the keyboard; only the selected path should move.
        old = paths()
        x, y = page.locator('#draft path[data-index="0"][fill="none"]').evaluate(
            """s=>{const p=s.getPointAtLength(s.getTotalLength()/2).matrixTransform(s.getScreenCTM());return [p.x,p.y]}"""
        )
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x + 12, y + 5, steps=6)
        page.mouse.up()
        drawn()
        assert page.locator("#stroke").input_value() == "0"
        assert old[0] != paths()[0] and old[1:] == paths()[1:]
        offset = float(page.locator("#offset-x").input_value())
        assert 0 < offset < 16
        page.press("#draft", "ArrowLeft")
        drawn()
        assert float(page.locator("#offset-x").input_value()) == offset - 1
        page.click("#center-stroke")
        drawn()
        assert old == paths()
        change("thickness", 80)
        if args.dict:
            corrected = download("json")
            selected = page.locator("#weight").input_value()
        page.click("#teach")
        page.wait_for_selector("#preference")
        page.fill("#first", "海")
        drawn()
        taught = paths()
        example = download("json")
        saved = json.loads(example.read_text())
        assert not saved["request"]["controls"]["offsets"]
        assert len(saved["request"]["controls"]["examples"]) == 1
        if args.dict:
            check_edit(folder, args.dict.resolve(), corrected, example, selected)
        page.click("#forget")
        drawn()
        assert paths() != taught
        assert page.locator("#preference").is_hidden()
        page.set_input_files("#file", example)
        page.wait_for_selector("#preference")
        assert taught == paths()
        saved["versions"]["optics"] = "previous"
        example.write_text(json.dumps(saved))
        page.set_input_files("#file", example)
        page.wait_for_selector("#error")
        assert page.locator("#preference").is_hidden()
        assert "似た画への反映を外しました" in page.locator("#error").text_content()
        page.click('[data-example="永"]')
        drawn()
        if args.font:
            page.click('[data-modal="upload"]')
            page.select_option("#class", "true")
            page.set_input_files("#font", args.font)
            page.click("#measure")
            page.wait_for_selector("#upload", state="hidden")
            drawn()
            assert (
                args.font.name in page.locator("#family option:checked").text_content()
            )
            assert len(paths()) == 7
            # Actual kana outside of the designed character are proof-only.
            single = paths()
            page.fill("#line", "紙の上に□を刷る")
            page.check("#show-ink")
            page.wait_for_selector("#ink-row:not([hidden])")
            assert page.locator("#ink-strip>div").count() == 8
            assert page.locator("#ink-strip .current span").inner_text() == "永"
            assert paths() == single
            assert "手元の書体" in page.locator("#line-note").inner_text()
            gaps = page.locator("#ink-strip .pair-gap")
            assert gaps.count() == 7
            horizontal = gaps.all_inner_texts()
            assert all(0 <= float(n.rstrip("+")) <= 100 for n in horizontal)
            shot("context")
            page.click("#vert")
            page.wait_for_selector("#lines.vert")
            assert gaps.count() == 7 and gaps.all_inner_texts() != horizontal
            assert "上下" in page.locator("#ink-label").text_content()
            page.click("#horiz")
            page.wait_for_selector("#lines:not(.vert) svg")
            assert gaps.all_inner_texts() == horizontal
            assert page.evaluate("""()=>{
                const square = [{d:"M10 8H180V192H10Z"}];
                const [edge]=edgeProfiles(square);
                return seam(edge,edge)===30;
            }""")
            page.click("#export")
            assert page.locator('[data-download="line"]').is_disabled()
            page.click("#save .close")
            page.uncheck("#actual")
            page.wait_for_selector("#lines svg", state="hidden")
            page.fill("#line", "明朝活字□東京印刷")
            page.wait_for_selector("#lines svg")
            assert paths() == single
        page.click('[data-mincho="true"]')
        page.click('[data-example="⿰木永"]')
        drawn()
        for width in [920, 390, 320]:
            page.set_viewport_size({"width": width, "height": 805})
            page.evaluate("window.scrollTo(0,0)")
            assert page.evaluate("document.documentElement.scrollWidth") <= width
            if width == 390:
                shot("mobile")
                page.locator("#stroke").scroll_into_view_if_needed()
                page.wait_for_selector("#preview-link")
                page.click("#preview-link")
                page.wait_for_selector("#preview-link", state="hidden")
        assert not problems, problems
        print(
            "WASM, controls, 6 exports, errors, reimport, responsive layout and offline check passed."
        )
        browser.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--file", type=Path, default=LAB / "index.html")
    p.add_argument("--browser", help="Path to an installed Chromium or Google Chrome")
    p.add_argument("--font", type=Path)
    p.add_argument(
        "--dict", type=Path, help="Exercise the native CLI with the editor's dictionary"
    )
    p.add_argument("--screens", type=Path)
    check(p.parse_args())
