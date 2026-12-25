"""Compare the uninstalled Duo OTCs in Pango/Cairo, using private fontconfig.

Use the system Python with Cairo, gi, gi-cairo, Pango and Pillow.
The release fonts are the only fonts visible to this process. Options are
Cairo API requests. The report makes no claim about which backend or
TrueType instructions implement them.
"""

import argparse
import os
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.sax.saxutils import escape

from arc_pango import PINS, roster
from duo_otc import digest, require
from duo_otc_specimen import store

DUO = {
    "Compact": "5608d926d0f5c20c397e99b5fb16324bbc608ee912563de1835caf34f81e3acd",
    "Screen": "4721e019427c2bc08ad80581bd954ac0a8963fb31387514eee80ad2dcf754eb9",
}
SIZES = (12, 16, 24, 32, 48, 64)
WEIGHTS = (300, 400, 473, 700)
MODES = ("default", "none", "slight", "medium", "full")
PAIR = ("博\U000e0106", "博\U000e0105")


def strength(hist):
    return sum(i * count for i, count in enumerate(hist))


def compare(a, b, step):
    from PIL import ImageChops

    require(a.size == b.size and a.width % step == 0, "wrong grid")
    diff = ImageChops.difference(a, b)
    cols, _ = diff.getprojection()
    hist = diff.histogram()
    return dict(
        compared=a.width // step,
        differs=sum(any(cols[i : i + step]) for i in range(0, len(cols), step)),
        pixels=sum(hist[1:]),
        peak=max(i for i, n in enumerate(hist) if n),
        sum_abs=strength(hist),
        ink_compact=strength(a.histogram()),
        ink_screen=strength(b.histogram()),
    )


def combine(rows):
    counts = Counter()
    for r in rows:
        counts.update(r)
    counts["peak"] = max(r["peak"] for r in rows)
    ink = counts["ink_compact"] + counts["ink_screen"]
    absolute = counts["sum_abs"]
    require(0 <= absolute < ink and 0 <= counts["differs"] <= counts["compared"], "invalid ink")
    return dict(**counts, iou=(ink - absolute) / (ink + absolute))


def engine():
    import cairo
    import gi
    from PIL import Image

    gi.require_foreign("cairo")
    gi.require_version("Pango", "1.0")
    gi.require_version("PangoCairo", "1.0")
    from gi.repository import Pango, PangoCairo

    def render(chars, which, px, w, mode, mj=False):
        # The two MJ comparison strings are shaped separately, each as
        # a single IVS. GJ has fixed advances. Space the glyphs by 1 em.
        step = px * 2
        n = 1 if mj else len(chars)
        width = n * step
        surface = cairo.ImageSurface(cairo.FORMAT_A8, width, step)
        cr = cairo.Context(surface)
        cr.set_source_rgb(0, 0, 0)
        options = cairo.FontOptions()
        options.set_antialias(cairo.ANTIALIAS_GRAY)
        options.set_hint_style(getattr(cairo, "HINT_STYLE_" + mode.upper()))
        cr.set_font_options(options)
        family = f"Bunsen Mincho Duo {which} MJ" if mj else f"Bunsen Mincho {which} GJ"
        spec = Pango.FontDescription()
        spec.set_family(family)
        spec.set_variations("wght=" + str(w))
        spec.set_absolute_size(px * Pango.SCALE)
        layout = PangoCairo.create_layout(cr)
        layout.set_font_description(spec)
        if not mj:
            attrs = Pango.AttrList()
            attrs.insert(Pango.attr_letter_spacing_new(px * Pango.SCALE))
            layout.set_attributes(attrs)
        layout.set_text(chars, -1)
        require(layout.get_unknown_glyphs_count() == 0, "unmapped glyph")
        iterator = layout.get_iter()
        count = 0
        while True:
            run = iterator.get_run_readonly()
            if run:
                require(run.item.analysis.font.describe().get_family() == family, "unexpected fallback")
                count += run.glyphs.num_glyphs
            if not iterator.next_run():
                break
        require(
            count == n and layout.get_size()[0] == (width - px) * Pango.SCALE,
            "not one full em per character",
        )
        cr.move_to(px // 2, 3 * px // 2 - layout.get_baseline() / Pango.SCALE)
        PangoCairo.show_layout(cr, layout)
        surface.flush()
        im = Image.frombytes(
            "L", (width, step), bytes(surface.get_data()), "raw", "L", surface.get_stride()
        )
        cols, rows = im.getprojection()
        require(
            not rows[0] and not rows[-1] and not any(cols[::step]) and not any(cols[step - 1 :: step]),
            "ink on a grid edge",
        )
        require(all(any(cols[i : i + step]) for i in range(0, width, step)), "empty tile")
        return im

    return render, dict(pango=Pango.version_string(), cairo=cairo.cairo_version_string(), antialias="gray")


def study(text):
    render, versions = engine()
    stats = []
    for px in SIZES:
        for w in WEIGHTS:
            for mode in MODES:
                rows = []
                for i in range(0, len(text), 128):
                    images = [render(text[i : i + 128], key, px, w, mode) for key in DUO]
                    rows.append(compare(*images, 2 * px))
                total = combine(rows)
                stats.append(dict(px=px, weight=w, mode=mode, **total))
                print(px, w, mode, total["differs"], round(total["iou"], 6), flush=True)
    pair = []
    for px in (12, 14, 16, 24):
        for mode in MODES:
            for edition in DUO:
                a, b = [render(ch, edition, px, 400, mode, True) for ch in PAIR]
                diff = compare(a, b, 2 * px)
                pair.append(
                    dict(px=px, mode=mode, edition=edition, pixels=diff["pixels"], peak=diff["peak"])
                )
    return dict(
        sha256=DUO,
        sources=PINS["Mincho"],
        **versions,
        glyphs=len(text),
        sizes=list(SIZES),
        weights=list(WEIGHTS),
        data=stats,
        variants=dict(chars=list(PAIR), weight=400, data=pair),
    )


def verify(result):
    require(
        result["sha256"] == DUO and result["sources"] == PINS["Mincho"] and result["glyphs"] == 9420,
        "unexpected Duo input",
    )
    table = {(r["mode"], r["px"], r["weight"]): r for r in result["data"]}
    require(
        len(table) == len(result["data"]) == len(MODES) * len(WEIGHTS) * len(SIZES),
        "incomplete application grid",
    )
    for mode in MODES:
        for px in SIZES:
            for w in WEIGHTS:
                s = table[mode, px, w]
                require(
                    s["compared"] == 9420 and 0 <= s["differs"] <= 9420 and 0 < s["iou"] <= 1,
                    "invalid totals",
                )
                require(
                    (s["peak"] == 0) == (s["pixels"] == 0) == (s["differs"] == 0) == (s["sum_abs"] == 0),
                    "invalid differences",
                )
            for k in ("ink_compact", "ink_screen"):
                require(table[mode, px, 300][k] < table[mode, px, 700][k], "unresponsive weight")
    variants = result["variants"]
    require(variants["chars"] == list(PAIR) and variants["weight"] == 400, "wrong IVS pair")
    checks = {(r["edition"], r["mode"], r["px"]) for r in variants["data"]}
    require(
        len(checks) == len(variants["data"])
        and checks == {(v, m, p) for v in DUO for m in MODES for p in (12, 14, 16, 24)},
        "missing IVS",
    )


def main(compact, screen, sources, output, limit=0):
    require(0 <= limit <= 9420, "invalid sample limit")
    gj, _, _ = roster(sources, "Mincho")
    text = "".join(gj.values())[: limit or None]
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        fonts = root / "fonts"
        fonts.mkdir()
        for key, file in zip(DUO, (compact, screen), strict=True):
            require(digest(file) == DUO[key], "wrong Duo file")
            (fonts / (key + ".otc")).symlink_to(file.resolve())
        base = escape(tmp)
        config = root / "fonts.conf"
        config.write_text(
            f"<fontconfig><dir>{base}/fonts</dir><cachedir>{base}/cache</cachedir></fontconfig>",
            encoding="utf8",
        )
        os.environ["FONTCONFIG_FILE"] = str(config)
        os.environ["XDG_CACHE_HOME"] = str(root / "cache")
        result = study(text)
        if len(text) == 9420:
            verify(result)
        store(output, result)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("compact", "screen", "sources", "output"):
        p.add_argument(name, type=Path)
    p.add_argument("--limit", type=int, default=0)
    main(**vars(p.parse_args()))
