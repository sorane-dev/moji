"""Test the offline application and all 1,748 Wasm glyphs against native Rust."""

from argparse import ArgumentParser
from base64 import b64decode
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree
from zipfile import ZipFile
import json

import numpy as np
from PIL import Image
from cubic import build_otf
from design_kit import load, read_book, program, compile_net
from family_edit import Letter, adjust
from family_page import PAGE
from family_port import Laws, KIT
from print_data import REF
from sources import hash_of
from verify_design import Native
from verify_field import browser
from verify_forms import take, loadfont, compare

GEN = """
([style,name,enabled,hints,scope,chars])=>{
 const ex=engine.fit(style,engine.charts[name],enabled);
 const read=c=>engine.letter(style,c);
 const v=editsFor({scope,hints,mix:100},read,ex,engine.info.fit);
 const data=[];
 for(const c of chars)data.push(...read(c).draw(v.theta).parts[0].coords);
 const raw=new Uint8Array(Int16Array.from(data).buffer);let result="";
 for(let i=0;i<raw.length;i+=8192)result+=String.fromCharCode(...raw.subarray(i,i+8192));
 return {coeff:Array.from(v.theta),data:btoa(result),base:Array.from(ex.theta)};
}
"""


def numeric(page, kit, tmp):
    info, book, alphas = load(kit)
    net = Laws(kit)
    binary = tmp / "net.so"
    compile_net(binary, False)
    lib = Native(net, binary)
    audit = {}
    for k, style in enumerate(("gothic", "mincho")):
        data = read_book(book, style)
        goal = info["anchors"][k]
        obs = net.reference([program(data[c]) for c in REF], alphas[goal])
        stock = {}
        for c, v in data.items():
            row = Letter.from_paths(net, program(v))
            stock[c] = replace(row, response=lib.run(row))
        base = "BIZUD" + style.title()
        hints = [["杜", 1, 0, 19, None], ["桜", 0, 1, -12, None]]
        for mode, face, letters, edit in [
            ("basic", "-Regular", "一三日機", hints),
            ("detail", "-Bold", "口青", hints),
            ("all", "-Regular", REF, []),
            ("all", "-Bold", REF, hints),
        ]:
            name = base + face
            visible = [c in letters for c in REF]
            rule = obs.solve(alphas[name], visible=visible)
            theta = adjust(rule, net.fit["ridge"], stock, edit, mode)
            chars = book["chars"] if len(letters) == 16 else "杜桜州松海口のるアー"
            shown = page.evaluate(GEN, [style, name, visible, edit, mode, chars])
            got = np.frombuffer(b64decode(shown["data"]), "<i2").reshape(-1, 2)
            gap = float(abs(theta - shown["coeff"]).max())
            baseline = float(abs(rule.coefficients - shown["base"]).max())
            assert gap < 1.0e-4 and baseline < 1.0e-4, (style, mode, gap, baseline)
            ref = np.concatenate([stock[c].draw(theta) for c in chars])
            diff = abs(ref - got)
            assert diff.max() <= 2 and diff.mean() < 0.004, (style, mode, diff.max(), diff.mean())
            worst = 0
            for row in data.values():
                worst = max(worst, len(row))
            info_row = dict(
                chars=len(chars),
                points=len(ref),
                longest=worst,
                coefficient=gap,
                reference=baseline,
                differing=int((diff > 0).sum()),
                maximum=int(diff.max()),
                average=float(diff.mean()),
            )
            audit[name + "-" + mode] = info_row
            print(name, mode, info_row, flush=True)
    return audit


def read_archive(page, path, kit, tmp):
    with ZipFile(path) as z:
        assert z.testzip() is None
        raw = z.read("family.json")
        rec = json.loads(raw)
        assert rec["stamp"] == hash_of(kit / "config.json")
        config = rec["config"]
        (name,) = [p for p in z.namelist() if p.endswith(".otf")]
        dest = tmp / name
        dest.write_bytes(z.read(name))
        loadfont(page, dest)
        info, book, _ = load(kit)
        assert all(n in z.namelist() for n in info["licenses"])
        ref = read_book(book, config["style"])
        for row in config["imported"]:
            ref[chr(row["cp"])] = np.asarray(row["points"]).reshape(-1, 3)
        shapes = {}
        for c, coords in rec["positions"]:
            a = ref[c].copy()
            a[:, :2] = np.array(coords).reshape(-1, 2)
            shapes[ord(c)] = program(a)
            svg = ElementTree.fromstring(z.read(f"svg/U+{ord(c):04X}.svg"))
            assert svg.attrib["viewBox"] == "0 0 1000 1000"
            assert len(svg) == 1 and svg[0].attrib["d"].count("M") == len(shapes[ord(c)])
        font = tmp / "match.otf"
        font.write_bytes(build_otf(shapes, preserve=True))
        stats = compare(dest, font, "".join(map(chr, shapes)))
        from family import parser, run
        from verify_design_cli import exact

        saved = tmp / (name + ".json")
        saved.write_bytes(raw)
        after = tmp / (name + "-cpu")
        extended = "".join(map(chr, shapes)) + "飴"
        recpu = run(
            parser().parse_args(
                ["--edits", str(saved), "--text", extended, "--out", str(after), "--kit", str(kit)]
            )
        )
        exact(dest, after / "design.otf", "".join(map(chr, shapes)))
        assert recpu["letters"]["飴"]["origin"] == "composed"
        return raw, dict(
            file=hash_of(dest),
            size=dest.stat().st_size,
            chars=list(shapes),
            diff=stats,
            extension=recpu["file"],
        )


def upload(page, button, filename, content, kind="application/json"):
    with page.expect_file_chooser() as choice:
        page.locator("#" + button).click()
    choice.value.set_files(dict(name=filename, mimeType=kind, buffer=content))


def workflow(q, tmp, kit, composer):
    def click(k):
        return q.locator("#" + k).click()

    def status():
        return q.locator("#status").inner_text()

    q.set_default_timeout(10000)
    q.wait_for_selector('#bench[aria-busy="false"]')
    assert q.locator("#faces button").count() == 16
    saved = q.evaluate("serialize()")
    assert len(saved["config"]["hints"]) == 2
    click("eight")
    expanded = q.evaluate("serialize()")
    assert len(expanded["config"]["hints"]) == 8
    before = dict(saved["positions"])
    after = dict(expanded["positions"])
    assert all(before[c] != after[c] for c in "桜杜申州")
    click("undo")
    assert q.evaluate("serialize()") == saved
    click("redo")
    assert q.evaluate("serialize()") == expanded
    click("reset")
    q.select_option("#profile", "bold")
    click("four")
    assert q.evaluate("state.enabled.filter(Boolean).length") == 4
    click("all")
    sheet = take(q, "template", tmp / "chart.png")
    with Image.open(sheet) as im:
        assert im.size == (512, 512)
    f = q.evaluate("serialize()")
    upload(q, "importSheet", "hand.png", sheet.read_bytes(), "image/png")
    q.wait_for_selector('#status:text("手本を端末内")')
    same = q.evaluate("serialize()")
    assert f["positions"] == same["positions"]
    q.locator("#paint summary").click()
    q.select_option("#tile", "0")
    click("blank")
    box = q.locator("#sketch")
    box.scroll_into_view_if_needed()
    r = box.bounding_box()
    q.mouse.move(r["x"] + 0.08 * r["width"], r["y"] + 0.5 * r["height"])
    q.mouse.down()
    q.mouse.move(r["x"] + 0.86 * r["width"], r["y"] + 0.49 * r["height"], steps=20)
    q.mouse.up()
    click("useTile")
    assert q.evaluate("serialize().coefficients") != same["coefficients"]
    q.locator("#paint summary").click()
    q.fill("#focus", "杜")
    click("go")
    click("nodes")
    q.press("#art", "Shift+ArrowRight")
    trial = q.evaluate("serialize()")
    assert trial["config"]["hints"][0][:4] == ["杜", 0, 0, 10]
    click("local")
    q.press("#art", "]")
    q.press("#art", "Shift+ArrowDown")
    fine = q.evaluate("serialize()")
    a, b = map(dict, [trial["positions"], fine["positions"]])
    assert a["桜"] == b["桜"] and a["杜"] != b["杜"]
    assert np.sum(abs(np.array(a["杜"]) - b["杜"])) == 10
    click("diff")
    for i in range(4):
        q.locator("#quick button").nth(i).click()
        assert q.locator("#status").get_attribute("data-error") != "true", status()
    q.locator("#quick button").nth(0).click()
    q.check("#vertical")
    q.check("#negative")
    picture = take(q, "png", tmp / "sheet.png")
    with Image.open(picture) as im:
        assert im.height > im.width
    archive = take(q, "save", tmp / "draft.zip")
    raw, report = read_archive(q, archive, kit, tmp)
    click("gothic")
    upload(q, "restore", "family.json", raw)
    q.wait_for_selector('#status:text("編集を再開")')
    again = take(q, "save", tmp / "again.zip")
    assert archive.read_bytes() == again.read_bytes()
    record = json.loads(raw)
    record["positions"][1][1][3] += 10
    upload(q, "restore", "bad.json", json.dumps(record).encode())
    q.wait_for_selector('#status[data-error="true"]')
    assert q.evaluate("serialize()") == json.loads(raw)
    # Carry an invented, supplementary private-use character from the other
    # editor with one genuine Unicode letter. No network request.
    z = q.context.new_page()
    z.set_default_timeout(10000)
    z.goto(composer.resolve().as_uri())
    z.wait_for_selector('#bench[aria-busy="false"]')
    z.click("[data-style=gothic]")
    z.fill("#request", "杜")
    z.click("#lookup button")
    z.click("#keep")
    z.fill("#request", "⿰木石")
    z.click("#lookup button")
    z.fill("#point", "U+F0001")
    z.click("#keep")
    with ZipFile(take(z, "download", tmp / "pair.zip")) as pack:
        external = pack.read("curves.json")
    z.close()
    upload(q, "curves", "curves.json", external)
    q.wait_for_selector('#status:text("持ち込みの原稿")')
    assert q.evaluate("state.style") == "gothic"
    result = take(q, "save", tmp / "import.zip")
    restored, other = read_archive(q, result, kit, tmp)
    assert other["chars"] == [ord("杜"), 0xF0001], other["chars"]
    click("mincho")
    upload(q, "restore", "family.json", restored)
    q.wait_for_selector('#status:text("編集を再開")')
    assert q.evaluate("serialize()") == json.loads(restored)
    q.set_viewport_size(dict(width=375, height=780))
    q.locator("#alphabet summary").click()
    assert q.evaluate("document.body.scrollWidth<=innerWidth+1")
    return dict(printed=report, imported=other, chart=hash_of(sheet), roundtrip=True)


def main(file, kit, chrome, out, composer, skip=False):
    with browser(chrome) as b, TemporaryDirectory() as temp:
        tmp = Path(temp)
        ctx = b.new_context(viewport=dict(width=1260, height=920), accept_downloads=True)
        q = ctx.new_page()
        net = []
        errors = []
        q.context.set_offline(True)
        q.context.on(
            "request",
            lambda r: net.append(r.url) if r.url.startswith(("https:", "http:")) else None,
        )
        q.on("pageerror", lambda e: errors.append(str(e)))
        q.goto(file.resolve().as_uri())
        q.wait_for_selector('#bench[aria-busy="false"]')
        results = None if skip else numeric(q, kit, tmp)
        actions = workflow(q, tmp, kit, composer)
        assert not errors and not net, (errors, net)
        record = dict(
            file=hash_of(file),
            composer=hash_of(composer),
            chrome=b.version,
            numeric=results,
            workflow=actions,
        )
        print(actions, flush=True)
        if out:
            out.parent.mkdir(exist_ok=True, parents=True)
            out.write_text(json.dumps(record, ensure_ascii=False, indent=1, allow_nan=False) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--file", type=Path, default=PAGE)
    p.add_argument("--composer", type=Path, default=PAGE.parent / "compose.html")
    p.add_argument("--kit", type=Path, default=KIT)
    p.add_argument("--chrome", default="/usr/bin/google-chrome")
    p.add_argument("--out", type=Path)
    p.add_argument("--skip", action="store_true")
    main(**vars(p.parse_args()))
