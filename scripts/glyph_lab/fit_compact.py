"""Make the Compact / v0.10 / Screen comparison from the v0.10 audit."""

import argparse
from pathlib import Path

from fontTools.ttLib import TTFont

from fit_roster import PIN, require
from pan_plan import digest, reach, read, store, vertical

COMPACT = {
    "ipamjm.ttf": PIN["ipamjm.ttf"],
    "acgjm.ttf": PIN["acgjm.ttf"],
    "compact.otc": "5608d926d0f5c20c397e99b5fb16324bbc608ee912563de1835caf34f81e3acd",
    "duo.otc": PIN["duo.otc"],
    "screen.otc": "4721e019427c2bc08ad80581bd954ac0a8963fb31387514eee80ad2dcf754eb9",
}


def create(source, fonts, output):
    old = read(source / "roster.json")
    require(old["fonts"] == PIN, "unexpected source")
    require(all(digest(fonts / n) == token for n, token in COMPACT.items()), "source hash mismatch")
    for g in (0, 1):
        with TTFont(fonts / "duo.otc", fontNumber=g, lazy=True) as old_font:
            for variant in ("compact.otc", "screen.otc"):
                with TTFont(fonts / variant, fontNumber=g, lazy=True) as f:
                    require(
                        reach(old_font) == reach(f) and vertical(old_font) == vertical(f), "missing GIDs"
                    )
    rows = [[g, d, d, *rest] for g, d, k, *rest in old["rows"] if d]
    require(len(rows) == 70769, "unexpected compact coverage")
    output.mkdir(exist_ok=True, parents=True)
    store(
        output / "roster.json",
        dict(version=1, profile="compact", fonts=COMPACT, index=old["index"], rows=rows),
    )
    (output / "pairs.txt").write_text("".join(f"{g} {d} {d}\n" for g, d, *_ in rows), encoding="ascii")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("source", "fonts", "output"):
        p.add_argument(arg, type=Path)
    create(**vars(p.parse_args()))
