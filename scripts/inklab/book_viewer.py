"""Sealed first-repetition specimens for each of the 21 pairs of volumes.

No cherry-picking. Display all 20 common kana and all 8 kanji per pair.
The metrics displayed next to the specimens use all repetitions.
"""

from argparse import ArgumentParser
from pathlib import Path
import numpy as np

from archive import records, PAGE
from crops import A, U
from folio_data import alphabet, letters, load, read
from folio_draft import TITLES
from folio_proofs import checked, path
from score_folio import PAIRS
from sources import ROOT, hash_of
from viewer import pack_json, gray64, write_page

METHODS = {
    "panel": "16字から学習",
    "panel_one": "1字から学習",
    "panel_four": "4字から学習",
    "panel_pick": "16字から学習 ＋ 配置選択",
    "panel_more": "16字から学習、強さ1.5",
    "panel_null": "同じ生成器、強さ0",
    "invert": "反復推定",
    "palette": "学習本の配合",
    "choice": "配置選択だけ",
    "geometry": "幅・高さ・傾き・墨量だけ",
    "neutral": "配合条件なし",
}


def plate(ink, n=28):
    # Each row contains n tiles. Black ink on white. Keep 8-bit pixels.
    y = ink.reshape(-1, n, 64, 64).transpose(0, 2, 1, 3).reshape(-1, 64 * n)
    return gray64(255 - y)


def flatten(summary, scale, shape):
    table = {}
    for name in ["real", *METHODS]:
        methods = table[name] = {}
        for lang, group in summary["methods"][name].items():
            entry = methods[lang] = dict(correct=group["stats"]["correct"], rows={})
            for k in ["gray", "binary", "mass", "fixed_width"]:
                if k in scale["methods"]:
                    sizes = scale["methods"][k][name][lang]
                    general = group["style"]["eye" if k == "gray" else "binary"]
                else:
                    report = shape["methods"][k][name][lang]
                    sizes = report["sizes"]
                    general = report["whole"]
                entry["rows"][k] = dict(
                    contrast=general["contrast"],
                    amplitude=general["amplitude"],
                    winners=general["winning"],
                    pairs=general["pairs"],
                    centered=general.get("centered"),
                    raw=general.get("uncentered"),
                    sizes=sizes,
                )
    return table


def prepare(root):
    source = path(root, "test")
    data, meta = load(root, "test", True)
    samples, specs = checked(root, "test")
    summary, scale, shape = [read(source / (k + ".json")) for k in ("summary", "scale", "shape")]
    assert summary["proofs"] == specs
    assert scale["proofs"] == shape["proofs"] == hash_of(source / "ready.json")
    assert scale["eye"] == shape["eye"] == summary["evaluator"]
    stats = flatten(summary, scale, shape)
    cfg = alphabet(root)
    db, _, rows, _, _ = records(root)

    def ref(i):
        r = rows[i]
        return [db["pages"][r[PAGE]]["id"], int(r[A])]

    keys = np.arange(meta["queries"])
    idx = keys[data["rep"] == 0]
    assert len(idx) == 476 and len(meta["pairs"]) == 21
    assert np.array_equal(rows[data["idx"][idx], U], np.asarray(cfg)[data["y"][idx] - 1])
    refs = data["reference"][:, 0]
    books = [
        dict(title=TITLES[v], id=v, source=[ref(i) for i in r])
        for v, r in zip(meta["books"], refs, strict=True)
    ]
    pairs = []
    for j, (a, b) in enumerate(PAIRS):
        pair = meta["pairs"][j]
        assert pair["books"] == [books[a]["id"], books[b]["id"]]
        for group in [0, 1]:
            ids = []
            for book in (a, b):
                pos = np.flatnonzero(
                    (data["pair"][idx] == (j + 1 if group else 0)) & (data["book"][idx] == book)
                )
                assert letters(data["y"][idx[pos]], cfg) == (
                    pair["chars"] if group else meta["kana"]
                )
                ids.append(pos.tolist())
            assert np.array_equal(*[data["seeds"][idx[v]] for v in ids])
            pairs.append(
                dict(
                    idx=j,
                    language=["kana", "kanji"][group],
                    book=[a, b],
                    chars=pair["chars"] if group else meta["kana"],
                    ids=ids,
                )
            )
    trial = {}
    plates = {}
    with np.load(source / "measurements.npz") as measured:
        assert np.array_equal(measured["keys"], keys)
        for name in stats:
            if name == "real":
                ink = data["ink"]
                prompt = []
            else:
                assert np.array_equal(samples[name]["keys"], keys)
                ink = samples[name]["ink"]
                prompt = samples[name]["index"].tolist()
            rank = measured[name + "_rank"]
            for k, lang in enumerate(("kana", "kanji")):
                assert (
                    abs(stats[name][lang]["correct"] - np.mean(rank[data["kind"] == k] == 1))
                    < 1.0e-6
                )
            trial[name] = dict(
                guess=letters(measured[name + "_guess"][idx], cfg),
                rank=rank[idx].tolist(),
                prompt=prompt,
            )
            plates[name] = plate(ink[idx])
    labels = meta["support"]
    return dict(
        books=books,
        pairs=pairs,
        labels=labels,
        methods=METHODS,
        stats=stats,
        trial=trial,
        ref=plate(data["x"], 16),
        sheets=plates,
        sources=[ref(i) for i in data["idx"][idx]],
        hash=scale["proofs"],
        seed=data["seeds"][idx].tolist(),
    )


def build(root, out):
    out.mkdir(exist_ok=True, parents=True)
    table = prepare(root)
    write_page(out, "books", pack_json(table))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    args = p.parse_args()
    build(args.root, args.out or args.root)
