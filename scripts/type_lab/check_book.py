"""Verify complete exported fonts, printed proof and editor links without a server."""

import argparse
import csv
import json
import tempfile
from pathlib import Path

from fontTools.ttLib import TTFont
from playwright.sync_api import sync_playwright
from prepare import EVAL_FACES, LAB, digest


def check(root, browser_path):
    data = (
        root / "fonts"
        if (root / "fonts/audit.json").is_file()
        else root / "presets/type-lab"
    )
    split = root if (root / "jis.txt").is_file() else root / "work/type-lab"
    info = json.loads((data / "audit.json").read_text())
    refine = json.loads((data / "refine.json").read_text())
    expected = set(map(ord, (split / "jis.txt").read_text()))
    assert len(expected) == 10050
    with sync_playwright() as engine, tempfile.TemporaryDirectory() as tmp:
        browser = engine.chromium.launch(
            executable_path=browser_path, headless=True, args=["--disable-gpu"]
        )
        context = browser.new_context(
            viewport={"width": 1240, "height": 920},
            locale="ja-JP",
            accept_downloads=True,
        )
        errors = []
        context.on(
            "request",
            lambda r: (
                errors.append(r.url) if r.url.startswith(("http:", "https:")) else None
            ),
        )
        page = context.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.set_default_timeout(7500)
        for sheet in ("specimen", "review", "compare"):
            page.goto((root / (sheet + ".html")).resolve().as_uri())
            page.evaluate("document.fonts.ready")
            if sheet == "specimen":
                assert page.locator(".hero svg").count() == 8
                assert (
                    page.evaluate(
                        "[...document.fonts].filter(f=>f.status==='loaded').length"
                    )
                    == 8
                )
            elif sheet == "compare":
                assert page.locator("#stage img").count() == 48
                assert page.locator("#results").is_hidden()
                assert page.locator("#back").is_disabled()
                assert page.evaluate(
                    """Array.from(document.images).every(i=>i.naturalWidth===i.naturalHeight&&[16,24,64].includes(i.naturalWidth))"""
                )
            else:
                count = page.locator("article").count()
                assert count == len({tuple(it[:3]) for it in info["disagreements"]})
                expected_variants = sum(
                    c in refine["suggestions"].get(s, {})
                    for s, c, _ in {tuple(it[:3]) for it in info["disagreements"]}
                )
                assert page.locator("article details").count() == expected_variants
                # Hidden details have no layout dimensions until opened.
                page.evaluate(
                    "document.querySelectorAll('details').forEach(el=>el.open=true)"
                )
                assert page.evaluate(
                    "Array.from(document.images).every(i=>i.naturalWidth>0 && Math.abs(i.width-i.height)<1.1)"
                )
                page.evaluate(
                    "document.querySelectorAll('details').forEach(el=>el.open=false)"
                )
            for w in [1240, 770, 390, 320]:
                page.set_viewport_size({"width": w, "height": 920})
                assert page.evaluate("document.documentElement.scrollWidth") <= w, (
                    sheet,
                    w,
                )
                if w in (1240, 390):
                    page.screenshot(
                        path=root / f"{sheet}-{w}.png", full_page=sheet == "specimen"
                    )
            page.set_viewport_size({"width": 1240, "height": 920})
            if sheet == "compare":
                answers = ["A", "B", "差なし", "保留"] * 4

                def click(choice):
                    page.locator('[data-choice="' + choice + '"]').click()

                click("B")
                page.locator("#back").click()
                assert (
                    page.locator("[data-choice=B]").get_attribute("aria-pressed")
                    == "true"
                )
                seen = []
                for i, choice in enumerate(answers):
                    assert page.locator("progress").get_attribute("value") == str(i)
                    assert page.locator("#results").is_hidden()
                    assert all(
                        w not in page.locator("body").inner_text()
                        for w in (
                            "採寸と規則",
                            "学習を加えた初案",
                            "BIZ UD",
                            "Noto CJK",
                        )
                    )
                    text = page.locator("#stage figure .n64").evaluate_all(
                        """xs=>xs.map(x=>[...x.children].map(i=>i.alt).join(''))"""
                    )
                    assert text[0] == text[1] and len(text[0]) == 8
                    seen.append(text[0])
                    click(choice)
                assert page.locator("#results").is_visible()
                assert page.locator("#list tr").count() == len(answers)
                assert page.locator("dd").all_inner_texts()[2:] == ["4 組", "4 組"]
                assert (
                    sum(int(t.split()[0]) for t in page.locator("dd").all_inner_texts())
                    == 16
                )
                with page.expect_download() as result:
                    page.click("#csv")
                csvfile = Path(tmp) / "answers.csv"
                result.value.save_as(csvfile)
                rows = list(
                    csv.reader(csvfile.read_text(encoding="utf-8-sig").splitlines())
                )[1:]
                assert [r[5] for r in rows] == answers and [r[2] for r in rows] == seen
                for r in rows:
                    assert r[6] == {"A": r[3], "B": r[4]}.get(r[5], r[5])
                for face in EVAL_FACES:
                    assert {r[3] for r in rows if r[-1] == face} == {
                        "採寸と規則",
                        "学習を加えた初案",
                    }
                    assert {r[7] for r in rows if r[-1] == face} == {
                        "見出し",
                        "未学習字",
                    }
                page.locator("summary").first.click()
                for w in (1240, 770, 390, 320):
                    page.set_viewport_size({"width": w, "height": 920})
                    assert page.evaluate("document.documentElement.scrollWidth") <= w
                page.set_viewport_size({"width": 1240, "height": 920})
                continue
            with page.expect_popup() as popup:
                if sheet == "specimen":
                    page.locator(".hero .glyph").nth(2).click()
                else:
                    page.locator("article select").first.select_option(label="要修正")
                    page.locator("#filter").select_option(label="要修正")
                    assert page.locator("article:visible").count() == 1
                    with page.expect_download() as result:
                        page.click("#csv")
                    csvfile = Path(tmp) / "test.csv"
                    result.value.save_as(csvfile)
                    rows = list(
                        csv.reader(csvfile.read_text(encoding="utf-8-sig").splitlines())
                    )
                    assert len(rows) == count + 1 and rows[1][-1] == "要修正"
                    page.locator("article:visible a").first.click()
            tab = popup.value
            tab.wait_for_selector("#lines svg")
            if sheet == "specimen":
                assert tab.locator("#second").input_value() == "⿱日月"
            else:
                assert tab.locator("#codepoint").text_content() == rows[1][2]
                assert (
                    tab.locator("#weight").input_value()
                    == info["fonts"]["Mincho" if rows[1][0] == "明朝" else "Gothic"][
                        "face"
                    ]
                )
            tab.close()
            if sheet == "review" and expected_variants:
                page.locator("#filter").select_option("")
                card = page.locator("article:has(details)").first
                style = card.get_attribute("data-style")
                c = card.get_attribute("data-keys").split()[0]
                point = refine["suggestions"][style][c]
                opts = refine["options"][point["index"]]
                card.locator("summary").click()
                with page.expect_popup() as target:
                    card.locator("details a").click()
                variant = target.value
                variant.wait_for_selector("#lines svg")
                assert variant.locator("#codepoint").inner_text() == f"U+{ord(c):04X}"
                for key, value in opts.items():
                    if key == "seed":
                        assert variant.locator("#number").inner_text() == (
                            f"別案 {value}" if value else "初案"
                        )
                    else:
                        assert variant.locator("#" + key).input_value() == str(
                            round(value * 100)
                        )
                variant.close()
        for style, values in info["fonts"].items():
            path = root / "fonts" / f"MojiDraft-{style}.ttf"
            assert digest(path) == values["sha256"]
            with TTFont(path, lazy=True) as font:
                cmap = font.getBestCmap()
                assert set(cmap) == expected
                assert len(set(cmap.values())) == len(expected)
                glyf = font["glyf"]
                assert len({glyf.glyphs[g].data for g in cmap.values()}) == len(cmap)
                assert all(glyf[g].numberOfContours > 0 for g in cmap.values())
                assert all(
                    font["hmtx"][g][0] == font["head"].unitsPerEm for g in cmap.values()
                )
            page.goto((root / "index.html").resolve().as_uri())
            page.wait_for_selector("#lines svg")
            page.set_input_files("#font", path)
            ok = page.locator("#font").evaluate("""async el=>{
                const file=await el.files[0].arrayBuffer();
                const face=new FontFace('test',file);await face.load(); document.fonts.add(face);
                return face.status==="loaded" && document.fonts.check("20px test","春夏秋冬");
            }""")
            assert ok, style
        assert not errors, errors
        print(
            "Full TTFs, all proof sheets, blinded comparison, CSVs, glyph links, narrow screens and offline mode passed."
        )
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser")
    parser.add_argument("--root", type=Path, default=LAB)
    opts = parser.parse_args()
    check(opts.root, opts.browser)
