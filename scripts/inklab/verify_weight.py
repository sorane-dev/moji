"""Check control coordinates, vertical typesetting and actual variable prints.

Run --make once, then use the same folder to build the HTML specimen.
"""

from argparse import ArgumentParser
from itertools import product
import json
from pathlib import Path

import numpy as np
from fontTools.pens.recordingPen import RecordingPen
from fontTools.ttLib import TTFont
import uharfbuzz as hb

from cut_export import OPEN, CLOSED, BASE, EXTRA
from cut_profiles import KIT, load_kit
from elastic_curves import polygon, render
from print_data import Face
from sources import ROOT, hash_of


def program(row, z):
    return [(q["ops"], z[q["indices"]]) for q in row["program"]]


def predicted(row, u, v):
    p = {k: np.asarray(row["positions"][k], float) for k in ("initial", CLOSED, OPEN)}
    end = p[CLOSED] * (1.0 - v) + p[OPEN] * v
    return program(row, p["initial"] * (1 - u) + end * u)


def controls(glyph):
    pen = RecordingPen()
    glyph.draw(pen)
    pts = np.vstack([v for op, v in pen.value if op != "closePath"])
    pts[:, 1] = 880 - pts[:, 1]
    return [op for op, _ in pen.value], pts


def shape(file, text, location):
    glyphs = hb.Font(hb.Face(file.read_bytes()))
    glyphs.set_variations(location)
    result = {}
    for direction in ("ttb", "ltr"):
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        buf.direction = direction
        hb.shape(glyphs, buf)
        if not all(g.codepoint for g in buf.glyph_infos) or len(buf.glyph_infos) != len(text):
            raise ValueError("missing glyph in " + direction)
        advances = [
            k.x_advance if direction == "ltr" else -k.y_advance for k in buf.glyph_positions
        ]
        assert set(advances) == {1000}
        result[direction] = len(advances)
    return result


def inspect(folder):
    doc = json.loads((folder / "report.json").read_text())
    papers = doc["letters"]
    file = folder / "variable.otf"
    text = "".join(papers)
    assert len(text)
    end = doc["weight"]
    variable = Face(file, n=192)
    results = []
    with TTFont(file) as f:
        assert all(k in f for k in ("CFF2", "HVAR", "VVAR", "vmtx", "vhea"))
        assert [k.axisTag for k in f["fvar"].axes] == ["wght", EXTRA]
        cmap = f.getBestCmap()
        assert set(cmap) == {32, *map(ord, text)}
        for ratio, clear in product([0.0, 0.5, 1.0], [0.0, 0.37, 1.0]):
            location = dict(wght=BASE + (end - BASE) * ratio, CNTR=100.0 * clear)
            glyphs = f.getGlyphSet(location=location)
            variable.face.set_var_design_coords(list(location.values()))
            raster = []
            differences = []
            for c, row in papers.items():
                paths = predicted(row, ratio, clear)
                commands, pts = controls(glyphs[cmap[ord(c)]])
                expected = np.vstack([v for _, v in paths])
                if [op for ops, _ in paths for op in ops] != commands:
                    raise ValueError((file, c, "program changed"))
                differences.append(float(np.max(abs(pts - expected))))
                x, tags, ends, *_ = polygon([(op, v * 0.128) for op, v in paths])
                reference = render(x, tags, ends, n=192)
                actual = variable.draw(c)
                assert actual is not None
                raster.append(float(np.abs(actual.astype(float) - reference).mean() / 255.0))
            results.append(
                dict(
                    location=location,
                    count=len(differences),
                    points=max(differences),
                    print_mae=float(np.mean(raster)),
                    print_peak=max(raster),
                    shape=shape(file, text, location),
                )
            )
    if max(q["points"] for q in results) > 1.0e-6:
        raise ValueError("coordinate error")
    for name, which in (("base", "initial"), ("result", doc["selected"])):
        with TTFont(folder / (name + ".otf")) as f:
            cmap = f.getBestCmap()
            glyphs = f.getGlyphSet()
            for c, row in papers.items():
                paths = program(row, np.asarray(row["positions"][which], float))
                commands, pts = controls(glyphs[cmap[ord(c)]])
                np.testing.assert_equal(pts, np.vstack([v for _, v in paths]))
                assert commands == [op for ops, _ in paths for op in ops]
    return dict(
        records=results,
        letters=len(text),
        references=doc["seen"],
        sha={
            name: hash_of(folder / name)
            for name in ("base.otf", "result.otf", "variable.otf", "report.json")
        },
    )


def generate(folder, profile, engine, doc):
    import weight

    a = weight.parser().parse_args(["--profile", profile, "--out", str(folder), "--all", "--full"])
    weight.generate(a, engine, doc)


def run(folder, make):
    engine, doc = load_kit()
    stats = {}
    for k in doc["profiles"]:
        if make:
            generate(folder / k, k, engine, doc)
        row = stats[k] = inspect(folder / k)
        print(
            k,
            row["letters"],
            max(z["points"] for z in row["records"]),
            max(z["print_peak"] for z in row["records"]),
            flush=True,
        )
    record = dict(profiles=stats, catalog=hash_of(KIT / "catalog.json"))
    (folder / "proof.json").write_text(
        json.dumps(record, indent=1, ensure_ascii=False, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--folder", type=Path, default=ROOT / "kit-proof")
    p.add_argument("--make", action="store_true")
    run(**vars(p.parse_args()))
