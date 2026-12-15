"""Re-read each real drawing and initial outline through the deployment decoder."""

from argparse import ArgumentParser
from pathlib import Path
from time import monotonic

import numpy as np

from kana_data import SEQUENCE, names, read, HIRA, KATA
from panel_context import write
from ribbon_families import align
from ribbon_eye import FOLDER
from ribbon_runtime import Runtime, tensor_data
from ribbon_traits import Marks
from ribbon_types import raster, drawings, basic
from sources import ROOT, hash_of


def reproduce(root, name, model="mixture"):
    rt = Runtime(root, tensor_data(root, name))
    m = Marks(root, model)
    images = read(root)
    folder = root / FOLDER
    start = monotonic()
    faces = np.arange(len(names()))
    truth = {}
    evidence = {}
    for kind in ("ref", "draft"):
        keys = []
        vals = []
        ref, raw = (m.seen, m.raw) if kind == "ref" else basic(root, model)
        scope = faces if kind == "ref" else faces[40:]
        for i in scope:
            if kind == "draft":
                data = drawings(root, i)
                pages = {c: raster(*data[c]) for c in HIRA + KATA}
            else:
                pages = dict(zip(SEQUENCE, images[i], strict=True))
            for c, img in pages.items():
                a = rt(img)
                keys.extend([i, SEQUENCE.index(c), int(j)] for j in a[:, 0])
                vals.extend(a[:, 1:])
            if i % 10 == 0:
                print(kind, i, len(vals), round(monotonic() - start, 1), flush=True)
        x = np.array(vals)
        take = align(m.table, np.array(keys), x, faces)
        seen = take >= 0
        actual = np.where(seen[:, :, None], x[take], 0.0)
        joint = seen & ref
        diff = np.max(abs(raw[joint] - actual[joint]), axis=1)
        wrong = np.flatnonzero(diff > 0.025)
        head = [(int(i), m.table[j].name) for i, j in np.column_stack(np.where(joint))[wrong[:12]]]
        truth[kind] = dict(
            expected=int(ref.sum()),
            actual=int(seen.sum()),
            both=int(joint.sum()),
            mismatch=int(len(wrong)),
            first=head,
            error=np.quantile(diff, [0.5, 0.95, 0.99, 1.0]).tolist(),
        )
        print(kind, truth[kind], flush=True)
        evidence[kind + "_seen"] = seen
        evidence[kind + "_raw"] = actual.astype("<f4")
    path = folder / (name + "-runtime.npz")
    np.savez_compressed(path, **evidence)
    write(
        path.with_suffix(".json"),
        dict(
            source=hash_of(folder / (name + ".npz")),
            model=model,
            binary=hash_of(folder / "desk.so"),
            sha=hash_of(path),
            report=truth,
        ),
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--name", default="mixture")
    reproduce(**vars(p.parse_args()))
