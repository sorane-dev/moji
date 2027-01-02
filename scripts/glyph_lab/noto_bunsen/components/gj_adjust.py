"""Resolve the reviewed GJ corrections against the pinned pair of CFF donors."""

from __future__ import annotations

from noto_parts import check, rings

from ..donors import cut
from ..mincho import regional
from . import gj_fit, recipes
from . import gj_strokes as s
from .gj_parts import render

# figure / source pair / side / shift / observation / operation / alternate / extra
PLANS = {
    "GJ007296": (35060, 35216, 1, 15, "高の上を縦画に", None, None, None),
    "GJ000337": (
        15272,
        31758,
        1,
        -24,
        "缶の山の左を止める",
        s.foot,
        None,
        ("山", 15875),
    ),
    "GJ001063": (
        10093,
        38467,
        1,
        -24,
        "内の左払いを縦画から離す",
        s.inside,
        None,
        None,
    ),
    "GJ001461": (10856, 21035, 0, -15, "八の右払いの起筆を揃える", s.eight, None, None),
    "GJ002042": (12498, 31115, 1, 12, "文の下に月の縦画を揃える", s.moon, None, None),
    "GJ003705": (
        60079,
        21751,
        1,
        6,
        "匚の左の止めと非の三本目の横画",
        s.frame,
        None,
        ("山", 15875),
    ),
    "GJ003739": (40668, 4240, 0, 12, "夫の右払い", s.husband, None, ("夫", 14061)),
    "GJ005119": (24967, 20471, 1, 24, "山の左を止める", s.foot, None, ("山", 15875)),
    "GJ006106": (
        29054,
        31378,
        1,
        6,
        "恵の車の下は横画のみ",
        s.favour,
        None,
        ("恵", 17791),
    ),
    "GJ006112": (28978, 16521, 1, 9, "喬の上を天の横画に", s.high, None, ("天", 14057)),
    "GJ008590": (42265, 28647, 1, 18, "臣の左を止める", s.foot, None, ("山", 15875)),
    "GJ004086": (
        20320,
        25285,
        1,
        12,
        "缶の山の左を止める",
        s.foot,
        None,
        ("山", 15875),
    ),
    "GJ006360": (31579, 45511, 1, -12, "屯の左を止める", s.foot, None, ("山", 15875)),
    "GJ008356": (41346, 3259, 1, 18, "岩の山の左を止める", s.foot, None, ("山", 15875)),
    "GJ009085": (
        46682,
        46658,
        1,
        12,
        "鸟の折れの前を縦に止める",
        s.foot,
        None,
        ("山", 15875),
    ),
    "GJ005858": (
        36801,
        21079,
        0,
        12,
        "左は礻。衤の短い払いを除く",
        s.shrine,
        None,
        None,
    ),
    "GJ006811": (33561, 33717, 1, 6, "仙の山の左を止める", s.hermit, None, None),
    "GJ004809": (24229, 23820, 1, 18, "満の内側の山の左を止める", s.full, None, None),
    "GJ002831": (
        16331,
        14785,
        1,
        12,
        "岸の山の左端を止める",
        None,
        ("硸", "JP", 28350, "2,3,4"),
        None,
    ),
    "GJ000090": (
        13719,
        14785,
        1,
        -6,
        "岸の山の左端を止める",
        None,
        ("硸", "JP", 28350, "2,3,4"),
        None,
    ),
    "GJ006662": (32926, 33356, 1, -6, "毛の横画二本を水平に", s.level, None, None),
    "GJ001349": (59440, 18202, 1, 6, "貫の上の縦画を立てる", s.vertical, None, None),
    "GJ006984": (
        34052,
        34316,
        1,
        18,
        "肥の月の中は横画二本",
        s.months,
        ("萉", "JP", 34315, "0,1,2,3,4,5"),
        None,
    ),
    "GJ005874": (
        28843,
        29544,
        1,
        -18,
        "身の下は右上がり",
        None,
        ("鯓", "TC", 45662, "10,11,12,13"),
        None,
    ),
    "GJ003156": (
        17231,
        29544,
        1,
        -18,
        "身の下は右上がり",
        None,
        ("鯓", "TC", 45662, "10,11,12,13"),
        None,
    ),
    "GJ004759": (
        24435,
        21652,
        1,
        12,
        "奏の最終画は右払い",
        None,
        ("凑", "JP", 11065, "2,3,4"),
        None,
    ),
    "GJ008827": (19963, 60806, 0, 12, "果の右下は右払い", s.tree, None, ("森", 21412)),
    "GJ006583": (
        32150,
        39702,
        0,
        12,
        "耒の右下は右払い",
        s.plough,
        None,
        ("森", 21412),
    ),
    "GJ003515": (
        21936,
        17793,
        0,
        -12,
        "二つ目の木の右下は右払い",
        s.grove,
        None,
        ("森", 21412),
    ),
    "GJ007864": (
        61112,
        16505,
        1,
        -6,
        "米の右下は右払い",
        s.rice,
        ("嶙", "HK", 16505, "0,1,2,4,5,6,7"),
        ("森", 21412),
    ),
    "GJ008509": (41697, 20517, 1, 18, "景の中段を縦画に", s.capital, None, None),
    "GJ004509": (22520, 47410, 0, 6, "兪の上は人の右払い", s.roof, None, ("全", 10904)),
    "GJ003978": (20375, 26355, 1, 12, "车の左下は斜画の下端を出す", s.car, None, None),
    "GJ009348": (
        32119,
        7781,
        1,
        12,
        "車の右の縦画に接した点",
        s.dot,
        None,
        ("犬", 25855),
    ),
    "GJ008873": (28527, 61396, 1, -18, "石と頁の間は点", s.stone, None, ("犬", 25855)),
    "GJ001946": (17161, 26951, 1, 12, "用の右の縦画を止める", s.use, None, None),
    "GJ004607": (24435, 22950, 1, 0, "匚の下を縦に止める", s.square, None, None),
    "GJ001622": (
        11110,
        44214,
        0,
        6,
        "山の左を止め、下を比の左下の形に",
        s.mountain,
        None,
        ("比", 22767),
    ),
    "GJ004094": (
        20546,
        12671,
        1,
        18,
        "老の匕は斜めの画を戻し、右下をはねる",
        s.old,
        None,
        ("老", 32122),
    ),
    "GJ002274": (13971, 13961, 1, 0, "卩のはねの前を縦に", s.hook, None, None),
    "GJ009224": (15447, 10904, 1, -18, "宀と王の間隔を狭める", None, None, None),
}


def instructions(k, axis, original):
    a, b, side, d, label, fix, change, donor = PLANS[k]
    check(
        [p["cid"] for p in original] == [f"cid{n:05}" for n in (a, b)],
        "Changed GJ pair " + k,
    )
    new = [
        dict(p, x=str(x), y=str(y))
        for p, (x, y) in zip(original, gj_fit.moves(axis, d), strict=True)
    ]
    patch = {
        "label": label,
        "side": side,
        "operation": fix.__name__ if fix else "select",
    }
    if change:
        char, region, n, paths = change
        new[side].update(donor=char, region=region, cid=f"cid{n:05}", rings=paths)
    if donor:
        patch.update(donor=donor[0], region="JP", cid=f"cid{donor[1]:05}")
    return new, patch


def revise(row):
    row["initial"]["recipe"] = row["recipe"]
    row["recipe"], row["patch"] = instructions(row["id"], row["axis"], row["recipe"])


def draw(row, entry, bank):
    k = row["id"]
    axis = row["axis"]
    patch = row["patch"]
    check(
        (row["recipe"], patch) == instructions(k, axis, row["initial"]["recipe"])
        and axis in ("⿰", "⿱")
        and all(
            p["keys"] == recipes.key(entry["inputs"][0])
            and p["version"] == regional.CURRENT
            and p["axis"] == p["knots"] == "-"
            and p["dx"] == p["dy"] == "0"
            and p["slot"] == str(j)
            for j, p in enumerate(row["recipe"], 1)
        ),
        "Stale GJ adjustment " + k,
    )
    op = PLANS[k][5]
    if not op:
        return gj_fit.replay(entry, axis, row["recipe"], bank)
    maps, glyphs = bank[regional.CURRENT]

    def group(p):
        return rings(glyphs[regional.resolve(maps, p["donor"], p["region"], p["cid"])])

    ops = []
    for j, p in enumerate(row["recipe"]):
        if j == patch["side"]:
            src = group(p)
            op(src, group(patch) if "donor" in patch else None)
            ops.append(
                cut(
                    src,
                    tuple(map(int, p["rings"].split(","))),
                    int(p["x"]),
                    int(p["y"]),
                )
            )
        else:
            ops.append(regional.piece(p, bank)[1])
    glyph, parts, gap = gj_fit.geometry_of(ops)
    proof, *actual = render([glyph, *parts])
    check(gj_fit.reread(axis, proof, actual), "Changed part separation " + k)
    return glyph, gap
