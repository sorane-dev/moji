"""Test the offline CFF editor in a real browser, including font round trips."""

import argparse
from base64 import b64encode
import io
import json
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

from fontTools.pens.recordingPen import RecordingPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.sfnt import calcChecksum
import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright
import uharfbuzz as hb

from cubic import build_otf
from form_viewer import sources
from native_draft import replay
from print_data import Face
from sources import ROOT, hash_of


def steps(f, cp):
    # FontTools combines collinear vertical / horizontal commands in Type2.
    # Remove a point only if it is on the segment between its neighbors.
    p = RecordingPen()
    f.getGlyphSet()[f.getBestCmap()[cp]].draw(p)
    out = []
    for key, pts in p.value:
        if key == "lineTo" and out:
            end = pts[0]
            if out[-1][1][-1] == end:
                continue
            while len(out) >= 2 and out[-1][0] == "lineTo":
                u = out[-2][1][-1]
                v = out[-1][1][-1]
                if not (
                    (v[0] - u[0]) * (end[1] - u[1]) == (v[1] - u[1]) * (end[0] - u[0])
                    and all(min(a, b) <= c <= max(a, b) for a, b, c in zip(u, end, v, strict=True))
                ):
                    break
                out.pop()
        out.append((key, pts))
    return out


def shaping(path, text):
    f = hb.Font(hb.Face(path.read_bytes()))
    assert f.face.upem == 1000
    for direction in ("ltr", "ttb"):
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        buf.direction = direction
        hb.shape(f, buf)
        assert len(buf.glyph_infos) == len(text) and all(i.codepoint for i in buf.glyph_infos)
        advances = [(i.x_advance, i.y_advance) for i in buf.glyph_positions]
        assert advances == ([(1000, 0)] if direction == "ltr" else [(0, -1000)]) * len(text)


def compare(path, ref, text):
    raw = path.read_bytes()
    assert calcChecksum(raw) == 0xB1B0AFBA
    shaping(path, text)
    with TTFont(path, checkChecksums=2) as a, TTFont(ref) as b:
        for tag in a.keys()[1:]:
            a[tag]
        assert set(a.getBestCmap()) == set(map(ord, text + " "))
        assert a.getBestCmap() == b.getBestCmap()
        assert len(a["CFF "].cff.topDictIndex[0].CharStrings.charStrings) == len(text) + 2
        assert a["maxp"].numGlyphs == len(text) + 2
        assert "Open Font License" in a["name"].getDebugName(13)
        assert "Adobe" in a["name"].getDebugName(0)
        assert a["name"].getDebugName(6) == a["CFF "].cff.fontNames[0]
        for k in ("vmtx", "hmtx"):
            assert a[k].metrics == b[k].metrics, (
                path,
                k,
                [(c, a[k].metrics[c], v) for c, v in b[k].metrics.items() if a[k].metrics[c] != v],
            )
        for c in text:
            assert steps(a, ord(c)) == steps(b, ord(c)), (path, c)
    worst = 0.0
    for size in (32, 128, 256, 512):
        u, v = Face(path, size), Face(ref, size)
        for c in text:
            x = u.draw(c)
            y = v.draw(c)
            assert x.max() > 100
            error = np.abs(x.astype(float) - y).mean() / 255.0
            worst = max(worst, error)
            assert error < 0.00003, (size, path, c, error)
    return worst


def loadfont(page, path):
    # In particular exercise the browser's OpenType Sanitizer.
    status = page.evaluate(
        """async s=>{
        const f=new FontFace('Review',Uint8Array.from(atob(s),x=>x.charCodeAt(0)));
        await f.load();
        return f.status;
    }""",
        b64encode(path.read_bytes()).decode(),
    )
    assert status == "loaded"


def take(page, id, path):
    with page.expect_download() as ev:
        page.locator("#" + id).click()
    ev.value.save_as(path)
    return path


def test(root, tmp, source, chrome):
    with sync_playwright() as api:
        browser = api.chromium.launch(executable_path=chrome, headless=True, args=["--disable-gpu"])
        tab = browser.new_page(viewport={"width": 1250, "height": 950}, accept_downloads=True)
        tab.set_default_timeout(7000)
        errors = []
        tab.on("pageerror", lambda exc: errors.append(str(exc)))
        tab.on(
            "request",
            lambda r: errors.append(r.url[:60]) if r.url.startswith(("http:", "https:")) else None,
        )
        tab.goto(source.resolve().as_uri())
        tab.wait_for_selector("#letters button")
        thumb = tab.locator("#letters button")
        worst = 0.0
        count = 0
        records = []
        for j, (name, v) in enumerate(sources(root)):
            data = json.loads((v.out / "recipe.json").read_text())
            records.append(data)
            if tab.locator("#style").input_value() != v.style:
                tab.select_option("#style", v.style)
                tab.wait_for_selector("#space[aria-busy=false]")
            tab.select_option("#groupSelect", str(j % (tab.locator("#groupSelect option").count())))
            tab.wait_for_selector("#space[aria-busy=false]")
            assert tab.locator("#batchText").text_content() == v.text
            assert thumb.count() == len(v.text)
            file = take(tab, "font", tmp / f"set-{j}.otf")
            loadfont(tab, file)
            err = compare(file, v.out / data["font"], v.text)
            worst = max(worst, err)
            count += len(v.text)
            print(j, name, v.style, len(v.text), round(err, 7), flush=True)
        tab.select_option("#style", "mincho")
        tab.wait_for_selector("#space[aria-busy=false]")
        tab.select_option("#groupSelect", "0")
        tab.wait_for_selector("#space[aria-busy=false]")
        # A motion and a scale, a manually shifted mark, and a substitution.
        for key, value in (("axis", 63), ("scale", -11), ("move", 17)):
            slider = tab.locator(f'#controls [data-kind="{key}"][type=number]').first
            slider.fill(str(value))
            slider.press("Tab")
        thumb.nth(5).click()
        tab.locator("#picker button").nth(1).click()
        tab.check("#island")
        tab.select_option("#ringChoice", "1")
        tab.keyboard.press("Shift+ArrowLeft")
        tab.locator("#omit").click()
        tab.locator("#undo").click()
        tab.locator("#redo").click()
        thumb.nth(1).click()
        tab.locator("#alts button").nth(1).click()
        initial = records[0]
        report = take(tab, "zip", tmp / "now.zip")
        edited = tmp / "draft.otf"
        with zipfile.ZipFile(report) as z:
            assert (
                z.testzip() is None and len([n for n in z.namelist() if n.endswith(".svg")]) == 12
            )
            assert "OPEN FONT LICENSE" in z.read("NotoSerifCJK-OFL.txt").decode().upper()
            assert "Adobe" in z.read("NotoSansCJK-OFL.txt").decode()
            assert Image.open(io.BytesIO(z.read("field.png"))).size == (1152, 384)
            for name in z.namelist():
                if name.endswith(".svg"):
                    ElementTree.fromstring(z.read(name))
            edited.write_bytes(z.read(next(n for n in z.namelist() if n.endswith(".otf"))))
            obj = json.loads(z.read("edits.json"))
        assert obj["edits"]["図"][1]["hidden"] == [1] and obj["edits"]["杜"][0]["axis"][0] == 63
        assert obj["edits"]["蓋"][0]["choice"] == 1
        shapes = {}
        for row in initial["values"]:
            changes = obj["edits"].get(row["char"], [None] * len(row["layers"]))
            shapes[row["assignment"]] = [
                r for p, e in zip(row["layers"], changes, strict=True) for r in replay(p, e)
            ]
        ref = tmp / "model.otf"
        ref.write_bytes(build_otf(shapes))
        loadfont(tab, edited)
        delta = compare(edited, ref, initial["text"])
        worst = max(worst, delta)
        rec = take(tab, "save", tmp / "edits.json")
        assert json.loads(rec.read_text()) == obj
        tab.reload()
        tab.wait_for_selector("#letters button")
        tab.locator("#file").set_input_files(rec)
        tab.wait_for_selector('#stats:has-text("3 字を調整")')
        assert take(tab, "font", tmp / "copy.otf").read_bytes() == edited.read_bytes()
        obj["edits"]["杜"][0]["stamp"] = "different"
        rec.write_text(json.dumps(obj))
        tab.locator("#file").set_input_files(rec)
        tab.wait_for_selector("#flash.caution")
        assert take(tab, "font", tmp / "rejected.otf").read_bytes() == edited.read_bytes()
        for w in (320, 375, 702, 994, 1200):
            tab.set_viewport_size({"width": w, "height": 960})
            assert tab.evaluate("document.documentElement.scrollWidth") <= w
        assert not errors, errors
        browser.close()
    return dict(
        sha=hash_of(source),
        sets=len(records),
        count=count,
        edited=len(initial["text"]),
        sizes=[32, 128, 256, 512],
        maximum_mae=worst,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--source", type=Path, default=Path("presets/ink-lab/forms.html"))
    p.add_argument("--chrome", default="/usr/bin/google-chrome")
    a = p.parse_args()
    with TemporaryDirectory() as temp:
        result = test(a.root, Path(temp), a.source, a.chrome)
    print(result)
    (a.root / "form-viewer/check.json").write_text(json.dumps(result, indent=1) + "\n")
