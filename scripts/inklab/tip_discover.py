"""Pack the calibrated detector and test transfer without seeing new glyphs.

The machine-readable decisions here are compared with automatically
aligned KanjiVG hints. This experiment neither measures reader preference
nor demonstrates an increase in the number of correct characters.
"""

from argparse import ArgumentParser
from base64 import b64encode
from pathlib import Path
from hashlib import sha256
import json
import zlib
import numpy as np
import torch

from sources import ROOT, hash_of
from tip_detect import restore, prep, predict, select, records, NAMES, assess
from tip_harvest import STYLE


def package(net, cfg):
    chunk = bytearray()
    n = len(net.offset)
    chunk.extend(net.offset.cpu().numpy().astype("<f4").tobytes())
    chunk.extend(net.scale.cpu().numpy().astype("<f4").tobytes())
    layers = []
    for layer in net.layers:
        if not isinstance(layer, torch.nn.Linear):
            continue
        w = layer.weight.detach().cpu().numpy()
        b = layer.bias.detach().cpu().numpy()
        d, h = w.shape
        assert h == n
        scale = float(np.abs(w).max()) / 32767
        q = np.rint(w / scale).astype("<i2")
        chunk.extend(b.astype("<f4").tobytes())
        chunk.extend(q.tobytes())
        layers.append([d, h, scale])
        layer.weight.data.copy_(torch.from_numpy(q.astype(np.float32) * scale))
        n = d
    assert n == 1
    tag = sha256(chunk).hexdigest()
    return dict(
        layers=layers,
        cut=cfg["thresholds"],
        source=cfg["model"],
        sha=tag,
        data=b64encode(zlib.compress(bytes(chunk), 9)).decode("ascii"),
    )


def pack(root, method="full"):
    net, cfg = restore(root, method)
    if method != "full":
        raise ValueError("the browser reader expects the full observation")
    return package(net, cfg)


def summary(tags, prob, threshold):
    row = select(tags, prob, threshold)
    select_face = {}
    for j in np.unique(tags[:, 2]):
        mask = tags[:, 2] == j
        s = select(tags[mask], prob[mask], threshold)
        select_face[NAMES[j]] = s["overall"]
    row["byFont"] = select_face
    return row


def run(o):
    torch.set_num_threads(2)
    data = records(o.root, "eval")
    meta = data[:, :8].astype(int)
    assert meta[:, 1].min() == meta[:, 1].max() == 2
    assert np.all(np.array(STYLE)[meta[:, 2]])
    count = len(meta)
    report = dict(
        weakLabels="KanjiVG role and contour matching",
        total=count,
        glyphs=len(set(meta[:, 0])),
        all=summary(meta, np.ones(count), np.full(4, 0.5)),
        scores={},
        inputs=hash_of(o.root / "nibs" / "spots" / "features.json"),
    )
    for mode in o.methods:
        net, cfg = restore(o.root, mode)
        tags, x = prep(data, mode)
        x = torch.from_numpy(x)
        base = predict(net, x)
        code = package(net, cfg)
        score = predict(net, x)
        threshold = cfg["thresholds"]
        stored = summary(tags, score, threshold)
        keep = np.asarray(threshold)[tags[:, 4]]
        stored.update(
            model=cfg["model"],
            packed=code["sha"],
            step=cfg["step"],
            ntrain=cfg["train"],
            dev=cfg["development"]["overall"],
            familiar=cfg["familiar"]["overall"],
            changed=int(((score >= keep) != (base >= keep)).sum()),
        )
        report["scores"][mode] = stored
        print(mode, stored["overall"], stored["macroFhalf"], stored["changed"], flush=True)
        if mode == "full":
            report["thresholds"] = threshold
            s = score >= keep
            d = {}
            for value in [0.1, 0.5, 0.75, 0.90, 0.95, 0.99]:
                d[str(value)] = assess(meta[:, 6], score >= value)
            report["fixed"] = d
            by_class = {}
            for k in range(4):
                ids = meta[:, 4] == k
                by_class[str(k)] = assess(meta[ids, 6], s[ids])
            print(by_class)
    o.out.write_text(json.dumps(report, indent=1, allow_nan=False) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--methods", nargs="+", default=["seam", "shape", "no_arc", "no_bitmap", "full"])
    p.add_argument("--out", type=Path, default=Path("presets/ink-lab/nibs-discovery.json"))
    run(p.parse_args())
