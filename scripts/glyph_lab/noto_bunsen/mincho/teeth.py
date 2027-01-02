"""Even strokes, teeth, four dragons and turtles."""

from .alternates import END, line, remap, start, window
from .boars import parade
from .crossed_hands import again
from .forests import work
from .fragments import fit, solid
from .horses import tree
from .lips import drop
from .outstretched import broad
from .partners import people
from .singles import Drawing, ink
from .soils import cap
from .sprouts import shelter
from .strides import veil
from .walking import tight


def even(s, b=456):
    return s.part("齊", 47207, 36, b, 965, 841, keep=(0, 1, 4, 5))


def roofed(s, r=453):
    return s.part("齯", 47312, 36, -71, r, 839, keep=range(7))


def teeth(s, t=425, x=40, r=956):
    return s.part("齹", 47340, x, -77, r, t, keep=range(9))


def narrow(s):
    ps = s.part("齋", 47210)
    p = ps[2]
    ps[2] = p[:21] + p[25:]
    ps.append(s.stroke("㇔", 369, 583, 461, 695))
    p = ps[6]
    ps[6] = p[:3] + [line(745, 462), line(741, 481)] + p[5:]
    return fit(ps, 29, -64, 473, 842)


def mixed(s):
    yield s.finish(
        "𪖑",
        "鼻に縦と曲がり",
        s.part("鼻", 47181, 36, -77, 516, 838),
        s.stroke("㇙", 534, 96, 754, 735),
        s.stroke("㇟", 722, -45, 963, 833),
    )
    for c, u, cid in (("𪗅", "又", 11858), ("𪗍", "妻", 14358)):
        yield s.finish(
            c, f"齊の中に{u}", *even_parts(s), s.part(u, cid, 261, -43, 764, 294)
        )
    yield s.finish(
        "𪗐",
        "齊の下、囲いの中に人と田と日",
        even(s, 473),
        s.part("囗", 13116, 109, -75, 899, 483),
        shelter(s, 276, 418, 208, 781),
        solid(427, 313, 560, 334),
        s.part("田", 26957, 313, 157, 687, 287),
        s.part("日", 20195, 319, 16, 679, 144),
    )
    yield s.finish(
        "𪗒",
        "齋と匕、直の下部と夂",
        narrow(s),
        s.part("匕", 11567, 516, 639, 944, 839),
        s.part("目", 27746, 622, 311, 905, 618),
        s.post(504, 221, 617, 56, True),
        s.cross(522, 950, 227, 0.58),
        ink(s.part("夂", 13988, 462, -73, 963, 215), 6, 6),
    )
    yield s.finish(
        "𪗚",
        "齒の右、卜と乙",
        roofed(s, 514),
        s.upright(606, 515, 843),
        s.cross(627, 908, 676, 0.55),
        s.part("乙", 9633, 501, -32, 942, 576),
    )
    yield s.finish(
        "𪗲",
        "丷と目、中の横線を左右に分け、右に令",
        drop(s, 74, 575, 224, 815),
        ink(s.stroke("㇒", 258, 572, 408, 836), 12, 6),
        *tight(s, 68, -62, 415, 581),
        *[
            u
            for y in (126, 313)
            for u in (s.cross(94, 238, y, 0.36), solid(252, y, 365, y + 28))
        ],
        s.part("令", 9833, 452, -71, 966, 845),
    )


def even_parts(s):
    return [even(s, 468), s.part("齎", 47220, 68, -73, 922, 473, keep=(4, 5))]


def edge(s):
    yield s.finish(
        "𪙅",
        "齒と公、小の下に又",
        roofed(s, 425),
        s.part("公", 10913, 453, 469, 962, 824),
        s.post(686, 268, 459, 60, True),
        ink(s.stroke("㇒", 430, 266, 624, 431), 7, 5),
        drop(s, 798, 270, 966, 421),
        ink(again(s, 421, -78, 960, 298), 4, 3),
    )
    yield s.finish(
        "𪙒",
        "齒に千と二人、下に山",
        roofed(s, 425),
        cap(s, 476, 952, 835),
        s.cross(437, 965, 572, 0.57),
        s.upright(677, 256, 778),
        people(s, 452, 263, 647, 548),
        people(s, 774, 272, 964, 551),
        s.part("山", 15875, 523, -77, 941, 230),
    )
    yield s.finish(
        "𪙓",
        "圭と尤の下に齒",
        s.part("圭", 13250, 49, 455, 498, 838),
        s.part("尤", 15740, 472, 422, 948, 836),
        teeth(s),
    )
    yield s.finish(
        "𪙖",
        "釆と大と齒",
        s.part("釆", 41255, 43, 504, 954, 842),
        broad(s, 338, t=534),
        teeth(s, 321),
    )
    yield s.finish(
        "𪙪",
        "厂と二つの禾、下に齒",
        s.part("厂", 11750, 29, -73, 967, 822),
        *[s.part("禾", 28945, x, 435, x + 359, 703) for x in (223, 600)],
        teeth(s, 406, 197, 967),
    )
    yield s.finish(
        "𪙯",
        "亠の二横を左払いで貫く。右の縦画を四横の上に出す。下は齒",
        s.upright(465, 757, 839),
        s.cross(46, 951, 743, 0.64),
        s.cross(82, 942, 662, 0.62),
        ink(s.stroke("㇒", 38, 452, 431, 739), 8, 6),
        s.upright(197, 360, 535),
        s.post(382, 362, 560, 56, True),
        s.upright(607, 380, 642, 58),
        *[s.cross(401, 930, y, 0.52) for y in (382, 451, 518, 585)],
        teeth(s, 355),
    )
    yield s.finish(
        "𪙶",
        "易と舌の下に齒",
        s.part("易", 20266, 53, 411, 471, 821),
        s.part("舌", 33215, 500, 432, 946, 839),
        teeth(s, 427),
    )
    yield s.finish(
        "𪙸",
        "齒の右に縦を挟む四人と左",
        roofed(s, 423),
        *tree(s, 451, 362, 965, 837),
        s.cross(442, 965, 323, 0.62),
        s.stroke("㇒", 417, -77, 680, 342),
        *work(s, 582, -49, 959, 217),
    )
    yield s.finish(
        "𪙼",
        "縦の左右に四人、下は厂、工、齒",
        s.part("乊", 9612, 84, 759, 895, 844, keep=(2,)),
        s.upright(465, 580, 796),
        *parade(s, 97, 547, 895, 770, 83),
        s.part("厂", 11750, 50, -71, 946, 550),
        *work(s, 252, 328, 935, 458),
        teeth(s, 321, 216, 937),
    )
    yield s.finish(
        "𪚍",
        "二つの齒と差",
        teeth_at(s, 43, 359, 494, 832),
        teeth_at(s, 510, 359, 957, 832),
        s.part("差", 16679, 51, -57, 946, 353),
    )
    yield s.finish(
        "𪚥", "上下二段に四つの龍", *[twin_dragons(s, b) for b in (-75, 397)]
    )


def twin_dragons(s, b):
    ps = []
    for x in (35, 519):
        drake = s.part("龍", 47367, x, b, x + 442, b + 440)
        drake[0] = fit([drake[0]], x + 42, b + 315, x + 142, b + 378)[0]
        ps.extend(drake)
    return ps


def teeth_at(s, x, b, r, t):
    return s.part("齹", 47340, x, b, r, t, keep=range(9))


def carapace(s):
    a, p, c, _, e, _, _, _ = s.glyph("龜", 47400)
    straight = (
        p[:25]
        + [
            line(600, 672),
            line(600, 778),
            line(542, 778),
            line(542, 600),
            line(600, 600),
            line(600, 643),
            line(778, 643),
            line(778, 543),
            line(604, 543),
            line(542, 572),
            line(542, 401),
            line(455, 401),
            line(455, 515),
            line(479, 532),
            line(415, 579),
            line(389, 550),
            line(242, 550),
            line(242, 643),
            line(395, 643),
            line(395, 600),
            line(455, 600),
            line(455, 778),
            line(395, 778),
            line(395, 672),
            line(241, 672),
            line(181, 708),
        ]
        + p[37:]
    )
    yield s.finish(
        "𪚦",
        "龜の最上部を横画に。縦画二本は上で分け、中央に横画二本を通す",
        a,
        straight,
        c,
        e,
        s.cross(58, 959, 760, 0.63),
    )
    _, p, _, _, _, _, g, h = s.glyph("龜", 47400)
    frame = p[:1] + [line(455, 513)] + p[17:42] + [line(395, 401)] + p[43:]
    yield s.finish(
        "𪚧",
        "龜の右下に甲",
        frame,
        g,
        h,
        window(455, 543, 778, 643),
        s.part("甲", 26959, 536, 40, 910, 464),
    )
    a, p, *_ = s.glyph("龜", 47400)
    arms = [start(395, 401)] + p[43:63] + [line(395, 372), END]
    left = [start(395, 135)] + p[65:85] + [line(395, 105), END]
    yield s.finish(
        "𪚨",
        "宀に八、下は左右に横画と四角の中の交差",
        ink(veil(s, 61, 595, 946, 785), 4, 6),
        s.upright(445, 727, 839),
        ink(s.stroke("㇒", 54, 450, 371, 677), 8, 10),
        ink(s.part("兮", 10918, 466, 541, 952, 678, keep=(2,)), 8, 9),
        s.cross(262, 739, 470, 0.43),
        s.stroke("㇟", 431, -66, 961, 486),
        fit([arms, left], 59, -13, 405, 433),
        fit([a], 628, 153, 807, 350),
        s.part("口", 11898, 557, 69, 899, 405),
    )
    _, p, _, _, _, _, g, h = s.glyph("龜", 47400)
    frame = p[:1] + [line(455, 513)] + p[17:42] + [line(395, 401)] + p[43:]
    body = [
        remap(t, lambda x, y: (round(23 + x * 0.66), y))
        for t in (frame, g, h, window(455, 543, 778, 643))
    ]
    body[0] = body[0][:-10] + p[-10:-3] + body[0][-3:]
    yield s.finish(
        "𪚫",
        "龜の左と目、右側に丹",
        body,
        s.part("目", 27746, 367, 101, 549, 472),
        ink(s.part("丹", 9590, 569, 48, 967, 816), 6, 1),
    )


def draw(original):
    s = Drawing(original)
    yield from mixed(s)
    yield from edge(s)
    yield from carapace(s)
