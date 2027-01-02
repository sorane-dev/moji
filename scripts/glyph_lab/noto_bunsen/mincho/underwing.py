"""Short strokes under compressed top halves, including rare MJ forms."""

from .alternates import END, curve, line, start
from .herons import grass
from .registered_forms import finish
from .singles import Drawing, ink
from .watchers import grasp


def perch(s, y, x=53, r=943, b=-78):
    return ink(s.part("隻", 43180, x, b, r, y, keep=(2, 3, 4, 5)), 1, 1)


def roof(s, y):
    return ink(s.part("㚝", 3162, 36, y, 964, 841, keep=(0,)), 4, 5)


def draw(original):
    s = Drawing(original)
    note = "下の隹の短い画を左に払う"
    yield finish(
        s,
        "𩀉",
        "上は胡。" + note,
        s.part("胡", 32574, 44, 402, 936, 834),
        perch(s, 387),
    )
    yield finish(
        s,
        "𩀰",
        "上は從。" + note,
        s.part("熧", 25341, 44, 398, 966, 842, keep=(1, 3, 4, 5)),
        perch(s, 380),
    )
    yield finish(
        s,
        "𩁐",
        "上は路。" + note,
        s.part("露", 43454, 47, 395, 970, 838, keep=(4, 5, 6, 7, 8, 9)),
        perch(s, 374),
    )
    yield finish(
        s,
        "𩁡",
        "上は穀。冖の下に一と禾。" + note,
        s.part("穀", 29168, 28, 582, 515, 841, keep=(0, 2)),
        s.cross(113, 419, 554, 0.38),
        ink(s.part("穀", 29168, 40, 342, 507, 537, keep=(1,)), 1, 5),
        s.part("穀", 29168, 508, 367, 958, 826, keep=(3, 4, 5)),
        perch(s, 312),
    )
    yield finish(
        s,
        "𮥿",
        "亠の頭に縦画、下に口を二つ置く。" + note,
        s.part("交", 9738, 53, 670, 954, 841, keep=(2,)),
        s.part("喌", 12518, 106, 407, 909, 625, keep=(6, 7, 8, 9)),
        perch(s, 384),
    )
    top = s.part("斃", 20012, 27, 389, 967, 839, keep=(0, 1, 2, 3))
    del top[1][33]
    yield finish(
        s,
        "䨆",
        "敝の左上は左払い、右上は点、冂の右下をはねる。" + note,
        top,
        perch(s, 369),
    )
    yield finish(
        s,
        "𡚜",
        "大の下の雚の草冠は中央の横画を開く。" + note,
        roof(s, 549),
        s.part("艹", 58885, 204, 473, 807, 611, variant=1),
        s.part("觀", 37383, 168, 310, 860, 454, keep=(0, 1, 6, 7)),
        perch(s, 292, 76, 934),
    )
    yield finish(
        s,
        "𡚟",
        "大の下は難。隹の短い画を左に払う",
        roof(s, 581),
        s.part("難", 43266, 71, -73, 912, 571),
    )
    yield finish(
        s, "𡚠", "大の下に矍。" + note, roof(s, 596), grasp(s, 67, 932, -75, 589)
    )

    yield finish(
        s,
        "㿑",
        "病垂の頭は縦画、羽の左右は払い。" + note,
        s.part("痙", 27229, keep=(3, 5)),
        s.part("翟", 32035, 289, 414, 918, 674, keep=(0, 1)),
        s.part("翟", 32035, 268, -78, 955, 391, keep=(2, 3, 4, 5)),
    )
    gate = s.part("簡", 30187, 106, -78, 939, 600, keep=(0, 1, 2, 3, 4, 5))
    gate[2][6:12] = [
        line(832, 5),
        curve((832, -9), (826, -13), (809, -13)),
        line(745, -13),
        line(745, -28),
        curve((788, -31), (805, -43), (805, -78)),
    ]
    nest = ink(s.part("隻", 43180, 207, -6, 791, 276, keep=(2, 3, 4, 5)), 4, 3)
    del nest[1][36]
    yield finish(
        s,
        "䉮",
        "竹冠、門の中の隹の短い画は左払い",
        gate,
        s.part("簡", 30187, 38, 568, 971, 839, keep=(9, 10)),
        nest,
    )
    yield finish(
        s,
        "擓",
        "匯の隹の短い画は左払い",
        s.part("攜", 19848, 33, -78, 307, 835, keep=(0,)),
        s.part("匯", 11619, 332, -51, 959, 821),
    )
    yield finish(
        s,
        "䕹",
        "草冠は二つの十。雜の左下は木、隹の短い画は左払い",
        grass(s),
        s.part("雜", 43249, 33, -77, 963, 643),
    )
    body = ink(s.part("隻", 43180, 415, 276, 916, 565, keep=(2, 3, 4, 5)), 5, 3)
    del body[1][36]
    yield finish(
        s,
        "𣡛",
        "匚の中は二つの十、隹、臼。隹の短い画は左払い",
        s.part("㯓", 4608, 33, -77, 310, 830, keep=(7,)),
        s.part("匣", 11595, 333, -78, 967, 817, keep=(5,)),
        grass(s, 431, 933, 586, 712),
        body,
        ink(s.part("臼", 33186, 460, 54, 851, 251), 5, 4),
    )
    # Split the last pair of strokes in 廾. Leave both feet level.
    left = [
        start(45, 98),
        line(53, 68),
        line(267, 68),
        curve((258, -6), (184, -45), (36, -67)),
        line(44, -82),
        curve((217, -70), (325, -43), (335, 68)),
        line(479, 68),
        curve((493, 68), (504, 73), (507, 84)),
        line(433, 149),
        line(392, 98),
        line(336, 98),
        line(336, 127),
        curve((359, 130), (369, 136), (370, 149)),
        line(267, 159),
        line(267, 98),
        END,
    ]
    right = [
        start(533, 98),
        line(541, 68),
        line(646, 68),
        line(646, -78),
        line(658, -78),
        curve((684, -78), (712, -62), (712, -51)),
        line(712, 68),
        line(934, 68),
        curve((948, 68), (958, 73), (961, 84)),
        line(886, 151),
        line(843, 98),
        line(712, 98),
        line(712, 128),
        curve((735, 132), (744, 139), (747, 152)),
        line(646, 162),
        line(646, 98),
        END,
    ]
    yield finish(
        s,
        "𦿠",
        "草冠、下の廾はそれぞれ左右を分ける。隺の短い画は左払い",
        grass(s),
        s.part("隺", 43178, 37, 174, 961, 644),
        left,
        right,
    )
