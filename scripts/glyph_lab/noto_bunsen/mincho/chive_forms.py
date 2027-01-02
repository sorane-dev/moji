"""Independent horizontal in 韱, and the rising foot of 𩐅."""

from .chives import short
from .registered_forms import finish
from .singles import Drawing


def draw(original):
    s = Drawing(original)
    yield finish(s, "韱", "韭の二縦を上で結び、横画を戈から離す", short(s), variation=2)
    yield s.finish(
        "𩐅",
        "天の下に韭、底を右上がりにする。右は攴",
        s.part("䪞", 8668, 30, 391, 595, 828, keep=(1,)),
        s.part("韱", 43822, 41, -64, 576, 442, keep=(3,)),
        s.part("㪃", 4248, 535, -83, 970, 835, keep=(0, 1)),
    )
