"""Make an offline proof with real, generated OpenType fonts.

The HTML embeds WOFF2 and the notices; the PNG uses the very same web
fonts. No training or reference bitmaps are copied into the proof.
"""

import argparse
from base64 import b64encode
from html import escape
from io import BytesIO
import json
from pathlib import Path

from fontTools.ttLib import TTFont
import numpy as np

from print_data import ORDER
from sources import HERE, ROOT, hash_of


def read(file):
    return json.loads(file.read_text())


def proof_records(root):
    folder = root / "tree-test"
    with np.load(folder / "queries.npz") as z:
        data = {
            c.item(): [expr.item(), route.item()]
            for c, expr, route in zip(z["chars"], z["ids"], z["first"], strict=True)
        }
    for style in ("mincho", "gothic"):
        with np.load(folder / f"{style}.npz") as z:
            guess, ok, area, err = (
                z["backoff_" + k] for k in ("label", "right", "iou", "gap_error")
            )
            for i, c in enumerate(data):
                assert (ORDER[int(guess[i])] == c) == ok[i]
                data[c].append([ORDER[int(guess[i])], round(float(area[i]), 3), int(err[i])])
    assert len(data) == 633
    return data


def make_font(path, chars):
    font = TTFont(path, recalcTimestamp=False)
    assert set(font.getBestCmap()) == {32, *map(ord, chars)}
    font.flavor = "woff2"
    output = BytesIO()
    font.save(output)
    blob = output.getvalue()
    f2 = TTFont(BytesIO(blob))
    assert f2.getBestCmap() == font.getBestCmap()
    assert ("GSUB" in f2) == ("GSUB" in font)
    return b64encode(blob).decode("ascii")


def jibo_alts(meta):
    rows = {}
    for m in meta["values"]:
        forms = rows.setdefault(m["sound"], [])
        if not m["index"]:
            assert m["char"] not in [v["char"] for v in forms]
            fields = "char code base mj source examples variant cv value".split()
            forms.append({k: m.get(k) for k in fields})
        forms[-1].setdefault("seeds", []).append(m["seed"])
    for c, forms in rows.items():
        assert c == forms[0]["char"]
        assert all(len(t["seeds"]) == 2 for t in forms)
    return rows


def assemble(root, out):
    trees = proof_records(root)
    tp = root / "tree-test/fonts/backoff"
    ap = root / "atlas-demo"
    jp = root / "jibo-demo"
    art = read(ap / "recipe.json")
    pen = read(jp / "recipe.json")
    kanas = {m["char"]: [[None, 0, m["mode"]]] for m in art["values"]}
    for m in art["alternates"]:
        kanas[m["char"]].append([m["feature"], m["value"], m["mode"]])
    variants = jibo_alts(pen)
    hist = [f["char"] for forms in variants.values() for f in forms]
    assert len(kanas) == 12 and len(hist) == 137 and len(variants) == 48
    fonts = {
        "InkMin": (tp / "InkLabTreeMincho.otf", trees),
        "InkSan": (tp / "InkLabTreeGothic.otf", trees),
        "InkKana": (ap / art["font"], kanas),
        "InkBook": (jp / pen["font"], hist),
    }
    names = {}
    css = []
    for name, (path, chars) in fonts.items():
        print(name, path, len(chars), flush=True)
        names[path.name] = hash_of(path)
        css.append(
            "@font-face{font-family:"
            + name
            + ";src:url(data:font/woff2;base64,"
            + make_font(path, chars)
            + ") format('woff2');font-display:block}"
        )
    notice = [
        tp / "NotoSerifCJK-OFL.txt",
        tp / "NotoSansCJK-OFL.txt",
        ap / "Training-OFL.txt",
        ap / "SOURCE.txt",
        jp / "SOURCE.txt",
    ]
    text = "\n\n".join(f"{p.parent.name} / {p.name}\n{p.read_text().strip()}" for p in notice)
    hashes = "\n".join(f"{v}  {file}" for file, v in names.items())
    content = json.dumps(
        dict(kanji=trees, kana=kanas, jibo=variants), ensure_ascii=False, separators=(",", ":")
    ).replace("<", "\\u003c")
    page = (
        (HERE / "web/specimen.html")
        .read_text()
        .replace("/*FONTS*/", "\n".join(css))
        .replace("/*DATA*/", content)
        .replace("<!--NOTICES-->", escape(text + "\n\nSHA256\n" + hashes))
    )
    out.mkdir(exist_ok=True, parents=True)
    page = "\n".join(line.rstrip() for line in page.splitlines()) + "\n"
    (out / "index.html").write_text(page)
    print(out / "index.html", len(page.encode()))


def render(out, chrome):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome, headless=True, args=["--disable-gpu"])
        errors = []
        page = browser.new_page(
            viewport={"width": 1160, "height": 900}, device_scale_factor=1.25, offline=True
        )
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto((out / "index.html").resolve().as_uri() + "?print=1")
        page.wait_for_selector("body.ready")
        assert page.evaluate("Array.from(document.fonts, f=>f.status)") == ["loaded"] * 4
        page.locator("#print").screenshot(path=out / "specimen.png")
        assert not errors, errors
        browser.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path, default=Path("presets/ink-lab"))
    p.add_argument("--build-only", action="store_true")
    p.add_argument("--render-only", action="store_true")
    p.add_argument("--chrome", default="/usr/bin/google-chrome")
    a = p.parse_args()
    if not a.render_only:
        assemble(a.root, a.out)
    if not a.build_only:
        render(a.out, a.chrome)
