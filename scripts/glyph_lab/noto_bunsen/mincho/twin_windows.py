"""Two mouths under the cover in 𡄜."""

from .fragments import solid
from .singles import Drawing


def draw(original):
    s = Drawing(original)
    yield s.finish(
        "𡄜",
        "士と冖の間を少し離し、冖の下に口を二つ並べる。下は嚢の下部",
        s.part("㚄", 3135, 73, 669, 922, 842, keep=(0,)),
        s.part("㚄", 3135, 34, 472, 969, 645, keep=(2,)),
        *[
            part
            for x in (191, 541)
            for part in (
                s.post(x, 404, 518, 55, True),
                s.bend(x + 22, x + 205, 406, 518, 56),
                solid(x + 38, 428, x + 241, 453),
            )
        ],
        s.part("嚢", 13015, 45, -79, 955, 373, keep=(4, 5, 6)),
    )
