"""Exercise the standalone composer including edit and ZIP round trips."""

from argparse import ArgumentParser
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree
from zipfile import ZipFile

import numpy as np

from cubic import build_otf, draw
from fontTools.pens.recordingPen import RecordingPen
from fontTools.svgLib.path import parse_path
from loop_data import reconstruct
from portable_pair import PAGE
from rays_inventory import Inventory
from sources import ROOT, hash_of
from verify_field import browser
from verify_forms import take, compare, loadfont


def verify_archive(page, stock, folder, path):
    with ZipFile(path) as z:
        assert z.testzip() is None
        curves = json.loads(z.read("curves.json"))
        assert curves["format"] == "ink-lab-curves/1"
        raw = z.read("edit.json")
        d = json.loads(raw)
        assert d["style"] == stock.style and d["stamp"][stock.style] == stock.meta["sha"]
        assert "BabelStone" in z.read("IDS.txt").decode()
        for family in ("Sans", "Serif"):
            assert b"OPEN FONT LICENSE" in z.read("Noto" + family + "CJK-OFL.txt").upper()
        font = folder / "pair.otf"
        (title,) = [p for p in z.namelist() if p.endswith(".otf")]
        font.write_bytes(z.read(title))
        loadfont(page, font)
        shapes = {}
        for item, coords in zip(d["drafts"], d["positions"], strict=True):
            pair = stock.pair(item["op"] + item["a"] + item["b"], item["choice"])
            cp = item["cp"]
            export = curves["rows"][len(shapes)]
            assert export["cp"] == cp
            assert curves["style"] == d["style"]
            portable = np.concatenate(
                [
                    np.c_[np.array(pos).reshape(-1, 2), p.data[:, 2] & 3]
                    for p, pos in zip(pair, coords, strict=True)
                ]
            )
            assert np.array_equal(portable.ravel(), export["points"])
            outline = shapes[cp] = []
            doc = ElementTree.fromstring(z.read(f"svg/U+{cp:04X}.svg"))
            assert len(doc) == 2 and doc.attrib["viewBox"] == "0 0 1000 1000"
            for source, part, path in zip(pair, coords, doc, strict=True):
                flags = source.data[:, 2]
                xy = np.asarray(part).reshape(-1, 2)
                assert len(flags) == len(xy)
                start = 0
                fragments = []
                for end in np.flatnonzero(flags & 2) + 1:
                    fragments.append(reconstruct(xy[start:end], flags[start:end] & 1))
                    start = end
                outline.extend(fragments)
                expected = RecordingPen()
                draw(fragments, expected, False, True)
                actual = RecordingPen()
                parse_path(path.attrib["d"], actual)

                # The SVG parser explicitly closes the last line in a ring.
                def close(v):
                    p = []
                    for k, q in v.value:
                        if k == "moveTo":
                            first = q
                        if k == "closePath" and p and p[-1][1][-1:] != first:
                            p.append(("lineTo", first))
                        p.append((k, q))
                    return p

                assert close(actual) == close(expected)
        ref = folder / "proof.otf"
        ref.write_bytes(build_otf(shapes, preserve=True))
        diff = compare(font, ref, "".join(map(chr, shapes)))
        return raw, dict(
            hash=hash_of(font), bytes=font.stat().st_size, characters=list(shapes), diff=diff
        )


def exercise(page, root, tmp, source):
    page.set_default_timeout(12000)
    page.on("dialog", lambda dialog: dialog.accept())
    page.goto(source.resolve().as_uri())
    page.wait_for_selector("#bench[aria-busy=false]")
    assert page.locator("#formula").text_content().startswith("杜")
    for width in [320, 375, 390, 715, 768, 1024, 1200, 1440]:
        page.set_viewport_size(dict(width=width, height=960))
        assert page.evaluate("document.body.scrollWidth<=innerWidth"), width
    page.fill("#many", "杜松桜樺飴蓋")
    page.click("#addMany")
    assert page.locator("#cards button").count() == 6
    page.click("[data-view=nodes]")
    page.locator("#knots rect").first.click(force=True)
    assert page.evaluate("focus") >= 0
    page.keyboard.press("Shift+ArrowDown")
    page.fill("#dxVal", "12")
    page.press("#dxVal", "Tab")
    page.click("#carry summary")
    page.click("#transfer")
    page.click("#keep")
    assert page.evaluate("items().map(t=>t.edits[0].dx)") == [12, 12, 12, 12, 0, 0]
    page.click("#undo")
    assert page.evaluate("items()[0].edits[0].dx") == 0
    page.click("#redo")
    assert page.evaluate("items()[0].edits[0].dx") == 12
    page.fill("#request", "⿰木石")
    page.click("#lookup button")
    assert page.locator("#category").text_content() == "私用字"
    page.click("[data-level='140']")
    page.locator("#choices0 button").nth(1).click()
    assert page.locator("#strength").input_value() == "140"
    page.click("#keep")
    page.check("#tategaki")
    page.check("#invert")
    archive = take(page, "download", tmp / "proof.zip")
    raw, stats = verify_archive(page, Inventory(root, "mincho"), tmp, archive)
    d = json.loads(raw)
    assert d["drafts"][0]["edits"][0]["offsets"] and d["drafts"][-1]["choice"] == [1, 0]
    assert stats["characters"][-1] == 0xE000
    page.click("#remove")

    def put(doc):
        page.locator("#file").set_input_files(
            dict(name="edit.json", mimeType="application/json", buffer=doc)
        )

    put(raw)
    page.wait_for_selector('#status:text("編集記録")')
    again = take(page, "download", tmp / "again.zip")
    assert archive.read_bytes() == again.read_bytes()
    d["drafts"][0]["choice"] = [100, 0]
    put(json.dumps(d).encode())
    page.wait_for_selector("#status.bad")
    assert page.locator("#cards button").count() == 7
    page.click("[data-style=gothic]")
    assert page.locator("#cards button").count() == 0
    page.click('[data-op="⿱"]')
    page.fill("#key0", "艹")
    page.fill("#key1", "盍")
    page.click("#apply")
    assert "⿱艹盍" in page.locator("#formula").text_content()
    page.click("#matches button:text-is('蓋')")
    page.click("#keep")
    page.click("[data-view=diff]")
    page.fill("#request", "⿰木土")
    page.click("#lookup button")
    page.fill("#point", "U+F0001")
    page.click("#keep")
    path = take(page, "download", tmp / "other.zip")
    _, extra = verify_archive(page, Inventory(root, "gothic"), tmp, path)
    assert extra["characters"] == [ord("蓋"), 0xF0001]
    page.click("[data-style=mincho]")
    assert page.locator("#cards button").count() == 7
    return dict(mincho=stats, gothic=extra, roundtrip=hash_of(again))


def run(root, source, chrome, out):
    with browser(chrome) as b, TemporaryDirectory() as tmp:
        q = b.new_page(accept_downloads=True)
        q.context.set_offline(True)
        errors = []
        q.on("pageerror", lambda e: errors.append(str(e)))
        q.on(
            "request",
            lambda r: errors.append(r.url[:60]) if r.url.startswith(("https:", "http:")) else None,
        )
        result = exercise(q, root, Path(tmp), source)
        assert not errors, errors
        result.update(file=hash_of(source), chrome=b.version)
        print(result)
        if out:
            out.parent.mkdir(exist_ok=True, parents=True)
            out.write_text(json.dumps(result, indent=1) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--source", type=Path, default=PAGE)
    p.add_argument("--chrome", default="/usr/bin/google-chrome")
    p.add_argument("--out", type=Path)
    run(**vars(p.parse_args()))
