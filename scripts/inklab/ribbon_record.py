"""Check the chain of evidence from segmentation training through readback."""

from sources import hash_of
from ribbon_eye import FOLDER
from panel_context import read_json, PLATES
from kana_data import QUERY


def record(root, take):
    folder = root / FOLDER
    r = take(FOLDER + "/ribbons")
    for k, check in r["sha"].items():
        assert hash_of(folder / (k + ".json")) == check
    masked = take(FOLDER + "/masked")
    assert masked["source"] == r["sha"]["exam"]
    assert masked["targets"] == r["letters"] == QUERY
    assert masked["reference"] == r["plate"] == PLATES["both"]
    assert masked["drawings"] == 26 * len(QUERY)
    assert r["training"]["mixture"]["base"] == r["training"]["compact"]["sha"]
    assert r["training"]["shared"]["registry"] == r["sha"]["mixture-marks"]
    assert not set(QUERY) & set(r["training"]["shared"]["scope"])
    data = hash_of(root / "kana/ink.npy")
    for k, v in r["training"].items():
        assert v["sha"] == hash_of(folder / (k + ".npz"))
        if k != "shared":
            assert v["plates"] == data
    assert read_json(folder / "mixture-marks.json")["sha"] == hash_of(folder / "mixture-read.npz")
    assert read_json(folder / "mixture-read.json")["net"] == r["training"]["mixture"]["sha"]
    assert read_json(folder / "shared-map.json")["learned"] == r["training"]["shared"]["sha"]
    exam = read_json(folder / "exam.json")
    assert exam["base"] == hash_of(folder / "mixture-base.npz")
    assert exam["learned"] == hash_of(folder / "shared-map.npy")
    return dict(
        verification=masked,
        occlusion=r["occlusion"]["mixture"]["test"],
        metrics=r["metrics"],
        methods=r["methods"],
        forecast=r["prediction"]["test"]["both"],
        readback=r["readback"],
        delta={k: v["delta"] for k, v in r["drawing"].items()},
    )
