"""The IVS forms of four name-use ideographs still missing from Text 005.

All indices and coordinates refer to the pinned Noto Serif CJK font. No
external raster or font is consulted. Keep the full Japanese strokes and
change only the relevant joins, end positions or alternate selection.
"""

from noto_parts import check, rings, unicode_map

from ..static import assembled, to_tt
from .variants import remap


def line(x, y):
    return "lineTo", ((x, y),)


def curve(a, b, c):
    return "curveTo", (a, b, c)


def draw(noto):
    glyphs = noto.getGlyphSet()
    cmap = noto.getBestCmap()
    uvs = unicode_map(noto)
    for cp, default in (
        (0x651D, "cid19851"),
        (0x727D, "cid25778"),
        (0x8A3B, "cid37625"),
        (0x8D73, "cid39081"),
    ):
        check(cmap[cp] == default, "Unexpected Japanese design")

    # 攝. The upper and lower-right 耳 have projecting bars on MJ012918.
    # Both stop at the right stem on MJ012919. Only the upper one projects
    # on MJ012920. The default MJ012921 has triangle terminals in both.
    master = rings(glyphs["cid19851"])
    yield (0x651D, 0xE0102), "cid19851", to_tt(glyphs["cid19851"].draw)
    for selector, ears in ((0xE0104, (1, 7)), (0xE0105, (7,))):
        paths = list(master)
        for index in ears:
            p = paths[index]
            paths[index] = p[:7] + p[11:]
        yield (
            (0x651D, selector),
            "cid19851 / 耳 " + ",".join(map(str, ears)),
            assembled(paths),
        )

    # 牽. Bring the second oblique stroke up to the dot above the 冖.
    # Reconnect the sloping stroke with the lower segment, leaving a
    # continuous stem at the centre of the cover.
    paths = rings(glyphs["cid25778"])
    old = paths[1]
    paths[1] = (
        old[:11]
        + [line(407, 525), curve((367, 494), (326, 465), (289, 440))]
        + old[13:21]
        + [line(335, 440), curve((383, 468), (432, 497), (474, 525))]
        + old[23:30]
        + [
            line(500, 554),
            curve((563, 582), (627, 616), (669, 644)),
            curve((693, 639), (709, 649), (714, 661)),
            line(618, 678),
            curve((568, 644), (485, 607), (426, 583)),
            curve((422, 599), (406, 616), (393, 625)),
        ]
        + old[37:]
    )
    yield (0x727D, 0xE0102), "cid25778 / 幺", assembled(paths)

    # 註. A continuous vertical in 主 instead of a second brush entry
    # immediately under the horizontal. Use the original stem width.
    paths = rings(glyphs["cid37625"])
    upper, lower = paths[4:6]
    paths[4:6] = [
        upper[:4] + [line(640, 613)] + lower[1:19] + [line(705, 613)] + upper[4:]
    ]
    paths[4] = remap(paths[4], lambda x, y: (x + 16 if x < 450 and y > 600 else x, y))
    yield (0x8A3B, 0xE0103), "cid37625 / 主", assembled(paths)

    # 赳. The diagonal stops at the stem on MJ025172. MJ025173 has
    # the triangle terminal already present in Noto's Japanese IVS.
    paths = rings(glyphs["cid39081"])
    paths[0] = paths[0][:7] + paths[0][11:]
    yield (0x8D73, 0xE0103), "cid39081 / 右", assembled(paths)
    cid = uvs[0x8D73, 0xE0101]
    check(cid == "cid62737", "Unexpected 赳 alternate")
    yield (0x8D73, 0xE0104), cid, to_tt(glyphs[cid].draw)
