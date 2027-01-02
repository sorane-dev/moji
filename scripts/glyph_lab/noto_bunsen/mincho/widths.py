"""Width variants drawn only from Noto Serif and Noto Serif CJK."""

from __future__ import annotations

from collections import defaultdict
from copy import deepcopy

from noto_parts import check

from ..repertoire import aliases, mapping
from ..static import EM, SCALE, to_tt
from .nonhan import latin_glyph
from .sources import feature


def variants(plan, noto, latin):
    steps = defaultdict(dict)

    def use(tag, src, out):
        if src != out:
            steps[tag].setdefault(src, out)

    cjk = noto.getGlyphSet()
    roman = latin.getGlyphSet()
    inputs = aliases(mapping(noto))
    cmap = latin.getBestCmap()
    slots = {
        n: t for t, (kind, n) in plan.origins.items() if kind in ("cjk", "extra-cjk")
    }

    def japanese(cid):
        if cid in slots:
            return slots[cid]
        for key in inputs.get(cid, ()):
            if key in plan.keys and len(key) == 1:
                return plan.keys[key]
        w = round(noto["hmtx"][cid][0] * SCALE)
        g = plan.put((), to_tt(cjk[cid].draw), "extra-width", cid, width=w)
        slots[cid] = g
        plan.purposes[g] = "Noto Serif CJK width variant"
        return g

    for tag in ("fwid", "hwid", "pwid"):
        for src, cid in sorted(feature(noto, tag).items()):
            for key in inputs.get(src, ()):
                if len(key) != 1 or key not in plan.keys:
                    continue
                name = plan.keys[key]
                target = japanese(cid)
                desired = {"fwid": EM, "hwid": EM // 2}.get(tag)
                if desired and plan.horizontal[target][0] != desired:
                    continue
                use(tag, name, target)
                if tag == "hwid":
                    use("pwid", target, name)
                if tag == "fwid" and key[0] < 128:
                    use("pwid", target, name)

    def latin_width(tag, name, n, w):
        g, width = latin_glyph(latin, roman, n, w)
        dst = plan.put((), g, "extra-width", f"Noto Serif {n} {tag}", width=width)
        plan.purposes[dst] = tag + " " + n
        use(tag, name, dst)
        return dst

    for cp, n in sorted(cmap.items()):
        name = plan.keys[cp,]
        natural = plan.western[n]
        if cp in range(48, 58):
            use("pwid", name, natural)
        if (
            name not in steps["hwid"]
            and chr(cp) in "¡¥«»¿ÄÇÑÖÜßàáâäçèéêëíîïñóôöùúûüʻʼ“”˜"
        ):
            dst = latin_width("hwid", name, n, 500)
            use("pwid", dst, natural)
        if chr(cp) in "±×÷°′″§¶−‘’" and name not in steps["fwid"]:
            cid = noto.getBestCmap().get(cp)
            if cid and noto["hmtx"][cid][0] == 1000 and plan.horizontal[name][0] != EM:
                dst = plan.put((), to_tt(cjk[cid].draw), "extra-width", cid, width=EM)
                plan.purposes[dst] = "fwid " + n
                use("fwid", name, dst)
                use("pwid", dst, name)
    # Preserve the same design for each spacing accent and its combining
    # alias. The JP donor has no palt entry for the double hyphen.
    for tag, text, width in (
        ("hwid", "¯", 500),
        ("fwid", "°′″¨´", 1000),
        ("pwid", "゠", 540),
    ):
        advance = round(width * SCALE)
        for c in text:
            name = plan.keys[ord(c),]
            old = plan.horizontal[name][0]
            check(name not in steps[tag] and old != advance, f"Redundant {tag} {c}")
            copy = deepcopy(plan.glyphs[name])
            copy.coordinates.translate((round((advance - old) / 2), 0))
            provenance = plan.origins[name][1]
            dst = plan.put(
                (), copy, "extra-width", f"{provenance} {tag}", width=advance
            )
            plan.purposes[dst] = f"{tag} U+{ord(c):04X}"
            use(tag, name, dst)
            use("fwid" if tag == "pwid" else "pwid", dst, name)

    # A deliberately tabular, slashed zero for the Japanese half-em figures.
    zero = feature(latin, "zero")[cmap[ord("0")]]
    ordinary = plan.keys[ord("0"),]
    if ordinary in steps["hwid"]:
        latin_width("zero", steps["hwid"][ordinary], zero, 500)
    check(
        all(steps[k] for k in ("fwid", "hwid", "pwid", "zero")),
        "Incomplete width features",
    )
    plan.widths = dict(steps)
