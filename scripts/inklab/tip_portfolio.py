"""A reproducible contact sheet from exported glyphs, without cherry picking.

Take the nearest ranks to three quantiles of (previous - new) error in
each face and stroke class, based on the actual editor including its
contact guards, fallbacks and rounding. Never skip a fallback.
"""

from argparse import ArgumentParser
from pathlib import Path
import json
import numpy as np

from sources import ROOT, hash_of, fonts
from elastic_curves import Contours
from tip_swap import NAMES, source_outline
from tip_harvest import FAMILIES, open_data
from tip_parallel import data
from tip_matrix import Matrix, BAND


LEVELS = (0.10, 0.50, 0.90)


def check_outputs(base, src, target):
    m = Matrix(base.parent)
    h = data(base.parent, "held")
    with np.load(base / "transfer-held" / "held-kage.npz") as q:
        t = q["tags"]
        a, b = q["pairs"].T
        assert np.array_equal(t, h["tags"][b])
        assert np.array_equal(target["tags"], np.c_[t[:, [0, 2, 3, 4]], a, t[:, 1]])
        errors = {}
        for name, series in [("echo-long", src), ("paired@1.5", target)]:
            e = series["prediction"] - q[name + "-code"]
            dif = ((e * (m.scale**0.76 * BAND)) @ m.basis).reshape(-1, 97, 2)
            delta = np.linalg.norm(dif, axis=2)
            errors[name] = dict(mean=float(delta.mean()), maximum=float(delta.max()))
            if delta.max() > 0.25:
                raise ValueError(("browser response differs from checkpoint", errors[name]))
        print("Browser / PyTorch", errors)
    return errors


def selected(t, delta):
    for face in NAMES:
        for k in range(4):
            ids = np.flatnonzero((t[:, 0] == face) & (t[:, 3] == k))
            ranking = ids[np.argsort(delta[ids], kind="stable")]
            for quantile in LEVELS:
                pos = round((len(ids) - 1) * quantile)
                yield face, k, int(quantile * 100), pos + 1, len(ids), ranking[pos]


def prepare(root):
    base = root / "nibs"
    folder = base / "transfer"
    with np.load(folder / "old.npz") as q:
        src = dict(q)
    with np.load(folder / "new.npz") as q:
        target = dict(q)
    assert np.array_equal(target["tags"], src["tags"])
    profile = json.loads((folder / "pen.json").read_text())
    assert profile["sha"] == str(target["weights"])
    assert np.array_equal(target["originalRounded"], src["originalRounded"])
    tags = target["tags"]
    errors = check_outputs(base, src, target)
    with np.load(base / "cast.npz") as z:
        stamp = z["tags"]
    library = fonts(root)
    saved = []
    delta = src["editorRounded"] - target["editorRounded"]
    selection = list(selected(tags, delta))
    for face in NAMES:
        name = FAMILIES[face]
        db, meta = open_data(root, face)
        assert hash_of(library[name]) == meta["font"]
        contours = Contours(library[name])
        try:
            for j, k, q, n, size, id_ in selection:
                if j != face:
                    continue
                _, cp, split, role, a, i = tags[id_]
                assert split == 2 and k == role
                assert stamp[a, 0] == cp and stamp[a, 5] == k
                t = np.array([face, i, cp, split, k, db["row"][i, 3]])
                original = source_outline(contours, db, i, t)
                distances = [
                    src["originalRounded"][id_],
                    src["editorRounded"][id_],
                    target["editorRounded"][id_],
                ]
                saved.append(
                    dict(
                        **original,
                        id=int(id_),
                        face=name,
                        font=NAMES[face],
                        role=k,
                        layer=int(stamp[a, 3]),
                        stroke=int(stamp[a, 4]) + 1,
                        rank=n,
                        total=size,
                        quantile=q,
                        scores=[round(float(v), 5) for v in distances],
                        previous=str(src["action"][id_]),
                        current=str(target["action"][id_]),
                    )
                )
        finally:
            contours.close()
    assert len(saved) == 72 == len({x["id"] for x in saved})
    result = dict(profiles=[str(src["weights"]), profile["sha"]], records=saved)
    (folder / "examples.json").write_text(
        json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    )
    entries = [{k: v for k, v in x.items() if k not in ("master", "cut")} for x in saved]
    (folder / "edition.json").write_text(
        json.dumps(
            dict(concordance=errors, examples=entries),
            ensure_ascii=False,
            allow_nan=False,
            indent=1,
        )
        + "\n"
    )
    for j in range(0, len(saved), 12):
        print(
            saved[j]["font"],
            " ".join("".join(e["c"] for e in saved[i : i + 3]) for i in range(j, j + 12, 3)),
        )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    prepare(p.parse_args().root)
