"""Browser integration and mechanical trial checks. No participant records."""

from collections import Counter
from io import BytesIO
import json
from zipfile import ZipFile

from playwright.sync_api import expect
from sources import ROOT, fonts


def inspect_craft(page, folder):
    from tip_verify import download, inspect_font

    def snapshot():
        return page.evaluate("""()=>safeGlyphs(state.c+state.line).map(c=>{
          const p=renderPlan(c);
          return [c,compound(p.shapes),savedPress(hand(),c),p.placement];
        })""")

    def hit(key):
        page.locator("#" + key).click()

    def save():
        hit("save")
        with ZipFile(BytesIO(download(page, "#zip"))) as z:
            assert z.testzip() is None
            ft = next(n for n in z.namelist() if n.endswith(".otf"))
            text = "".join(t[0] for t in snapshot())
            inspect_font(z.read(ft), text, page.evaluate("hand().id==='local'"))
            assert "細部の仕上げ" in z.read("README.txt").decode()
            for c in text:
                assert b"stroke-" in z.read(f"svg/{c}.svg")
            doc = json.loads(z.read("nibs.json"))
        assert doc["schema"] == "moji-nibs-edit-6"
        assert doc["press"]["craft"]["model"] == page.evaluate("tipsData.craft.sha")
        hit("closePopup")
        return doc

    def reload():
        page.reload()
        page.wait_for_selector("#workspace", timeout=40000)

    def replay(doc):
        dest = folder / "finished.json"
        dest.write_text(json.dumps(doc, ensure_ascii=False))
        before = snapshot()
        reload()
        hit("openSource")
        page.locator("#sourceFile").set_input_files(dest)
        page.wait_for_selector("#popup", state="hidden", timeout=40000)
        assert before == snapshot()

    reload()
    assert page.evaluate("!craftRequest")
    page.evaluate("location.hash='craft'")
    expect(page.locator("#craftShelf figure")).to_have_count(4, timeout=60000)
    page.evaluate(
        "history.replaceState(null,'',location.pathname+location.search)"
        if page.url.startswith("http")
        else "location.hash=''"
    )
    assert page.evaluate("""async()=>{
        const {banks}=await craftPacket();
        return Object.keys(banks).length===14&&Object.values(banks).every(sheet=>
          verifyCraft({sheet,model:tipsData.craft.sha,parser:tipsData.craft.parser}));
    }""")
    paths = page.locator("#craftShelf path").evaluate_all("a=>a.map(x=>x.getAttribute('d'))")
    assert len(set(paths)) == 4
    page.locator("#craftAreas button").nth(1).click()
    expect(page.locator("#craftExplain")).to_contain_text("鱗")
    hit("craftDiff")
    expect(page.locator("#craftChange")).to_have_count(1)
    for width in [320, 360, 480, 760, 1024, 1350]:
        page.set_viewport_size(dict(width=width, height=825))
        assert page.locator("#popup").evaluate("t=>t.scrollWidth<=t.clientWidth+1"), width
    hit("craftDiff")
    page.locator("#craftNav button").nth(5).click()
    expect(page.locator("#craftAreas")).to_contain_text("上はね")
    page.locator("#craftAreas button").nth(1).click()
    expect(page.locator("#craftExplain")).to_contain_text("内側")
    page.locator('[name="gSize"][value="16"]').check()
    assert page.locator("#craftLines svg").first.bounding_box()["width"] == 16
    hit("craftAll")
    expect(page.locator("#noTip")).to_contain_text("個別編集")
    before = snapshot()
    assert len(before) == 8 and all(q[2] == "craft/100" for q in before)
    hit("back")
    assert page.evaluate("!weightRecord(hand()).length")
    hit("forward")
    assert before == snapshot()
    hit("craftDemo")
    page.wait_for_selector("#craftView")
    page.locator("#craftText").fill("木永水")
    hit("craftRun")
    page.wait_for_selector("#craftView")
    hit("craftOne")
    hit("variant")
    assert page.evaluate("state.c==='木'&&design.cuts[0].seed>0")
    page.evaluate("""async()=>{
        const h=hand();
        await preparePress(h,["林"],70,personal,true);
        await preparePress(h,["森"],100);
        state.weighted[pressureId(h,"林")]="edge/70";
        state.weighted[pressureId(h,"森")]=100;
        sync();
    }""")
    mixed = save()
    assert {a[2] if len(a) > 2 else None for a in mixed["press"]["rows"]} == {
        "craft",
        "edge",
        None,
    }
    replay(mixed)
    assert page.evaluate(
        """async d=>{
      for(const mutate of [q=>q.schema="moji-nibs-edit-5",q=>delete q.press.craft,
          q=>q.press.craft.model="old",q=>q.press.craft.worker="old",q=>q.press.rows=[["木",70,"craft"]],
          q=>q.press.rows=[["木",100,"edge"]],q=>q.press.rows.push(q.press.rows[0])]){
        const bad=structuredClone(d);mutate(bad);
        try{await openProject(bad);return false}catch{}
      }
      return true;
    }""",
        mixed,
    )
    print(
        "pass craft, desktop and narrow displays, mixed edits, replay and broken model rejection",
        flush=True,
    )

    hit("openSource")
    page.locator("#faceKind").select_option("0")
    page.locator("#faceInput").set_input_files(fonts(ROOT)["BIZUDMincho-Bold"])
    expect(page.locator("#faceAdopt")).to_be_enabled(timeout=30000)
    expect(page.locator("#faceCraft")).to_be_checked()
    button = page.locator("#faceRows button").first
    button.click()
    reduced = json.loads(download(page, "#faceDownload"))
    button.click()
    hit("faceAdopt")
    page.wait_for_selector("#popup", state="hidden", timeout=40000)
    assert page.evaluate(
        """async reduced=>{
       const sheet=(await craftPacket()).banks["BIZUDMincho-Bold"];
       // V8 builds can differ in the last bit of Math.tan/atan2.
       function close(a,b){
         if(a===b)return true;
         if(typeof a==="number"&&typeof b==="number")return Math.abs(a-b)<1e-10;
         if(!a||!b||typeof a!=="object"||typeof b!=="object")return false;
         return Object.keys(a).length===Object.keys(b).length&&Object.keys(a).every(k=>close(a[k],b[k]));
       }
       const short=reduced.sample.craft.sheet;
       return hand().id==="local"&&close(sheet,hand().craft.sheet)&&
         sheet.serifs.list.length>short.serifs.list.length&&close(sheet.risers,short.risers);
    }""",
        reduced,
    )
    hit("craftDemo")
    expect(page.locator("#craftStyle")).to_have_value("local")
    page.wait_for_selector("#craftView", timeout=40000)
    expect(page.locator("#craftShelf figure")).to_have_count(3)
    hit("craftOne")
    sample = save()
    assert "craft" in sample["reference"]["sample"]
    replay(sample)
    assert page.evaluate(
        """async d=>{
      for(const mutate of [q=>delete q.sheet.fold,q=>q.sheet.serifs.list[0][1]=1e12,
           q=>q.sheet.risers.list[0].pop(),q=>q.sheet.quills[3].n=4,
           q=>q.sheet.panels[1].values=[],q=>q.sheet.gain=[888],q=>q.parser="bad"]){
        const bad=structuredClone(d);mutate(bad.reference.sample.craft);
        try{await openProject(bad);return false}catch{}
      }
      return true;
    }""",
        sample,
    )
    print("pass local craft card, deselection, replay and schema bounds", flush=True)
    reload()


def inspect_words(page, folder):
    """Exercise the balanced trial with artificial data. No human votes."""
    from tip_verify import download

    def hit(key):
        page.locator("#" + key).click()

    page.set_viewport_size({"width": 320, "height": 740})
    hit("craftBlind")
    expect(page.locator("#craftStudy")).to_have_value("BIZUDMincho-Bold")
    hit("craftStart")
    expect(page.locator("[data-option]")).to_have_count(3, timeout=60000)
    assert page.locator("#blind").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
    assert page.evaluate("""()=>{
      const {pairs,cards,items}=craftSession;
      const glyphs=items.map(q=>q.word).join("");
      return new Set(glyphs).size===32&&Array.from(glyphs).every(c=>!tipsData.craft.letters.includes(c))&&
        items.every((q,i)=>cards[i][+q.left]===pairs[i][0]&&cards[i][+!q.left]===pairs[i][1]&&
          q.same===(pairs[i][1]===pairs[i][0])&&cards[i].every(c=>c.split("<svg").length===3));
    }""")
    page.locator("[data-option='0']").click()
    hit("blindClose")
    hit("craftBlind")
    hit("craftResume")
    expect(page.locator("#questions")).to_contain_text("2 / 16")
    hit("previous")
    for j in range(16):
        assert "新案" not in page.locator("#questions").inner_text()
        page.locator(f"[data-option='{j % 3}']").click()
    expect(page.locator("#craftReview article")).to_have_count(16)
    data = json.loads(download(page, "#craftVoteSave"))
    assert data["schema"] == "moji-nibs-craft-study-1" and data["condition"] == "finished-words"
    assert len(data["answers"]) == len(data["items"]) == 16
    assert len(Counter((q["kind"], q["left"], q["small"]) for q in data["items"])) == 16
    assert [q["choice"] for q in data["answers"]] == [j % 3 for j in range(16)]
    assert all(
        (a["px"] == 22) == k["small"] for k, a in zip(data["items"], data["answers"], strict=True)
    )
    values = [
        int(v)
        for v in page.locator("#craftTally tbody tr").first.locator("td").all_text_contents()
    ]
    assert sum(values) == 16 and values[2] == 5 and values[3] == 0
    hit("craftAgain")
    hit("blindClose")
    page.set_viewport_size({"width": 1280, "height": 840})
    print("pass synthetic balanced full-word trial and resume", flush=True)
