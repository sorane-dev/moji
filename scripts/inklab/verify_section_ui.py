"""Verify local solves, explicit decisions and replay through CFF2 and HarfBuzz."""

from argparse import ArgumentParser
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree
from zipfile import ZipFile
from fontTools.ttLib import TTFont
import numpy as np
from playwright.sync_api import sync_playwright

from cut_profiles import KIT, load_kit
from print_data import Face
from section_demo import SAMPLES
from sources import ROOT, hash_of
from verify_forms import take, loadfont
from verify_weight import shape, controls
from weight import generate, parser


def save(page, tmp):
    path = take(page, "download", tmp / "edited.zip")
    with ZipFile(path) as archive:
        assert archive.testzip() is None
        font = tmp / "editable.otf"
        file = tmp / "edits.json"
        (otf,) = [k for k in archive.namelist() if k.endswith(".otf")]
        sources = [k for k in archive.namelist() if k.endswith("OFL.txt")]
        assert sources and all(b"OPEN FONT LICENSE" in archive.read(k).upper() for k in sources)
        font.write_bytes(archive.read(otf))
        file.write_bytes(archive.read("edits.json"))
        doc = json.loads(file.read_text())
        svg = ElementTree.fromstring(archive.read(f"U+{ord(doc['letter']):04X}.svg"))
        assert svg[0].attrib["d"] == page.locator("#glyph").get_attribute("d")
    loadfont(page, font)
    return hash_of(path), font, file, doc


def compare(src, dst, chars):
    size = []
    with TTFont(src) as a, TTFont(dst) as b:
        m = a.getBestCmap()
        assert m == b.getBestCmap()
        assert all(k in b for k in ("CFF2", "HVAR", "VVAR", "fvar", "vhea"))
        (w,) = b["fvar"].axes
        assert w.axisTag == "wght"
        end = w.maxValue if w.minValue == 400 else w.minValue
        proof = Face(dst, 192)
        for v in [400.0, (end + 400.0) / 2.0, end]:
            loc = dict(wght=v)
            proof.face.set_var_design_coords([v])
            x, y = a.getGlyphSet(location=loc), b.getGlyphSet(location=loc)
            points = 0
            for c in chars:
                k = m[ord(c)]
                ops, first = controls(x[k])
                cmd, last = controls(y[k])
                assert ops == cmd
                np.testing.assert_array_equal(first, last)
                points += len(first)
                assert proof.draw(c) is not None
            size.append(dict(location=loc, points=points, shaped=shape(dst, chars, loc)))
    return size


def run(folder, html, chrome):
    model, kit = load_kit()
    checks = {}
    errors = []
    with TemporaryDirectory() as temp, sync_playwright() as pw:
        tmp = Path(temp)
        browser = pw.chromium.launch(executable_path=chrome, headless=True, args=["--disable-gpu"])
        page = browser.new_page(
            offline=True, viewport=dict(width=1210, height=984), accept_downloads=True
        )
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("request", lambda r: errors.append(r.url) if r.url.startswith("http") else None)
        page.set_default_timeout(10000)

        def ready():
            page.locator("#bench[aria-busy=false]").wait_for()
            page.locator("#sample:not(:empty)").wait_for()
            assert not page.locator("#status.bad").count()

        def click(id):
            page.locator("#" + id).click()

        def choose(c):
            page.locator("#shelf button").filter(has_text=c).first.click()
            ready()

        def docload(z):
            page.locator("#file").set_input_files(
                dict(
                    name="edits.json",
                    mimeType="application/json",
                    buffer=json.dumps(z, ensure_ascii=False).encode(),
                )
            )

        url = html.resolve().as_uri()
        for key, chars in SAMPLES.items():
            page.goto(url + "?profile=" + key + "&char=森")
            ready()
            base, font, _, doc = save(page, tmp)
            assert not doc["edits"] and doc["key"] == key
            source = folder / key / "variable.otf"
            first = compare(source, font, chars)
            # For each editable letter compare all quantized coordinates, both
            # before and after touching the graph. The same edits are later
            # applied through the command-line Python program.
            touched = page.evaluate("""async () => {
                const key=document.querySelector("#family").value;
                const book=await WeightFont.decode(JSON.parse(document.querySelector("#data").textContent)[key]);
                const edits={};let n=0,coords=0,peak=0;
                for(const c of book.chars){
                    const r=book.data[c],z=await InkSolve.unpack(r);
                    if(!z)continue;
                    const res=InkSolve.solve(z);
                    for(let i=0;i<res.points.length;i++)
                        if(res.points[i]!==r.a[i]+r.b[i])throw Error("unmodified "+c+" "+i);
                    const contacts={},bands={};
                    if(z.info.contacts.length)contacts[0]=z.info.joined[0]===1?-1:1;
                    if(z.info.bands.length)bands[0]=1.2;
                    const edit=edits[c]={stamp:z.info.stamp,contacts,bands};
                    const changed=InkSolve.solve(z,edit);
                    peak=Math.max(peak,changed.steps);
                    n++;coords+=res.points.length;
                }
                return {n,coords,peak,edits};
            }""")
            if key == "ud-mincho":
                click("join")
                assert "分離 → 接触" in page.locator("#result").inner_text()
                click("lines")
                click("more")
                a = page.locator("#glyph").get_attribute("d")
                choose("雪")
                click("keep")
                choose("杜")
                click("undo")
                ready()
                assert page.locator("#reset").is_disabled()
                click("redo")
                ready()
                assert page.locator("#reset").is_enabled()
                choose("森")
                assert page.locator("#glyph").get_attribute("d") == a
                click("reset")
                click("undo")
                ready()
                assert page.locator("#glyph").get_attribute("d") == a
                for width in (320, 375, 745, 746, 850, 1200):
                    page.set_viewport_size(dict(width=width, height=801))
                    assert page.evaluate("document.body.scrollWidth<=innerWidth"), width
            doc.update(edits=touched.pop("edits"))
            docload(doc)
            page.locator("#status").filter(has_text=str(touched["n"]) + "字を調整").wait_for()
            ready()
            saved, font, replay, edition = save(page, tmp)
            assert edition == doc
            output = tmp / key
            args = parser().parse_args(
                [
                    "--out",
                    str(output),
                    "--method",
                    "bridge",
                    "--edits",
                    str(replay),
                    "--profile",
                    key,
                    "--text",
                    chars,
                ]
            )
            generate(args, model, kit)
            other = compare(output / "variable.otf", font, chars)
            page.reload()
            ready()
            docload(edition)
            page.locator("#status").filter(has_text=str(touched["n"]) + "字を調整").wait_for()
            again = save(page, tmp)
            assert again[0] == saved and again[3] == edition
            for bad in [
                dict(edits={"__proto__": {}}),
                dict(id="bad"),
                dict(edits={"森": dict(stamp=doc["edits"]["森"]["stamp"], bands={"-2": 1})}),
            ]:
                docload(doc | bad)
                page.locator("#status.bad").wait_for()
                click("over")
            checks[key] = dict(
                initial=first,
                edited=other,
                run=touched,
                source=hash_of(source),
                font=hash_of(font),
                raw=base,
                replayed=saved,
            )
            print(key, touched, flush=True)
        browser.close()
    if errors:
        raise ValueError(errors)
    report = dict(file=hash_of(html), results=checks)
    (folder / "ui.json").write_text(json.dumps(report, indent=1, allow_nan=False) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--folder", type=Path, default=ROOT / "section-kit")
    p.add_argument("--html", type=Path, default=KIT.parent / "intervals.html")
    p.add_argument("--chrome", default="/usr/bin/google-chrome")
    run(**vars(p.parse_args()))
