"""Exercise the single-file Kana tool with the network disconnected."""

from argparse import ArgumentParser
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree
from zipfile import ZipFile

from fontTools.ttLib import TTFont
from PIL import Image

from kana_data import files
from panel_context import write
from sources import ROOT, hash_of
from syllables import FOLDER
from syllable_proof import example
from verify_field import browser
from verify_syllables import connect


def record(q):
    return q.evaluate("JSON.stringify(jobRecord())")


def check(q, root, tmp):
    issues = []
    q.on("console", lambda m: issues.append(m.text) if m.type == "error" else None)

    def click(name):
        q.locator("#" + name).click()

    def sel(css):
        q.locator(css).first.click()

    def drawing():
        return q.locator("#ink").get_attribute("d")

    def save(name):
        with q.expect_download(timeout=30000) as download:
            click(name)
        target = tmp / download.value.suggested_filename
        download.value.save_as(target)
        return target

    def stage(mode):
        sel("[data-mode=" + mode + "]")

    def see(id):
        return q.locator("#" + id).inner_text()

    def has(id):
        return q.locator("#" + id).is_visible()

    def press(id, key):
        q.locator("#" + id).press(key)

    def switch(name, c):
        item = q.locator("#" + name)
        item.fill(c)
        item.press("Enter")

    def slide(id, x):
        q.locator("#" + id).evaluate(
            """(el,v)=>{
            el.value=v;
            for(const a of ['input','change'])el.dispatchEvent(new Event(a,{bubbles:true}));
        }""",
            x,
        )

    def step(n):
        print(n, see("notice"), flush=True)

    original = drawing()
    assert original and q.locator("[data-form]").count() == 3
    sel("[data-form='0']")
    assert original != drawing()
    click("undo")
    assert original == drawing()
    click("redo")
    assert original != drawing()
    click("undo")
    stage("tip")
    assert q.locator("#accentLayer [data-tip]").count() >= 2
    sel("[data-source]")
    assert original != drawing()
    changed = drawing()
    click("undo")
    assert original == drawing()
    click("redo")
    assert changed == drawing()
    step("pen")
    stage("edit")
    x = drawing()
    q.get_by_role("button", name="→", exact=True).click()
    assert "固定" in see("stateBadge") and x != drawing(), see("notice")
    held = drawing()
    slide("weight", 26)
    assert drawing() == held
    click("lock")
    assert drawing() != held
    step("lock")
    switch("focus", "ぬ")
    assert "306C" in see("unicode")
    ordinary = drawing()
    sel("[data-scope=one]")
    slide("white", 50)
    assert drawing() != ordinary and q.evaluate("!!shown().room")
    local = drawing()
    click("next")
    click("prev")
    assert local == drawing()
    sel("[data-scope=all]")
    click("resetPlan")
    switch("focus", "さ")
    sel("[data-profile='0']")
    assert drawing() != original
    q.select_option("#set", "kanji")
    assert q.evaluate("!reference.hand.pens.bank.length")
    q.select_option("#set", "four")
    assert q.locator("#masks button").count() == 4
    sel("[data-profile='2']")
    q.select_option("#set", "both")
    click("editHand")
    field = q.locator("#sketch")
    q.select_option("#paper", "一")
    click("clearInk")
    box = field.bounding_box()
    q.mouse.move(box["x"] + box["width"] * 0.11, box["y"] + box["height"] * 0.55)
    q.mouse.down()
    q.mouse.move(box["x"] + box["width"] * 0.88, box["y"] + box["height"] * 0.49, steps=21)
    q.mouse.up()
    click("addInk")
    click("useHand")
    assert not has("handModal"), see("handMessage")
    assert not q.evaluate("reference.samples['一'].every((x,j)=>studio.preset(2)['一'][j]===x)")
    step("sketch")
    click("editHand")
    q.select_option("#fontGroup", "four")
    q.set_input_files("#fontFile", str(files(root)["BIZUDGothic-Regular"].resolve()))
    q.get_by_text("字を追加しました。", exact=False).last.wait_for(timeout=5000)
    click("useHand")
    step("local font")
    assert not has("handModal")
    for i in [1, 0]:
        doc = example(i)
        q.set_input_files(
            "#mixedFile",
            dict(name="curves.json", mimeType="application/json", buffer=json.dumps(doc).encode()),
        )
        q.locator("#nHan").get_by_text("3字").wait_for()
        step("add kanji")
    q.locator("#line").fill("「朝のカフェ」きょうは、か゚。")
    sel("[data-dir=col]")
    assert not see("unmet"), see("unmet")
    png = save("savePrint")
    Image.open(png).verify()
    svg = save("svgOut")
    assert ElementTree.parse(svg).getroot().find("{http://www.w3.org/2000/svg}path").attrib["d"]
    path = save("saveWork")
    backup = path.read_text().strip()
    assert record(q) == backup
    before = drawing()
    sel("[data-profile='1']")
    assert before != drawing()
    q.set_input_files("#jsonFile", str(path))
    q.get_by_text("編集データを復元しました。", exact=True).wait_for()
    assert before == drawing(), "contours"
    if record(q) != backup:
        prev = json.loads(backup)
        raise AssertionError([k for k, v in json.loads(record(q)).items() if v != prev[k]])
    step("roundtrip")
    bad = json.loads(backup)
    bad["config"]["locks"]["さ"] = {"c": "さ", "k": 0, "r": [999999]}
    q.set_input_files(
        "#jsonFile",
        dict(name="reject.json", mimeType="application/json", buffer=json.dumps(bad).encode()),
    )
    q.get_by_text("編集記録の版・数値・文字を確認してください。", exact=True).wait_for()
    assert before == drawing(), "contours"
    if record(q) != backup:
        prev = json.loads(backup)
        raise AssertionError([k for k, v in json.loads(record(q)).items() if v != prev[k]])
    click("export")
    try:
        path = save("zipAll")
        otf = save("otfOnly")
    except Exception:
        print(see("exportInfo"), flush=True)
        raise
    with ZipFile(path) as archive:
        assert archive.testzip() is None
        assert archive.read("kana.json").decode().strip() == backup
        assert archive.read(otf.name) == otf.read_bytes()
        assert "Training-OFL.txt" in archive.namelist() and "kanji/IDS.txt" in archive.namelist()
        tsv = archive.read("check.tsv").decode().splitlines()
        assert all(len(t.split("\t")) == 9 for t in tsv)
        for name in archive.namelist():
            if name.endswith(".svg"):
                ElementTree.fromstring(archive.read(name))
        with TTFont(BytesIO(otf.read_bytes())) as f:
            assert all(ord(c) in f.getBestCmap() for c in "朝機土ぎさゑㇷ")
            count = len(f.getGlyphOrder())
            assert len(tsv) == count - 1
        review = sum("REVIEW" in t for t in tsv)
    click("dismiss")
    step("zip")
    assert not issues, issues
    return dict(otf=hash_of(otf), glyphs=count, review=review)


def control(q, errors):
    stats = []
    for w in (1400, 1024, 860, 768, 540, 390, 375, 320):
        q.set_viewport_size(dict(width=w, height=858))
        for mode in ("form", "tip", "edit"):
            q.locator("[data-mode=" + mode + "]").click()
            overflow = q.evaluate("document.documentElement.scrollWidth-innerWidth")
            if overflow:
                print("overflow", w, mode, overflow, flush=True)
            stats.append(overflow)
        assert not errors, errors
    return stats


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--page", type=Path, default=ROOT / FOLDER / "syllables.html")
    p.add_argument("--chrome", default="/usr/bin/google-chrome")
    a = p.parse_args()
    with TemporaryDirectory() as place, browser(a.chrome) as b:
        tmp = Path(place)
        path = tmp / "kana.html"
        path.write_bytes(a.page.read_bytes())
        context = b.new_context(
            offline=True, accept_downloads=True, viewport=dict(width=1240, height=980)
        )
        q = context.new_page()
        q.set_default_timeout(5500)
        errors = connect(q, path)
        try:
            report = check(q, a.root, tmp)
        except Exception:
            print(errors, q.locator("#notice").inner_text(), flush=True)
            q.screenshot(path=a.root / FOLDER / "failed.png")
            raise
        assert not errors, errors
        q = context.new_page()
        errors = connect(q, path)
        report["overflow"] = control(q, errors)
        print(report, flush=True)
        assert max(report["overflow"]) <= 0
        write(a.root / FOLDER / "ui.json", dict(page=hash_of(path), **report))
