"""Build an offline, one-sheet introduction from the actual trial outputs."""

from argparse import ArgumentParser
from base64 import b64encode
from pathlib import Path
from unicodedata import normalize
from io import BytesIO
from zipfile import ZipFile
import json

from PIL import Image
import numpy as np

from compare_book import CASES, SLICES
from sources import ROOT, HERE, hash_of
from print_data import Face
from ribbon_board import Board, positions
from verify_field import browser

PRESET = Path("presets/ink-lab")
FILE = "ink-lab-day-one"
PDF = Path("output/pdf") / (FILE + ".pdf")


def data(image):
    if isinstance(image, bytes):
        raw = image
    else:
        buf = BytesIO()
        Image.fromarray(255 - image).save(buf, format="PNG", optimize=True)
        raw = buf.getvalue()
    return "data:image/png;base64," + b64encode(raw).decode("ascii")


def illustrations(root, chrome, cache):
    cached = root / "day-sheet.json"
    if cache and cached.exists():
        return json.loads(cached.read_text())
    a = {}
    comp = json.loads((root / "comparison/photos.json").read_text())
    assert comp["chars"] == CASES and round(comp["total"]["draw"]["iou"], 4) == 0.7103
    for key, src, tag in SLICES:
        if key not in ("kage", "draw", "target"):
            continue
        for face, letters in [("Mincho", "申杜声臣"), ("Gothic", "桜巫些岩")]:
            path = root / src / ("BIZUD" + face + "-Regular") / ("score-" + tag + ".npz")
            with np.load(path) as z:
                for ch in letters:
                    a[key + ch] = data(z["ink"][CASES.index(ch)])
    path = root / "nest/deep-gallery"
    for method in ("base", "layout", "ink"):
        font = path / ("mincho-" + method + ".otf")
        cfg = json.loads(font.with_suffix(".json").read_text())
        assert hash_of(font) == cfg["otf"]
        case = next(q for q in cfg["list"] if q["char"] == "森")
        assert case["parts"] == list("木木木") and not set(case["from"]) & set("森林")
        print("森", method, case["from"], cfg["otf"][:10])
        face = Face(font, 240)
        for ch in "森品湖":
            a[method + ch] = data(face.draw(ch))
    b = Board(root, 4, 4)
    for ch in "さり":
        images = b.set(positions("test")[3], ch)
        for j, im in enumerate((images[0], images[2], images[3])):
            a[str(j) + ch] = data(im)
    for face, *_ in b.cache.values():
        face.close()
    with browser(chrome) as app:
        q = app.new_page(accept_downloads=True)
        q.context.set_offline(True)
        q.goto((PRESET / "brush.html").resolve().as_uri())
        q.wait_for_selector("#strips canvas", timeout=90000)
        q.wait_for_selector("#generate:enabled")
        with q.expect_download() as dl:
            q.locator("#archive").click()
        with ZipFile(dl.value.path()) as z:
            print(z.read("sequence.txt").decode())
            raw = z.read("ink.png")
            (root / "day-brush.png").write_bytes(raw)
            a["brush"] = data(raw)
    cached.write_text(json.dumps(a, ensure_ascii=False))
    return a


def build(a):
    doc = (HERE / "web/day.html").read_text()
    rows = []
    for i, letters in enumerate(("申杜声桜", "臣声杜岩")):
        rows.append("<div" + (" hidden" if i else "") + ">")
        for k, title in [("kage", "旧試作"), ("draw", "新案"), ("target", "目標")]:
            rows.append(f'<div class="row {k}"><span>{title}</span>')
            for ch in letters:
                rows.append(
                    f'<a href="comparison.html?char={ch}"><img alt="{title}の{ch}" src="{a[k + ch]}"></a>'
                )
            rows.append("</div>")
        rows.append("</div>")
    doc = doc.replace("@@GRID@@", "".join(rows))
    steps = [("base", "固定配置"), ("layout", "配置を学習"), ("ink", "線と白も調整")]
    items = [f'<div><img src="{a[k + "森"]}" alt="{title}の森">{title}</div>' for k, title in steps]
    doc = doc.replace("@@MORI@@", "<span>→</span>".join(items))
    kana = [
        f'<div><img src="{a[str(j) + "さ"]}" alt="{title}のさ">{title}</div>'
        for j, title in enumerate(("初稿", "補正後"))
    ]
    doc = doc.replace("@@KANA@@", "".join(kana)).replace("@@BRUSH@@", a["brush"])
    assert "@@" not in doc
    file = PRESET / "report.html"
    file.write_text(doc)
    return file


def output(path, chrome):
    from pypdf import PdfReader

    PDF.parent.mkdir(exist_ok=True, parents=True)
    with browser(chrome) as app:
        tab = app.new_page(viewport={"width": 1100, "height": 1280})
        tab.context.set_offline(True)
        errors = []
        tab.on("pageerror", lambda e: errors.append(str(e)))
        tab.goto(path.resolve().as_uri())
        tab.wait_for_function(
            "Array.from(document.images).every(im=>im.complete && im.naturalWidth>0)"
        )
        tab.evaluate("document.fonts.ready")
        tab.locator("[data-example='1']").click()
        assert (
            tab.locator("#compare>div:not([hidden]) img").first.get_attribute("alt") == "旧試作の臣"
        )
        tab.locator("[data-example='0']").click()
        for w in [375, 700, 760, 1180]:
            tab.set_viewport_size({"width": w, "height": 1140})
            assert tab.evaluate("document.body.scrollWidth <= innerWidth")
        tab.emulate_media(media="print")
        print(
            "article",
            tab.evaluate("document.querySelector('article').getBoundingClientRect().height"),
        )
        tab.pdf(
            path=str(PDF),
            prefer_css_page_size=True,
            print_background=True,
            tagged=True,
            outline=True,
        )
        assert not errors
    pdf = PdfReader(str(PDF))
    text = "".join(p.extract_text() for p in pdf.pages)
    print(PDF, PDF.stat().st_size, len(pdf.pages), len(text), text[:56])
    clean = "".join(normalize("NFKC", text).split())
    assert len(pdf.pages) == 1 and "0.710" in clean and "同じ骨格から" in clean


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--chrome", default="/usr/bin/google-chrome")
    p.add_argument("--cached", action="store_true")
    args = p.parse_args()
    output(build(illustrations(args.root, args.chrome, args.cached)), args.chrome)
