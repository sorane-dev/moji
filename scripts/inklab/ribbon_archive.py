"""Read repeated stroke profiles without supplying labels, axes or connectivity."""

from argparse import ArgumentParser
from pathlib import Path
from time import monotonic

import cv2
import numpy as np

from kana_data import SEQUENCE, names, read
from panel_context import write, read_json
from ribbon_eye import FOLDER, Guide, build, network, segment
from ribbon_shape import profile
from sources import ROOT, hash_of


def measure(guide, net, images, size=192, axes=3):
    queue = []

    def finish():
        if not queue:
            return
        a, b = segment(net, [tr.align().crop(img) for _, _, tr, img in queue])
        for (i, j, tr, img), t, u in zip(queue, a, b, strict=True):
            r = profile(tr, img, t, u)
            if r is not None:
                yield i, j, r
        queue.clear()

    for i, img in enumerate(images):
        for j, tr in enumerate(guide(img, axes)):
            queue.append((i, j, tr, img))
        if len(queue) >= size:
            yield from finish()
    yield from finish()


def archive(root, model, threads):
    import torch

    torch.set_num_threads(threads)
    cv2.setNumThreads(1)
    f = root / FOLDER
    build(root)
    guide = Guide(root)
    net = network(root, model)
    raw = read(root)
    assert raw.shape == (len(names()), len(SEQUENCE), 128, 128)
    ids = []
    rows = []
    t = monotonic()
    for fac, letters in enumerate(raw):
        for i, j, row in measure(guide, net, letters):
            ids.append([fac, i, j])
            rows.append(row.features())
        if fac % 5 == 0:
            print(fac, len(rows), round(monotonic() - t, 1), flush=True)
    path = f / (model + "-read.npz")
    np.savez_compressed(
        path, key=np.array(ids, dtype=np.int16), value=np.array(rows, dtype=np.float32)
    )
    files = [
        "ribbon_search.rs",
        "ribbon_eye.py",
        "ribbon_shape.py",
        "ribbon_archive.py",
    ]
    write(
        path.with_suffix(".json"),
        dict(
            count=len(rows),
            model=model,
            sha=hash_of(path),
            net=hash_of(f / (model + ".npz")),
            faces=names(),
            letters=SEQUENCE,
            plates=hash_of(root / "kana/ink.npy"),
            code={k: hash_of(Path(__file__).with_name(k)) for k in files},
        ),
    )
    print(len(rows), round(monotonic() - t, 1), flush=True)


def load(root, model="compact"):
    path = root / FOLDER / (model + "-read.npz")
    d = read_json(path.with_suffix(".json"))
    if d["sha"] != hash_of(path) or d["faces"] != names() or d["letters"] != SEQUENCE:
        raise ValueError("invalid stroke measurements")
    with np.load(path) as f:
        return f["key"].astype(int), f["value"].astype(float)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--model", default="compact")
    parser.add_argument("--threads", type=int, default=4)
    archive(**vars(parser.parse_args()))
