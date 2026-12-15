"""Exercise the print dialog, per-slot overrides and round trips without a network."""

from argparse import ArgumentParser
from csv import DictReader
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree
from zipfile import ZipFile

from fontTools.ttLib import TTFont

from panel_context import write
from proof_bank import FOLDER
from sources import ROOT, hash_of
from verify_field import browser
from verify_syllable_ui import check, control, record
from verify_syllables import connect


def print_test(q, folder, tmp):
    errors = []
    q.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)

    def click(name):
        q.locator("#" + name).click()

    def save(key):
        with q.expect_download(timeout=45000) as result:
            click(key)
        path = tmp / result.value.suggested_filename
        result.value.save_as(path)
        return path

    def shown():
        return q.locator("#ink").get_attribute("d")

    q.evaluate("switchTo('て',true)")
    before = shown()
    click("openPress")
    q.locator("#impression[open]").wait_for()
    assert "要確認" in q.locator("#pressBefore").inner_text()
    assert "要確認" not in q.locator("#pressAfter").inner_text()
    click("pressZoom")
    click("pressThreshold")
    click("pressNext")
    click("pressPrev")
    assert q.locator("#pressGlyph option:checked").inner_text().startswith("て")
    click("pressThreshold")
    click("pressScan")
    q.locator("#pressQueue:visible").wait_for(timeout=45000)
    notes = q.locator("#pressTally").inner_text()
    q.screenshot(path=folder / "proof.png")
    overs = []
    for w in (1024, 862, 768, 610, 450, 390, 375, 320):
        q.set_viewport_size(dict(width=w, height=808))
        overs.append(
            q.evaluate(
                "()=>{const q=el('impression');return Math.max(q.scrollWidth-q.clientWidth,document.documentElement.scrollWidth-innerWidth)}"
            )
        )
    print(notes, overs, flush=True)
    assert max(overs) == 0
    q.set_viewport_size(dict(width=1240, height=980))
    edited = save("pressSvg")
    first = edited.read_bytes()
    click("pressUse")
    assert not q.locator("#pressUse").is_checked()
    raw = save("pressSvg")
    ElementTree.parse(raw)
    assert first != raw.read_bytes()
    path = save("pressZip")
    otf = save("pressOTF")
    original = otf.read_bytes()
    with ZipFile(path) as z:
        assert z.testzip() is None
        assert original == z.read(otf.name)
        jobs = z.read("kana.json")
        assert json.loads(jobs) == json.loads(record(q))
        assert "Training-OFL.txt" in z.namelist()
        table = list(DictReader(StringIO(z.read("press.tsv").decode()), delimiter="\t"))
        assert len(table) == 369
        use = sum(int(t["Corrected"]) for t in table)
        assert use > 0 and all(t["Corrected"] == "0" for t in table if int(t["GID"]) == 58)
        assert z.read("svg/0058-U+3066.svg") == raw.read_bytes()
        for item in z.namelist():
            if item.endswith(".svg"):
                ElementTree.fromstring(z.read(item))
    with TTFont(otf, checkChecksums=2) as f:
        n = len(f.getGlyphOrder())
        assert n == 374 and "GSUB" in f
    print(n, use, flush=True)
    click("pressClose")
    assert shown() == before
    click("export")
    base = save("otfOnly")
    assert base.read_bytes() != original
    click("dismiss")
    click("openPress")
    click("pressUse")
    q.locator('[data-plan="fine"]').click()
    click("pressScan")
    click("pressStop")
    q.locator("#pressMessage").get_by_text("中止", exact=False).wait_for(timeout=15000)
    click("pressClose")
    q.set_input_files("#jsonFile", dict(name="job.json", mimeType="application/json", buffer=jobs))
    q.get_by_text("編集データを復元しました。", exact=True).wait_for()
    click("openPress")
    assert not q.locator("#pressUse").is_checked()
    assert q.locator('[data-plan="book"]').get_attribute("aria-pressed") == "true"
    assert save("pressOTF").read_bytes() == original
    assert not errors, errors
    return dict(glyphs=n, corrected=use, notes=notes, overflow=overs, sha=hash_of(otf))


def main(root, page, chrome):
    with TemporaryDirectory() as place, browser(chrome) as b:
        tmp = Path(place)
        folder = root / FOLDER
        context = b.new_context(
            offline=True, accept_downloads=True, viewport=dict(width=1240, height=980)
        )

        def tab():
            q = context.new_page()
            q.set_default_timeout(9000)
            errors = connect(q, page)
            return q, errors

        q, errors = tab()
        try:
            copy = print_test(q, folder, tmp)
            assert not errors, errors
            q.close()
            q, errors = tab()
            source = check(q, root, tmp)
            assert not errors, errors
            q.close()
            q, errors = tab()
            source["overflow"] = control(q, errors)
            assert max(source["overflow"]) == 0 and not errors
        except Exception:
            print(errors, q.locator("#pressMessage").inner_text(), flush=True)
            q.screenshot(path=folder / "failed.png")
            raise
        write(folder / "ui.json", dict(page=hash_of(page), print=copy, source=source))
        print(copy, source)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--page", type=Path, default=ROOT / FOLDER / "syllables.html")
    p.add_argument("--chrome", default="/usr/bin/google-chrome")
    main(**vars(p.parse_args()))
