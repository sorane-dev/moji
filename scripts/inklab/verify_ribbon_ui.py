"""Exercise all changes in the offline desktop using Chrome with no network."""

from argparse import ArgumentParser
from json import loads, dumps
from pathlib import Path
from tempfile import TemporaryDirectory

from panel_context import write
from ribbon_pack import OUT
from sources import ROOT, hash_of
from verify_field import browser
from verify_proof_ui import print_test
from verify_syllables import connect
from verify_syllable_ui import record, control


def inspect(q, folder, temp, legacy):
    def hit(query):
        q.locator(query).first.click()

    def paper():
        return q.locator("#ink").get_attribute("d")

    def slide(id, x):
        q.locator("#" + id).evaluate(
            """(el,v)=>{
          el.value=v;
          for(const name of ["input","change"])el.dispatchEvent(new Event(name,{bubbles:true}));
        }""",
            x,
        )

    def file(doc):
        q.set_input_files(
            "#jsonFile",
            dict(name="case.json", mimeType="application/json", buffer=dumps(doc).encode()),
        )

    def notice(text):
        q.locator("#notice").get_by_text(text, exact=False).wait_for()

    def save(id):
        with q.expect_download() as dl:
            hit("#" + id)
        path = temp / dl.value.suggested_filename
        dl.value.save_as(path)
        return path

    assert q.evaluate("mode==='stroke'&&planState.profile===1&&shown().analysis.status.cut")
    original = paper()
    assert q.locator(".rIndex button").count() >= 3
    first = q.locator(".rRefs button").first.text_content()
    assert first[0] == "き", first
    assert q.evaluate("shown().analysis.requests[0].top[0].every(x=>x.ref.c!==letter)")
    values = q.locator(".rValues dd").all_text_contents()
    assert values[0] != values[-1] and float(values[-1].rstrip("°")) == 0
    q.screenshot(path=folder / "design.png")
    hit(".rRefs button")
    assert q.locator("#paper").input_value() == first[0]
    q.keyboard.press("Escape")
    hit("#rLook button")
    before = paper()
    assert before != original
    hit("#rLook button:last-child")
    assert paper() == original
    hit("#rTrace")
    assert q.locator(".rMark").count() == 0 and paper() == original
    hit("#rTrace")
    hit(".rMark:nth-last-child(1)")
    assert q.evaluate("rIndex(shown())===shown().analysis.requests.length-1")
    hit(".rIndex button")
    assert q.evaluate("rIndex(shown())===0")
    hit("#rKeep")
    assert not q.locator("#rKeep").is_checked() and paper() != original
    hit("#undo")
    assert paper() == original
    hit("#rTrait button:nth-child(3)")
    assert q.evaluate("rTrait") == 6
    slide("rNudge", 70)
    new = paper()
    assert new != original
    hit("#undo")
    assert paper() == original
    hit("#redo")
    assert paper() == new
    hit("#rTools summary")
    hit("#rRelease")
    assert paper() != new and not q.evaluate("shown().analysis.status.cut")
    slide("rlayout", 76)
    assert q.evaluate("focusState().strokes.layout") == 0.76
    hit("#rStraight")
    assert not q.evaluate("focusState().strokes.straight")
    drawn = paper()
    backup = record(q)
    data = loads(backup)
    assert loads(save("saveWork").read_text()) == data
    assert data["format"] == "ink-lab-ribbons/1"
    assert data["config"]["strokes"]["changes"]
    hit("#rOn")
    assert paper() == before
    file(data)
    notice("復元しました")
    assert record(q) == backup and paper() == drawn
    for bad in ["revision", "range", "key", "length", "type", "legacy"]:
        doc = loads(backup)
        cfg = doc["config"]["strokes"]
        changes = cfg["changes"]
        group = next(iter(changes.values()))
        axes = next(iter(group.values()))
        if bad == "revision":
            doc["reader"] = "unknown"
        if bad == "range":
            axes[1] = -1.01
        if bad == "key":
            changes["nonexistent.98"] = group.copy()
        if bad == "length":
            axes.pop()
        if bad == "type":
            cfg["axis"] = "1"
        if bad == "legacy":
            doc["format"] = "ink-lab-kana/v2"
        q.evaluate("message('check')")
        file(doc)
        notice("編集記録の版")
        assert paper() == drawn and record(q) == backup
    file(legacy)
    notice("復元しました")
    assert paper() == before and not q.locator("#rOn").is_checked()
    hit("#rOn")
    assert paper() == original
    hit("#lock")
    assert q.locator("[data-mode=stroke]").is_disabled() and paper() == original
    hit("#lock")
    hit("[data-mode=stroke]")
    hit("[data-mode=tip]")
    assert paper() == before
    hit("[data-mode=stroke]")
    assert paper() == original
    print("save/load and prior projects", values, first, flush=True)
    hit("[data-profile='0']")
    assert q.evaluate("shown().analysis.status.cut")
    hit("[data-profile='3']")
    assert not q.evaluate("shown().analysis.status.cut")
    hit("[data-profile='2']")
    for setting in ("kana", "kanji", "four", "both"):
        q.select_option("#set", setting)
        assert q.evaluate(
            "shown().analysis.requests.every(r=>r.top.every(a=>a.every(v=>v.ref.c!==letter)))"
        )
    hit(".rRefs button")
    hit("#removeInk")
    hit("#useHand")
    assert q.evaluate("planState.custom&&Object.keys(planState.custom).length") == 31
    prior = record(q)
    custom = paper()
    hit("#undo")
    file(loads(prior))
    notice("復元しました")
    assert paper() == custom and prior == record(q)
    q.evaluate("switchTo('が')")
    assert q.locator("[data-mode=stroke]").is_disabled()
    hit("[data-profile='1']")
    q.evaluate("switchTo('さ')")
    hit("[data-mode=stroke]")
    spans = []
    for w in (1366, 1024, 860, 768, 610, 390, 375, 320):
        q.set_viewport_size(dict(width=w, height=808))
        spans.append(
            q.evaluate("""Math.max(document.documentElement.scrollWidth-innerWidth,
          ...[...document.querySelectorAll('.rRefs button,#tabs button,#rTrait button')].map(e=>e.scrollWidth-e.clientWidth))""")
        )
    print("layout", spans, flush=True)
    assert max(spans) == 0
    return dict(
        measurement=values,
        first=first,
        forms=len(data["config"]["strokes"]["changes"]),
        invalid=6,
        overflow=spans,
    )


def main(root, source, chrome, skip_print):
    folder = root / OUT
    page = source or folder / "mixture.html"
    with TemporaryDirectory() as directory, browser(chrome) as b:
        temp = Path(directory)
        context = b.new_context(viewport=dict(width=1240, height=988), accept_downloads=True)
        context.set_offline(True)
        q = context.new_page()
        q.set_default_timeout(25000)
        errors = connect(q, root / "proof-bank/syllables.html")
        q.locator("[data-profile='1']").click()
        legacy = loads(record(q))
        errors2 = connect(q, page)
        info = inspect(q, folder, temp, legacy)
        info["all"] = control(q, errors)
        assert not errors and not errors2 and max(info["all"]) == 0
        if not skip_print:
            q.set_viewport_size(dict(width=1240, height=980))
            q.goto(page.absolute().as_uri() + "?profile=2")
            q.locator("body#ready").wait_for(state="attached")
            assert q.evaluate("planState.profile===2&&focusState().strokes.on")
            info["press"] = print_test(q, folder, temp)
        assert not errors and not errors2
        context.close()
    write(
        folder / ("session" + ("-short" if skip_print else "") + ".json"),
        dict(page=hash_of(page), inspection=info),
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--source", type=Path)
    p.add_argument("--chrome", default="/usr/bin/google-chrome")
    p.add_argument("--skip-print", action="store_true")
    main(**vars(p.parse_args()))
