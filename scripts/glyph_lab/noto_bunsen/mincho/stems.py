"""Join selected stems of fitted Noto donors in their 1000-unit em.

References use zero-based contours in component order, including counters.
A cap is the inclusive run of vertices at the free end of a stroke. Removing
the cap and continuing both edges into a bar preserves its original width.
"""

from noto_parts import check

from ..donors import join
from ..static import assembled
from .alternates import END, curve, line, remap, start


def point(p, i):
    return p[i][1][-1]


def arc(p, first, last):
    """Open a closed contour, including a possible implicit line back to vertex 0."""
    if first < last:
        return p[first + 1 : last + 1]
    wrap = [] if point(p, 0) == point(p, -2) else [line(*point(p, 0))]
    return p[first + 1 : -1] + wrap + p[1 : last + 1]


def attach(paths, bar, e, stem, a, b, axis=0):
    """Attach a vertical or horizontal stem to the straight edge ending at e."""
    q, p = paths[bar], paths[stem]
    prev = e - 1 if e else -2
    x, y = point(q, prev)[:: 1 - 2 * axis]
    end, level = point(q, e)[:: 1 - 2 * axis]
    left = point(p, b)[axis]
    r = point(p, a)[axis]
    check(
        y == level
        and (x < left < r < end or x > left > r > end)
        and (e == 0 or q[e][0] == "lineTo"),
        f"Stem outside bar {bar} {e}: {x} {left} {r} {end}",
    )

    def corner(t):
        return line(t, y) if not axis else line(y, t)

    rest = arc(p, b, a)
    check(len(rest) > 2, "Short stem")
    # Preserve curved ends right up to the point where the extension begins.
    if rest[0][0] != "lineTo" or point(rest, 0)[axis] != left:
        rest.insert(0, line(*point(p, b)))
    if rest[-1][0] == "lineTo" and point(rest, -2)[axis] == r:
        rest = rest[:-1]
    at = e if e else -1
    paths[bar] = q[:at] + [corner(left)] + rest + [corner(r)] + q[at:]
    paths[stem] = []


def fuse(paths, i, a, b, j, c, d):
    """Remove facing terminals and continue one stem into the other."""
    p, q = paths[i], paths[j]
    y = arc(q, d, c)
    x = arc(p, b, a)
    check(all(t[0] == "lineTo" for t in [x[0], x[-1], y[0], y[-1]]), "Curved stitch")
    left, r = point(x, 0)[0], point(x, -2)[0]
    y[0] = line(r, point(y, 0)[1])
    y[-2] = line(left, point(y, -2)[1])
    paths[i] = [start(*point(x, 0))] + x[1:-1] + y[:-1] + [END]
    paths[j] = []


def split(segments):
    paths = []
    for s in segments:
        k = 0
        for n, op in enumerate(s):
            if op[0] == "closePath":
                paths.append(s[k : n + 1])
                k = n + 1
        check(k == len(s), "Broken path")
    return paths


def open_center(p, n):
    """垔 with two side counters and the two middle uprights open below."""
    head = p[n + 3]
    check(len(head) == 26 and len(p[n + 5]) == 23, "Expected right side of 湮")
    a, b = point(head, 4)[0], point(head, 20)[0]
    left, r = point(p[n], 1)[0], point(p[n], 0)[0]
    y = point(head, 4)[1]
    foot = point(head, 8)[1] + 17
    base = point(head, 11)[1]
    check(a < left < r < b and foot < base < y, "Reversed counter")

    def leg(x, X):
        return [
            line(x, foot),
            line(x + 10, foot),
            curve((x + 27, foot), (X, foot + 10), (X, foot + 18)),
        ]

    p[n + 3] = (
        head[:12]
        + [line(a, base)]
        + leg(a, left)
        + [line(left, y), line(r, y)]
        + leg(r, b)
        + [line(b, base)]
        + head[12:]
    )
    p[n] = p[n + 1] = []
    p[n + 5] = remap(p[n + 5], lambda x, y: (x, y - round(max(0, y - 230) * 0.34)))


def two_posts(p):
    """Keep the short crossbars on the outside of the two posts of 丗."""
    top, _, _, b = p
    check(len(b) == 32 and len(top) == 17, "Unexpected crossbars")
    h = point(p[1], 0)[1]
    x = point(top, 5)[0]
    X = point(top, 7)[0]
    p[0] = (
        top[:5]
        + [line(x, h), line(point(b, 22)[0], h), line(*point(b, 11))]
        + b[12:-1]
        + [line(*point(b, 0))]
        + b[1:6]
        + [line(point(b, 5)[0], h), line(X, h)]
        + top[8:]
    )
    p[1] = p[2] = p[3] = []


def slim(p):
    # Straight inner left stroke below 田, in place of the diagonal of 碑.
    q = p[5]
    p[5] = (
        q[:6]
        + [
            line(205, 166),
            line(205, 256),
            curve((222, 259), (232, 265), (234, 277)),
            line(150, 289),
            line(150, 166),
        ]
        + q[11:]
    )


def left_side(p):
    q = p[2]
    t = p[3]
    a = point(q, 0)[0]
    b = point(q, 3)[0]
    p[2] = (
        [start(*point(q, 3))]
        + q[4:24]
        + [
            line(a, 389),
            curve((a, 201), (158, 43), point(t, 1)),
            t[2],
            curve((218, 47), (b, 179), (b, 389)),
            END,
        ]
    )
    p[3] = []


def vertical(p):
    q = p[2]
    p[2] = (
        q[:2]
        + [
            line(549, 553),
            line(549, 600),
            curve((571, 604), (582, 610), (585, 623)),
            line(484, 635),
            line(484, 436),
            line(495, 436),
            curve((520, 436), (549, 449), (549, 456)),
            line(549, 525),
        ]
        + q[9:]
    )


def straight_hand(p):
    # The crossbar of 扌 continues past the top of 王.
    a, b = p
    q = remap(b, lambda x, y: (x, y - 16 if y >= 530 else y))
    p[0] = [start(*point(q, 0)), q[1]] + a[2:27] + q[24:]
    p[1] = (
        [start(610, 527)]
        + b[5:23]
        + [line(676, 486), curve((700, 490), (709, 502), (712, 514)), END]
    )


def bridge_upper(p):
    a = p[0]
    # Preserve the short left sweep of 忎 as a separate contour.
    p.append([start(*point(a, 3))] + a[4:10] + [END])
    p[0] = (
        a[:2]
        + [
            line(548, 658),
            line(566, 713),
            curve((588, 714), (599, 720), (606, 733)),
            line(504, 753),
            line(490, 658),
        ]
        + a[11:13]
        + [line(484, 631), line(455, 520), line(510, 520), line(541, 631)]
        + a[18:]
    )
    p[1] = (
        p[1][:13]
        + [line(507, 482), line(541, 631)]
        + arc(p[0], 12, 9)
        + [line(450, 482)]
        + p[1][13:]
    )
    p[0] = []


def slope(p):
    q = p[0]
    p[2] = (
        p[2][:37]
        + [line(505, 609), line(571, 770)]
        + arc(q, 7, 2)
        + [line(484, 770), line(450, 609)]
        + p[2][37:]
    )
    p[0] = []


def diagonal(p):
    q = p[1]
    p[1] = (
        q[:12]
        + [
            line(396, 462),
            curve((471, 499), (511, 543), (527, 606)),
            line(459, 606),
            curve((451, 547), (410, 499), (327, 462)),
        ]
        + q[17:]
    )
    p[0] = p[0][:15] + [line(459, 606)] + arc(p[1], 14, 13) + p[0][15:]
    p[1] = []


def axe(p):
    upper, left, cross = p
    p[0] = (
        [
            start(*point(upper, 0)),
            curve((720, 785), (441, 730), (234, 712)),
            line(169, 742),
            line(*point(left, 0)),
        ]
        + [
            curve((169, 271), (140, 77), point(left, 1)),
            left[2],
            curve((197, 50), (232, 225), (235, 373)),
        ]
        + cross[9:-1]
        + cross[1:7]
        + [line(235, 402), line(235, 693)]
        + upper[3:]
    )
    p[1] = p[2] = []


def continuation(p):
    q, t = p[1:3]
    p[1] = (
        q[:3]
        + [curve((721, 426), (631, 111), point(t, 3))]
        + t[4:8]
        + [curve((772, 360), (852, 552), point(q, 5))]
        + q[6:]
    )
    p[2] = []


def central(p):
    # The middle post extends through the bottom bar of 山.
    q = remap(
        p[5],
        lambda x, y: (
            x,
            (
                y + (y - 190)
                if y >= 200
                else y + 59
                if y >= 25
                else y + 42
                if y > 0
                else y + 19
            ),
        ),
    )
    h = point(q, 14)[1]
    x = point(q, 5)[0]
    y = point(q, 2)[0]
    p[5] = (
        q[:15]
        + [
            line(x, h),
            line(x, -81),
            line(x + 13, -81),
            curve((x + 30, -81), (y, -72), (y, -64)),
            line(y, h),
        ]
        + q[15:]
    )
    attach(p, 3, 5, 5, 3, 5)


def summit(p):
    q = p[0]
    t = p[1]
    p[0] = (
        q[:4]
        + [curve((241, 688), (355, 702), (463, 718))]
        + t[7:12]
        + [
            line(172, 201),
            line(184, 201),
            curve((203, 201), (236, 211), (236, 220)),
            line(236, 238),
        ]
        + t[16:-1]
        + t[1:4]
        + [line(528, 727), curve((641, 743), (739, 761), point(q, 4))]
        + q[5:]
    )
    p[1] = []


def double_foot(p):
    # Two posts between 田 and 廾, with a counter between them.
    q, b = p[2], p[7]
    y = point(q, 1)[1]
    x = point(b, 10)[0]
    X = point(b, 2)[0]
    p[2] = (
        q[:2] + [line(x, y)] + b[11:-1] + [line(*point(b, 0)), b[1], line(X, y)] + q[2:]
    )
    p[7] = [start(point(b, 8)[0], y), line(point(b, 4)[0], y)] + b[5:8] + [END]


def double_bar(p):
    # Vertical sides below the second bar, leaving the last horizontal free.
    q = p[1]
    y = point(q, 10)[1]
    h = point(q, 0)[1]
    p[1] = (
        q[0:1]
        + [line(716, h), line(716, y)]
        + q[5:11]
        + [line(298, y), line(298, h)]
        + q[13:]
    )
    p[2] = [start(363, h), line(363, y), line(651, y), line(651, h), END]
    attach(p, 1, 7, 0, 5, 7)


def left_curve(p):
    q, b = p[2], p[6]
    p[2] = (
        q[:8]
        + [
            line(251, 445),
            curve((251, 361), (193, 331), (126, 290)),
            line(136, 278),
            curve((154, 284), (169, 290), (183, 296)),
        ]
        + b[8:-1]
        + [line(*point(b, 0))]
        + b[1:6]
        + [line(247, 335), curve((293, 368), (311, 399), (315, 427))]
        + q[12:]
    )
    p[6] = []


def sweeps(p):
    q = p[2]
    p[2] = (
        q[:7]
        + [
            curve((170, 238), (285, 329), (364, 437)),
            line(615, 437),
            curve((707, 309), (795, 247), (894, 197)),
            curve((900, 228), (925, 247), (958, 257)),
            line(961, 269),
            curve((857, 286), (726, 354), (640, 437)),
        ]
        + q[10:]
    )
    p[1] = []
    attach(p, 2, 2, 0, 3, 5)


# Each sequence uses the donor order and CFF contour order of parts-006.tsv.
# Donor version, face, CID, ring numbers and placement are pinned in that file.
# Tuples give the attachment routine followed by its arguments.
def beneath_eye(p):
    # Join the two legs of 見 directly to the lowest horizontal in 香.
    h, a, b = p[1], p[5], p[6]
    p[1] = (
        h[:15]
        + [line(349, 158)]
        + a[2:4]
        + [curve((283, -47), (409, 33), (420, 158)), line(572, 158)]
        + b[2:14]
        + [line(637, 158)]
        + h[15:]
    )
    p[5] = p[6] = []


def shared_stroke(p):
    a, b = p[2], p[9]
    # The long bar under 立 runs across the rightward slant of 戈.
    p[2] = (
        a[:4]
        + [line(628, 531)]
        + b[22:29]
        + [line(*b[0][1][0])]
        + b[1:9]
        + [curve((712, 342), (698, 423), (690, 531)), line(940, 531)]
        + [curve((957, 531), (966, 536), (969, 547)), line(879, 620), line(835, 560)]
        + [line(687, 560)]
        + b[15:18]
        + [curve((611, 744), (616, 628), (620, 560))]
        + a[8:]
    )
    p[1] = [
        start(183, 685),
        line(169, 680),
        curve((191, 653), (207, 609), (209, 577)),
        curve((251, 549), (292, 627), (183, 685)),
        END,
    ]
    p[9] = []


FORMS = {
    "𡪳": ("寠馨篼", (beneath_eye,)),
    "𢨒": ("贛䴀㦼", (shared_stroke,)),
    "𠀛": (
        "叁褭笍",
        (attach, 0, 2, 1, 10, 1),
        (attach, 0, 6, 2, 22, 24),
    ),
    "𠋿": (
        "葆湮",
        (open_center, 1),
    ),
    "𠑾": (
        "㲋𥆩𤦻",
        (left_side,),
    ),
    "𠙻": (
        "叁亢嶨",
        (attach, 0, 2, 1, 9, 0),
        (attach, 0, 6, 2, 2, 4),
    ),
    "𠦔": (
        "臯丗",
        (two_posts,),
    ),
    "𠧳": (
        "苫眔䚲",
        (attach, 1, 12, 4, 3, 5),
    ),
    "𡉈": (
        "㩫蛀",
        (straight_hand,),
    ),
    "𡋰": (
        "𦬕刓鋎",
        (attach, 2, 4, 1, 10, 12),
        (attach, 3, 0, 0, 10, 12),
    ),
    "𡑢": (
        "㵩塓㵩",
        (attach, 3, 24, 5, 3, 5),
    ),
    "𡟽": (
        "姠湮",
        (open_center, 2),
    ),
    "𡴄": (
        "崇䒗",
        (diagonal,),
    ),
    "𡹆": (
        "崑髻毒",
        (attach, 0, 15, 1, 4, 6),
    ),
    "𡿹": (
        "邕巤另山",
        (central,),
    ),
    "𢀄": (
        "螛顓㜉雝",
        (attach, 0, 27, 1, 10, 12),
    ),
    "𢀘": (
        "篻亓",
        (attach, 1, 2, 0, 9, 0),
    ),
    "𢂉": (
        "䳤劥䳤貥",
        (fuse, 0, 6, 8, 1, 9, 0),
        (fuse, 2, 6, 8, 3, 3, 5),
    ),
    "𢍚": (
        "尭㚄㟖",
        (attach, 1, 12, 0, 10, 12),
        (double_foot,),
    ),
    "𢪐": (
        "呈䠾㰡㰡",
        (attach, 0, 22, 2, 0, 2),
    ),
    "𢲖": (
        "攇湮",
        (open_center, 1),
    ),
    "𢽛": (
        "禩碑𢽴",
        (slim,),
    ),
    "𣂑": (
        "湲䝇辻",
        (axe,),
    ),
    "𤣪": (
        "贡宺禀",
        (fuse, 2, 0, 2, 4, 9, 0),
        (attach, 0, 13, 2, 0, 2),
    ),
    "𤣫": (
        "豈桒号",
        (attach, 0, 2, 1, 14, 0),
        (attach, 2, 0, 0, 7, 9),
    ),
    "𥉢": (
        "𥅈湮",
        (open_center, 4),
    ),
    "𦘸": (
        "艹肌肐",
        (attach, 4, 1, 0, 1, 3),
    ),
    "𦤔": (
        "實臱髣",
        (attach, 0, 5, 5, 2, 4),
        (attach, 1, 2, 0, 41, 43),
    ),
    "𦬈": (
        "蔟煢",
        (vertical,),
        (attach, 3, 0, 2, 6, 8),
    ),
    "𦭩": (
        "草嵤亣",
        (attach, 1, 10, 2, 2, 4),
    ),
    "𩑋": (
        "夏喨槵",
        (attach, 3, 20, 5, 13, 0),
        (attach, 3, 20, 4, 3, 0),
    ),
    "𫝔": (
        "桒菨蕘",
        (double_bar,),
    ),
    "𬽍": (
        "毫桒袞㠀",
        (attach, 3, 2, 4, 2, 4),
    ),
    "𭁡": (
        "賨冄",
        (slope,),
    ),
    "𭔄": (
        "官宫寜",
        (left_curve,),
    ),
    "𭕾": (
        "屲六",
        (attach, 1, 16, 2, 7, 9),
        (summit,),
    ),
    "𭖀": (
        "崐琴勽",
        (continuation,),
    ),
    "𭘆": (
        "亮坐",
        (attach, 0, 4, 1, 13, 15),
    ),
    "𭜙": (
        "𠦄蓘慕",
        (sweeps,),
    ),
    "𭤧": (
        "粱芀",
        (attach, 1, 16, 0, 10, 12),
    ),
    "𭥚": (
        "暜沯",
        (attach, 2, 7, 3, 10, 12),
    ),
    "𭾜": (
        "忎苜",
        (bridge_upper,),
    ),
    "𮏩": (
        "菓帯苿",
        (attach, 1, 24, 4, 33, 1),
    ),
    "𮮠": (
        "龷㡀",
        (attach, 0, 9, 5, 3, 5),
    ),
}
ADJUSTMENTS = {f"{ord(c):X}": v for c, v in FORMS.items()}


def connect(rows, segments, spec):
    donors, *actions = spec
    check("".join(row["donor"] for row in rows) == donors, "Unexpected stem donors")
    # First reject collisions in the ordinary composition. Then edit the
    # affected ends explicitly, before the normal whole-glyph geometry tests.
    join(segments)
    paths = split(segments)
    for routine, *args in actions:
        routine(paths, *args)
    return assembled([p for p in paths if p])
