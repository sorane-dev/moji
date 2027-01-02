"""Open the middle of 卝 on the listed figures only.

The two indices name opposite horizontal edges in the original CFF.
Separate the paths at the inside faces of both stems, keeping all the
curves on the two outer branches. Apply this before any local fit.
"""

from noto_parts import check

from .alternates import END, line, start
from .fragments import fit
from .names import curve
from .registered_forms import finish
from .shimesu import cap
from .singles import Drawing

# Character, CID, variation (or scalar), contour, lower and upper edge.
HEADS = (
    ("㙹", 3124, None, 0, 19, 7),
    ("㜴", 3351, None, 1, 19, 7),
    ("㝱", 3418, None, 2, 19, 7),
    ("㝲", 3419, None, 5, 27, 15),
    ("㠛", 3601, None, 1, 19, 7),
    ("㦜", 4001, None, 4, 19, 7),
    ("㩢", 4211, None, 5, 19, 7),
    ("㩲", 4230, None, 1, 19, 7),
    ("䁾", 5895, 2, 6, 19, 7),
    ("䌩", 6615, None, 10, 19, 7),
    ("䌯", 6623, None, 5, 19, 7),
    ("䑅", 6922, None, 0, 19, 7),
    ("䑏", 6932, None, 1, 19, 7),
    ("䙦", 7539, None, 1, 19, 7),
    ("䙮", 7547, None, 2, 19, 7),
    ("䚭", 7613, None, 0, 19, 7),
    ("䝔", 7789, None, 1, 41, 55),
    ("䟒", 7917, None, 1, 19, 7),
    ("䠢", 8000, None, 0, 8, 22),
    ("䠰", 8014, None, 1, 28, 42),
    ("䩏", 8588, None, 1, 44, 7),
    ("䯦", 9018, None, 6, 19, 7),
    ("劐", 11360, None, 4, 54, 7),
    ("壦", 13950, None, 0, 19, 7),
    ("嬳", 15277, None, 0, 4, 18),
    ("孉", 15324, None, 1, 19, 7),
    ("巏", 16623, None, 0, 19, 7),
    ("懱", 18479, None, 9, 19, 7),
    ("櫗", 22301, None, 0, 8, 22),
    ("獾", 26193, None, 1, 19, 7),
    ("瓁", 26719, None, 0, 70, 84),
    ("矆", 28086, None, 0, 53, 67),
    ("矔", 28111, None, 0, 19, 7),
    ("礣", 28641, None, 5, 31, 45),
    ("耯", 32210, None, 0, 5, 19),
    ("臒", 33096, None, 0, 4, 18),
    ("萈", 34314, None, 0, 8, 22),
    ("薎", 35248, None, 0, 8, 22),
    ("蘉", 35555, None, 0, 10, 24),
    ("蠸", 36577, None, 0, 8, 22),
    ("鄸", 40921, None, 1, 10, 24),
    ("酄", 40947, None, 0, 8, 22),
    ("鑖", 42349, None, 0, 8, 22),
    ("顭", 44030, None, 2, 8, 22),
    ("鱯", 45950, None, 5, 43, 57),
    ("鱴", 45960, 0, 4, 8, 22),
    ("鱹", 45969, None, 11, 19, 7),
    ("瀎", 24530, 0, 3, 8, 22),
)

# A component may share only one part of the original assignment.
EDITS = {
    ("407E+E0101", "襪"): ("2.003", "cid62687", 1, 14, 2),
    ("9800+E0102", "韄"): ("2.003", "cid43728", 0, 4, 18),
    ("20427", "懵"): ("2.003", "cid18486", 0, 7, 21),
    ("20FC5", "雈"): ("2.003", "cid43207", 0, None, None),
    ("20FC5", "芙"): ("2.003", "cid33528", 0, 7, 21),
    ("222D2", "蒦"): ("1.001", "cid35573", 3, 39, 53),
    ("22416", "莒"): ("2.003", "cid34052", 0, 7, 21),
    ("22447", "舊"): ("2.003", "cid33211", 0, 8, 22),
    ("227E1", "僃"): ("2.003", "cid10609", 0, 7, 21),
    ("240EB", "薨"): ("2.003", "cid35314", 0, 8, 22),
    ("243F9", "僃"): ("2.003", "cid10609", 0, 7, 21),
    ("24430", "蒦"): ("2.003", "cid34670", 0, 42, 56),
    ("2470D", "鑵"): ("2.003", "cid42410", 0, 7, 21),
    ("24ED9", "镬"): ("2.003", "cid42672", 1, 19, 7),
    ("24F01", "瞢"): ("2.003", "cid28027", 0, 7, 21),
    ("2502F", "鑖"): ("2.003", "cid42349", 0, 8, 22),
    ("2534A", "雚"): ("2.003", "cid43244", 0, 7, 21),
    ("255AA", "䪝"): ("2.003", "cid08667", 2, 5, 19),
    ("258EB", "櫗"): ("2.003", "cid22301", 0, 8, 22),
    ("2590A", "鑵"): ("2.003", "cid42410", 0, 7, 21),
    ("263CA", "萈"): ("2.003", "cid34314", 0, 8, 22),
    ("26EE7", "蒦"): ("2.003", "cid34670", 0, 42, 56),
    ("27A05", "菱"): ("1.001", "cid35185", 0, 5, 19),
    ("27F9B", "䪝"): ("2.003", "cid08667", 2, 5, 19),
    ("28782", "萑"): ("2.003", "cid34336", 1, 8, 22),
    ("288F1", "鑖"): ("2.003", "cid42349", 0, 8, 22),
    ("28BE0", "㜴"): ("2.003", "cid03351", 1, 19, 7),
    ("29067", "罐"): ("2.003", "cid31768", 1, 19, 7),
    ("297D3", "䪝"): ("2.003", "cid08667", 2, 5, 19),
    ("29AAD", "䪝"): ("2.003", "cid08667", 2, 5, 19),
    ("29E81", "蓁"): ("1.001", "cid35638", 0, 5, 19),
    ("2A1E1", "劐"): ("2.003", "cid11360", 4, 54, 7),
    ("2A1F4+E0101", "襪"): ("2.003", "cid62687", 1, 14, 2),
    ("2C235", "菊"): ("2.003", "cid34170", 1, 26, 40),
    ("2C7B8", "寛"): ("2.003", "cid62148", 1, 7, 21),
}


def separate(p, lower, upper):
    check(p[lower][0] == p[upper][0] == "lineTo", "Missing herb strokes")
    a, b, c, d = (p[t][1][-1] for t in (lower - 1, lower, upper - 1, upper))
    check(
        a[1] == b[1] < c[1] == d[1]
        and abs(a[0] - d[0]) <= 12
        and abs(b[0] - c[0]) <= 12
        and b[0] - a[0] >= 70,
        "Unexpected herb stem geometry",
    )

    def section(i, j):
        inside = p[i + 1 : j]
        if i > j:
            close = [] if p[-2][1][-1] == p[0][1][0] else [line(*p[0][1][0])]
            inside = p[i + 1 : -1] + close + p[1:j]
        return [start(*p[i][1][-1]), *inside, END]

    return section(lower, upper), section(upper, lower)


def two_crosses(p, lower, upper):
    """Two 十, both with inward arms. Unlike 卝, the left arm has a serif."""
    right, left = separate(p, lower, upper)
    a, lo = p[lower - 1][1][-1]
    b, hi = p[upper - 1][1][-1]
    check(b - a >= 200 and 26 <= hi - lo <= 31, "Unexpected width of paired crosses")
    end = (a + b) // 2 + 1
    left[-1:] = [
        line(end - 21, lo),
        curve((end - 9, lo), (end - 2, lo + 6), (end, lo + 15)),
        line(end - 54, lo + 62),
        line(end - 83, hi),
        END,
    ]
    right[-1:] = [line(end + 28, hi), line(end + 36, lo), END]
    return right, left


# The right-hand short stroke at the head of 隹 slopes to the left in
# these MJ drawings. Some CIDs have an isolated dot, some join the bar.
# The contour IDs below are for version 2.003 only.
# CID -> (contour, start edge, first edge after the dot).
ATTACHED = {
    13950: (1, 3, 6),
    16623: (1, 3, 7),
    15277: (0, 78, 82),
    26719: (0, 49, 53),
    28086: (0, 36, 40),
    28111: (1, 35, 39),
    32210: (0, 101, 105),
    33096: (0, 58, 62),
    33211: (1, 3, 6),
    43728: (0, 58, 62),
}
FREE = {
    3601: 0,
    4001: 0,
    4230: 0,
    6623: 0,
    6932: 0,
    7547: 0,
    7789: 0,
    7917: 0,
    8014: 0,
    8667: 0,
    11360: 2,
    26193: 0,
    31768: 0,
    34336: 0,
    42672: 0,
    45950: 0,
    45969: 4,
}


def lean(x, y):
    # x, y is the base of the stroke above the first horizontal.
    return [
        curve((x + 21, y + 16), (x + 36, y + 29), (x + 45, y + 42)),
        curve((x + 62, y + 42), (x + 70, y + 47), (x + 73, y + 55)),
        line(x + 7, y + 79),
        curve((x + 2, y + 54), (x - 12, y + 23), (x - 27, y)),
    ]


def swing(paths, cid):
    if cid in FREE:
        k = FREE[cid]
        p = paths[k]
        check(len(p) == 5, "Expected a separate stroke")
        x, y = p[2][1][-1]
        x += 8
        y -= 23
        paths[k] = [start(x, y), *lean(x, y), END]
    if cid in ATTACHED:
        k, i, j = ATTACHED[cid]
        p = paths[k]
        x, y = p[i - 1][1][-1]
        paths[k] = p[:i] + lean(x - 15, y) + p[j:]
    if cid == 7613:
        p = paths[1]
        paths[1] = p[:13] + [line(713, 434)] + p[17:]
        paths.append([start(685, 340), *lean(685, 340), END])
    return paths


def correct(src, cid, n, a, b):
    paths = list(src)
    # Split before extending or shortening a contour so all addresses
    # refer to the actual unmodified donor.
    if cid in ATTACHED and ATTACHED[cid][0] == n:
        _k, i, j = ATTACHED[cid]
        change = 4 - (j - i)
        if i < a:
            a += change
        if i < b:
            b += change
    swing(paths, cid)
    paths[n] = [p for row in separate(paths[n], a, b) for p in row]
    return paths


def change(row):
    if row["donor"] == "雈":
        return "隹の短い画を左払いに"
    note = "草冠の横画を分ける"
    if row["keys"] == "29E81":
        return note + "。三本の横画の上に短い縦画"
    if row["keys"] == "222D2":
        return note + "。隹の短い画を左払いに"
    return note


def revise(row, paths):
    version, cid, n, a, b = EDITS[row["keys"], row["donor"]]
    check(
        (row["version"], row["cid"]) == (version, cid)
        and (row["rings"] == "*" or str(n) in row["rings"].split(",")),
        "Changed herb donor",
    )
    paths = list(paths)
    if row["donor"] == "雈":
        paths[0] = [
            start(524, 499),
            curve((548, 534), (570, 556), (585, 589)),
            curve((607, 588), (622, 597), (626, 610)),
            line(526, 643),
            curve((521, 592), (503, 539), (489, 506)),
            END,
        ]
        return paths
    if row["keys"] == "26EE7":
        paths[n] = [p for row in two_crosses(paths[n], a, b) for p in row]
        return paths
    if row["keys"] == "222D2":
        paths[4] = [start(499, 589), *lean(499, 589), END]
    if row["keys"] == "29E81":
        # MJ055258. The first short stroke is upright. Begin the left
        # sweep at the upper horizontal of the three, below the crown.
        main = list(paths[3])
        check(len(main) == 41, "Changed 蓁")
        main[10:12] = [line(468, 498), curve((482, 522), (494, 546), (503, 570))]
        main[16:21] = [
            line(512, 600),
            line(512, 681),
            curve((533, 685), (544, 694), (546, 707)),
            line(445, 720),
            line(445, 600),
        ]
        main[23:25] = [line(440, 570), curve((431, 545), (418, 522), (402, 498))]
        paths[3] = main
    # Keep the original ring index for the component manifest.
    return correct(paths, int(cid[3:]) if version == "2.003" else None, n, a, b)


def draw(original):
    s = Drawing(original)
    for ch, cid, v, n, a, b in HEADS:
        src = list(s.glyph(ch, cid))
        if cid == 15324:
            alt = correct(s.glyph("㩲", 4230), 4230, 1, 19, 7)
            src = [src[0], src[-1], *fit(alt[:10], 342, -79, 968, 838)]
        else:
            src = correct(src, cid, n, a, b)
        note = "草冠の横画を左右の縦で止め、中央を空ける"
        if cid in FREE or cid in ATTACHED or cid in (7613, 15324):
            note += "。隹の短い画は左払い"
        if cid in (3418, 3419, 7539, 7547):
            slot = 1 if cid == 7547 else 0
            if cid in (3418, 3419):
                src[slot] = cap(s, 469, 714, 844)
                note += "。宀の頭は縦"
            else:
                src[slot] = cap(s, 170, 607, 835)
                note += "。衣偏の頭は縦"
        if cid in (6615, 6623):
            src = [r for j, r in enumerate(src) if j not in (1, 2, 3, 4)]
            src.extend(s.part("縞", 31265, 31, -76, 389, 837, keep=(0, 1, 8, 9)))
            note += "。糸偏の下は小"
        if cid in (24530, 45960):
            i, left, right = (9, 384, 563) if cid == 24530 else (16, 493, 661)
            p = src[i]
            src[i] = p[:5] + p[7:]
            src.append(s.cross(left, right, 119, 0.51))
            note += "。戈の左に短い横"
        yield finish(s, ch, note, src, variation=v)
