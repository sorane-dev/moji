"""Keep a separate record for character selection and local variant evidence.

For two glyphs A and B in one family integrate the signed difference of
their unhinted 160 ppem impressions over 20 by 20 cells in the em. Positive
and negative values have opposite meanings. Report the agreement of this
difference with the source pair, independently of the absolute darkness.
A weak signal or a negative cosine is not an identity judgment.
"""

from argparse import ArgumentParser
import csv
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import freetype as ft
import numpy as np
import uharfbuzz as hb

from print_data import Face
from ..probe import LAB, IPAMJ, PIN
from ..readback import pair
from ..report import write
from ..signals import lines, ROOT, TAGS, flags
from ..hires import FORMATS
from .build import HOME


def rows(path):
    with path.open() as f:
        return list(csv.DictReader(f, delimiter="\t"))


def difference(path, pairs, reference=False):
    inst = Face(path, 160)
    seen = {}
    shaped = {}
    face = hb.Font(hb.Face(path.read_bytes()))
    failures = []
    columns = ("var_a", "gid_a", "var_b", "gid_b") if reference else ("a", "left", "b", "right")
    x, i, y, j = columns

    def lookup(base, var, gid):
        tag = base, var
        if tag not in shaped:
            seq = [int(base[2:], 16)]
            if var != "base":
                seq.append(int(var[2:], 16))
            buf = hb.Buffer()
            buf.add_codepoints(seq)
            buf.direction = "ltr"
            buf.script = "hani"
            buf.language = "ja"
            hb.shape(face, buf)
            shaped[tag] = [v.codepoint for v in buf.glyph_infos]
            if shaped[tag] != [gid]:
                failures.append(dict(base=base, var=var, expected=gid, actual=shaped[tag]))
        if gid not in seen:
            a = inst.draw_gid(gid)
            if a is None:
                raise RuntimeError(f"empty {base} {var}")
            grid = a.reshape(20, 8, 20, 8).mean((1, 3), dtype=np.float32) / 255.0
            seen[gid] = grid.ravel()
        return seen[gid]

    diff = []
    for row in pairs:
        a = lookup(row["base"], row[x], int(row[i]))
        b = lookup(row["base"], row[y], int(row[j]))
        diff.append(a - b)
    result = np.stack(diff)
    return result, dict(unique=len(shaped), distinctGlyphs=len(seen), failures=failures)


def measures(ground, b):
    dot = (ground * b).sum(1)
    energy = (b * b).sum(1)
    actual = (ground * ground).sum(1)
    agreement = dot / np.maximum(1.0e-10, (actual * energy) ** 0.5)
    # Absence of a difference gives 0, not agreement by default.
    return agreement, np.sqrt(energy / np.maximum(actual, 1.0e-10))


def fp(v):
    return round(float(v), 6)


def comparison(method, mode, source, truth):
    keys = [(r["base"], r["var_a"], r["var_b"]) for r in source]
    data = {}
    counts = {}
    for label in ["regular", "light", "medium"]:
        for option in ["stock"] if label == "regular" else ["uniform", method]:
            key = label + "-" + option
            stock = option in ("stock", "uniform")
            tsv = (
                ROOT / f"{mode}-{'reg' if label == 'regular' else label}.tsv"
                if stock
                else HOME / "fonts" / option / label / (mode + ".tsv")
            )
            font = (
                pair(label, "MJ", mode)
                if stock
                else HOME / "fonts" / option / label / pair(label, "MJ", mode).name
            )
            doc = rows(tsv)
            assert [(r["base"], r["a"], r["b"]) for r in doc] == keys
            mask = np.array([float(r["ref"]) < 0.92 for r in doc])
            warnings = np.array([r["collapsed"] == "true" for r in doc])
            delta, route = difference(font, doc)
            agree, power = measures(truth, delta)
            data[key] = dict(
                agree=agree, power=power, warning=warnings, ink=[float(r["ink"]) for r in doc]
            )
            counts[key] = dict(
                routing=route,
                separatedRef=int(mask.sum()),
                n=int(warnings.sum()),
                mean=fp(agree[mask].mean()),
                median=fp(np.median(agree[mask])),
                negative=int((agree[mask] < 0).sum()),
                flat=int((delta[mask] == 0).all(1).sum()),
            )
            print(
                mode, key, len(route["failures"]), counts[key]["n"], counts[key]["mean"], flush=True
            )
    comparisons = {}
    warnings = []
    for label in ("light", "medium"):
        a, b = [data[label + "-" + o] for o in ("uniform", method)]
        gain = b["agree"] - a["agree"]
        up = a["warning"] & ~b["warning"]
        down = ~a["warning"] & b["warning"]
        comparisons[label] = dict(
            meanDelta=fp(gain[mask].mean()),
            gains=int((gain[mask] > 0.01).sum()),
            losses=int((gain[mask] < -0.01).sum()),
            removed=int(up.sum()),
            added=int(down.sum()),
            recoveredWithLowerAgreement=int((up & (gain < -0.01)).sum()),
            addedWithHigherAgreement=int((down & (gain > 0.01)).sum()),
        )
    for k, r in enumerate(source):
        if not any(q["warning"][k] for q in data.values()):
            continue
        warnings.append(
            dict(
                base=r["base"],
                a=r["var_a"],
                b=r["var_b"],
                left=r["kage_a"],
                right=r["kage_b"],
                reference=float(r["ref_pair_iou"]),
                values={
                    q: dict(
                        iou=fp(v["ink"][k]),
                        warning=bool(v["warning"][k]),
                        agreement=fp(v["agree"][k]),
                        strength=fp(v["power"][k]),
                    )
                    for q, v in data.items()
                },
            )
        )
    return dict(counts=counts, warnings=warnings, changes=comparisons)


def changes(method, label, mode):
    a, b = [
        lines(p.with_suffix(".jsonl"))
        for p in [ROOT / f"{mode}-{label}", HOME / "fonts" / method / label / mode]
    ]
    reg = lines(ROOT / f"{mode}-reg.jsonl")
    results = []
    for left, right, mid in zip(a, b, reg, strict=True):
        assert left["name"] == right["name"] == mid["name"]
        if flags(left) == flags(right) == flags(mid) == 0:
            continue

        def cell(doc):
            return [doc["topology"][tag] for tag in TAGS]

        results.append(
            dict(name=mid["name"], regular=cell(mid), uniform=cell(left), proposed=cell(right))
        )
    return results


def run(method):
    source = rows(LAB / "regular/ivs_audit.tsv")
    with TemporaryDirectory() as tmp, ZipFile(IPAMJ) as archive:
        path = Path(tmp) / "ipamjm.ttf"
        path.write_bytes(archive.read("ipamjm.ttf"))
        truth, routing = difference(path, source, True)
    result = {
        "pin": PIN,
        "profile": method,
        "em": 160,
        "cells": 20,
        "harfbuzz": hb.version_string(),
        "freetype": ft.version(),
        "mapping": routing,
        "pairs": len(source),
        "tags": TAGS,
        "variants": {},
        "gj": {},
    }
    for mode in FORMATS:
        result["variants"][mode] = comparison(method, mode, source, truth)
        result["gj"][mode] = {label: changes(method, label, mode) for label in ("light", "medium")}
    write(HOME / (method + "-exceptions.json"), result)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("method")
    run(p.parse_args().method)
