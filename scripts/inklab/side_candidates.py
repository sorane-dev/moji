"""Generate complete, editable native-outline candidates by different policies."""

from polish import refine
from rhythm import adjust_position
from swelling import correct
from side_pressure import load, scales, compensate

METHODS = (
    "layout",
    "soft",
    "full",
    "nudge",
    "width",
    "weight",
    "recast",
    "recast_light",
    "mix",
    "mix_light",
)


def blend(pairs, baseline, amount):
    out = []
    for a, b in zip(pairs, baseline, strict=True):
        group = []
        for (ops, x), (sig, y) in zip(a, b, strict=True):
            assert ops == sig
            group.append((ops, (x * amount + y * (1.0 - amount)).astype("float32")))
        out.append(group)
    return out


def design(root, pair, flow, surface, optical, position, props, q, boxes):
    from score_cubic import adjust

    origins, goals, scale, style = optical
    turn, params = position
    # Width compensation observed in independent training pairs, without
    # access to the pressure model trained on the overlapping enclosures.
    local = scales(props, q, boxes, origins, scale)
    width = compensate(load(root), pair, turn, origins, local, style)
    weight = correct(width, *optical, 0.84, 0.36)
    cache = {}
    nudge = adjust(pair, flow, "nudge", surface, optical, cache, position)
    # An optional projection to the *generated* density, not the reference.
    optimized = [refine(side, surface, 0.45) for side in width]
    recast = correct(optimized, *optical, 0.84, 0.36)
    shifted = adjust_position(recast, turn, params, 0.45)
    return dict(
        layout=pair,
        soft=cache["soft"],
        full=cache["full"],
        nudge=nudge,
        width=width,
        weight=weight,
        recast=shifted,
        recast_light=recast,
        mix=blend(shifted, nudge, 0.48),
        mix_light=blend(recast, cache["full"], 0.48),
    )
