"""Read back the finished fonts. Never feed reference signals to the renderer."""

from argparse import ArgumentParser
import csv
import json
import subprocess
from fontTools.ttLib import TTFont
import numpy as np
from sources import hash_of
from ..readback import BINS, pair, SCRIPTS, SUFFIXES
from ..probe import LAB, IPAMJ, ACGJM
from ..signals import TAGS, single, lines
from ..sfnt import CHECK
from ..twins import LABELS
from .build import HOME


def check(folder, label, group):
    stock = pair(label, group, "ttf")
    path = folder / stock.name
    control = single(LAB / f"controls-{label}-{group}.json")
    title, weight = LABELS[label]
    info = {}
    with TTFont(stock) as source, TTFont(path, checkChecksums=2) as font:
        table = {k: font.reader[k] for k in CHECK}
        names = source.getGlyphOrder()
        assert names == font.getGlyphOrder()
        for k in ("name", "cmap"):
            assert table[k] == source.reader[k]
        for k in ("hmtx", "vmtx"):
            assert {name: v[0] for name, v in font[k].metrics.items()} == {
                name: v[0] for name, v in source[k].metrics.items()
            }
        assert font["OS/2"].usWeightClass == weight and font["name"].getDebugName(2) == title
        assert font["name"].getDebugName(1) == control["name"]
    for key in ("ttf", "cff"):
        candidate = path.with_suffix(SUFFIXES[key])
        if key == "cff":
            with TTFont(candidate, checkChecksums=2) as b:
                assert b.getGlyphOrder() == names
                assert all(b.reader[k] == v for k, v in table.items())
                assert b["CFF "].cff.fontNames == [b["name"].getDebugName(6)]
        if label == "regular":
            assert hash_of(candidate) == control["files"][key]["sha"]
        info[key] = {"sha": hash_of(candidate), "bytes": candidate.stat().st_size}
    return dict(
        name=control["name"],
        style=title,
        weight=weight,
        count=len(names),
        cmap=control["cmap"],
        ivs=control["ivs"],
        files=info,
    )


def readback(folder, label):
    summary = {group: check(folder, label, group) for group in ("MJ", "GJ")}
    for mode in ("ttf", "cff"):
        paths = {g: (folder / pair(label, g, mode).name) for g in ("MJ", "GJ")}
        subprocess.run(
            [
                BINS / "uvs",
                LAB / "regular/ivs_audit.tsv",
                IPAMJ,
                paths["MJ"],
                folder / (mode + ".tsv"),
            ],
            check=True,
        )
        subprocess.run(
            [BINS / "printed", LAB / "gj/audit.jsonl", ACGJM, paths["GJ"], folder / mode],
            check=True,
        )
    return summary


def changed(a, b):
    assert len(a) == len(b)
    return dict(
        before=int(a.sum()),
        after=int(b.sum()),
        fixed=int((a & ~b).sum()),
        added=int((~a & b).sum()),
    )


def compare(folder, label, mode):
    def load(prefix):
        glyphs = lines(prefix.with_suffix(".jsonl"))
        pairs = list(csv.DictReader(prefix.with_suffix(".tsv").open(), delimiter="\t"))
        topology = np.asarray([[g["topology"][tag] for tag in TAGS] for g in glyphs])
        ivs = np.asarray([r["collapsed"] == "true" for r in pairs])
        ink = np.asarray([r["ink"] for r in glyphs])
        covered = [(r["base"], r["a"], r["b"], r["left"], r["right"], r["ref"]) for r in pairs]
        names = [g["name"] for g in glyphs]
        return topology, ivs, ink, covered, names

    direct = load(LAB / "gj" / (mode + "-" + SCRIPTS[label]))
    stock = load(LAB / "gj" / (mode + "-reg"))
    result = load(folder / mode)
    assert direct[3:] == stock[3:] == result[3:]
    assert len(result[0]) == 2706 and len(result[1]) == 8261
    wrong = [x[0].any(1) for x in (direct, stock, result)]
    m = (result[2] - stock[2]) * (1 if label == "medium" else -1)
    return dict(
        errors={
            key: changed(direct[0][:, i] > 0, result[0][:, i] > 0) for i, key in enumerate(TAGS)
        },
        any=changed(wrong[0], wrong[2]),
        fromRegular=changed(wrong[1], wrong[2]),
        pairs=changed(direct[1], result[1]),
        pairsFromRegular=changed(stock[1], result[1]),
        stockInk=float(stock[2].mean()),
        uniformInk=float(direct[2].mean()),
        ink=float(result[2].mean()),
        orderFaults=int((m <= 0).sum()),
        meanResponse=float((result[2] / stock[2] - 1).mean()),
        minStep=float(m.min()),
    )


def run(model, label):
    folder = HOME / "fonts" / model / label
    tables = readback(folder, label)
    record = dict(
        tables=tables,
        model=model,
        label=label,
        post={mode: compare(folder, label, mode) for mode in ("ttf", "cff")},
    )
    (folder / "audit.json").write_text(json.dumps(record, indent=1) + "\n")
    print(model, label, record["post"], flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("model")
    p.add_argument("weights", nargs="+", choices=["light", "medium"])
    o = p.parse_args()
    for key in o.weights:
        run(o.model, key)
