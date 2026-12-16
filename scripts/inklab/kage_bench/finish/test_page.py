"""Acceptance tests for both the offline and deployed-layout studios.

Local browser only. All clicks are synthetic, never collected as votes.
"""

import json
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
from shutil import which
from urllib.parse import urlsplit
from xml.etree.ElementTree import fromstring

from playwright.sync_api import expect, sync_playwright

WALK = """() => {
    const verify=(value,message)=>{if(!value)throw new Error(String(message))}
    let letters=0,changes=0,routes=0,drawn=0
    const select=(id,v)=>{ $(id).value=v; $(id).dispatchEvent(new Event('change')) }
    const check=()=>{
        verify($('status').textContent==='',letter+': '+$('status').textContent)
        const group=document.querySelectorAll("#gallery svg")
        verify(group.length===3,"three faces "+letter)
        verify((focused<0&&$('details').hidden)||document.querySelectorAll('#details svg').length===3,letter)
        const paths=[...document.querySelectorAll("#gallery [data-stroke]")].map(p=>p.getAttribute("d"))
        verify(paths.length>0 && paths.every(d=>/^M/.test(d)&&!/undefined|NaN|Infinity/.test(d)),letter)
        verify(!/undefined|NaN|Infinity/.test(document.querySelector('main').innerText.slice(0,5500)),letter)
        drawn+=paths.length
    }
    for(const btn of $("picks").children){
        btn.click()
        for(const w of $("weights").children){
            w.click()
            check()
            verify(w.getAttribute('aria-pressed')==='true',w.textContent)
            for(const view of $("display").children){view.click();check()}
            $("display").children[0].click()
            for(const p of [...$("parts").children]){
                p.click()
                verify(Number(p.dataset.value)===focused,letter)
                verify(document.querySelectorAll('#split clipPath').length===2,letter)
            }
            for(const card of [...$("gallery").children]){card.click();check()}
            letters++
        }
    }
    $("weights").children[1].click()
    for(const v of ["gothic","bookFixed","wide"]){
        select("third",v)
        check()
        verify(chosen===v,v)
    }
    for(const id of ["grid","boxes"]){$(id).click();check();$(id).click()}
    for(const name of ["zoom","reveal"]){
        for(const val of [$(name).min,$(name).max]){
            $(name).value=val;$(name).dispatchEvent(new Event("input"));check()
        }
    }
    for(const btn of $("cases").children){
        btn.click()
        check()
        if(!payload.edits[letter])verify(decision('book',focused).decision==='Paper',letter)
    }
    for(const btn of $("routes").querySelectorAll("button")){
        btn.click()
        const name=btn.dataset.value
        const initial=raw
        const edit=payload.edits[name]
        verify(!edited&&name===letter&&weight===suggestWeight(name),name)
        verify($("case").querySelectorAll("svg").length===3,name)
        for(const button of $("case").querySelectorAll(".row .switch:first-child button"))button.click()
        $("case").querySelector(".tools button:last-child").click()
        check()
        verify(edited && initial!==raw && raw===replaceEntry(initial,edit),name)
        $("case").querySelector(".tools button:first-child").click()
        check()
        verify(!edited&&raw===initial&&raw===skeleton(bank,name),name)
        routes++
        changes+=Number(edit.strict)
    }
    return {routes,letters,changes,drawn}
}"""


def check_browser(browser, src, shots=None):
    url = src if "://" in src else Path(src).resolve().as_uri()
    root = urlsplit(url)
    ctx = browser.new_context(
        locale="ja-JP", viewport={"width": 1200, "height": 948}, device_scale_factor=1
    )
    errors = []
    page = ctx.new_page()
    page.set_default_timeout(7000)

    def route(r):
        parsed = urlsplit(r.request.url)
        if (
            parsed.scheme == root.scheme
            and parsed.netloc == root.netloc
            and parsed.path
            in (
                root.path,
                root.path + "finish.js",
                root.path.removesuffix("index.html") + "finish.js",
            )
        ) or parsed.scheme in ("data", "blob"):
            r.continue_()
        else:
            errors.append(r.request.url[:120])
            r.abort()

    ctx.route("**/*", route)
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on(
        "console",
        lambda msg: errors.append(msg.text[:200]) if msg.type == "error" else None,
    )

    def visit(suffix=""):
        page.goto("about:blank")
        page.goto(url + suffix)
        page.wait_for_selector("#loading[hidden]", state="attached")
        page.evaluate("document.fonts.ready")
        assert not errors, errors[:3]

    def load(button):
        with page.expect_download() as ev:
            page.locator(button).click()
        return ev.value.suggested_filename, ev.value.path().read_bytes()

    def size(w):
        page.set_viewport_size({"width": w, "height": 962 if w > 760 else 739})
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), w

    def lookup(query):
        page.fill("#query", query)
        page.press("#query", "Enter")

    def info():
        return page.locator("#letter").inner_text()

    visit()
    assert info() == "永"
    if shots:
        shots.mkdir(exist_ok=True, parents=True)
        page.locator("#proof .paper").screenshot(path=shots / "finish.png")
        page.locator("#lens").screenshot(path=shots / "finish-hook.png")
    for w in [320, 356, 391, 704, 760, 968, 1230]:
        size(w)
        assert all(
            node.bounding_box()["width"] > 50
            for node in page.locator("#gallery svg").all()
        )
    lookup("U+6728")
    assert info() == "木"
    lookup("not-here")
    assert info() == "木" and "収録" in page.locator("#status").inner_text()
    lookup("gj-6562")
    assert info() == "GJ006562"
    if shots:
        page.locator("#case").screenshot(path=shots / "finish-draft.png")
    for w in [320, 376, 744, 1050]:
        size(w)
    page.locator("#case .tools button").last.click()
    assert info() == "GJ006562・変更案"
    page.locator("#audit summary").click()
    name, trace = load("#record")
    record = json.loads(trace)
    assert (
        record["trial"]
        and "trial" in name
        and "1:12:13:49.5:112:49.5:148.5" in record["raw"]
    )
    assert record["decisions"]["book"]
    name, svg = load("#download")
    assert name.endswith("-book.svg")
    doc = fromstring(svg)
    assert (
        len(doc.findall(".//{http://www.w3.org/2000/svg}path")) > 2
        and b"<script" not in svg
    )
    assert "GlyphWiki" in load("#license")[1].decode()
    page.locator("#editor summary").click()
    page.click("#use")
    assert page.input_value("#draft") == record["raw"]
    page.click("#custom")
    assert info() == "入力原稿"
    for bad in (
        "",
        "a | | 99:0:0:0:0:200:200:a",
        "1:0:0:1:2:NaN:89",
        "<svg/onload=alert(1)>",
        "1:0:4:0:0:3:2\n" * 97,
    ):
        page.fill("#draft", bad)
        page.click("#custom")
        assert page.locator("#draftStatus").inner_text(), bad[:20]
    page.click("#example")
    page.click("#custom")
    assert not page.locator("#draftStatus").inner_text()
    assert load("#textSave")[1].decode() == page.input_value("#draft")
    page.fill("#draft", "1:0:0:21:32:21:150")
    page.click("#custom")
    assert page.locator("#parts").is_hidden()
    page.locator("#textFile").set_input_files(
        {"name": "a.txt", "mimeType": "text/plain", "buffer": b"1:0:0:20:40:185:40"}
    )
    expect(page.locator("#draft")).to_have_value("1:0:0:20:40:185:40")
    page.click("#custom")
    assert page.locator("#parts").is_visible()
    result = page.evaluate(WALK)
    assert (
        result["routes"] == 67 and result["changes"] == 1 and result["letters"] >= 33
    ), result
    print(root.scheme, result, flush=True)
    visit("#case-GJ006562")
    assert info() == "GJ006562"
    assert abs(page.locator("#copy").bounding_box()["y"]) < 15
    for i in ("#lens", "#test", "#judge"):
        visit(i)
        assert page.locator(i).bounding_box()["y"] < 250
    size(335)
    page.click("#begin")
    page.wait_for_timeout(250)
    page.click("#l")
    page.click("#pause")
    assert page.locator("#poll").is_hidden()
    page.click("#begin")
    assert "02" in page.locator("#position").inner_text()
    page.click("#undo")
    assert "01" in page.locator("#position").inner_text()
    for i in range(16):
        assert page.evaluate(
            "document.querySelector('#poll').scrollWidth<=document.querySelector('#poll').clientWidth+1"
        )
        a, b = page.locator("#choices svg").all()
        assert abs(a.bounding_box()["width"] - b.bounding_box()["width"]) <= 1
        assert a.bounding_box()["x"] + a.bounding_box()["width"] < b.bounding_box()["x"]
        assert not any(
            k in page.locator("#poll").inner_text() for k in ("KAGE", "学習案", "固定")
        )
        assert page.evaluate("""() => {
            const records=[...document.querySelectorAll('#choices svg')].map(svg=>[...svg.children].map(p=>p.getAttribute('d')))
            return records[0].filter((v,i)=>records[1][i]!==v).length===1
        }""")
        page.wait_for_timeout(240)
        page.click(("#l", "#r", "#unsure")[i % 3])
    assert page.locator("#votes tr").count() == 17
    log = json.loads(load("#votes > button")[1])
    assert len({a["c"] for a in log["answers"]}) == 16
    trials = Counter((a["kind"], a["control"], a["where"]) for a in log["answers"])
    assert len(trials) == 16 and set(trials.values()) == {1}
    assert sum(a["result"] == "unsure" for a in log["answers"]) == 5
    page.locator("#votes td button").first.click()
    assert info() == log["answers"][0]["c"]
    assert not errors, errors[:4]
    ctx.close()


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("pages", nargs="+")
    p.add_argument("--screens", type=Path)
    p.add_argument("--browser", default=which("google-chrome") or which("chromium"))
    args = p.parse_args()
    with sync_playwright() as manager:
        browser = manager.chromium.launch(
            executable_path=args.browser, args=["--disable-gpu"]
        )
        print(browser.version, flush=True)
        for i, page_url in enumerate(args.pages):
            check_browser(browser, page_url, None if i else args.screens)
        browser.close()
