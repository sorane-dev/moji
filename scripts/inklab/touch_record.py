"""Verify the grouped and cut-level probes, mixtures, and independent reprints."""

import json

from kana_data import PANEL, SEQUENCE, REF, QUERY
from panel_context import PLATES
from touch_data import DOMAIN, dictionary
from touch_counter import SIX, SIZE, HIRA
from touch_metric import NETWORKS, KEYS, SETTINGS
from sources import hash_of


def record(root, take):
    data = take(DOMAIN + "/training")
    zoom = take(DOMAIN + "/zoom")
    assert data["cuts"] == PANEL["train"] and dictionary(data["cuts"]) == (
        data["series"],
        data["group"],
    )
    assert data["sources"] == hash_of(root / "fields/index.json")
    assert zoom["source"] == hash_of(root / DOMAIN / "training.json")
    assert zoom["batch"]["text"] == data["batches"]["train"]["text"]
    for key, f in {**data["batches"], "zoom": zoom["batch"]}.items():
        assert not set(SEQUENCE) & set(f["text"])
        assert hash_of(root / DOMAIN / (key + ".npy")) == f["sha"]
    assert not set(data["batches"]["train"]["text"]) & set(data["batches"]["val"]["text"])
    doc = dict(
        series=data["series"],
        train=len(data["batches"]["train"]["text"]),
        validation=len(data["batches"]["val"]["text"]),
        patches=data["count"],
        experiments={},
        white={},
    )
    metric = doc["weights"] = take("touch-metric/weights")
    assert tuple(metric["keys"]) == KEYS and metric["functions"] == SETTINGS
    assert (
        metric["metric"] == hash_of(root / "kana-atlas/style.json")
        and metric["training"] == PANEL["train"]
    )
    assert metric["rings"] == hash_of(root / "kana-atlas/rings.npz")
    for net in NETWORKS:
        folder = "touch-" + net
        base = take(folder + "/config")
        best = take(folder + "/best")
        switch = take(folder + "/switch")
        history = [
            json.loads(line) for line in (root / folder / "record.jsonl").read_text().splitlines()
        ]
        assert history[-1]["step"] == base["steps"] and best == max(
            history, key=lambda v: v["score"]
        )
        assert base["source"] == zoom["source"] and base["group"] == net
        assert set(base["validation"]) <= set(data["batches"]["val"]["text"])
        assert base["labels"] == (data["cuts"] if net == "cut" else data["series"])
        if net == "zoom":
            assert base["zoom"] == hash_of(root / DOMAIN / "zoom.json")
        assert (
            switch["net"]
            == hash_of(root / folder / "model.safetensors")
            == metric["models_sha"][net]
        )
        assert switch["features"] == hash_of(root / folder / "features.npy")
        assert max(switch["parity"].values()) < 0.00012
        assert switch["source"] == hash_of(root / "kana/ink.npy")
        assert switch["labels"] == SEQUENCE
        doc["experiments"][net] = dict(config=base, development=best, transfer=switch)
    for s in ("val", "test", "final"):
        label = "panel-" + s
        view = take(label + "/touch-counter")
        assert SIX == view["selected"] and HIRA == view["ch"] and view["condition"] == REF
        assert (
            view["scale"] == SIZE and view["faces"] == PANEL[s] and len(set(QUERY) & set(SIX)) == 6
        )
        assert list(view["plates"]) == list(PLATES)
        for key, report in view["plates"].items():
            assert report["source"] == hash_of(root / label / (key + "-touch") / "edition.json")
        doc["white"][s] = {k: v for k, v in view.items() if k != "plates"}
    return doc
