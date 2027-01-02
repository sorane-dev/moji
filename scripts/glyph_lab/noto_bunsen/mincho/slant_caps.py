"""Forms with the rising upper stroke of 壬."""

from .alternates import remap
from .clouds import rain
from .leaves import leaf
from .registered_forms import finish
from .singles import Drawing, ink


def draw(original):
    s = Drawing(original)
    yield finish(
        s,
        "𦣨",
        "臣に任。壬の頭は左払い",
        s.part("䑑", 6934, 43, -52, 403, 805, keep=(4, 5, 6, 7)),
        ink(s.part("任", 9868, 392, -79, 608, 833, keep=(1,)), 4, 0),
        ink(s.part("任", 9868, 574, -34, 966, 800, keep=(0,)), 8, 0),
    )
    yield finish(
        s,
        "𦹠",
        "草冠は中央で分ける。左は歹、右は下を壬にした呈",
        *leaf(s, 640),
        s.part("茢", 33826, 40, -78, 475, 580, keep=(3,)),
        ink(s.part("珵", 26358, 486, -46, 970, 622, keep=(0, 1, 2)), 6, 2),
    )
    yield finish(
        s,
        "𨙼",
        "左は壬。上は左払い、下は短く上げて右はおおざと",
        [
            remap(
                p, lambda x, y: (x, y + (355 if y > 325 else (172 if y > 150 else 0)))
            )
            for p in s.part("郢", 40768, keep=(2,))
        ],
        s.part("郢", 40768, keep=(3,)),
    )
    man = s.part("任", 9868, 34, -77, 209, 445, keep=(1,))
    yield finish(
        s,
        "𩄸",
        "雨冠の下は任と攴。壬の頭は左払い、下は右上がり",
        rain(s, 476),
        ink(man, 7, 3),
        ink(s.part("郢", 40768, 206, -60, 580, 430, keep=(2,)), 4, 1),
        ink(s.part("㪞", 4275, 534, -69, 969, 425, keep=(7, 8)), 3, 3),
    )
    yield finish(
        s,
        "𦔽",
        "耳の下の横画は右の縦画まで。右は壬",
        s.part("聴", 32352, keep=(8, 9, 10, 11)),
        ink(s.part("𡈼", 59712, 440, -38, 966, 827), 10, 0),
    )
    yield finish(
        s,
        "𦷺",
        "左右に分けた草冠に紝。糸偏は下の中央を縦画にし、壬の横画から離す",
        *leaf(s, 650),
        ink(s.part("紡", 30748, 36, -77, 422, 618, keep=(0, 1, 3, 4)), 1, 4),
        ink(s.part("𡈼", 59712, 440, -39, 972, 601), 10, 3),
    )
