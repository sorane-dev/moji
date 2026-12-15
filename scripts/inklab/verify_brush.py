"""Check the delivered self-contained file in Chrome with networking blocked.
Read the browser's own ZIPs, compare OpenType shaping and outline coordinates
with all SVGs, and verify that downloaded recipes replay the same image.
"""

from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from fontTools.ttLib import TTFont
from fontTools.ttLib.sfnt import calcChecksum
import numpy as np
from PIL import Image

from sorts_font import proof, run
from sources import ROOT, hash_of
from verify_field import browser


def verify_file(blob, columns):
    assert calcChecksum(blob) == 0xB1B0AFBA
    tests = []
    with TTFont(BytesIO(blob), checkChecksums=2) as f:
        f.ensureDecompiled()
        assert set(f.getBestCmap()) == {32, *map(ord, "".join(t for t, _, _ in columns))}
        assert f["name"].getDebugName(14) == "https://creativecommons.org/licenses/by-sa/4.0/"
        seen = set()
        for text, record, svg in columns:
            xml = ET.fromstring(svg)
            assert xml.attrib["viewBox"] == "0 0 1000 " + str(record["advance"])
            assert xml[0].text == text and "10.5281/zenodo.18765466" in xml[1].text
            cmd = xml[2].attrib["d"]
            a = np.array(re.findall(r"Q(-?\d+) (-?\d+) ", cmd), int)
            assert len(a) == record["points"]
            assert a.shape[1] == 2
            expected_ends = np.cumsum([t.count("Q") for t in cmd.split("Z") if t]) - 1
            vertical = run(blob, text)
            assert len(vertical) == 1
            assert all(run(blob, text, script=tag) == vertical for tag in ("Hani", "Kana"))
            for join, direction in ((True, False), (False, False), (False, True)):
                separate = run(blob, text, vertical=direction, join=join)
                assert len(separate) == len(text)
                assert all(
                    v["gid"]
                    and v["dy"] == (-1000 if direction else 0)
                    and v["dx"] == (0 if direction else 1000)
                    for v in separate
                )
            p = vertical[0]
            assert p["dy"] == -record["advance"] and p["x"] == -500 and p["y"] == -880
            assert p["gid"] not in seen
            seen.add(p["gid"])
            g = f["glyf"][f.getGlyphName(p["gid"])]
            coords = np.asarray(g.coordinates)
            assert (np.asarray(g.flags) == 0).all()
            assert np.array_equal(coords[:, 0], a[:, 0])
            assert np.array_equal(880 - coords[:, 1], a[:, 1])
            assert np.array_equal(expected_ends, g.endPtsOfContours)
            count = []
            for width in (24, 96, 192):
                im = proof(blob, text, width)
                assert 0.03 < im.mean() / 255 < 0.85
                count.append(round(float(im.mean() / 255), 6))
            tests.append(
                dict(text=text, points=len(coords), advance=record["advance"], density=count)
            )
    return tests


def inspect(q, download):
    with ZipFile(download.path()) as z:
        assert z.testzip() is None
        cfg = json.loads(z.read("recipe.json"))
        font = z.read(cfg["font"])
        pieces = z.read("sequence.txt").decode().splitlines()
        assert pieces == [w["text"] for w in cfg["inputs"]]
        cases = [
            (t, r, z.read("AB"[i] + ".svg"))
            for i, (t, r) in enumerate(zip(pieces, cfg["results"], strict=True))
        ]
        assert len(cfg["singles"]) == len(set("".join(pieces)))
        with Image.open(BytesIO(z.read("ink.png"))) as image:
            image.load()
            assert image.width == len(cases) * 304
        tests = verify_file(font, cases)
        test = q.evaluate(
            """async bytes=>{
        const face=new FontFace('CheckBrush',Uint8Array.from(atob(bytes),c=>c.charCodeAt(0)));
        await face.load();document.fonts.add(face);return face.status
        }""",
            b64encode(font).decode("ascii"),
        )
        assert test == "loaded"
        return dict(variants=tests, sha=sha256(font).hexdigest(), hash=cfg["hash"]), z.read(
            "recipe.json"
        )


def proposals(q, root):
    reference = None
    if root:
        from spelling_engine import engine

        reference = engine(root)
    count = 0
    for text in ("山の花の色", "はるのよにはなをみる", "四の君にあはせ給", "𛂙は𛂋のの"):
        q.locator("#phrase").fill(text)
        q.locator("#t1").select_option("1")
        for book in ("200008316", "200010454", ""):
            q.locator("#book").select_option(book)
            for which in ("frequency", "independent", "joint"):
                q.locator("#plan").select_option(which)
                chosen = q.text_content("#candidate")
                assert len(chosen) == len(text)
                if reference:
                    expected = reference.decide(
                        text,
                        book=book,
                        strength=0 if which == "frequency" else 1,
                        sequence="joint" if which == "joint" else "independent",
                    )
                    assert chosen == expected["result"], (
                        text,
                        book,
                        which,
                        chosen,
                        expected["result"],
                    )
                q.locator("#choose").click()
                settings = q.evaluate("specs()")
                assert [a["text"] for a in settings] == list(dict.fromkeys((text, chosen)))
                assert all(a["links"][0] == 1 for a in settings)
                count += 1
        q.locator("#match").click()
        assert len(q.evaluate("specs()")) == 1
    q.locator("#phrase").fill("山川草木")
    assert q.locator("#suggestion").is_hidden()
    return {"totals": count, "python": bool(reference)}


def verify(src, chrome, out, root):
    records = []
    with browser(chrome) as app:
        ctx = app.new_context(viewport=dict(width=1240, height=930), accept_downloads=True)
        q = ctx.new_page()
        errors = []
        q.on("pageerror", lambda e: errors.append(str(e)))
        q.on(
            "request",
            lambda r: errors.append(r.url) if r.url.startswith(("https:", "http:")) else None,
        )
        q.set_default_timeout(90000)
        ctx.set_offline(True)
        q.goto(src.resolve().as_uri())

        def ready():
            q.wait_for_selector("#generate:enabled")
            assert q.locator("#message.caution").count() == 0, q.inner_text("#message")
            assert q.evaluate("document.body.scrollWidth<=innerWidth")

        def file(button):
            with q.expect_download() as f:
                q.locator("#" + button).click()
            return f.value

        def save():
            ready()
            check, raw = inspect(q, file("archive"))
            records.append(check)
            print(check, flush=True)
            return raw

        def edit(k, v):
            q.locator("#" + k).select_option(v)

        q.wait_for_selector("#strips canvas")
        ready()
        for mode in ("chart", "outline", "nodes", "diff", "ink"):
            edit("display", mode)
            assert q.locator("#strips canvas").count() == 2
        q.locator("#cut").press("ArrowRight")
        q.locator("#detail").press("ArrowLeft")
        init = save()
        assert json.loads(init)["cut"] == 0.51 and json.loads(init)["detail"] == 0.95
        q.locator("#phrase").fill("山🪶")
        assert q.locator("#phrase:invalid").count() == 1
        q.locator("#load").set_input_files(
            dict(name="recipe.json", mimeType="application/json", buffer=init)
        )
        q.get_by_text("設定を読み込みました。", exact=False).wait_for()
        q.locator("#generate").click()
        assert json.loads(init) == json.loads(save())
        assert records[0] == records[1]

        q.set_viewport_size(dict(width=375, height=740))
        q.locator("#preferences summary").click()
        edit("steps", "6")
        for text, variant, kind in (
            ("に𛂋", "に", "tokens"),
            ("はるのよにはなをみるかな", "", "clear"),
            ("山川草木", "", "flow"),
        ):
            q.locator("#phrase").fill(text)
            if variant:
                edit("B2", variant)
            edit("method", kind)
            q.locator("#generate").click()
            save()
        auto = proposals(q, root)
        q.locator("#another").click()
        q.locator("#stop").click()
        ready()
        assert not errors, errors
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            json.dumps(
                dict(chrome=app.version, file=hash_of(src), checks=records, proposals=auto),
                ensure_ascii=False,
                indent=1,
            )
            + "\n"
        )
        ctx.close()


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, help="also compare candidate strings to Python models")
    p.add_argument("--src", type=Path, default=Path("presets/ink-lab/brush.html"))
    p.add_argument("--chrome", default="/usr/bin/google-chrome")
    p.add_argument("--out", type=Path, default=ROOT / "portable/shaping.json")
    verify(**vars(p.parse_args()))
