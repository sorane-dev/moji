"""Bind the held-print, live-input and browser checks for the released pen."""

from argparse import ArgumentParser
from pathlib import Path
import json
import numpy as np

from sources import ROOT, hash_of
from tip_web import OUT
from tip_site import bundle
from tip_contact_report import read


def compact(box):
    return {k: v for k, v in box.items() if k != "cuts"}


def score_dump(path):
    values = read(path / "measurements.json")
    twins = read(path / "repeats.json")
    return {
        k: dict(
            measurements={
                mode: {name: compact(e) for name, e in series.items()}
                for mode, series in values[k].items()
            },
            repeated={
                mode: {name: e["all"] for name, e in series["results"].items()}
                for mode, series in twins[k].items()
            },
        )
        for k in twins
    }


def archive(root, page, out):
    base = root / "nibs"
    folder = base / "transfer"
    profile = read(folder / "pen.json")
    name = profile["model"] + "@" + str(profile["floor"])
    held = read(base / "transfer-held" / "measurements.json")
    dev = read(base / "transfer-dev" / "measurements.json")
    assert held["weights"] == dev["weights"]
    assert held["weights"][name] == profile["weights"]
    packaged = bundle(page)[1]
    assert packaged["weights"] == held["weights"]["echo-long"]
    assert packaged["transfer"]["sha"] == profile["sha"]
    report = read(folder / "new.json")
    assert report["model"] == profile["sha"]
    old = read(folder / "old.json")
    assert old["model"] == packaged["weights"]
    gallery = read(folder / "gallery.json")
    assert gallery["page"] == hash_of(page)
    assert gallery["examples"] == hash_of(folder / "examples.json")
    training = {}
    for model in ("parallel", "accent", "paired"):
        config = read(base / model / "config.json")
        assert config["basis"] == held["basis"]
        assert config["start"] == packaged["weights"]
        assert held["weights"][model] == hash_of(base / model / "model.safetensors")
        training[model] = config
    results = dict(
        generator=profile,
        training=training,
        measures=held["measures"],
        definitions=dict(
            error="mean distance at 97 arc-length positions, 1000 UPM",
            feature="serif rise, normal offset at farthest point of a fall, left hook reach",
            assignment="all qualifying pairs of distinct characters. Reuse of the same terminal is possible.",
            roles=["horizontal", "left falling", "right falling", "hook"],
            moreThanTwo="RMS at least 2 UPM units",
        ),
        modelHashes=held["weights"],
        gallery=gallery,
        **score_dump(base / "transfer-dev"),
        **score_dump(base / "transfer-held"),
        before=old,
        browser=report,
        **read(folder / "edition.json"),
    )
    with np.load(folder / "new.npz") as z, np.load(folder / "old.npz") as old:
        target = z["tags"]
        assert len(target) == 10692
        before, after = old["editorRounded"], z["editorRounded"]
        for source, trial in (("reconstruction", before), ("editorRounded", after)):
            check = [np.mean(trial[target[:, 3] == k]) for k in range(4)]
            assert np.allclose(check, report["scores"][source]["types"], atol=1e-5)
        results["byCharacter"] = []
        for cp in np.unique(target[:, 1]):
            take = target[:, 1] == cp
            idx = target[take, 3]
            results["byCharacter"].append(
                [
                    chr(cp),
                    np.bincount(idx, minlength=4).tolist(),
                    *[
                        np.bincount(idx, weights=v[take], minlength=4).round(6).tolist()
                        for v in [before, after]
                    ],
                ]
            )
    results["byCharacterFields"] = [
        "character",
        "counts",
        "sum of reconstruction error",
        "sum of transfer error",
    ]
    details = {}
    for split in ["dev", "valid", "held"]:
        src = base / ("transfer-held" if split == "held" else "transfer-dev")
        scores = read(src / "measurements.json")[split]
        pairs = read(src / "repeats.json")[split]
        details[split] = dict(
            perFont={k: v[name]["cuts"] for k, v in scores.items()},
            repeat={
                mode: {k: series["results"][k] for k in ("echo-long", "paired", name)}
                for mode, series in pairs.items()
            },
        )
    out.write_text(json.dumps(results, ensure_ascii=False, allow_nan=False, indent=1) + "\n")
    extra = out.with_name(out.stem + "-details.json")
    extra.write_text(
        json.dumps(details, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n"
    )
    print(name, report["scores"]["reconstruction"])
    print("text", out.stat().st_size, extra.stat().st_size)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--page", type=Path, default=OUT)
    p.add_argument("--out", type=Path, default=OUT.with_name("nibs-transfer.json"))
    archive(**vars(p.parse_args()))
