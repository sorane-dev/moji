"""Bind the portable tool, its runtime and the held-out checks to one revision."""

import numpy as np

from kana_data import PANEL, files, SEQUENCE
from kana_fit import KANA
from marks_data import VOICED
from metrics import interval
from sources import hash_of
from syllables import FOLDER, stamp
from syllable_extra import DEST, SLOTS


def record(root, take):
    folder = root / FOLDER
    page = hash_of(folder / "syllables.html")
    native = take(FOLDER + "/source")
    checked = take(FOLDER + "/kernel")
    assert checked["engine"] == native["rust"] == stamp()
    assert checked["inputs"] == hash_of(root / "kana/ink.npy") and checked["letters"] == SEQUENCE
    assert all(sha == hash_of(folder / f) for f, sha in native["binary"].items())
    assert all(not row["mismatch"] and not row["large"] for row in checked["ends"].values())
    forms = take(DEST + "/extra")
    voice = take(DEST + "/voice")
    assert forms["letters"] == SLOTS and voice["letters"] == VOICED
    assert hash_of(root / DEST / "extra.npz") == forms["sha"]
    assert hash_of(root / DEST / "voice.npy") == voice["sha"]
    assert forms["inputs"] == voice["files"] == {k: hash_of(files(root)[k]) for k in PANEL["train"]}
    assert forms["faces"] == voice["cuts"] == PANEL["train"]

    def audit(name):
        entry = take(FOLDER + "/" + name)
        assert entry["page"] == page, (name, "outdated browser results")
        return entry

    cli = audit("browser")
    assert cli["same"] == cli["n"] and not cli["tips"]["disagreement"]
    assert not cli["flags"]
    ui = audit("ui")
    assert not any(ui["overflow"])
    prints = audit("fonts")["report"]
    assert set(prints) == {v for cut in ["val", "test", "final"] for v in PANEL[cut]}
    worst = max(r["error"] for r in prints.values())
    assert worst < 1.0e-6
    counts = {k: sum(r[k] for r in prints.values()) for k in ["glyphs", "substitutions", "coords"]}
    reports = {
        name: dict(
            sha=s["sha"], reprint=s["raster"], feedback=len(s["flags"]), repeated=s["repeated"]
        )
        for name, s in prints.items()
    }
    summary = {}
    for split in ["val", "test", "final"]:
        q = audit("voice-" + split)
        assert q["names"] == PANEL[split]
        assert not set(q["targets"]) & set(q["hand"])
        table = q["metrics"]
        effects = {}
        for key in ("fixed", "paste", "match"):
            effects[key] = {}
            for metric in ("iou", "corner_iou", "touch", "area_pp", "combined"):
                delta = np.subtract(*[table[n]["series"][metric] for n in ["average", key]])
                effects[key][metric] = dict(gain=float(np.mean(delta)), ci=interval(delta))
        summary[split] = dict(
            n=q["n"],
            held_out=q["targets"],
            hand=q["hand"],
            groups=q["groups"],
            statistics={k: d["mean"] for k, d in table.items()},
            average_minus=effects,
        )
    return dict(
        page=page,
        bytes=(folder / "syllables.html").stat().st_size,
        engine=native["rust"],
        observations=checked["errors"],
        contacts=checked["ends"],
        kana=len(KANA),
        extension=len(SLOTS),
        voice_pairs=voice["count"],
        voices=summary,
        browser=cli,
        offline=ui,
        readback=dict(total=counts, error=worst, faces=reports),
    )
