"""Probe variable text in Chrome and Pango/Cairo PDF output on Linux.

Each face gets a page at 12 pt. Render it back at 576 dpi and independently
check embedding, ink, IVS and two text extractors. Files stay local. The
system interpreter needs gi, Pango and Cairo. Other dependencies are only
needed by the driver. See PRINTING.md.
"""

import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import unicodedata
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.sax.saxutils import escape

from arc_app_text import DUO, PAIR, WEIGHTS
from compact_collection import inspect
from duo_otc import digest, require
from duo_otc_specimen import store

COUNT = 64
COLS = 16
PT = 12
DPI = 576
PPEM = PT * DPI // 72
MEMBERS = ("MJ", "GJ", "EX")
MODES = ("chrome", "axis", "named")
PICKS = {300: 300, 400: 400, 473: 500, 700: 700}
VS = "\ufe00-\ufe0f\U000e0100-\U000e01ef"
CLUSTER = re.compile(f"[^{VS}][{VS}]*")
PINS = {
    "Mincho": "20817c26d893158f26db96bb800f5604691538c97e980eec769a503785257218",
    "Gothic": "2c7d180c73351b0795f0c45d2ee306b1ff85ae7fd1d4b55b38ca9ea34d7e8b22",
    **DUO,
}


def name_for(style, member):
    if style in DUO:
        token = "Duo " if member == "MJ" else ""
        return f"Bunsen Mincho {token}{style} {member}"
    return f"Bunsen {style} Pan Compact {member}"


def native(root, mode):
    # A fresh process for each method, with only the input OTCs available.
    config = root / "fonts.conf"
    config.write_text(
        f"<fontconfig><dir>{escape(str(root / 'fonts'))}</dir>"
        f"<cachedir>{escape(str(root / 'cache'))}</cachedir></fontconfig>",
        encoding="utf8",
    )
    os.environ.update(FONTCONFIG_FILE=str(config), XDG_CACHE_HOME=str(root / "cache"))
    import cairo
    import gi

    gi.require_foreign("cairo")
    gi.require_version("Pango", "1.0")
    gi.require_version("PangoCairo", "1.0")
    from gi.repository import Pango, PangoCairo

    for key, row in json.loads((root / "cases.json").read_text(encoding="utf8")).items():
        side = 2 * PT * COLS
        surface = cairo.PDFSurface(str(root / f"{key}-{mode}.pdf"), side, side)
        context = cairo.Context(surface)
        opts = cairo.FontOptions()
        opts.set_antialias(cairo.ANTIALIAS_GRAY)
        opts.set_hint_style(cairo.HINT_STYLE_NONE)
        opts.set_hint_metrics(cairo.HINT_METRICS_OFF)
        context.set_font_options(opts)
        cell = 0
        for weight in WEIGHTS:
            spec = Pango.FontDescription()
            spec.set_family(row["family"])
            if mode == "named":
                spec.set_weight(Pango.Weight(PICKS[weight]))
            spec.set_variations(f"wght={weight}")
            spec.set_absolute_size(PT * Pango.SCALE)
            layout = PangoCairo.create_layout(context)
            layout.set_font_description(spec)
            for text in row["texts"]:
                layout.set_text(text, -1)
                require(layout.get_unknown_glyphs_count() == 0, "unmapped text")
                it = layout.get_iter()
                n = 0
                while True:
                    run = it.get_run_readonly()
                    if run:
                        require(
                            run.item.analysis.font.describe().get_family() == row["family"],
                            "unexpected fallback",
                        )
                        n += run.glyphs.num_glyphs
                    if not it.next_run():
                        break
                w, h = layout.get_size()
                require(n == 1 and w == PT * Pango.SCALE, "expected a single full-width glyph")
                x, y = cell % COLS, cell // COLS
                context.move_to(
                    (2 * x + 1) * PT - w / (2 * Pango.SCALE), (2 * y + 1) * PT - h / (2 * Pango.SCALE)
                )
                PangoCairo.show_layout(context, layout)
                cell += 1
        context.show_page()
        surface.finish()
    print(json.dumps({"pango": Pango.version_string(), "cairo": cairo.cairo_version_string()}))


def select(mapping, member):
    # Prefer the IVS spellings to test if extraction preserves them even
    # when a glyph has multiple code point sequences in the same face.
    import numpy as np

    picked = {}

    def take(text):
        gid = mapping.get(tuple(map(ord, text)))
        if gid:
            picked.setdefault(gid, text)

    if member == "MJ":
        for text in [*"文選明朝渡邊齋藤葛直", *PAIR]:
            take(text)
        for seq in sorted(mapping):
            if len(seq) == 2 and seq[0] == ord("博"):
                take("".join(map(chr, seq)))
        require(all(t in picked.values() for t in PAIR), "missing 博 pair")
    rest = {}
    for seq, gid in sorted(mapping.items()):
        cp = seq[0]
        if len(seq) != 1 or not gid or gid in picked:
            continue
        if member == "GJ":
            if gid < 2:
                continue
        elif not (0x3400 <= cp <= 0x9FFF or 0x20000 <= cp < 0x40000):
            continue
        s = chr(cp)
        if unicodedata.normalize("NFC", s) == s:
            rest.setdefault(gid, s)
    keys = sorted(rest)
    require(len(picked) < COUNT <= len(rest) + len(picked), "unexpected sample size")
    for i in np.linspace(0, len(rest) - 1, COUNT - len(picked)).round().astype(int):
        take(rest[keys[i]])
    require(len(picked) == COUNT, "incomplete sample")
    return dict(gids=list(picked), texts=list(picked.values()))


PAGE = """<!doctype html><html lang="ja"><meta charset="utf-8"><style>
@page{size:512px 512px;margin:0}
html,body{margin:0;padding:0;width:512px;height:512px}
span{position:absolute;display:block;white-space:pre;color:#000;font-family:Proof;
font-size:16px;line-height:32px;width:32px;height:32px;text-align:center;
font-synthesis:none;font-kerning:none;font-feature-settings:"palt" 0}
input{display:none}
</style><body><input type="file"></body></html>"""
DRAW = """async ({texts,weights})=>{
 const file=document.querySelector("input").files[0];
 const ff = new FontFace("Proof",await file.arrayBuffer(),{weight:"300 700"});
 document.fonts.add(await ff.load());
 let idx=0;
 for(const weight of weights){
   for(const s of texts) {
    const span=document.createElement('span');
    span.style.fontWeight=weight;
    span.style.fontVariationSettings='"wght" '+weight;
    span.style.left=(idx%16)*32+'px';
    span.style.top=Math.floor(idx/16)*32+'px';
    span.textContent=s;
    document.body.append(span);
    idx++;
   }
 }
 await document.fonts.ready;
 return [ff.status,document.body.scrollWidth,document.body.scrollHeight]
}"""


def browser_pages(root, cases, executable):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as client:
        browser = client.chromium.launch(executable_path=executable)
        for key, row in cases.items():
            page = browser.new_page(locale="ja-JP", viewport=dict(width=512, height=512))
            page.set_content(PAGE)
            page.locator("input").set_input_files(str(root / key))
            state = page.evaluate(DRAW, dict(texts=row["texts"], weights=WEIGHTS))
            require(state == ["loaded", 512, 512], "font load or layout failed")
            page.pdf(
                path=root / (key + "-chrome.pdf"),
                prefer_css_page_size=True,
                print_background=True,
                tagged=True,
            )
            page.close()
        version = browser.version
        browser.close()
        return version


def extracted(text, expected, mapping):
    actual = "".join(text.split())
    clusters = CLUSTER.findall(actual)

    def gid(s):
        return mapping.get(tuple(map(ord, s)))

    errors = Counter()
    mismatched = 0
    for a, b in zip(expected, clusters):
        if a != b:
            errors[(a, b)] += 1
            mismatched += int(gid(a) != gid(b))
    return dict(
        exact=actual == "".join(expected),
        count=len(clusters),
        selectors=len(re.findall(f"[{VS}]", actual)),
        aligned=len(clusters) == len(expected) and "".join(clusters) == actual,
        gid_changes=mismatched if len(clusters) == len(expected) and "".join(clusters) == actual else None,
        changes=[
            dict(before=list(map(ord, a)), after=list(map(ord, b)), n=n)
            for (a, b), n in errors.most_common(10)
        ],
    )


def embedded(page):
    fonts = Counter()
    for item in page["/Resources"]["/Font"].get_object().values():
        font = item.get_object()
        entry = font["/DescendantFonts"][0].get_object() if "/DescendantFonts" in font else font
        kind = entry["/Subtype"]
        if kind == "/Type3":
            require(bool(entry.get("/CharProcs")), "empty Type 3 subset")
        else:
            desc = entry["/FontDescriptor"].get_object()
            require(any(k in desc for k in ("/FontFile", "/FontFile2", "/FontFile3")), "unembedded font")
        require("/ToUnicode" in font, "missing Unicode map")
        fonts[str(kind)] += 1
    require(bool(fonts), "missing PDF text")
    return dict(fonts)


def image_stats(data, expected):
    import numpy as np
    from PIL import Image

    with Image.open(io.BytesIO(data)) as image:
        sheet = 255 - np.asarray(image.convert("L"), dtype="uint8")
    step = PPEM * 2
    require(sheet.shape == (COLS * step, COLS * step), "unexpected page dimensions")
    cells = (
        sheet.reshape(COLS, step, COLS, step).transpose(0, 2, 1, 3).reshape(len(WEIGHTS), COUNT, step, step)
    )
    ink = cells.sum(axis=(2, 3))
    require(
        ink.min() > 0 and not (cells[:, :, [0, -1], :].any() or cells[:, :, :, [0, -1]].any()),
        "blank or clipped",
    )
    pair = []
    if all(c in expected for c in PAIR):
        a, b = (cells[:, expected.index(c)] for c in PAIR)
        pair = np.abs(a.astype("int16") - b).max(axis=(1, 2)).tolist()
    return dict(
        pixels=hashlib.sha256(sheet.tobytes()).hexdigest(),
        ink=ink.sum(1).tolist(),
        nonincreasing=(ink[1:] <= ink[:-1]).sum(1).tolist(),
        identical=(cells[1:] == cells[:-1]).all((2, 3)).sum(1).tolist(),
        variant_peak=pair,
    )


def measure(file, row, mapping):
    from pypdf import PdfReader

    def poppler(tool, *args):
        return subprocess.check_output([tool, *args, file] + (["-"] if tool == "pdftotext" else []))

    doc = PdfReader(file)
    require(len(doc.pages) == 1, "wrong page count")
    sheet = doc.pages[0]
    expected = row["texts"] * len(WEIGHTS)
    text = poppler("pdftotext", "-enc", "UTF-8", "-raw").decode("utf8")
    pgm = poppler("pdftoppm", "-singlefile", "-gray", "-r", str(DPI))
    return dict(
        fonts=embedded(sheet),
        actual_text=sheet.get_contents().get_data().count(b"/ActualText"),
        poppler=extracted(text, expected, mapping),
        pypdf=extracted(sheet.extract_text(), expected, mapping),
        **image_stats(pgm, row["texts"]),
    )


def family_edition():
    """Keep the legacy proof fixed, with an explicit second set of input hashes."""
    from bunsen_families import EDITIONS, VERSION

    known = Path(__file__).parent / "samples" / f"families-v{VERSION}.json"
    values = json.loads(known.read_text(encoding="utf-8"))["collections"]
    hashes = {v["name"]: v["sha256"] for v in values}
    by_key = dict(zip(("Compact", "Screen", "Mincho", "Gothic"), EDITIONS, strict=True))
    require(all(e.source_sha == PINS[k] for k, e in by_key.items()), "wrong legacy family")
    return {k: hashes[e.filename] for k, e in by_key.items()}, by_key


def validate(report, *, renamed=False):
    """Require the complete grid and legible weight response in release proofs."""
    pins, editions = family_edition() if renamed else (PINS, None)
    require(
        report["sha256"] == pins
        and report["dpi"] == DPI
        and report["pt"] == PT
        and report["weights"] == list(WEIGHTS)
        and report["pick"] == list(PICKS.values()),
        "wrong print setup",
    )
    cases = report["cases"]
    names = {s + g for s in PINS for g in MEMBERS if not (s in DUO and g == "EX")}
    require(set(cases) == names, "missing print cases")
    for name, row in cases.items():
        if renamed:
            style, member = name[:-2], name[-2:]
            require(row["family"] == editions[style].family(member), "wrong family name")
        require(
            len(row["gids"]) == len(set(row["gids"])) == len(row["texts"]) == COUNT
            and set(row["pdf"]) == set(MODES),
            "missing sample or PDF",
        )
        for mode, scan in row["pdf"].items():
            require(
                scan["fonts"]
                and len(scan["ink"]) == len(WEIGHTS)
                and min(scan["ink"]) > 0
                and len(scan["identical"]) == len(scan["nonincreasing"]) == len(WEIGHTS) - 1
                and all(0 <= i <= d <= COUNT for i, d in zip(scan["identical"], scan["nonincreasing"]))
                and scan["poppler"]["exact"],
                "bad PDF extraction or metrics",
            )
            if name.endswith("MJ"):
                require(
                    len(scan["variant_peak"]) == len(WEIGHTS) and min(scan["variant_peak"]) > 0,
                    "lost variant",
                )
            if mode != "axis":
                require(max(scan["nonincreasing"]) == 0, "lost print weight")
    for g in ("GJ", "MJ"):
        for mode in MODES:
            hashes = {cases[v + g]["pdf"][mode]["pixels"] for v in DUO}
            require(len(hashes) == 1, "different Duo prints")


def probe(files, output, executable, pango_python, renamed=False):
    import pypdf
    from fontTools.ttLib import TTFont
    from pan_plan import reach

    pins, editions = family_edition() if renamed else (PINS, None)
    known = {key: style for style, key in pins.items()}
    cases = {}
    inputs = {}
    versions = dict(
        pypdf=pypdf.__version__,
        poppler=subprocess.check_output(
            ["pdftoppm", "-v"], stderr=subprocess.STDOUT, text=True
        ).splitlines()[0],
    )
    with TemporaryDirectory() as directory:
        root = Path(directory)
        for d in ("fonts", "cache"):
            (root / d).mkdir()
        for file in files:
            key = digest(file)
            require(key in known and known[key] not in inputs, "duplicate or unknown OTC")
            style = known[key]
            inputs[style] = key
            (root / "fonts" / (style + ".otc")).symlink_to(file.resolve())
            split = root / style
            split.mkdir()
            entries = inspect(file, split)
            for i in range(len(entries)):
                member = MEMBERS[i]
                name = style + member
                face = root / name
                (split / str(i)).rename(face)
                with TTFont(face, lazy=True) as f:
                    family = editions[style].family(member) if renamed else name_for(style, member)
                    require(f["name"].getDebugName(1) == family, "wrong PDF family")
                    cases[name] = dict(family=family, **select(reach(f), member))
        store(root / "cases.json", cases)
        versions.update(chrome=browser_pages(root, cases, executable))
        for mode in ("axis", "named"):
            env = os.environ.copy()
            env.pop("PYTHONPATH", None)
            env.pop("LD_LIBRARY_PATH", None)
            result = subprocess.check_output(
                [pango_python, Path(__file__).resolve(), "--native", root, mode], env=env, text=True
            )
            versions.update(json.loads(result))
        for name, row in cases.items():
            with TTFont(root / name, lazy=True) as f:
                mapping = reach(f)
            row["pdf"] = {mode: measure(root / f"{name}-{mode}.pdf", row, mapping) for mode in MODES}
            print(name, *(row["pdf"][m]["identical"] for m in MODES), flush=True)
    result = dict(
        versions=versions,
        sha256=inputs,
        weights=list(WEIGHTS),
        pick=list(PICKS.values()),
        dpi=DPI,
        pt=PT,
        cases=cases,
    )
    if renamed:
        validate(result, renamed=True)
    store(output, result)


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--native":
        require(sys.argv[3] in ("axis", "named"), "wrong print mode")
        native(Path(sys.argv[2]), sys.argv[3])
    else:
        p = argparse.ArgumentParser(description=__doc__)
        p.add_argument("files", type=Path, nargs="+")
        p.add_argument("-o", "--output", type=Path, required=True)
        p.add_argument("--executable", default="/usr/bin/google-chrome")
        p.add_argument("--pango-python", default="/usr/bin/python3")
        p.add_argument("--renamed", action="store_true", help="test all four v0.13.0 collections")
        probe(**vars(p.parse_args()))
