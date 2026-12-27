"""Draw the actual OTC in Pango/fontconfig with no other fonts available.

Requires the system Python with gi, Cairo and Pango. Run in a fresh
process per collection so that fontconfig reads the private configuration.
"""

import argparse
import csv
import os
import unicodedata as ud
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.sax.saxutils import escape

from compact_collection import inspect
from duo_otc import digest, require
from duo_otc_specimen import GJ_SOURCES, store

PINS = {
    "Duo": GJ_SOURCES,
    "Mincho": "d51f42b5db17eadd6044283d6d561f6f018b69c40c2138980f7840d93f1094a2",
    "Gothic": "5b18cdeec483aa63fe92f6bd4e8bd8e691ecc291fa4b3964a49b1c01403bfe2d",
}


def roster(path, style):
    require(digest(path) == PINS[style], "wrong source list")
    gj = {}
    mj = set()
    ex = []
    with path.open(encoding="utf8") as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            face = row["face"]
            for s in row["sequences"].split(" | "):
                if not s.startswith("U+") or " " in s:
                    continue
                cp = int(s.removeprefix("U+"), 16)
                if face == "MJ":
                    mj.add(chr(cp))
                if face == "GJ" and row["gj_name"]:
                    gj[row["gj_name"]] = chr(cp)
                elif face == "EX" and (
                    0x3400 <= cp <= 0x9FFF or 0x20000 <= cp <= 0x3FFFF
                ):
                    ex.append(chr(cp))
    require(
        len(gj) == len(set(gj.values())) == 9420
        and len(set(ex)) == (0 if style == "Duo" else 50021),
        "bad fallback sample",
    )
    return gj, ex, {c for c in ex if ud.normalize("NFC", c) in mj}


def render(font, style, sources, output, previous, edition=None, version=None):
    import cairo
    import gi

    gi.require_foreign("cairo")
    gi.require_version("Pango", "1.0")
    gi.require_version("PangoCairo", "1.0")
    from gi.repository import Pango, PangoCairo

    families = [f"Bunsen {style} Pan Compact {g}" for g in ("MJ", "GJ", "EX")]
    if edition:
        families = [edition.family(group) for group in edition.groups]
    elif previous:
        families = [s.replace(" Pan Compact ", " ") for s in families]
    gj, ex, normalized = roster(sources, style)
    duo = style == "Duo"
    require(len(normalized) == (0 if duo else 530), "unexpected compatibility mapping")
    width, height = 1600, 1024
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
    c = cairo.Context(surface)

    def color(hexval):
        c.set_source_rgb(*(int(hexval[i : i + 2], 16) / 255 for i in (0, 2, 4)))

    paper, ink, muted, accent, rule = "FBFAF6", "132B2D", "3B5653", "A23B23", "BBC6BE"
    color(paper)
    c.paint()

    def shape(text, weight, size, primary=None):
        desc = Pango.FontDescription()
        desc.set_family(",".join(families) if primary is None else families[primary])
        desc.set_variations("wght=" + str(weight))
        desc.set_absolute_size(size * Pango.SCALE)
        layout = PangoCairo.create_layout(c)
        layout.set_font_description(desc)
        layout.set_text(text, -1)
        if layout.get_unknown_glyphs_count():
            raise ValueError("missing glyph in " + repr(text[:120]))
        data = text.encode()
        spans = []
        it = layout.get_iter()
        while True:
            run = it.get_run_readonly()
            if run:
                item = run.item
                value = data[item.offset : item.offset + item.length].decode()
                if value.strip():
                    spans.append((value, item.analysis.font.describe().get_family()))
            if not it.next_run():
                break
        return layout, spans

    def draw(x, y, text, px, w=400, hue=ink, expect=0, end=1540):
        layout, used = shape(text, w, px)
        require(
            used and all(f == families[expect] for _, f in used), f"wrong font {used}"
        )
        a, b = layout.get_pixel_size()
        require(x + a <= end, f"overflow {text} {a + x} > {end}")
        color(hue)
        c.move_to(x, y - b / 2)
        PangoCairo.show_layout(c, layout)
        return used

    def line(y, hue=rule, size=1):
        color(hue)
        c.rectangle(68, y, 1464, size)
        c.fill()

    if edition:
        from bunsen_families import VERSION

        draw(66, 86, edition.label, 72, 550, end=860)
        draw(870, 88, "可変ウェイト", 29, 450, accent, end=1134)
        draw(1148, 72, "  +  ".join(edition.groups) + "   /   OTC", 25, 450, muted)
        draw(
            1150,
            116,
            f"v{version or VERSION}     {font.stat().st_size / 1e6:.2f} MB",
            24,
            400,
            muted,
        )
    else:
        jp = "文選明朝" if style == "Mincho" else "文選ゴシック"
        draw(66, 86, jp, 74, 550)
        draw(604, 87, "広域軽量版", 36, 400, accent)
        draw(1148, 72, "Pan-CJK   /   VF   +   OTC", 26, 450, muted)
        draw(
            1150,
            116,
            "v0.12.0     " + f"{font.stat().st_size / 1e6:.2f} MB",
            24,
            400,
            muted,
        )
    line(158, ink, 2)
    headings = [
        (68, "太さ"),
        (207, "本文"),
        (679, "MJ　異体字"),
        (984, "GJ　行政事務標準文字"),
        (1280, "EX　拡張漢字"),
    ]
    if duo:
        headings = [*headings[:2], (792, "MJ　異体字"), (1168, "GJ　行政事務標準文字")]
    for x, label in headings:
        draw(x, 202, label, 22, 500, muted)
    mj = "博\U000e010a博\U000e010b葛\U000e0100葛\U000e0101"
    if duo:
        mj = "博\U000e010a博\U000e010b葛\U000e0102葛\U000e0103"
    labels = ["GJ000557", "GJ000661", "GJ005213", "GJ009300"]
    sample = "".join(gj[k] for k in labels)
    extra = "".join(chr(c) for c in (0x3403, 0x3918, 0x204F7, 0x235D7))
    checks = []
    for i, w in enumerate([300, 400, 500, 600, 700]):
        y = 304 + i * 124
        line(y - 62)
        draw(67, y, str(w), 39, w, accent)
        if duo:
            draw(205, y, "春の光、秋の月。", 66, w, end=788)
            a = draw(792, y, mj, 66, w, end=1168)
            b = draw(1168, y, sample, 66, w, expect=1)
            d = []
        else:
            draw(205, y, "春の光が差す。", 60, w, end=671)
            a = draw(679, y, mj, 58, w, end=978)
            b = draw(984, y, sample, 58, w, expect=1, end=1270)
            d = draw(1280, y, extra, 58, w, expect=2)
        checks.append({"weight": w, "runs": a + b + d})
    line(862, ink, 2)
    draw(
        68,
        911,
        "本文はMJ面、行政事務標準文字の私用符号はGJ面で組んでいます。"
        if duo
        else "1つのファイルで、戸籍や住民票に使われる文字、異体字、拡張漢字を組み合わせて表示できます。",
        27,
        430,
    )
    draw(
        68,
        970,
        "GJ の例　"
        + "　".join(labels)
        + ("" if duo else "　　　EX の例　U+3403　U+3918　U+204F7　U+235D7"),
        22,
        400,
        muted,
    )
    if not previous:
        surface.write_to_png(str(output / "specimen.png"))
    for w in (300, 400, 473, 500, 600, 700):
        for letters, member in [("".join(gj.values()), 1), ("".join(ex), 2)]:
            for start in range(0, len(letters), 96):
                chunk = letters[start : start + 96]
                text = "文" + "文".join(chunk) + "文"
                _, runs = shape(text, w, 22)
                # Pango may use the NFC mapping in the primary MJ font
                # for compatibility ideographs in the EX repertoire.
                runs = [(ch, name) for seq, name in runs for ch in seq]
                expected = [
                    (
                        ch,
                        families[0]
                        if ch == "文" or ch in normalized
                        else families[member],
                    )
                    for ch in text
                ]
                if member == 2:
                    _, direct = shape(chunk, w, 22, primary=2)
                    require(
                        all(name == families[2] for _, name in direct),
                        "direct EX resolution",
                    )
                if expected != runs:
                    at = next(
                        (i for i, (x, y) in enumerate(zip(expected, runs)) if x != y),
                        min(len(runs), len(expected)),
                    )
                    raise ValueError(
                        f"wrong fallback at {start} wght={w} {at} actual {runs[at : at + 3]} vs expected {expected[at : at + 3]}"
                    )
        print(style, w, len(gj), len(ex), flush=True)
    store(
        output / "pango.json",
        {
            "styles": families,
            "font": digest(font),
            "sources": digest(sources),
            "version": Pango.version_string(),
            "rows": checks,
            "weights": [300, 400, 473, 500, 600, 700],
            "gj_per_weight": len(gj),
            "ex_cjk_per_weight": len(ex),
            "ex_via_nfc_mj": len(normalized),
        },
    )


def proof(font, style, sources, output, previous=False, renamed=False, version=None):
    edition = None
    require(not version or renamed, "--version requires --renamed")
    if renamed:
        from bunsen_families import EDITIONS

        edition = next(e for e in EDITIONS if e.filename == font.name)
        require(style == edition.style and not previous, "wrong edition")
        require(len(inspect(font)) == len(edition.groups), "unexpected number of faces")
    elif style == "Duo":
        raise ValueError("Use --renamed for Duo or the earlier compact_specimen.py")
    elif not previous:
        require(len(inspect(font)) == 3, "expected three faces")
    output.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory() as tmp:
        t = Path(tmp)
        (t / "fonts").mkdir()
        (t / "cache").mkdir()
        (t / "fonts/Pan.otc").symlink_to(font.resolve())
        config = t / "fonts.conf"
        base = escape(tmp)
        config.write_text(
            f"<fontconfig><dir>{base}/fonts</dir><cachedir>{base}/cache</cachedir></fontconfig>"
        )
        os.environ["FONTCONFIG_FILE"] = str(config)
        os.environ["XDG_CACHE_HOME"] = str(t / "cache")
        render(font, style, sources, output, previous, edition, version)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("font", type=Path)
    p.add_argument("style", choices=PINS)
    p.add_argument("sources", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--previous", action="store_true")
    p.add_argument("--renamed", action="store_true", help="v0.13 family names")
    p.add_argument(
        "--version", help="Version label for a later release with the same family names"
    )
    proof(**vars(p.parse_args()))
