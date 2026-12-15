"""Fixed evaluation split. Do not use the reserved letters to choose a model."""

import json

from sources import ROOT
from tip_labels import CHARS
from tip_press_report import selected

from .labels import read_card


def sets(root=ROOT):
    pilot = selected()
    excluded = "葼"  # No matched baseline.
    reserved = "".join(sorted(set(CHARS["extra"]) - set(pilot + excluded)))
    assert len(reserved) == 3566 and len(set(pilot)) == 128
    assert not set(reserved).intersection(CHARS["test"] + CHARS["val"] + CHARS["train"])
    assert set(reserved + pilot + CHARS["test"]).isdisjoint(read_card(root))
    return {"pilot": pilot, "test": CHARS["test"], "reserved": reserved}


if __name__ == "__main__":
    (ROOT / "nibs/craft/reserved.json").write_text(
        json.dumps(sets(), ensure_ascii=False) + "\n"
    )
