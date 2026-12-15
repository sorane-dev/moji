"""Test hidden letters, undo/redo, cancellation and exported retry events."""

from argparse import ArgumentParser
from base64 import b64encode
from json import loads, dumps
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from panel_context import write, read_json, PLATES
from ribbon_pack import OUT
from ribbon_external import trial
from sources import ROOT, hash_of
from verify_field import browser
from verify_ribbon_ui import inspect
from verify_proof_ui import print_test
from verify_syllable_ui import control, record
from verify_syllables import connect


def controls(q, folder, temp, root):
    def hit(key):
        q.locator("#" + key).click()

    def proof():
        hit("tryHand")
        q.locator("#checkBody:not([hidden])").wait_for()

    def close():
        hit("checkClose")
        q.locator("#checkHand").wait_for(state="hidden")

    def reload(doc):
        q.set_input_files(
            "#jsonFile",
            dict(name="job.json", mimeType="application/json", buffer=dumps(doc).encode()),
        )
        q.get_by_text("編集データを復元しました。", exact=True).wait_for()

    def drawing():
        return q.locator("#ink").get_attribute("d")

    def save(button):
        with q.expect_download(timeout=65000) as e:
            hit(button)
        dl = e.value
        path = temp / dl.suggested_filename
        dl.save_as(path)
        return path

    original = record(q)
    initial = drawing()
    hit("tryHand")
    close()
    assert initial == drawing() and record(q) == original
    proof()
    q.screenshot(path=folder / "check.png")
    assert q.locator("#checkList button").count() == 16
    assert q.locator("#checkChoice option").count() == 11
    best = q.locator("#checkChoice").input_value()
    assert best == "7"
    rates = q.locator(".fitRate dd").all_text_contents()
    q.locator("#checkList button").first.click()
    assert q.locator("#checkGroup").text_content().startswith("あ")
    q.select_option("#checkChoice", "0")
    assert "外し" in q.locator("#checkDesign").text_content()
    hit("checkBest")
    assert q.locator("#checkChoice").input_value() == best
    overs = []
    for width in [1366, 1024, 860, 768, 610, 390, 375, 320]:
        q.set_viewport_size(dict(width=width, height=840))
        overs.append(
            q.evaluate(
                "Math.max(el('checkHand').scrollWidth-el('checkHand').clientWidth,document.documentElement.scrollWidth-innerWidth)"
            )
        )
    assert max(overs) == 0
    q.set_viewport_size(dict(width=1240, height=988))
    hit("checkApply")
    updated = record(q)
    applied = drawing()
    assert applied != initial and q.evaluate("focusState().strokes.layout===0.5")
    hit("undo")
    assert initial == drawing() and original == record(q)
    hit("redo")
    assert applied == drawing() and updated == record(q)
    q.select_option("#set", "kanji")
    hit("tryHand")
    q.locator("#checkMessage").get_by_text("2字以上", exact=False).wait_for()
    assert not q.locator("#checkBody").is_visible()
    close()
    q.select_option("#set", "four")
    proof()
    assert q.locator("#checkList button").count() == 4
    close()
    reload(loads(updated))
    assert applied == drawing() and updated == record(q)
    print("Reference check", rates, overs, flush=True)
    for _, name, images, _ in trial(root):
        if name == "Kapakana[wght]":
            break
    doc = loads(original)
    doc["hand"] = {
        c: b64encode(ink.tobytes()).decode() for c, ink in zip(PLATES["kana"], images, strict=True)
    }
    doc["letter"] = "メ"
    q.evaluate("message('...')")
    reload(doc)
    amount = q.evaluate("shown().recovered")
    assert 0 < amount < 1 and q.evaluate("penMotion.writer.valid(shown(),shown().x)")
    hit("export")
    bundled = save("zipAll")
    with ZipFile(bundled) as f:
        assert f.testzip() is None
        table = f.read("check.tsv").decode()
        events = [s for s in table.splitlines() if "RETRY " in s]
        assert len(events) == 1 and "U+30E1" in events[0]
        assert "メ 91%" in f.read("README.txt").decode()
        otf = f.read(next(n for n in f.namelist() if n.endswith(".otf")))
    file = temp / "check.otf"
    file.write_bytes(otf)
    hit("dismiss")
    print("Retry", amount, events, flush=True)
    return dict(
        best=int(best), values=rates, rate=amount, events=events, sha=hash_of(file), overflow=overs
    )


def main(root, source, chrome):
    folder = root / OUT / "adapted"
    folder.mkdir(exist_ok=True)
    page = source or root / OUT / "coach.html"
    with TemporaryDirectory() as t, browser(chrome) as b:
        temp = Path(t)
        context = b.new_context(viewport=dict(width=1240, height=988), accept_downloads=True)
        context.set_offline(True)
        q = context.new_page()
        q.set_default_timeout(50000)
        errors = connect(q, root / "proof-bank/syllables.html")
        q.locator("[data-profile='1']").click()
        legacy = loads(record(q))
        previous = connect(q, page)
        report = inspect(q, folder, temp, legacy)
        report["all"] = control(q, errors)
        assert max(report["all"]) == 0
        q.set_viewport_size(dict(width=1240, height=988))

        def show(n):
            q.goto(page.absolute().as_uri() + "?profile=" + str(n))
            q.locator("body#ready").wait_for(state="attached")

        show(3)
        fit = controls(q, folder, temp, root)
        show(2)
        report["press"] = print_test(q, folder, temp)
        assert not errors and not previous, (errors, previous)
        assert report == read_json(root / OUT / "session.json")["inspection"]
        context.close()
    write(root / OUT / "coaching.json", dict(page=hash_of(page), controls=fit, test=report))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--source", type=Path)
    p.add_argument("--chrome", default="/usr/bin/google-chrome")
    main(**vars(p.parse_args()))
