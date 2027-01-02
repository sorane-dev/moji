"""Use the left-falling stroke under paired 目, even with another 又 below."""

from .alternates import END, curve, line, start
from .fragments import fit
from .registered_forms import finish
from .singles import Drawing


def watch(s, x, r=964, y=-77, t=832):
    v = s.glyph("懼", 18501)[3:]
    # Open the junction between the second 目 and the short stroke.
    p = v[1]
    v[1] = [
        start(452, 456),
        *p[1:31],
        line(704, 392),
        curve((722, 392), (734, 399), (738, 411)),
        line(653, 435),
        line(626, 355),
        *p[50:],
    ]
    v.append(
        [
            start(669, 449),
            line(679, 449),
            curve((704, 449), (728, 458), (728, 465)),
            *p[36:47],
            END,
        ]
    )
    return fit(v, x, y, r, t)


def grasp(s, x, r=964, y=-77, t=830, short=False):
    v = s.glyph("攫", 19880)[1 : 11 if short else 13]
    p = v[1]
    # The full-size donor joins both strokes to the eyes. Lower the bar to
    # leave white space above it in the narrower forms.
    v[1] = [
        start(638, 548),
        curve((632, 523), (625, 494), (614, 470)),
        line(487, 470),
        line(503, 501),
        curve((522, 500), (535, 509), (538, 518)),
        line(458, 548),
        curve((419, 465), (350, 365), (281, 304)),
        *p[22:42],
        curve((870, 413), (844, 425), (844, 425)),
        line(819, 404),
        line(687, 404),
        line(687, 440),
        line(899, 440),
        curve((913, 440), (922, 445), (925, 456)),
        curve((898, 482), (857, 515), (857, 515)),
        line(820, 470),
        line(652, 470),
        curve((668, 483), (679, 493), (691, 504)),
        curve((710, 503), (721, 511), (725, 520)),
        END,
    ]
    v[7] = [start(477, 440), line(625, 440), *v[7][2:]]
    v.append([start(555, 571), *p[7:20], END])
    v.append(
        [
            start(677, 554),
            line(685, 554),
            curve((703, 554), (732, 561), (734, 565)),
            *p[55:66],
            END,
        ]
    )
    return fit(v, x, y, r, t)


def leather(s):
    v = s.glyph("韔", 43766)
    p = [
        start(288, 61),
        *v[7][3:18],
        line(348, 288),
        line(288, 288),
        line(288, 235),
        line(59, 235),
        line(67, 205),
        line(288, 205),
        line(288, 90),
        line(161, 90),
        line(175, 144),
        curve((192, 146), (204, 154), (206, 164)),
        line(118, 183),
        line(77, 21),
        line(135, 7),
        line(153, 61),
        END,
    ]
    return fit([*v[2:6], p], 30, -78, 397, 837)


def draw(original):
    s = Drawing(original)
    desc = "瞿の二つの目の下、隹の短い画は左払い"
    for ch, c, cid, p, x in (
        ("㜹", "㜹", 3356, (0, 12), 334),
        ("㩴", "㩴", 4233, (11,), 309),
        ("㬬", "㬬", 4428, (11, 12, 13), 359),
        ("䂂", "䂂", 5899, (11, 12, 13, 14), 364),
        ("忂", "忂", 17517, (0, 1), 286),
        ("爠", "爔", 25580, (0, 1), 340),
        ("鑺", "鑺", 42421, (0, 1, 2), 388),
        ("𤣓", "獟", 26138, (4,), 338),
        ("𥗫", "䃤", 6000, (3, 4), 364),
        ("𦔬", "耱", 32215, (6,), 374),
    ):
        yield finish(s, ch, desc, s.part(c, cid, keep=p), watch(s, x))
    for ch, c, cid, p, edge, x in (
        ("𩉗", "䩈", 8581, tuple(range(5, 11)), 411, 420),
        ("𩽩", "䲉", 9191, (0, 1, 2, 3, 6, 7, 8, 9, 10, 11), 389, 381),
    ):
        yield finish(
            s, ch, desc, s.part(c, cid, 31, -78, edge, 829, keep=p), watch(s, x)
        )
    yield finish(
        s,
        "𥎡",
        desc,
        s.part("務", 11471, 31, -78, 390, 569, keep=(3,)),
        s.part("務", 11471, 49, 555, 373, 829, keep=(4,)),
        watch(s, 346),
    )
    yield finish(s, "𩧘", desc, horse(s), watch(s, 391))
    for ch, c, cid, p, x in (
        ("𩁯", "雖", 43234, (4, 5, 6, 7), 552),
        ("𩧚", "騗", 44824, tuple(range(7)), 530),
    ):
        yield finish(
            s,
            ch,
            desc,
            watch(s, 32, x, -78, 824),
            s.part(c, cid, x - 20, -78, 972, 831, keep=p),
        )
    yield finish(
        s,
        "𬖇",
        "竹冠に" + desc,
        s.part("⺮", 60701, 37, 631, 965, 844),
        watch(s, 55, 938, -79, 623),
    )
    desc = "矍の二つの目の下、隹の短い画は左払い"
    for ch, c, cid, p, x in (
        ("䂄", "䂂", 5899, (11, 12, 13, 14), 371),
        ("彏", "彏", 17320, (0,), 371),
        ("欔", "欔", 22422, (12,), 350),
        ("𡤬", "㜹", 3356, (0, 12), 338),
        ("𢖦", "忂", 17517, (0, 1), 296),
    ):
        yield finish(s, ch, desc, s.part(c, cid, keep=p), grasp(s, x))
    for ch, c, cid, p, edge, x in (
        ("𥤘", "䄧", 6072, (1,), 397, 391),
        ("𦣒", "䏣", 6810, (4, 5, 6), 335, 337),
        ("𦫇", "䑺", 6979, (0, 1, 2, 3), 377, 366),
        ("𨏹", "䡋", 8043, (2, 3, 4, 5, 6), 392, 402),
    ):
        yield finish(
            s, ch, desc, s.part(c, cid, 31, -78, edge, 829, keep=p), grasp(s, x)
        )
    for ch, c, cid, p, x in (
        ("䣤", "䣤", 8204, (1,), 635),
        ("𧢭", "䚀", 7566, (4, 5, 6, 7), 536),
        ("𪈴", "鵑", 46235, (0, 1, 2, 3, 9, 10, 11), 518),
    ):
        yield finish(
            s,
            ch,
            desc,
            grasp(s, 34, x, 195, 832, short=True),
            s.part("䣤", 8204, 41, -77, x - 6, 174, keep=(0,)),
            s.part(c, cid, x + 26, -77, 972, 827, keep=p),
        )
    yield finish(s, "𩏺", desc + "。韋の下は斜めに折る", leather(s), grasp(s, 414))


def horse(s):
    paths = s.part("騠", 44839, 31, -78, 397, 829, keep=tuple(range(8)))
    (paths[2],) = fit([paths[2]], 231, 162, 300, 268, keep=False)
    return paths
