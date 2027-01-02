"""Static Regular, with shared GJ decisions for two-face and OFF5 builds."""

from __future__ import annotations

from fontTools.fontBuilder import FontBuilder
from noto_parts import check

from .. import VERSION, build

STEM = "BunsenMinchoOFL-Civic"
PACKAGE = f"{STEM}-v{VERSION}"
TTC = STEM + "-Regular.otc"
OFF = STEM + "-OFF5-Regular.ttf"
SIZES = (65436, 9422)
SHARED = 2
TOTAL = sum(SIZES) - SHARED
REGISTRY = "administrative.tsv"


def target(member, gid):
    """Only the missing glyph and the shared space are common to both faces."""
    check(member in (0, 1) and 0 <= gid < SIZES[member], "GID outside source")
    return gid if not member or gid < SHARED else gid + SIZES[0] - SHARED


def name(font, member=0, *, edition="", identity=""):
    names = build.names(member)
    suffix = (" " + edition) if edition else (" GJ" if member else "")
    en = build.FAMILY + " Civic" + suffix
    ja = "文選明朝 OFL 自治体試作" + suffix
    ps = en.replace(" ", "") + "-Regular"
    if edition:
        check(not member, "Single face only")
        names[0] += " " + build.ADMIN
    names[1] = {"en": en, "ja": ja}
    names[3] = f"{VERSION};MOJI;{ps};{identity[:16]}"
    names[4] = {"en": en + " Regular", "ja": ja + " Regular"}
    names[6] = ps
    names[10] = (
        "Independent Regular 400 pilot for municipal form checking. See OFL.txt and NOTICE.txt."
    )
    FontBuilder(font=font).setupNameTable(names, mac=False)
