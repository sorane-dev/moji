"""Prepare all jointly matched pairs, including misses, for visual review.

The page holds the original printed cuts separate from the generating
model. The model receives the same frozen hand and KAGE observations as
in the existing experiment. The withheld prints are opened only for display.
"""

from argparse import ArgumentParser
from pathlib import Path
from collections import Counter
import json
import numpy as np

from sources import ROOT, fonts, hash_of
from elastic_curves import Contours
from tip_atlas import packed, numbers
from tip_arcs import curves, Tip
from tip_exchange import TIGHT, load
from tip_harvest import FAMILIES, STYLE, open_data
from tip_reference import builtin

NAMES = {
    10: "ひな明朝",
    11: "さわらび明朝",
    12: "BIZ UD明朝",
    13: "BIZ UD明朝 太字",
    19: "BIZ UDゴシック",
    20: "BIZ UDゴシック 太字",
}


def reviewed(root):
    base = root / "nibs"
    folder = base / "exchange"
    h = load(root, "held")
    tag = h["tags"]
    loc = np.load(folder / "held-kage.npy")
    a, b, e = h["pairs"].T
    ok = (loc[a] >= 0) & (loc[b] >= 0)
    a = a[ok]
    b = b[ok]
    e = e[ok].astype(bool)
    with np.load(folder / "held-transfer.npz") as data:
        scores = dict(data)
    assert np.array_equal(scores["labels"], tag[np.stack([a, b], 1)])
    with np.load(base / "cast.npz") as z:
        stamps = z["tags"]
        f = z["feat"]
    delta = np.abs(f[loc[a], 2:] - f[loc[b], 2:])
    both = (delta <= np.r_[0, TIGHT]).all(1) & e
    sel = np.flatnonzero(both)
    match = np.load(base / "held" / "engine2.npz")["labels"]
    previous = set(map(tuple, match.tolist()))
    for i in np.r_[a, b]:
        assert tuple([*tag[i, [0, 2, 3, 4]], loc[i], tag[i, 1]]) in previous
    return h, loc, stamps, f, a, b, scores, sel


def assigned_transfer(root, h, loc, a, b):
    from tip_matrix import Matrix, BAND

    cache = root / "nibs" / "transfer-held"
    config = root / "nibs" / "transfer" / "pen.json"
    if not config.exists():
        return None
    spec = json.loads(config.read_text())
    method = spec["model"] + "@" + str(spec["floor"])
    expected = json.loads((cache / "measurements.json").read_text())
    assert expected["weights"][method] == spec["weights"]
    m = Matrix(root)
    with np.load(cache / "held-kage.npz") as u:
        left, right = u["pairs"].T
        idx = np.full(len(h["tags"]), -1, np.int32)
        idx[right] = np.arange(len(right))
        assert np.array_equal(left, loc[right])
        assert np.array_equal(u["tags"], h["tags"][right])
        assert (idx[a] >= 0).all() and (idx[b] >= 0).all()
        y = u[method + "-code"]
        scale = m.scale**0.76 * BAND
        v = (y[idx[a]] - y[idx[b]]) * scale
        q = (h["y"][a] - h["y"][b]) * scale
        value = (v * q).sum(1) / 97
        value[np.linalg.norm(v, axis=1) < 0.05 * np.sqrt(97)] = 0
        return value


def outcome(x):
    return 1 if x > 1e-6 else -1 if x < -1e-6 else 0


def source_outline(font, db, j, tag):
    c = chr(int(tag[2]))
    layer = int(db["row"][j, 4])
    assert db["row"][j, 0] == ord(c)
    r = curves(font.get(c))
    f = db["feat"][j]
    t = Tip(
        layer,
        int(tag[4]),
        *db["cut"][j, :2],
        f[:2],
        f[3],
        f[2],
        db["target"][j],
        f[4:].reshape(2, 2),
        0.0,
    )
    rows = []
    for idx, h in enumerate(r):
        v = packed(h, t if idx == layer else None)
        rows.append([idx, *[numbers(path) for path in v]])
    return dict(c=c, part=layer, master=rows, cut=[round(float(q), 5) for q in f[:4]])


def prepare(root):
    h, loc, stamps, f, a, b, scores, sel = reviewed(root)
    tag = h["tags"]
    use = np.r_[a[sel], b[sel]]
    assert set(NAMES) == set(np.flatnonzero(STYLE))
    available = fonts(root)
    hands = []
    pieces = {}
    for face in np.unique(tag[use, 0]):
        key = FAMILIES[face]
        hands.append(dict(id=key, **builtin(root, key, NAMES[face], bool(face >= 14))))
        font = Contours(available[key])
        data, meta = open_data(root, face)
        assert hash_of(available[key]) == meta["font"]
        try:
            for i in use[tag[use, 0] == face]:
                record = source_outline(font, data, tag[i, 1], tag[i])
                s = loc[i]
                pieces[i] = dict(
                    **record,
                    layer=int(stamps[s, 3]),
                    hand=key,
                    kind=int(stamps[s, -1]),
                    width=round(float(f[s, 3]), 5),
                )
        finally:
            font.close()
    records = []
    second = assigned_transfer(root, h, loc, a, b)
    for v in sel:
        i, j = a[v], b[v]
        assert tag[i, 4] == tag[j, 4]
        votes = {
            m: outcome(scores[m][v])
            for m in (
                "kage",
                "tuned",
                "echo-long",
                "echo-average",
                "echo-exchange",
                "full",
                "outer",
            )
        }
        if second is not None:
            votes["transfer"] = outcome(second[v])
        records.append(dict(id=int(v), pair=[pieces[i], pieces[j]], votes=votes))
    print("both", len(records), Counter(t["votes"]["echo-long"] for t in records))
    return dict(hands=hands, records=records)


def main(a):
    src = prepare(a.root)
    body = json.dumps(src, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    path = a.root / "nibs" / "exchange" / "swap.json"
    path.write_text(body)
    print(len(body), hash_of(path))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    main(p.parse_args())
