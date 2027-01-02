"""Inside the two small frames of 麗. Keep the central post independent."""

from fontTools.pens.reverseContourPen import reversedContour

from .alternates import END, curve, line, remap, shift, start
from .chambers import paired
from .compact import cell
from .fragments import fit
from .registered_forms import finish
from .singles import Drawing


def deer(s, *box, inner="stem"):
    a, b, c, d, p, *tail, q = s.glyph("麗", 62985, 1)
    # Keep the feet clear of 广 and its central upright. The original has
    # near-tangencies that close when reduced to the left or right side.
    right = (
        [start(581, 694), line(581, 538)] + shift(p[28:30], 19, 17) + [line(640, 664)]
    )
    right += (
        p[31:32]
        + shift(p[32:35], 0, 31)
        + p[35:39]
        + [line(642, 694), line(581, 722), END]
    )
    left = q[:1] + shift(q[1:4], 0, 20) + q[4:6] + shift(q[6:9], 0, 10) + q[9:]
    base = (
        [start(474, 582)]
        + p[3:25]
        + [line(537, 555), curve((545, 557), (549, 563), (550, 571)), END]
    )
    if inner == "dot":
        c, d = s.part("麗", 46789, keep=(2, 3))
        c = fit([c], 221, 532, 367, 640)[0]
        d = fit([d], 653, 536, 789, 642)[0]
    elif inner == "two":
        c, d = [[s.cross(x, x + 147, y, 0.31) for y in (550, 616)] for x in (179, 620)]
    feet = [shift(z, 0, -9) for z in tail[-2:]]
    return fit(
        [
            a,
            b,
            left,
            right,
            base,
            *tail[:-2],
            *feet,
            *(c + d if inner == "two" else [c, d]),
        ],
        *box,
    )


def draw(original):
    s = Drawing(original)
    note = "麗の左右の囲いの中を短い縦画に。鹿の頭にも縦画を置く"
    p = s.glyph("㿛", 5722)[13]
    yield finish(
        s,
        "㿛",
        note,
        s.part("㿛", 5722, keep=(4,)),
        p[:2] + p[7:],
        s.upright(509, 711, 842),
        deer(s, 206, -78, 965, 680),
    )
    p = s.glyph("廲", 17130)[11]
    yield finish(
        s,
        "廲",
        "广の下は" + note,
        p[:2] + p[6:],
        s.upright(489, 714, 842),
        deer(s, 150, -78, 948, 686),
    )
    yield finish(
        s,
        "䕻",
        "草冠を左右に分け、" + note,
        paired(s, 48, 960, 664, 838),
        deer(s, 39, -79, 960, 666),
    )
    yield finish(
        s,
        "𦌿",
        "罒の下は" + note,
        s.part("蘉", 35555, 114, 653, 929, 827, keep=(1, 2, 3, 4)),
        deer(s, 39, -79, 960, 634),
    )
    yield finish(
        s,
        "䚕",
        note + "。右に見",
        deer(s, 24, -45, 567, 822),
        s.part("䚕", 7588, 550, -79, 974, 817, keep=(13, 14, 15, 16)),
    )
    yield finish(
        s,
        "囇",
        "口の右は" + note,
        s.part("囇", 13087, 47, 94, 310, 788, keep=(13, 14)),
        deer(s, 288, -77, 974, 828),
    )
    yield finish(
        s,
        "矖",
        "目の右は" + note,
        s.part("矖", 28115, 52, -18, 302, 792, keep=(12, 13, 14, 15)),
        deer(s, 294, -78, 971, 819),
    )
    yield finish(
        s,
        "穲",
        "禾の右は" + note,
        s.part("程", 29068, 22, -79, 362, 836, keep=(3,)),
        deer(s, 329, -78, 972, 822),
    )
    yield finish(
        s,
        "邐",
        "一点のしんにょう。" + note,
        s.part("逃", 40254, keep=(2, 5)),
        deer(s, 270, 38, 952, 835),
        variation=2,
    )
    yield finish(
        s,
        "𣀷",
        note + "。右は攴",
        deer(s, 20, -79, 612, 823),
        s.part("㪃", 4248, 579, -72, 977, 837, keep=(0, 1)),
    )
    yield finish(
        s,
        "𠠫",
        "左は麗。二つの囲いの中は点、鹿の頭は縦画。右に刂",
        deer(s, 34, -78, 657, 824, inner="dot"),
        s.part("剽", 11332, 686, -78, 961, 819, keep=(3, 4)),
    )
    yield finish(
        s,
        "苄",
        "草冠を左右に分け、下の上に短い縦画を離して置く",
        paired(s, 57, 948, 570, 838),
        s.upright(465, 482, 615),
        s.part("苄", 33631, keep=(2,)),
    )
    yield finish(
        s,
        "嘉",
        "吉の下の横画に短い縦画を二本通す。その下に加",
        s.part("嘉", 12748, 52, 586, 945, 838, keep=(5,)),
        cell(s, 212, 412, 797, 526, stem=63),
        s.upright(342, 238, 383),
        s.upright(620, 238, 383),
        s.cross(42, 961, 290, 0.72),
        s.part("嘉", 12748, 39, -78, 931, 215, keep=(1, 2, 3)),
        variation=3,
    )
    shoulder = s.glyph("嘉", 62093, 1)[1]
    # This form has two tapering strokes passing through the bar.
    right = (
        shoulder[:2]
        + [line(579, 275)]
        + shoulder[13:16]
        + [line(662, 304)]
        + shoulder[21:]
    )
    left = list(reversedContour(remap(right, lambda x, y: (1010 - x, y))))
    yield finish(
        s,
        "嘉",
        "吉の下は斜めの二画を横画の下へ通す。下に加",
        s.part("嘉", 12748, 52, 586, 945, 838, keep=(5,)),
        cell(s, 212, 412, 797, 526, stem=63),
        fit([left, right], 297, 214, 716, 386),
        s.cross(42, 961, 290, 0.72),
        s.part("嘉", 12748, 39, -78, 931, 215, keep=(1, 2, 3)),
        variation=4,
    )
    yield finish(
        s,
        "𨏽",
        "車の右は麗の二つの囲いに横画を二本ずつ置く",
        s.part("軋", 39685, 23, -77, 371, 835, keep=(1, 2, 3, 4, 5)),
        deer(s, 334, -80, 979, 825, inner="two"),
    )
