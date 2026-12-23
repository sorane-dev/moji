"""Draw and verify a mixed line in Pango with the requested OTC.

Run once per OTC in a fresh Python process. Requires system Python with
python3-gi, python3-cairo, python3-gi-cairo and gir1.2-pango-1.0 on Linux.
No fonts are installed in the system or user directories.
"""

import argparse
import csv
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.sax.saxutils import escape

from duo_otc import digest, require, verify

GJ_SOURCES = "c9cc118ad8c280ff48fdd6992e92520fd01bf6cb68983a85c86d5b4bf428de04"
MJ_FAMILY = "Bunsen Mincho Duo MJ"
GJ_FAMILY = "Bunsen Mincho GJ"


def store(p, data):
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def gj_characters(sources):
    require(digest(sources) == GJ_SOURCES, "wrong GJ source map")
    with sources.open(encoding="utf-8") as f:
        text = "".join(
            chr(int(r["sequences"].removeprefix("U+"), 16))
            for r in csv.DictReader(f, delimiter="\t")
            if r["gj_name"]
        )
    require(len(text) == len(set(text)) == 9420 and min(map(ord, text)) == 0x100000, "unexpected GJ map")
    return text


def draw_proof(dest, style, key, sources, variant=None):
    mj_family = MJ_FAMILY if not variant else f"Bunsen Mincho Duo {variant} MJ"
    gj_family = GJ_FAMILY if not variant else f"Bunsen Mincho {variant} GJ"
    import cairo
    import gi

    gi.require_foreign("cairo")
    gi.require_version("Pango", "1.0")
    gi.require_version("PangoCairo", "1.0")
    from gi.repository import Pango, PangoCairo

    weights = [300, 400, 500, 600, 700] if style == "variable" else [400]
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 1220, 182 + 112 * len(weights))
    c = cairo.Context(surface)
    c.set_source_rgb(0.99, 0.98, 0.95)
    c.paint()
    colors = {"ink": (0.06, 0.12, 0.13), "accent": (0.62, 0.19, 0.11), "muted": (0.25, 0.34, 0.33)}

    def shape(text, size, weight):
        d = Pango.FontDescription()
        d.set_family(mj_family)
        d.set_absolute_size(size * Pango.SCALE)
        if style == "variable":
            d.set_variations("wght=" + str(weight))
        layout = PangoCairo.create_layout(c)
        layout.set_font_description(d)
        layout.set_text(text, -1)
        if layout.get_unknown_glyphs_count():
            raise ValueError(("missing", text))
        encoded = text.encode()
        it = layout.get_iter()
        runs = []
        while True:
            run = it.get_run_readonly()
            if run:
                r = run.item
                segment = encoded[r.offset : r.offset + r.length].decode()
                used = r.analysis.font.describe().get_family()
                if segment.strip():
                    runs.append((segment, used))
            if not it.next_run():
                break
        return layout, runs

    def draw(x, y, text, size, weight=400, shade="ink"):
        layout, runs = shape(text, size, weight)
        w, h = layout.get_pixel_size()
        if x + w > 1210:
            raise ValueError(("width", x, w))
        c.set_source_rgb(*colors[shade])
        c.move_to(x, y - h / 2)
        PangoCairo.show_layout(c, layout)
        return runs

    def line(y):
        c.set_source_rgb(0.69, 0.72, 0.67)
        c.set_line_width(1)
        c.move_to(50, y + 0.5)
        c.line_to(1170, y + 0.5)
        c.stroke()

    title = {"Compact": "文選明朝　二面版　軽量版", "Screen": "文選明朝　二面版　画面版"}
    draw(50, 53, title.get(variant, "文選明朝　二面版"), 46)
    draw(876, 55, "MJ  +  GJ   /   OTC", 26, shade="accent")
    line(101)
    draw(50, 132, "太さ", 21, shade="muted")
    draw(177, 132, "明朝本文", 21, shade="muted")
    draw(600, 132, "MJ　異体字", 21, shade="muted")
    draw(892, 132, "GJ　行政事務標準文字", 21, shade="muted")
    mj = (
        chr(0x535A)
        + chr(0xE010A)
        + chr(0x535A)
        + chr(0xE010B)
        + chr(0x2B9E4)
        + chr(0xE0102)
        + chr(0x2B9E4)
        + chr(0xE0103)
    )
    gj = "".join(map(chr, (0x100008, 0x105881, 0x10DB2F, 0x10FFFD)))
    runs = []
    letters = gj_characters(sources)
    for i, weight in enumerate(weights):
        y = 219 + i * 112
        line(y - 56)
        draw(48, y, str(weight), 39, weight, "accent")
        segments = draw(175, y, "春の光、海へ " + mj + " " + gj, 65, weight)
        print(style, weight, "fallback", len(segments))
        used = {a for t, a in segments}
        require(used == {mj_family, gj_family}, f"wrong fallback {used}")
        require("".join(t for t, a in segments if a == gj_family).strip() == gj, "unexpected GJ run")
        # Force a transition from MJ to GJ and back around every private-use character.
        for start in range(0, len(letters), 64):
            chunk = letters[start : start + 64]
            text = "明" + "明".join(chunk) + "明"
            _, spans = shape(text, 24, weight)
            expected = [(ch, mj_family if ch == "明" else gj_family) for ch in text]
            require(spans == expected, f"fallback mismatch at {start} wght={weight}")
        print("checked", len(letters), "GJ characters at", weight, flush=True)
        runs.append((weight, segments))
    surface.write_to_png(str(dest / "pango.png"))
    store(
        dest / "layout.json",
        dict(
            pango=Pango.version_string(),
            rows=runs,
            font=key,
            gj_sources=GJ_SOURCES,
            gj_per_weight=len(letters),
        ),
    )


def proof(path, dest, sources, system_fonts=False, variant=None):
    if variant:
        from compact_collection import inspect

        require(len(inspect(path)) == 2, "expected compact duo")
        result = {"variant": "variable", "sha256": digest(path)}
    else:
        result = verify(path)
    dest.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as tmp:
        cfg = Path(tmp)
        (cfg / "fonts").mkdir()
        (cfg / "cache").mkdir()
        (cfg / "fonts/Duo.otc").symlink_to(path.resolve())
        config = cfg / "fonts.conf"
        base = escape(str(cfg))
        include = "<include>/etc/fonts/fonts.conf</include>" if system_fonts else ""
        config.write_text(
            f"<fontconfig><dir>{base}/fonts</dir><cachedir>{base}/cache</cachedir>{include}</fontconfig>",
            encoding="utf-8",
        )
        os.environ["FONTCONFIG_FILE"] = str(config)
        os.environ["XDG_CACHE_HOME"] = str(cfg / "cache")
        draw_proof(dest, result["variant"], result["sha256"], sources, variant)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("collection", type=Path)
    parser.add_argument("dest", type=Path)
    parser.add_argument("--sources", type=Path, required=True, help="GJ/sources.tsv in the Duo ZIP")
    parser.add_argument("--system-fonts", action="store_true", help="Also include /etc/fonts/fonts.conf")
    parser.add_argument("--variant", choices=["Compact", "Screen"])
    args = parser.parse_args()
    proof(args.collection, args.dest, args.sources, args.system_fonts, args.variant)
