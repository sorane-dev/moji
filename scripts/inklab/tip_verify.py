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
from shutil import which
import tempfile
from threading import Thread
from urllib.parse import urlsplit
from zipfile import ZipFile
import json

from fontTools.ttLib import TTFont
from fontTools.pens.recordingPen import RecordingPen
from PIL import ImageFont
from playwright.sync_api import expect, sync_playwright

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


def inspect_font(data, expected, custom=False):
    with TTFont(BytesIO(data), checkChecksums=2) as font:
        assert font["head"].unitsPerEm == 1000
        assert set(font.getBestCmap()) == set(map(ord, expected)) | {32}
        assert font["name"].getDebugName(1).startswith("Moji Nibs ")
        assert "GlyphWiki" in font["name"].getDebugName(0)
        if custom:
            assert "Local proof" in font["name"].getDebugName(13)
            assert not font["name"].getDebugName(14)
        else:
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


def inspect_specimen(page, folder):
    page.locator("#openSource").click()
    font = page.locator("#faceInput")
    available = fonts(ROOT)
    font.set_input_files({"name": "bad.otf", "mimeType": "font/otf", "buffer": b"xyz"})
    expect(page.locator("#faceStatus")).to_contain_text("読めません")
    font.set_input_files(available["NotoSerifCJK-Regular"])
    adopt = page.locator("#faceAdopt")
    expect(adopt).to_be_enabled()
    expect(page.locator("#faceRows button")).to_have_count(28)
    assert page.locator("#faceIndex option").count() == 5
    page.locator("#faceIndex").select_option("2")
    expect(page.locator("#faceRows button")).to_have_count(29)
    page.locator("#faceIndex").select_option("0")
    expect(page.locator("#faceRows button")).to_have_count(28)
    page.set_viewport_size({"width": 320, "height": 720})
    assert page.evaluate(
        "document.querySelector('#popup').scrollWidth<=document.querySelector('#popup').clientWidth"
    )
    page.set_viewport_size({"width": 1240, "height": 815})
    right = page.locator(".sampleSet").nth(2).locator("button")
    assert right.count() == 2
    right.nth(0).click()
    right.nth(1).click()
    expect(adopt).to_be_disabled()
    right.nth(0).click()
    expect(adopt).to_be_enabled()
    expect(page.locator("#faceCount")).to_contain_text("27")
    page.locator("#faceName").fill("試作")
    hand = download(page, "#faceDownload")
    fields = {"name", "sans", "rows", "joins", "sheet"}
    if page.evaluate("!!tipsData.edge"):
        fields.add("turns")
    if page.evaluate("!!tipsData.pressure"):
        fields.add("mass")
        values = json.loads(hand)["sample"]["mass"]
        assert len(values) == 5 and all(0 < x <= (30 if j < 2 else 1) for j, x in enumerate(values))
    if page.evaluate("!!tipsData.craft"):
        fields.add("craft")
        sheet = json.loads(hand)["sample"]["craft"]
        assert page.evaluate("x=>!!verifyCraft(x)", sheet)
        page.locator("#faceCraft").uncheck()
        opted_out = json.loads(download(page, "#faceDownload"))["sample"]
        assert set(opted_out) == fields - {"craft"}
        page.locator("#faceCraft").check()
    assert set(json.loads(hand)["sample"]) == fields
    assert b"NotoSerifCJK" not in hand
    adopt.click()
    page.wait_for_selector("#popup", state="hidden")
    assert page.inner_text("#draftTitle") == "試作"
    assert page.evaluate("hand().counts") == [17, 6, 1, 3]
    custom = page.evaluate("compound(design.shapes)")
    page.locator("#style").select_option("BIZUDMincho-Regular")
    assert page.evaluate("compound(design.shapes)") != custom
    ref = folder / "hand.json"
    ref.write_bytes(hand)
    page.locator("#openSource").click()
    page.locator("#sourceFile").set_input_files(ref)
    page.wait_for_selector("#popup", state="hidden")
    assert page.evaluate("compound(design.shapes)") == custom
    page.locator("#openSource").click()
    page.locator("#faceInput").set_input_files(available["BIZUDGothic-Regular"])
    page.locator("#faceKind").select_option("1")
    expect(adopt).to_be_enabled()
    assert page.locator("#faceIndexBox").is_hidden()
    adopt.click()
    page.wait_for_selector("#popup", state="hidden")
    assert page.evaluate("hand().sans===true")
    assert "ゴシック" in page.inner_text("#engine")
    page.locator("#style").select_option("NotoSerifCJK-Regular")


def inspect_edits(page, folder):
    def click(i):
        page.locator("#" + i).click()

    def packed():
        return page.evaluate("compound(design.shapes)")

    def preview():
        click("lookAt")
        expect(page.locator("#lookAt")).to_be_enabled()

    def reopened(source):
        click("openSource")
        page.locator("#sourceFile").set_input_files(source)
        page.wait_for_selector("#popup", state="hidden")

    assert page.is_checked("#protect")
    page.locator("#style").select_option("NotoSerifCJK-Regular")
    page.evaluate("async ()=>await chooseGlyph('幅')")
    page.locator("#aimPanel summary").click()
    page.wait_for_selector("#grip", state="attached")
    assert page.evaluate("design.cuts.some(t=>t.reason==='aimed')")
    original = packed()
    view = page.locator("#newTip")
    view.scroll_into_view_if_needed()
    rect = view.bounding_box()
    x, y = rect["x"] + rect["width"] * 0.5, rect["y"] + rect["height"] * 0.5
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 11, y - 5, steps=8)
    page.mouse.up()
    assert original != packed()
    click("back")
    assert original == packed()
    page.locator("#aimY").press("ArrowLeft")
    assert original != packed()
    click("aimReset")
    assert original == packed()
    for width in (320, 375):
        page.set_viewport_size({"width": width, "height": 720})
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    click("ownFile")
    assert page.evaluate(
        """proposeCode("name | related | data\\n----+-----\\ncustom | | 99:0:0:0:0:200:200:u6728\\nu6728 | | 1:0:0:20:40:180:40")==='U+E000'"""
    )
    for bad, why in [
        ("gone | | 99:0:0:0:0:200:200:dep", "ありません"),
        ("cycle | | 99:0:0:0:0:200:200:cycle", "循環"),
        ("1:0:0:1:66666:1:1", "数値"),
    ]:
        page.locator("#recipe").fill(bad)
        preview()
        assert page.locator("#ownUse").is_disabled()
        assert why in page.inner_text("#ownStatus")
    example = folder / "dependency.txt"
    example.write_text(page.evaluate("tipsData.port.example"))
    page.locator("#drawingFile").set_input_files(example)
    expect(page.locator("#assign")).to_have_value("U+20BB7")
    preview()
    assert page.locator("#ownPreview figure").count() == 2
    assert page.evaluate(
        "document.querySelector('#popup').scrollWidth<=document.querySelector('#popup').clientWidth"
    )
    click("ownUse")
    assert page.evaluate("state.c==='𠮷'")
    click("ownFile")
    click("freeSample")
    preview()
    click("ownUse")
    assert page.locator("#letter").input_value() == "U+E000"
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.set_viewport_size({"width": 1240, "height": 815})
    page.locator("#style").select_option("KaiseiOpti-Regular")
    # A one-letter export must retain other drafts in the disclosed project.
    click("save")
    assert "2字" in page.inner_text("#saveFiles")
    assert len(json.loads(download(page, "#jsonOnly"))["kage"]["files"]) == 2
    click("closePopup")
    page.locator("#words").fill("𠮷　木　\ue000")
    page.locator("#words").press("Enter")
    expect(page.locator("#line button")).to_have_count(3)
    page.locator("#aimX").press("ArrowRight")
    assert page.evaluate("shiftValue()[0]===1")
    edited = packed()
    click("save")
    path = folder / "edits.json"
    with ZipFile(BytesIO(download(page, "#zip"))) as archive:
        assert archive.testzip() is None
        assert archive.read("kage/U+20BB7.txt").decode() == example.read_text().strip()
        assert archive.read("kage/U+E000.txt").decode() == page.evaluate("scratchKage")
        path.write_bytes(archive.read("nibs.json"))
        otf = next(x for x in archive.namelist() if x.endswith(".otf"))
        inspect_font(archive.read(otf), "𠮷木\ue000", custom=True)
    click("closePopup")
    page.reload()
    page.wait_for_selector("#workspace")
    reopened(path)
    assert page.evaluate("personal.size===2&&shiftValue()[0]===1")
    assert packed() == edited
    click("revise")
    click("ownClear")
    assert page.evaluate("personal.size===1&&state.c==='木'")
    legacy = json.loads((folder / "read.json").read_bytes())
    legacy.update(schema="moji-nibs-edit-1")
    for k in ("protect", "aim"):
        legacy.pop(k)
    path.write_text(json.dumps(legacy))
    reopened(path)
    assert page.evaluate("!personal.size&&!state.protect")


def inspect_paper(page, folder):
    import xml.etree.ElementTree as et

    def hit(name):
        page.locator("#" + name).click()

    def inspect():
        hit("paperSee")
        expect(page.locator("#paperSee")).to_be_enabled()

    def drawing():
        return page.evaluate("compound(design.shapes)")

    def accept(path):
        hit("openSource")
        page.locator("#sourceFile").set_input_files(path)

    def check_narrow():
        for width in [320, 375, 560, 768, 930, 1200]:
            page.set_viewport_size({"width": width, "height": 790})
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), width
            assert page.evaluate(
                "!$('popup').open||$('popup').scrollWidth<=$('popup').clientWidth"
            ), width

    page.reload()
    page.wait_for_selector("#workspace")
    hit("ownPrint")
    check_narrow()
    paper = page.locator("#paperFile")
    paper.set_input_files({"name": "bad.otf", "mimeType": "font/otf", "buffer": b"bad"})
    inspect()
    assert not page.is_visible("#paperAdd")
    assert page.inner_text("#paperMsg")
    page.locator("#paperExamples button").last.click()
    expect(page.locator("#paperRows figure")).to_have_count(10)
    check_narrow()
    page.locator("#paperExamples button").first.click()
    expect(page.locator("#paperHand")).to_have_value("KaiseiOpti-Regular")
    hit("paperAdd")
    assert page.evaluate("design.native&&personal.size===10&&design.parts.length===1")
    assert page.evaluate("design.cuts.map(t=>t.kind).sort()") == [0, 1, 2]
    assert page.evaluate("design.cuts.every(t=>t.ok)")
    check_narrow()
    # Off/on must preserve the retained source controls exactly.
    first = drawing()
    for i in range(3):
        page.locator("#slots button").nth(i).click()
        hit("original")
    assert drawing() == page.evaluate("compound(personal.get('木').source)")
    hit("resetGlyph")
    assert drawing() == first
    page.locator("#aimPanel summary").click()
    page.locator("#aimY").press("ArrowRight")
    assert page.evaluate("shiftValue()[1]===1")
    hit("variant")
    page.locator("#slots button").nth(1).click()
    hit("original")
    keep = drawing()
    hit("save")
    saved = folder / "print.json"
    with ZipFile(BytesIO(download(page, "#zip"))) as file:
        assert file.testzip() is None
        svg = et.fromstring(file.read("svg/森.svg"))
        assert len(svg) == 1 and svg[0].get("id") == "outline"
        assert svg[0].get("d").count("M") > 1
        assert not any(x.startswith("kage/") for x in file.namelist())
        otf = file.read(next(f for f in file.namelist() if f.endswith(".otf")))
        inspect_font(otf, "木小三永水森寺泉風春")
        saved.write_bytes(file.read("nibs.json"))
    hit("closePopup")
    hit("revise")
    hit("paperClear")
    expect(page.locator("#engine")).to_contain_text("KAGE")
    accept(saved)
    page.wait_for_selector("#popup", state="hidden")
    assert drawing() == keep
    doc = json.loads(saved.read_bytes())
    assert doc["schema"] == "moji-nibs-edit-3" and "kage" not in doc
    doc["ink"]["files"][0][1][0][-1] += 10
    saved.write_text(json.dumps(doc))
    accept(saved)
    expect(page.locator("#readStatus")).to_contain_text("輪郭")
    hit("closePopup")
    assert drawing() == keep
    page.reload()
    page.wait_for_selector("#workspace")
    hit("ownFile")
    hit("freeSample")
    hit("lookAt")
    expect(page.locator("#ownUse")).to_be_enabled()
    hit("ownUse")
    hit("ownPrint")
    page.locator("#paperFile").set_input_files(fonts(ROOT)["NotoSerifCJK-Regular"])
    page.locator("#paperWords").fill("木𠮷日春")
    page.locator("#paperIndex").fill("17")
    inspect()
    assert "番号" in page.inner_text("#paperMsg")
    page.locator("#paperIndex").fill("0")
    inspect()
    expect(page.locator("#paperRows figure")).to_have_count(4)
    hit("paperAdd")
    assert page.evaluate("personal.size===5&&ownFiles().length===1&&outlineFiles().length===4")
    assert page.evaluate("""async()=>{
        const original=personal.get('木'),p=original.source;
        const other=(await loadPrinted(null,[],0,[['\\ue167',p]])).files.get('\\ue167');
        return !other.bundled&&JSON.stringify(other.row)===JSON.stringify(original.row)
    }""")
    page.locator("#words").fill("木𠮷日春\ue000")
    page.locator("#words").press("Enter")
    expect(page.locator("#line button")).to_have_count(5)
    snapshot = page.inner_html("#line")
    hit("save")
    with ZipFile(BytesIO(download(page, "#zip"))) as file:
        assert [p for p in file.namelist() if p.startswith("kage/")] == ["kage/U+E000.txt"]
        assert file.read("svg/日.svg").count(b"M") >= 3
        saved.write_bytes(file.read("nibs.json"))
        inspect_font(
            file.read(next(f for f in file.namelist() if f.endswith(".otf"))),
            "木𠮷日春\ue000",
            custom=True,
        )
    hit("closePopup")
    accept(saved)
    page.wait_for_selector("#popup", state="hidden")
    assert page.inner_html("#line") == snapshot
    assert page.evaluate("personal.size===5&&ownFiles().length===1&&outlineFiles().length===4")
    print("native contours, private-code invariance, mixed replay and CFF passed", flush=True)


def inspect_twins(page):
    # The deck has no editing or preference state in common with the user drawing.
    def click(key):
        page.locator("#" + key).click()

    def ready():
        page.wait_for_selector(".twinCard")

    start = page.evaluate("compound(design.shapes)")
    click("twinStart")
    ready()
    assert "刊 ・ 払" in page.inner_text("#twinLabel")
    assert page.locator("#twinName option").count() == 91
    assert page.locator(".twinCard").count() == 3
    assert page.locator(".twinMeasure").all_inner_texts()[0].count("152.9") == 2

    def drawings():
        return page.locator(".twinGlyphs").evaluate_all("items=>items.map(e=>e.innerHTML)")

    a = drawings()
    click("twinFlip")
    b = drawings()
    assert [x == y for x, y in zip(a, b)] == [True, False, True]
    click("twinFlip")
    assert a == drawings()
    click("twinRed")
    assert a != drawings()
    click("twinRed")
    click("twinQuiz")
    assert page.locator(".twinCard").count() == 2
    assert page.locator("#twinReadout button").count() == 3
    assert "元の組み方" not in page.inner_text("#twinView")
    page.locator("#twinReadout button").last.click()
    assert "元の組み方" in page.inner_text("#twinView")
    assert "元の活字は" in page.inner_text("#twinReadout")
    click("twinMore")
    ready()
    assert "訴 ・ 搓" in page.inner_text("#twinLabel")
    assert page.locator("#twinReadout button").count() == 3
    click("twinQuiz")
    page.set_viewport_size({"width": 320, "height": 700})
    for v, n in [("3", 40), ("0", 51), ("miss", 25), ("hit", 66), ("base", 2), ("curve", 2)]:
        page.locator("#twinFilter").select_option(v)
        ready()
        assert page.locator("#twinName option").count() == n
        assert page.locator("#twinBoard").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
    assert "竢 ・ 須" in page.inner_text("#twinLabel")
    assert "曲線化後は" in page.inner_text("#twinReadout")
    click("twinPrev")
    ready()
    assert "岩 ・ 草" in page.inner_text("#twinLabel")
    if page.evaluate("!!tipsData.portfolio"):
        page.locator("#twinFilter").select_option("all")
        ready()
        page.locator("#twinName").select_option("0")
        ready()
        page.locator("#twinStyle").select_option("transfer")
        # Raw .57 comparison. The normal editor may smooth the same stroke.
        expect(page.locator(".twinMeasure").nth(1)).to_contain_text("166.6")
        for value, n in [("miss", 24), ("hit", 67), ("curve", 4)]:
            page.locator("#twinFilter").select_option(value)
            ready()
            assert page.locator("#twinName option").count() == n
        page.locator("#twinStyle").select_option("base")
        ready()
        assert page.locator("#twinName option").count() == 2
    page.set_viewport_size({"width": 1280, "height": 900})
    assert page.evaluate("compound(design.shapes)") == start
    print("pass exchange of held cuts, readout, narrow viewport and quiz", flush=True)


def inspect_transfer(page, folder):
    def hit(key):
        page.locator("#" + key).click()

    def swap(on):
        button = page.locator('[data-transfer="' + ("1" if on else "0") + '"]')
        button.click()
        expect(button).to_have_attribute("aria-pressed", "true")

    def ink():
        return page.evaluate("compound(design.shapes)")

    page.reload()
    page.wait_for_selector("#workspace")
    assert page.evaluate("!transferTool")
    before = ink()
    swap(True)
    after = ink()
    assert before != after
    hit("back")
    assert ink() == before
    hit("forward")
    assert ink() == after
    hit("variant")
    assert ink() != after
    hit("back")
    assert ink() == after
    hit("exampleStart")
    expect(page.locator("#exampleContent")).to_contain_text("洛")
    assert page.locator(".sampleArt svg").count() == 8
    for width in [320, 375, 550, 740, 820, 1000, 1240]:
        page.set_viewport_size({"width": width, "height": 845})
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), width
        assert page.locator("#examples").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
    hit("exampleBack")
    expect(page.locator(".sampleHead")).to_contain_text("奧")
    hit("exampleNext")
    expect(page.locator(".sampleHead")).to_contain_text("洛")
    prior = page.locator(".sampleArt").inner_html()
    hit("exampleInk")
    assert prior != page.locator(".sampleArt").inner_html()
    hit("exampleOpen")
    expect(page.locator("#letter")).to_have_value("洛")
    assert page.evaluate("state.key==='BIZUDMincho-Bold'&&design.cuts[selected].kind===2")
    hit("handInfo")
    assert page.locator("#handset figure").count() == 4
    hit("closePopup")
    sample = ink()
    hit("save")
    with ZipFile(BytesIO(download(page, "#zip"))) as z:
        project = folder / "project-transfer.json"
        project.write_bytes(z.read("nibs.json"))
        assert "手本を移す" in z.read("README.txt").decode()
        doc = json.loads(project.read_bytes())
        assert doc["model"] == page.evaluate("tipsData.transfer.sha")
        assert len([n for n in z.namelist() if n.endswith(".otf")]) == 1
    hit("closePopup")
    page.reload()
    page.wait_for_selector("#workspace")
    assert page.evaluate("!pen.hands.has('BIZUDMincho-Bold')&&!transferTool")
    hit("openSource")
    page.locator("#sourceFile").set_input_files(project)
    page.wait_for_selector("#popup", state="hidden")
    assert page.evaluate("state.transfer&&state.key==='BIZUDMincho-Bold'")
    assert sample == ink()
    hit("ownPrint")
    page.locator("#paperExamples button").first.click()
    expect(page.locator("#paperRows figure")).to_have_count(10)
    hit("paperAdd")
    assert page.evaluate("design.native&&state.transfer")
    native = ink()
    swap(False)
    assert native != ink()
    swap(True)
    assert native == ink()
    hit("save")
    with ZipFile(BytesIO(download(page, "#zip"))) as z:
        project.write_bytes(z.read("nibs.json"))
        font = next(n for n in z.namelist() if n.endswith(".otf"))
        inspect_font(z.read(font), "木小三永水森寺泉風春")
    hit("closePopup")
    swap(False)
    hit("openSource")
    page.locator("#sourceFile").set_input_files(project)
    page.wait_for_selector("#popup", state="hidden")
    assert native == ink() and page.evaluate("state.transfer")
    print(
        "pass optional pen, 72 example controls, active stroke, alternate-hand replay, printed sources and font",
        flush=True,
    )


def inspect_studies(page):
    page.locator("#practiceStart").click()
    expect(page.locator("#exampleContent")).to_contain_text("はね")
    assert page.locator(".sampleArt svg").count() == 12
    expect(page.locator("#exampleDetail")).to_be_visible()
    r = page.evaluate("""async()=>{
      const {records}=await practiceGallery();
      const selected=records.map(r=>r.c);
      await book.need(selected);
      for (const r of records){
        const u=await actualCuts(r);
        const a=book.get(r.c,u.h.sans);
        if(!u.practice||JSON.stringify(a)!==JSON.stringify((await practiceGallery()).sources[r.c][+u.h.sans]))throw Error("skeleton changed");
        const html=cardSet(u,true);
        if(/NaN|undefined|Infinity/.test(html)||u.slot===undefined||!u.items.every(t=>t.end.every(Number.isFinite)))throw Error(r.c);
      }
      return [records.length,new Set(selected).size];
    }""")
    assert r[0] == 48 and r[1] > 35
    for width in [320, 375, 550, 740, 820, 1000, 1240]:
        page.set_viewport_size({"width": width, "height": 845})
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), width
        assert page.locator("#examples").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
    page.locator("#exampleKind").select_option("0")
    page.locator("#exampleRank").select_option("90")
    expect(page.locator("#exampleDetail")).to_contain_text("高さ")
    page.locator("#exampleOpen").click()
    page.wait_for_function(
        "state.practice&&state.key==='BIZUDMincho-Bold'&&design.cuts[selected].kind===0"
    )
    assert page.evaluate("""async()=>{
        const {records}=await practiceGallery();
        const u=await actualCuts(records.find(r=>r.face===state.key&&r.c===state.c&&r.role===0&&r.quantile===90));
        const t=design.cuts[selected];
        return JSON.stringify(t.ok?t.alt:t.end)===JSON.stringify(u.items[2].end);
    }""")
    page.locator("#exampleStart").click()
    expect(page.locator("#exampleContent")).to_contain_text("洛")
    assert page.locator(".sampleArt svg").count() == 8
    print(
        "pass 48 practice examples, frozen target, editor decision, switch, narrow view", flush=True
    )


def inspect_practice(page, folder):
    def hit(name):
        page.locator("#" + name).click()

    def toggle(n):
        btn = page.locator(f'[data-transfer="{n}"]')
        btn.click()
        expect(btn).to_have_attribute("aria-pressed", "true")

    def read(c):
        field = page.locator("#letter")
        field.fill(c)
        field.press("Enter")
        page.wait_for_function("c=>state.c===c", arg=c)

    def pen_paths():
        return page.evaluate("compound(design.shapes)")

    def replay(custom=False):
        data = pen_paths()
        hit("save")
        with ZipFile(BytesIO(download(page, "#zip"))) as archive:
            expected = "".join(page.evaluate("safeGlyphs(state.c+state.line)"))
            inspect_font(
                archive.read(next(n for n in archive.namelist() if n.endswith(".otf"))),
                expected,
                custom,
            )
            doc = json.loads(archive.read("nibs.json"))
            assert doc["model"] == page.evaluate("tipsData.practice.sha")
            assert "試し書きで補正" in archive.read("README.txt").decode()
            assert doc["extra"] == page.evaluate("tipsData.extra.atlas")
        hit("closePopup")
        path = folder / "restore.json"
        path.write_text(json.dumps(doc, ensure_ascii=False))
        page.reload()
        page.wait_for_selector("#workspace")
        assert page.evaluate("!transferTool&&!practiceTool")
        hit("openSource")
        page.locator("#sourceFile").set_input_files(path)
        page.wait_for_selector("#popup", state="hidden")
        assert page.evaluate("state.practice&&state.transfer")
        assert data == pen_paths()
        return doc

    page.reload()
    page.wait_for_selector("#workspace")
    assert page.evaluate("!practiceTool")
    toggle(1)
    before = pen_paths()
    toggle(2)
    after = pen_paths()
    assert before != after
    hit("back")
    assert pen_paths() == before
    hit("forward")
    assert pen_paths() == after
    hit("variant")
    assert pen_paths() != after
    hit("back")
    assert pen_paths() == after
    for width in (320, 360, 768, 1280):
        page.set_viewport_size({"width": width, "height": 786})
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    if page.evaluate("!!tipsData.extra"):
        read("𠮟")
        expect(page.locator("#noTip")).to_be_visible()
        read("𡷠")
        assert page.evaluate("new Set(design.cuts.map(t=>t.kind)).size===4")
        page.locator("#words").fill("𡷠𠮟㐂木")
        page.locator("#words").press("Enter")
        page.wait_for_function('state.line==="𡷠𠮟㐂木"')
        expect(page.locator("#line button")).to_have_count(4)
        assert replay()["letter"] == "𡷠"
    hit("openSource")
    page.locator("#faceInput").set_input_files(fonts(ROOT)["NotoSerifCJK-Regular"])
    expect(page.locator("#faceAdopt")).to_be_enabled()
    hit("secondHead")
    extras = page.locator("#secondRows button")
    n = extras.count()
    assert n >= 12
    extras.first.click()
    hit("secondUse")
    expect(page.locator("#secondRows")).to_be_hidden()
    hit("secondUse")
    hit("faceAdopt")
    page.wait_for_selector("#popup", state="hidden")
    assert page.evaluate("hand().practice.length-hand().refs.length/56") == n - 1
    expect(page.locator("#generationNote")).to_contain_text("か所")
    doc = replay(True)
    assert doc["style"] == "local" and doc["reference"]["sample"]["sheet"]
    hit("ownPrint")
    page.locator("#paperExamples button").first.click()
    expect(page.locator("#paperRows figure")).to_have_count(10)
    hit("paperAdd")
    assert page.evaluate("design.native&&state.practice")
    expect(page.locator("#generationNote")).to_contain_text("Noto")
    assert replay()["ink"]["files"]
    awaitable = """async e=>{
      const ref=structuredClone(e.reference);
      ref.sample.sheet='abcdefgh';
      try{await openProject(ref);return false}catch{}
      delete ref.sample.sheet;
      if(ref.sample.turns!==undefined){
        try{await openProject(ref);return false}catch{}
        delete ref.sample.turns;
      }
      if(ref.sample.craft!==undefined){
        try{await openProject(ref);return false}catch{}
        delete ref.sample.craft;
      }
      await openProject(ref);
      return !hand().practice&&state.practice&&$("generationNote").textContent.includes('不足');
    }"""
    assert page.evaluate(awaitable, doc)
    print(
        "pass practice, undo, extra characters, supplementary cmap, chosen and legacy panels, print and project replay",
        flush=True,
    )


def inspect_pressure(page, folder):
    def hit(key):
        page.locator("#" + key).click()

    def proofs():
        return page.evaluate("""()=>safeGlyphs(state.c+state.line).map(c=>{
          const design=renderPlan(c);
          return [c,compound(design.shapes),design.placement];
        })""")

    def roundtrip(custom=False):
        before = proofs()
        hit("save")
        with ZipFile(BytesIO(download(page, "#zip"))) as archive:
            assert archive.testzip() is None
            chars = "".join(u[0] for u in before)
            font = archive.read(next(n for n in archive.namelist() if n.endswith(".otf")))
            inspect_font(font, chars, custom)
            doc = json.loads(archive.read("nibs.json"))
            assert doc["schema"] == "moji-nibs-edit-4"
            assert doc["press"]["model"] == page.evaluate("tipsData.pressure.sha")
            assert "線のモデル" in archive.read("README.txt").decode()
            for c in chars:
                svg = archive.read(f"svg/{c}.svg").decode()
                assert "stroke-" in svg
        hit("closePopup")
        out = folder / "fitted.json"
        out.write_text(json.dumps(doc, ensure_ascii=False))
        page.reload()
        page.wait_for_selector("#workspace")
        hit("openSource")
        page.locator("#sourceFile").set_input_files(out)
        page.wait_for_selector("#popup", state="hidden")
        assert proofs() == before
        return doc

    page.reload()
    page.wait_for_selector("#workspace")
    assert page.evaluate("!stockRequest&&!proofBook")
    first = page.evaluate("compound(design.shapes)")
    page.evaluate('location.hash="weight"')
    expect(page.locator("#fitGoal svg")).to_be_visible(timeout=18000)
    expect(page.locator("#fitProofs button")).to_have_count(5)
    expect(page.locator("#fitHand option")).to_have_count(14)
    assert page.locator("#fitCompare svg").count() == 4
    for width in (320, 360, 768, 1260):
        page.set_viewport_size(dict(width=width, height=812))
        assert page.locator("#popup").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
    page.evaluate(
        "history.replaceState(null,'',location.pathname+location.search)"
        if page.url.startswith("http")
        else "location.hash=''"
    )
    page.locator("#fitProofs button").nth(2).click()
    expect(page.locator("#fitOne")).to_contain_text("柗")
    painted = page.locator("#fitAfter path").first.get_attribute("d")
    hit("fitColor")
    assert page.locator("#fitAfter path").count() > 1
    hit("fitAll")
    assert page.evaluate("state.practice&&state.protect&&state.c==='柗'&&state.line==='木藿柗煐擋'")
    assert page.evaluate("compound(design.shapes)") == painted
    drawn = proofs()
    assert all(len(a) == 3 for _, _, a in drawn)
    hit("back")
    assert first == page.evaluate("compound(design.shapes)")
    hit("forward")
    assert proofs() == drawn
    hit("restoreWidth")
    assert page.evaluate("weightRecord(hand()).length===4&&!appliedTo(hand(),state.c)")
    hit("back")
    hit("variant")
    assert proofs() != drawn
    hit("back")
    assert proofs() == drawn
    doc = roundtrip()
    assert len(doc["press"]["rows"]) == 5
    assert page.evaluate(
        """async doc=>{
      const saved=JSON.stringify(state);
      for(const rows of [[["木",90]],[["木",70],["木",70]],[],Array(65).fill(["木",100])]){
        const clone=structuredClone(doc);clone.press.rows=rows;
        try{await openProject(clone);return false}catch{}
      }
      for(const k of ["worker","frame","model"]){
        const clone=structuredClone(doc);clone.press[k]="unknown";
        try{await openProject(clone);return false}catch{}
      }
      return JSON.stringify(state)===saved;
    }""",
        doc,
    )
    hit("matchWidth")
    expect(page.locator("#fitGoal")).to_be_visible()
    page.locator("#fitText").fill("木A")
    hit("fitRun")
    expect(page.locator("#fitNote")).to_contain_text("収録外")
    expect(page.locator("#fitView")).to_be_hidden()
    page.locator("#fitText").fill("木" * 65)
    hit("fitRun")
    expect(page.locator("#fitNote")).to_contain_text("64")
    page.locator("#fitText").fill("寺木𠮟")
    hit("fitSoften")
    expect(page.locator("#fitProofs button")).to_have_count(3)
    hit("fitAll")
    assert page.evaluate("weightRecord(hand()).length===7&&appliedTo(hand(),'木')===70")
    assert page.evaluate("Math.min(...printBounds(design.shapes).map((v,i)=>i<2?v:1000-v))>=8")
    assert sorted({v[1] for v in roundtrip()["press"]["rows"]}) == [70, 100]
    hit("matchWidth")
    hit("fitLine")
    expect(page.locator("#fitProofs button")).to_have_count(3)
    hit("fitDrop")
    assert page.evaluate("weightRecord(hand()).length===4")
    hit("back")
    hit("ownFile")
    page.locator("#recipe").fill(page.evaluate("tipsData.port.example"))
    page.locator("#assign").fill("U+20BB7")
    hit("lookAt")
    expect(page.locator("#ownUse")).to_be_enabled()
    hit("ownUse")
    hit("matchWidth")
    expect(page.locator("#fitProofs button")).to_have_count(1)
    hit("fitOne")
    assert page.evaluate("state.c==='𠮷'&&!!design.placement")
    assert roundtrip(True)["kage"]["files"]
    page.evaluate("async()=>await restoreOwn('𠮷')")
    assert page.evaluate("!appliedTo(hand(),'𠮷')&&state.c==='木'")
    hit("openSource")
    page.locator("#faceInput").set_input_files(fonts(ROOT)["NotoSerifCJK-Regular"])
    expect(page.locator("#faceAdopt")).to_be_enabled()
    hit("faceAdopt")
    expect(page.locator("#popup")).to_be_hidden()
    assert page.evaluate("hand().id==='local'&&hand().mass.length===5")
    hit("matchWidth")
    hit("fitFamiliar")
    expect(page.locator("#fitProofs button")).to_have_count(6, timeout=15000)
    expect(page.locator("#fitGoal")).to_be_hidden()
    hit("fitAll")
    doc = roundtrip(True)
    assert doc["style"] == "local" and len(doc["reference"]["sample"]["mass"]) == 5
    assert page.evaluate("""async ref=>{
       delete ref.sample.mass;
       if(ref.sample.craft!==undefined){
         try{await openProject(ref);return false}catch{}
         delete ref.sample.craft;
       }
       await openProject(ref);
       return !hand().mass;
    }""", doc["reference"])
    hit("matchWidth")
    expect(page.locator("#fitNote")).to_contain_text("16字")
    hit("closePopup")
    hit("ownPrint")
    page.locator("#paperExamples button").first.click()
    expect(page.locator("#paperRows figure")).to_have_count(10)
    hit("paperAdd")
    hit("matchWidth")
    expect(page.locator("#fitNote")).to_contain_text("輪郭原稿")
    hit("closePopup")
    page.reload()
    page.wait_for_selector("#workspace")
    print(
        "pass pressure, proof booklet, bounds, edits, rollback, 70%, custom KAGE, local font, exact replay and invalid projects",
        flush=True,
    )


def inspect_preference(page):
    """Synthetic left/right/undecided clicks only, with no saved participant data."""

    def hit(key):
        page.locator("#" + key).click()

    page.set_viewport_size(dict(width=320, height=780))
    hit("edgeBlind")
    expect(page.locator("#edgeStudyHand")).to_have_value("BIZUDMincho-Bold")
    hit("beginEdge")
    expect(page.locator("[data-option]")).to_have_count(3, timeout=30000)
    assert page.evaluate("""()=>{
       const {items,cards}=edgeSession;
       return items.length===16&&items.every((t,i)=>{
         const pair=cards[i].map(s=>s.match(/<svg.+?<\\/svg>/g));
         if(pair.some(a=>a.length!==2))return false;
         const ids=items.filter(z=>z.kind===t.kind&&z.small===t.small);
         return pair[0][1-t.focus]===pair[1][1-t.focus]&&
           (pair[0][t.focus]===pair[1][t.focus])===t.restored&&
           ids.length===2&&ids[0].context!==ids[1].context&&ids[0].left!==ids[1].left;
       });
    }""")
    assert page.locator("#blind").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
    page.locator("[data-option='0']").click()
    hit("blindClose")
    hit("edgeBlind")
    hit("resumeEdge")
    expect(page.locator("#questions")).to_contain_text("2 / 16")
    hit("previous")
    for j in range(16):
        assert "新しい案" not in page.locator("#questions").inner_text()
        page.locator("[data-option='" + str(j % 3) + "']").click()
    expect(page.locator("#edgeReview article")).to_have_count(16)
    expect(page.locator("#edgeReview svg")).to_have_count(64)
    assert page.locator("#blind").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
    raw = json.loads(download(page, "#saveEdgeAnswers"))
    assert raw["schema"] == "moji-nibs-edge-study-1" and raw["condition"] == "one-weighted-end"
    assert set(raw) == {
        "schema",
        "trial",
        "condition",
        "models",
        "style",
        "sans",
        "items",
        "answers",
    }
    assert raw["models"]["edge"] == page.evaluate("tipsData.edge.sha")
    assert [r["choice"] for r in raw["answers"]] == [j % 3 for j in range(16)]
    assert sum(t["left"] for t in raw["items"]) == sum(t["small"] for t in raw["items"]) == 8
    assert sum(a["px"] == 22 for a in raw["answers"]) == 8
    assert page.evaluate("""()=>{
       const counts=[0,0,0,0];
       edgeSession.items.forEach((t,i)=>{
         const c=edgeSession.answers[i].choice;
         counts[t.restored?3:c===2?2:Number((c===0)===t.left)]++;
       });
       return Array.from($("edgeTally").tBodies[0].rows[0].querySelectorAll("td"))
         .every((x,i)=>Number(x.textContent)===counts[i]);
    }""")
    hit("blindClose")
    hit("edgeBlind")
    expect(page.locator("#edgeReview")).to_be_visible()
    hit("retryEdge")
    expect(page.locator("#beginEdge")).to_be_visible()
    hit("blindClose")
    page.set_viewport_size(dict(width=1240, height=880))
    print(
        "pass isolated one-ending comparison, shared context, balanced placement, resume, zoom and save",
        flush=True,
    )


def inspect_edge(page, folder):
    def hit(key):
        page.locator("#" + key).click()

    def plots():
        return page.evaluate("""()=>safeGlyphs(state.c+state.line).map(c=>{
          const p=renderPlan(c);
          return [c,compound(p.shapes),savedPress(hand(),c),p.placement];
        })""")

    def record():
        hit("save")
        raw = download(page, "#zip")
        with ZipFile(BytesIO(raw)) as archive:
            assert archive.testzip() is None
            chars = "".join(r[0] for r in plots())
            inspect_font(
                archive.read(next(n for n in archive.namelist() if n.endswith(".otf"))),
                chars,
                page.evaluate('state.key==="local"'),
            )
            assert "筆端の再調整" in archive.read("README.txt").decode()
            for c in chars:
                assert b"stroke-" in archive.read(f"svg/{c}.svg")
            item = json.loads(archive.read("nibs.json"))
        assert item["schema"] == "moji-nibs-edit-5"
        assert item["press"]["edge"] == page.evaluate("tipsData.edge.sha")
        hit("closePopup")
        return item

    def replay(doc):
        snapshot = plots()
        dest = folder / "edges.json"
        dest.write_text(json.dumps(doc, ensure_ascii=False))
        page.reload()
        page.wait_for_selector("#workspace")
        hit("openSource")
        page.locator("#sourceFile").set_input_files(dest)
        page.wait_for_selector("#popup", state="hidden", timeout=30000)
        assert plots() == snapshot

    page.reload()
    page.wait_for_selector("#workspace")
    assert page.evaluate("!detailRequest")
    page.evaluate("location.hash='edge'")
    expect(page.locator("#fitGoal svg")).to_be_visible(timeout=20000)
    expect(page.locator("#fitZoom button")).to_have_count(4)
    expect(page.locator("#fitEdge")).to_be_checked()
    expect(page.locator("#fitDetail")).to_contain_text("112か所")
    expect(page.locator("#fitSamples>div")).to_have_count(4)
    paths = page.locator("#fitCompare svg path:first-child").evaluate_all(
        "els=>els.map(e=>e.getAttribute('d'))"
    )
    assert len(set(paths)) == len(paths) == 4
    for w in (320, 360, 768, 1260):
        page.set_viewport_size(dict(width=w, height=812))
        assert page.locator("#popup").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
    page.evaluate(
        "history.replaceState(null,'',location.pathname+location.search)"
        if page.url.startswith("http")
        else "location.hash=''"
    )
    for i in [2, 3, 1]:
        page.locator("#fitZoom button").nth(i).click()
        boxes = page.locator("#fitCompare svg").evaluate_all(
            "els=>els.map(e=>e.getAttribute('viewBox'))"
        )
        assert len(boxes) == 4 and len(set(boxes)) == 1 and boxes[0] != "0 0 1000 1000"
    expect(page.locator("#fitLessonTitle")).to_contain_text("33 / 33")
    hit("fitLessonTitle")
    expect(page.locator("#fitAfter svg circle")).to_have_count(4)
    expect(page.locator("#fitPractice figure")).to_have_count(33)
    expect(page.locator("#fitPractice circle")).to_have_count(132)
    for w in (320, 760, 1240):
        page.set_viewport_size(dict(width=w, height=850))
        assert page.locator("#popup").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
    hit("fitLessonTitle")
    expect(page.locator("#fitAfter svg circle")).to_have_count(0)
    page.locator("#fitProofs button").nth(4).click()
    expect(page.locator("#fitLesson")).to_be_hidden()
    expect(page.locator("#fitAfter svg")).to_have_attribute("viewBox", "0 0 1000 1000")
    page.locator("#fitProofs button").first.click()
    hit("fitAll")
    assert plots()[0][1] == paths[2]
    before = plots()
    assert all(q[2] == "edge/100" for q in before)
    hit("variant")
    assert plots() != before
    hit("back")
    assert plots() == before
    hit("matchWidth")
    expect(page.locator("#fitEdge")).to_be_checked()
    hit("fitEdge")
    expect(page.locator("#fitZoom")).to_be_hidden()
    expect(page.locator("#fitAfter svg")).to_be_visible()
    hit("fitOne")
    assert plots()[0][1] != paths[2] and plots()[0][2] == 100
    hit("back")
    assert plots() == before
    hit("forward")
    doc = record()
    assert sorted(map(len, doc["press"]["rows"])) == [2, 3, 3, 3, 3]
    replay(doc)
    assert page.evaluate(
        """async doc=>{
      const saved=JSON.stringify(state);
      for(const revise of [d=>d.schema='moji-nibs-edit-4',d=>delete d.press.edge,
          d=>d.press.edge='invalid',d=>d.press.rows=[['木',70,'?']],d=>d.press.rows=[['木',100]]]){
        const d=structuredClone(doc);revise(d);
        try{await openProject(d);return false}catch{}
      }
      return JSON.stringify(state)===saved;
    }""",
        doc,
    )
    hit("edgeDemo")
    expect(page.locator("#fitProofs button")).to_have_count(5, timeout=16000)
    hit("fitSoften")
    expect(page.locator("#fitView")).to_be_visible(timeout=16000)
    hit("fitAll")
    assert all(q[2] == "edge/70" for q in plots())
    replay(record())
    hit("openSource")
    page.locator("#faceInput").set_input_files(fonts(ROOT)["NotoSerifCJK-Regular"])
    expect(page.locator("#faceAdopt")).to_be_enabled(timeout=22000)
    hit("faceAdopt")
    hit("matchWidth")
    page.locator("#fitEdge").check()
    expect(page.locator("#fitView")).to_be_visible(timeout=18000)
    assert page.locator("#fitHand").input_value() == "local"
    hit("fitOne")
    assert plots()[0][2] == "edge/100"
    local = record()
    replay(local)
    assert page.evaluate(
        """async d=>{
        const prior=JSON.stringify(state),target=hand();
        for(const value of [false,[],await compactFloat([7,0]),await compactFloat([0,0]),
            await compactFloat([1,48,12,4,1,0,1,0,NaN,0,0])]){
          const copy=structuredClone(d);
          copy.reference.sample.turns=value;
          try{await openProject(copy);return false}catch{}
        }
        return hand()===target&&JSON.stringify(state)===prior;
    }""",
        local,
    )
    if page.evaluate("!!tipsData.edgeResults"):
        expect(page.locator("#edgeRows tr")).to_have_count(6)
        hit("tryEdge")
        expect(page.locator("#fitPractice circle")).to_have_count(132, timeout=16000)
        expect(page.locator("#fitAfter svg circle")).to_have_count(4)
        hit("closePopup")
    extra = fonts(ROOT).get("WDXLLubrifontJPN-Regular")
    if extra is not None and extra.exists():
        hit("openSource")
        page.locator("#faceKind").select_option("1")
        page.locator("#faceInput").set_input_files(extra)
        expect(page.locator("#faceAdopt")).to_be_enabled(timeout=22000)
        expect(page.locator("#faceCount")).to_contain_text("右払いを5か所")
        hit("secondHead")
        page.locator("#secondUse").uncheck()
        expect(page.locator("#faceAdopt")).to_be_disabled()
        page.locator("#secondUse").check()
        expect(page.locator("#faceAdopt")).to_be_enabled()
        hit("faceAdopt")
        page.wait_for_selector("#popup", state="hidden")
        assert page.evaluate("hand().counts") == [14, 1, 5, 1]
        assert page.evaluate("hand().practice.length===77&&hand().joints.length===77")
    if "ZenKurenaido-Regular" in fonts(ROOT):
        hit("openSource")
        page.locator("#faceInput").set_input_files(fonts(ROOT)["ZenKurenaido-Regular"])
        expect(page.locator("#faceAdopt")).to_be_enabled(timeout=22000)
        hit("faceAdopt")
        page.wait_for_selector("#popup", state="hidden")
        assert page.evaluate("hand().practice.length===147&&hand().joints.length===147")
    page.reload()
    page.wait_for_selector("#workspace")
    print(
        "pass 32-letter pen, close-ups, line, variants, mixed modes, 70%, local hand, replay and rejected models",
        flush=True,
    )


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
    assert ("10,049" if page.evaluate("!!tipsData.extra") else "6,355") in page.inner_text(
        "#coverage"
    )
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
    assert answer["condition"] == "fixed-base-057"
    assert all(t["px"] > 0 for t in answer["answers"])
    click("blindClose")
    # Poison every study slot with an invalid private replacement. The
    # printed study pair is required to ignore all of them as well as edits.
    assert page.evaluate("""()=>{
      const originals=personal,prev=state.protect;
      try{
        personal=new Map(Array.from(tipsData.letters,c=>[c,{row:[[],[]]}]));
        const trial=trials();
        return trial.cards.every((pair,i)=>{
          const t=trial.items[i];
          return Array.from(t.word).every((c,j)=>{
            const h=hand(),p=designSlots(pen,h,book.get(c,h.sans),[],.57);
            const slot=p.cuts.findIndex(c=>c.stroke+1===t.stroke&&c.kind===t.kind);
            return pair.every((cell,k)=>{
              const svg=svgBox(inkPath(strokePaths(p,n=>j===t.focus&&n===slot?+t.left!==k:t.context)));
              return cell.includes(svg);
            });
          });
        });
      }finally{personal=originals;state.protect=prev}
    }""")
    click("credits")
    page.wait_for_selector("#notices pre", state="attached")
    assert "GlyphWiki" in page.inner_text("#notices")
    click("closePopup")
    if page.evaluate("!!tipsData.reader") and reference:
        inspect_specimen(page, folder)
    if page.evaluate("!!tipsData.port"):
        inspect_edits(page, folder)
    if page.evaluate("!!tipsData.finder"):
        inspect_paper(page, folder)
    if page.evaluate("!!tipsData.exchange"):
        inspect_twins(page)
    if page.evaluate("!!tipsData.portfolio"):
        inspect_transfer(page, folder)
    if page.evaluate("!!tipsData.studies"):
        inspect_studies(page)
    if page.evaluate("!!tipsData.practice"):
        inspect_practice(page, folder)
    if page.evaluate("!!tipsData.pressure"):
        inspect_pressure(page, folder)
    if page.evaluate("!!tipsData.craft"):
        from craft.verify import inspect_craft, inspect_words

        inspect_craft(page, folder)
        inspect_words(page, folder)
    if page.evaluate("!!tipsData.edge"):
        inspect_edge(page, folder)
        if page.locator("#edgeBlind").count():
            inspect_preference(page)
    if online:
        # Exercise every on-demand data path, independent of user input.
        assert page.evaluate(
            "async()=>{await book.need(tipsData.letters);return book.entries.size}"
        ) == (10049 if page.evaluate("!!tipsData.extra") else 6355)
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
        "geometry, narrow layouts, CFF, replay, blind deck, adjustments and KAGE input",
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
    p.add_argument("--browser", default=which("google-chrome") or which("chromium"))
    p.add_argument("--page", type=Path, default=OUT)
    p.add_argument("--site", type=Path)
    p.add_argument("--sample", action="store_true")
    run(p.parse_args())
