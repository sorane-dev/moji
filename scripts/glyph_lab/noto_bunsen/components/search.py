"""Resolve unknown left/right boundaries and right-hand names together.

The input to predict() is a sequence of local GIDs. It accepts no expected
labels, radical groups, dictionary of decomposition sequences or MJ results.
"""

from __future__ import annotations

from dataclasses import dataclass

from noto_parts import check

from . import orientation, repeated
from .profiles import Match


@dataclass
class Reading:
    side: repeated.Proposal
    hits: tuple[Match, ...]
    soft: bool = False

    @property
    def score(self):
        return self.hits[0].score + self.side.cost

    @property
    def best(self):
        return self.hits[0]

    @property
    def other(self):
        return self.hits[1]

    @property
    def accepted(self):
        return orientation.accepted(self.best, self.other, soft=self.soft)


def resolve(cuts, lists, count, *, soft=False):
    best = [None] * count
    for (i, side), hits in zip(cuts, lists, strict=True):
        check(0 <= i < count and len(hits) >= 2, "Invalid search result")
        guess = Reading(side, hits, soft=soft)
        if best[i] is None or guess.score < best[i].score:
            best[i] = guess
    return best


class Search:
    def __init__(self, native, extended, render, *, soft=False):
        check(extended[: len(native)] == native, "Expected the native slots first")
        self.pool = repeated.Pool.create([gid for _, gid in native], render)
        self.index = orientation.Index.create(extended, render, soft=soft)
        self.prefix = len(native)
        self.render = render
        self.soft = soft

    def predict(self, gids, *, compare=False):
        """Return one result per GID or None when there is no viable split.

        Evaluating these in batches keeps memory independent of the number
        of requested characters. Prefix search is for the ablation only.
        """
        for start in range(0, len(gids), 512):
            batch = gids[start : start + 512]
            cuts = list(self.pool.partitions(batch, self.render))
            tiles = [side.tile for _, side in cuts]
            results = resolve(cuts, self.index.search(tiles), len(batch), soft=self.soft)
            local = (
                resolve(
                    cuts,
                    self.index.search(tiles, prefix=self.prefix),
                    len(batch),
                    soft=self.soft,
                )
                if compare
                else [None] * len(batch)
            )
            yield from zip(results, local, strict=True)
