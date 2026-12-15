"""Offline CFF2 writer parity, manual edits, layout and reload checks."""

from argparse import ArgumentParser
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree
from zipfile import ZipFile

from fontTools.ttLib import TTFont
import numpy as np
from playwright.sync_api import sync_playwright

from cut_port import KIT
from sources import ROOT, hash_of
from verify_weight import controls, shape
from verify_forms import take, loadfont


def export(q, tmp):
    path = take(q, "download", tmp / "edit.zip")
    with ZipFile(path) as z:
        assert z.testzip() is None
        raw = z.read("edit.json")
        saved = json.loads(raw)
        assert saved["format"] == "ink-lab-weight/1"
        for name in z.namelist():
            if name.startswith("Sources/"):
                assert b"OPEN FONT LICENSE" in z.read(name).upper()
        (name,) = [k for k in z.namelist() if k.endswith(".otf")]
        (title,) = [k for k in z.namelist() if k.endswith(".svg")]
        svg = ElementTree.fromstring(z.read(title))[0].attrib["d"]
        assert svg == q.locator("#current").get_attribute("d")
        assert title == f"U+{ord(saved['letter']):04X}.svg"
        font = tmp / "edit.otf"
        font.write_bytes(z.read(name))
    loadfont(q, font)
    return saved, font, hash_of(path)


def check_font(folder, file):
    reports = []
    with TTFont(folder / "variable.otf") as a, TTFont(file) as b:
        cmap = a.getBestCmap()
        assert cmap == b.getBestCmap()
        chars = "".join(chr(c) for c in cmap if c != 32)
        weight, clear = b["fvar"].axes
        assert weight.axisTag == "wght" and clear.axisTag == "CNTR"
        end = weight.minValue if weight.maxValue == 400 else weight.maxValue
        for w, g in [(400.0, 100.0), (end, 0.0), (end, 100.0), ((end + 400.0) / 2, 42.0)]:
            loc = dict(wght=w, CNTR=g)
            sa = a.getGlyphSet(location=loc)
            sb = b.getGlyphSet(location=loc)
            vertices = 0
            for name in cmap.values():
                if name == "space":
                    continue
                a0, x = controls(sa[name])
                b0, y = controls(sb[name])
                assert a0 == b0
                np.testing.assert_array_equal(x, y)
                vertices += len(y)
            reports.append(
                dict(
                    position=loc,
                    points=vertices,
                    letters=len(chars),
                    shaped=shape(file, chars, loc),
                )
            )
    return reports


def letter(q, c):
    q.locator("#letter").fill(c)
    q.locator("#choose").click()
    assert q.locator("#mark").inner_text() == c


def editable(q, tmp, folder, payload):
    key = payload["key"]
    letter(q, "お")
    q.locator("[data-mode=edit]").click()
    svg = q.locator("#canvas")
    svg.press("]")
    svg.press("Shift+ArrowLeft")
    q.locator("#status").filter(has_text="手で調整").wait_for()
    q.locator("#undo").click()
    assert q.locator("#reset").is_disabled()
    q.locator("#redo").click()
    assert q.locator("#reset").is_enabled()
    letter(q, "森")
    circ = q.locator("#nodes circle").first.bounding_box()
    u, v = circ["x"] + circ["width"] / 2, circ["y"] + circ["height"] / 2
    q.mouse.move(u, v)
    q.mouse.down()
    q.mouse.move(u + 4, v + 2, steps=4)
    q.mouse.up()
    q.locator("#status").filter(has_text="2字").wait_for()
    q.locator("[data-ratio='0.5'],[data-ratio='.5']").click()
    q.locator("[data-guard='0']").click()
    q.locator("#text").fill("杜図縄 春の雪。")
    q.locator("#tate").check()
    q.locator("#night").check()
    edit, f, stamp = export(q, tmp)
    assert set(edit["edits"]) == {"森", "お"} and edit["edits"]["お"]["0"] == -10
    with TTFont(folder / "variable.otf") as a, TTFont(f) as b:
        cap = a["fvar"].axes[0]
        end = cap.minValue if cap.maxValue == 400 else cap.maxValue
        for w, g in [(400, 0), (400, 100), (end, 0), (end, 100), ((400 + end) / 2, 67)]:
            pos = dict(wght=w, CNTR=g)
            one, two = [z.getGlyphSet(location=pos) for z in (a, b)]
            for code, name in a.getBestCmap().items():
                if code == 32:
                    continue
                src = controls(one[name])[1]
                pred = src.astype(float)
                for i, step in edit["edits"].get(chr(code), {}).items():
                    pred.flat[int(i)] += step * (w - 400) / (end - 400)
                np.testing.assert_allclose(pred, controls(two[name])[1], atol=1.0e-7, rtol=0.0)

    def upload(data):
        q.locator("#file").set_input_files(
            dict(
                name="edit.json",
                mimeType="application/json",
                buffer=json.dumps(data, ensure_ascii=False).encode(),
            )
        )

    q.reload()
    q.locator("#bench[aria-busy=false]").wait_for()
    upload(edit)
    q.locator("#status").filter(has_text="2字").wait_for()
    saved, font, repeated = export(q, tmp)
    assert saved == edit and stamp == repeated
    for bad in [
        dict(stamp="invalid"),
        dict(edits={"森": {"-1": 0}}),
        dict(edits={"森": {"0": 1000}}),
        dict(edits={"__proto__": {}}),
        dict(text="a" * 241),
    ]:
        upload(edit | bad)
        q.locator("#status.bad").wait_for()
        q.locator("#choose").click()
        assert q.locator("#status.bad").count() == 0
    assert export(q, tmp)[2] == stamp
    return dict(
        key=key,
        touched=list(edit["edits"]),
        archive=stamp,
        roundtrip=True,
        invalid=5,
        position=[edit["weight"], edit["gaps"]],
    )


def run(folder, html, chrome):
    errors = []
    report = {}
    with sync_playwright() as api, TemporaryDirectory() as temp:
        tmp = Path(temp)
        browser = api.chromium.launch(executable_path=chrome, headless=True, args=["--disable-gpu"])
        ctx = browser.new_context(
            offline=True, accept_downloads=True, viewport={"width": 1250, "height": 990}
        )
        q = ctx.new_page()
        q.on("pageerror", lambda e: errors.append(str(e)))
        q.on("request", lambda req: errors.append(req.url) if req.url.startswith("http") else None)
        q.set_default_timeout(12000)
        q.goto(html.resolve().as_uri())
        q.locator("#bench[aria-busy=false]").wait_for()
        for key in json.loads((folder / "proof.json").read_text())["profiles"]:
            q.locator("#profile").select_option(key)
            q.locator("#bench[aria-busy=false]").wait_for()
            q.locator("[data-mode=answer]").click()
            assert q.locator("#base").get_attribute("d")
            q.locator("[data-mode=ink]").click()
            saved, file, archive = export(q, tmp)
            assert not saved["edits"] and key == saved["key"]
            rows = check_font(folder / key, file)
            print(key, rows[0]["letters"], rows[0]["points"], flush=True)
            report[key] = dict(font=hash_of(file), archive=archive, views=rows)
        changes = editable(q, tmp, folder / key, saved)
        for w in [320, 375, 740, 751, 900, 1041, 1240]:
            q.set_viewport_size(dict(width=w, height=790))
            assert q.evaluate("document.body.scrollWidth<=innerWidth"), w
        browser.close()
    if errors:
        raise ValueError(errors)
    data = dict(
        file=hash_of(html), source=hash_of(folder / "proof.json"), checks=report, edits=changes
    )
    (folder / "ui.json").write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--folder", type=Path, default=ROOT / "kit-proof")
    p.add_argument("--html", type=Path, default=KIT.parent / "weight.html")
    p.add_argument("--chrome", default="/usr/bin/google-chrome")
    run(**vars(p.parse_args()))
