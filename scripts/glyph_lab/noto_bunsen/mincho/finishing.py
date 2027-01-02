"""Apply the Regular-only optical edits in the same order in proofs and releases."""

from . import (
    balance,
    bridges,
    crowns,
    food,
    posts,
    shoulders,
    sources,
    speech_bars,
    sweeps,
)


def finish(plan, noto, *, partial=False):
    def selected(name):
        records = sources.rows(name + "-400.tsv")
        if not partial:
            return records
        return (row for row in records if sources.parse(row["key"]) in plan.keys)

    counts = {
        "stroke_corrections": balance.apply(plan, selected("balance")),
        "grass_corrections": crowns.apply(plan, selected("crowns"), noto),
        "frame_corrections": shoulders.apply(plan, selected("shoulders"), noto),
        "speech_corrections": speech_bars.apply(plan, selected("speech")),
        "head_corrections": posts.apply(plan, selected("posts"), noto),
        "food_corrections": food.apply(plan, selected("food"), noto),
        "sweep_corrections": sweeps.apply(plan, selected("sweeps"), noto),
        "bridge_corrections": bridges.apply(plan, selected("bridges")),
    }
    plan.place()
    return counts
