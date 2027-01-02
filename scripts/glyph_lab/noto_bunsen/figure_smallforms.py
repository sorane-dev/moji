"""Counter and contact checks for 𡕿, 𨚒 and 𫙫."""

from .figure_retainers import stats

EXPECTED = {
    "upper-eye": "three",
    "lower-snake": "closed",
    "few-hook": "gap",
    "few-bottom": "joined",
    "fish-arms": "single",
    "fish-bag": "closed",
}
NAMES = {
    "upper-eye": "一の下の目",
    "lower-snake": "几の右の巳",
    "few-hook": "少の鉤と左払い",
    "few-bottom": "少と邑の左上",
    "fish-arms": "魚偏の右の払い",
    "fish-bag": "勹の中の巳",
}


def observe(image, name):
    mask = image >= 128
    counters = stats(~mask)
    if name == "upper-eye":
        count = sum(
            31 <= b <= 66
            and w >= 46
            and h >= 4
            and abs(a + w * 0.5 - 84) < 13
            and n > 0.92 * w * h
            for a, b, w, h, n in counters
        )
        return {2: "two", 3: "three"}.get(count)
    if name == "lower-snake":
        if any(
            104 <= a <= 130
            and 75 <= b <= 94
            and 12 <= w <= 30
            and h >= 5
            and n > 0.83 * w * h
            for a, b, w, h, n in counters
        ):
            return "closed"
        return (
            "open"
            if any(
                a > 100 and 68 <= b <= 86 and w >= 31 for a, b, w, h, n in stats(mask)
            )
            else None
        )
    if name == "few-hook":
        if any(
            48 <= a <= 69 and 8 <= b <= 23 and 20 <= w <= 50 and h >= 26
            for a, b, w, h, n in stats(mask)
        ):
            return "gap"
        return (
            "joined"
            if any(a < 26 and b < 22 and w >= 90 for a, b, w, h, n in stats(mask))
            else None
        )
    if name == "few-bottom":
        for a, b, w, h, n in stats(mask):
            if a < 28 and w > 89 and b < 55:
                return "joined" if b + h >= 95 else "gap"
        return None
    if name == "fish-arms":
        if any(
            a >= 112 and 56 <= b <= 84 and w >= 20 and h >= 16
            for a, b, w, h, n in stats(mask)
        ):
            return "double"
        if any(
            62 <= a <= 78 and b < 25 and w > 68 and h > 113
            for a, b, w, h, n in stats(mask)
        ):
            return "single"
        return None
    if any(
        80 <= a <= 105
        and 89 <= b <= 120
        and 14 <= w <= 31
        and h >= 10
        and n > 0.87 * w * h
        for a, b, w, h, n in counters
    ):
        return "closed"
    return None
