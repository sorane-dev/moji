"""Integrity checks for the paired detector and the two restoration trials."""

import json
from pathlib import Path

import numpy as np

from pieces_data import STYLES
from sources import hash_of


def detector(root, take):
    data = take("witness-data/config")
    for k in ("counts", "glyphs"):
        assert data[k] == hash_of(root / "witness-data" / (k + ".npy"))
    corpus = take("reserve/tree-data/corpus")
    assert data["corpus"] == hash_of(root / "reserve/tree-data/corpus.json")
    assert data["source"] == corpus["sources"]["train"]
    assert "".join(r[0] for r in corpus["splits"]["train"]) == data["chars"]
    letters = set(data["chars"])
    for db in (corpus, take("tree-data/corpus")):
        assert not any(r[0] in letters for key in ("test", "val") for r in db["splits"][key])
    cfg = take("witness/config")
    assert hash_of(root / "witness-data/config.json") == cfg["source"]
    assert len(set(data["chars"])) == len(data["chars"])
    train = cfg["training"]
    rng = np.random.default_rng(cfg["seed"])
    idx = rng.permutation(len(data["chars"]))[: len(data["chars"]) - train]
    assert cfg["validation"] == "".join(data["chars"][i] for i in idx)
    best = take("witness/best")
    history = [json.loads(s) for s in (root / "witness/history.jsonl").read_text().splitlines()]
    assert best == max(history, key=lambda q: q["score"])
    assert history[-1]["step"] == cfg["steps"]
    return dict(
        settings=cfg,
        best=best,
        training={k: v for k, v in data.items() if k != "chars"},
        model=hash_of(root / "witness/model.safetensors"),
    ), set(data["chars"])


def trial(root, take, prefix, model, excluded):
    def get(s):
        return take(prefix + s)

    def sha(s):
        return hash_of(root / prefix / s)

    fit = get("witness-mix/selection")
    choice = get("witness-mix/decision")
    audit = get("witness-mix/summary")
    assert audit["catalog"] == hash_of(root / "wide-judge/index.json")
    assert audit["study"] == sha("witness-mix/decision.json")
    assert fit["model"] == model
    assert fit["chosen"] == choice["chosen"] == audit["chosen"]
    assert fit["chosen"] == max(fit["trials"], key=lambda k: fit["rank"][k]["score"])
    assert choice["selection"] == sha("witness-mix/selection.json")
    assert fit["objective"] == sha("witness-mix/validation.npy")
    assert choice["output"] == sha("witness-mix/decision.npz")
    meta = get("solo-mix/selection")
    selected = meta["chosen"]
    expected = meta["validation"][selected]["model"]
    assert fit["generator"] == expected
    route = get("solo-mix/route")
    for split in ["val", "test"]:
        src = "witness-input/" + split
        inputs = get(src)
        items = get(src + "-net")
        assert inputs["generator"] == expected
        assert inputs["sha"] == sha(src + ".npz") == items["source"]
        assert items["sha"] == sha(src + "-net.npz") and items["net"] == model
        assert not set(inputs["letters"]) & excluded
        if split == "val":
            assert fit["features"] == items["sha"]
            assert fit["letters"] == inputs["letters"] == route["validation"]
            assert fit["source"] == inputs["sha"]
            before, after = "motion-val/", "solo-compare/" + selected + "/val/"
        else:
            assert choice["comparison"] == items["sha"]
            assert choice["test"] == inputs["sha"] and audit["eligible"] == len(inputs["letters"])
            before, after = "interactions-test/", "solo-test/"
        assert inputs["generated"] == [sha(after + s + "/manifest.json") for s in STYLES]
        assert inputs["constructed"] == [sha(before + s + "/manifest.json") for s in STYLES]
    letters = inputs["letters"]
    assert len(set(letters)) == len(letters) and not set(letters) & set(fit["letters"])
    for s in STYLES:
        assert audit["audit"][s] == sha("solo-mix/" + s + "/audit.npz")
        folder = "witness-mix/" + s + "/"
        assert choice["fonts"][s] == sha(folder + "manifest.json")
        note = get(folder + "manifest")
        assert note["decision"] == choice["output"] and len(note["chars"]) == audit["all"]
        assert not set(note["chars"]) & excluded
        assert letters == "".join(note["chars"][i] for i in note["inverse"])
        font = note["fonts"]["checked"]
        assert font["sha"] == sha(folder + font["path"])
        entry = audit["letters"][s]
        assert set(entry["review"]) == set(letters) and len(entry["review"]) == len(letters)
        assert entry["recovered"] == "".join(
            c for c, use in zip(note["chars"], note["chosen"], strict=True) if use
        )
    brief = {}
    for k, v in fit["rank"].items():
        assert v["best"] == max(v["trials"], key=lambda key: v["trials"][key]["utility"])
        brief[k] = dict(rule=v["best"], **v["trials"][v["best"]])
    result = dict(validation=fit["letters"], alternatives=brief, study=choice, audit=audit)
    parent = "witness-mix/heat/"
    if (root / prefix / parent / "summary.json").is_file():
        estimates = get(parent + "fit")
        maps = get(parent + "spots")
        scores = get(parent + "summary")
        assert maps["source"] == sha(parent + "fit.json") and scores["file"] == sha(
            parent + "spots.json"
        )
        assert estimates["weights"] == sha(parent + "models.npz")
        assert maps["sha"] == sha(parent + "spots.npz") and maps["letters"] == letters
        for split, summary in [("val", estimates), ("test", maps)]:
            for kind in ("shapes", "alerts"):
                row = summary["inputs"][kind]
                path = f"witness-spot/{split}-{kind}"
                assert get(path) == row and row["sha"] == sha(path + ".npz")
                src = split + "-net" if kind == "alerts" else split
                assert row["source"] == sha("witness-input/" + src + ".npz")
        key = estimates["chosen"]
        assert scores["chosen"] == maps["key"] == key
        assert key == max(estimates["fit"], key=lambda k: estimates["fit"][k]["ap"])
        assert scores["mixed_minus_shape"]["letters"] == len(letters)
        result["heat"] = dict(calibration=estimates, frozen=maps, results=scores)
    return result


def record(root, take):
    info, training = detector(root, take)
    result = dict(detector=info, primary=trial(root, take, "", info["model"], training))
    if (root / "reserve/witness-mix/summary.json").is_file():
        result["reserve"] = trial(root, take, "reserve/", info["model"], training)
    if (root / "witness-mix/web.json").is_file():
        work = take("witness-mix/web")
        assert work["file"] == hash_of(Path("presets/ink-lab/family.html"))
        assert work["study"] == hash_of(root / "witness-mix/decision.json")
        assert work["spots"] == hash_of(root / "witness-mix/heat/spots.json")
        assert work["kit"] == hash_of(Path("presets/ink-lab/family/review.json"))
        result["browser"] = work
    return result
