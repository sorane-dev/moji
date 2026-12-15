"""Refine generated curves and independently proof the serialized CFFs."""

from argparse import ArgumentParser
from collections import Counter
from ctypes import string_at
from multiprocessing import Pool
from pathlib import Path
from time import monotonic

import cv2
import freetype as ft
import numpy as np

from cubic import build_otf
from kana_data import PANEL
from kana_joinery import valid
from kana_master import paths
from metrics import topology
from panel_context import read_json, write
from print_data import Face
from proof_bank import Inventory, FOLDER
from proof_press import Corrector, PLANS, FIELDS, build, stamp
from sources import ROOT, hash_of

VARIANTS = ("raw", *PLANS)
# FreeType translations are prescribed on the 26.6 grid. None of the
# off-center phases or other sizes below is a constraint of the solver.
SCREENS = [
    (128, 0, 0),
    (96, 0, 0),
    (64, 0, 0),
    (128, -28, 1),
    (128, 6, -19),
    (128, 30, 29),
    (96, -17, 21),
    (96, 25, -28),
    (64, 20, 22),
    (64, -29, -26),
    (116, -10, 20),
    (112, 9, -11),
    (104, -4, -1),
    (88, 15, 28),
    (80, -22, -2),
    (72, -31, 19),
    (56, -16, 9),
    (48, 21, -13),
    (40, 0, 0),
    (32, 0, 0),
]


def uncut(face):
    bm = face.face.glyph.bitmap
    assert 0 < bm.width <= bm.pitch and 0 < bm.rows
    return np.frombuffer(
        string_at(bm._FT_Bitmap.buffer, bm.rows * bm.pitch), dtype=np.uint8
    ).reshape(bm.rows, bm.pitch)[:, : bm.width]


def proof(root, name, mode):
    folder = root / FOLDER / mode
    folder.mkdir(parents=True, exist_ok=True)
    data = Inventory(root)
    solver = Corrector(root)
    rows = data.read(name)
    curves = []
    report = []
    slots = []
    elapsed = 0.0
    for i, (r, x) in enumerate(rows):
        b = r["b"]
        h = len(r["r"]) - b
        if mode != "raw":
            start = monotonic()
            record, y = solver.apply(r, x, **PLANS[mode])
            elapsed += monotonic() - start
            assert record["failed"] <= record["failed0"] or record["pairs0"]
            assert record["peak"] <= PLANS[mode]["limit"] + 1e-8
            assert record["steps"] == 0 or record["peak"] > 0
        else:
            record = dict.fromkeys(FIELDS, 0.0)
            record["pairs"] = record["pairs0"] = len(solver.crossings(r, x))
            y = x

        # Handle lengths are invariant. Changes of angle are allowed only
        # at an already folded corner and must be reported by the solver.
        def tangents(p):
            q = p.reshape(-1, 3, 2)
            before = np.concatenate(
                [np.roll(w[:, 2], 1, axis=0) for w in np.split(q, np.cumsum(r["r"])[:-1])]
            )
            return np.stack((q[:, 1] - q[:, 0], before - q[:, 0]))

        old, new = tangents(x), tangents(y)
        change = np.linalg.norm(new - old, axis=2).max()
        assert abs(change - record["vector"]) < 1e-9
        assert change < 1e-9 or (record["pairs0"] and change <= 0.12000001)
        np.testing.assert_allclose(
            np.linalg.norm(old, axis=2), np.linalg.norm(new, axis=2), atol=1e-9
        )
        actual = np.linalg.norm((y - x).reshape(-1, 3, 2)[:, 0], axis=1).max()
        assert abs(actual - record["peak"]) < 1e-8
        if mode in ("display", "book", "fine"):
            assert record["pairs"] <= record["pairs0"], (name, r["c"])
        shape = y.reshape(-1, 3, 2)
        simple = valid(shape, dict(lengths=r["r"], signature=[b, h]), 16)
        curves.append(y)
        slots.append(paths(shape, r["r"]))
        report.append([*record.values(), int(not simple)])
    np.save(folder / (name + ".npy"), np.concatenate(curves))
    blob = build_otf({0xE000 + i: z for i, z in enumerate(slots)}, preserve=True, fraction_bits=16)
    font = folder / (name + ".otf")
    font.write_bytes(blob)
    results = []
    full = []
    coverage = []
    changed = []
    keys = [(128, 0, 0), (96, 0, 0), (64, 0, 0)]
    old = data.folder / (name + ".otf")
    for size, dx, dy in SCREENS:
        face = Face(font, size)
        face.face.set_transform(
            ft.Matrix(65536, 0, 0, 65536),
            ft.Vector(dx, round((face.baseline - face.ascent * size) * 64) - dy),
        )
        central = (size, dx, dy) in keys
        if central:
            source = Face(old, size)
        counts = []
        sheet = []
        diff = []
        area = []
        for i, (r, _) in enumerate(rows):
            image = face.draw(chr(0xE000 + i))
            assert image is not None
            a, h = topology(image >= 128)
            ink, holes = topology(uncut(face) >= 128)
            sheet.append([ink - r["b"], holes + r["b"] - len(r["r"])])
            counts.append([a - r["b"], h + r["b"] - len(r["r"])])
            if central:
                origin = source.draw_gid(r["gid"])
                assert origin is not None
                if mode == "raw":
                    assert topology(origin >= 128) == (a, h), (name, i, size)
                diff.append(float(cv2.absdiff(origin, image).mean()) / 255.0)
                area.append(float(image.sum()) / float(origin.sum()) - 1.0)
        results.append(counts)
        full.append(sheet)
        if central:
            changed.append(diff)
            coverage.append(area)
    np.savez(
        folder / (name + ".npz"),
        error=np.array(results),
        full=np.array(full),
        info=report,
        change=changed,
        weight=coverage,
    )
    problem = np.any(np.array(results) != 0, axis=-1)
    return dict(
        sha=hash_of(font),
        curves=hash_of(folder / (name + ".npy")),
        data=hash_of(folder / (name + ".npz")),
        seconds=round(elapsed, 4),
        n=len(rows),
        invalid=sum(int(t[-1]) for t in report),
        moved=sum(int(t[7] > 0) for t in report),
        fail=problem.sum(1).tolist(),
        unclipped=np.any(np.array(full) != 0, axis=-1).sum(1).tolist(),
    )


def job(inputs):
    root, mode, name = inputs
    cv2.setNumThreads(1)
    record = proof(root, name, mode)
    print(
        mode,
        name,
        record["invalid"],
        record["moved"],
        record["seconds"],
        *record["fail"][:3],
        sum(record["fail"][3:16]),
        flush=True,
    )
    return mode, name, record


def scan(root, workers, labels, variants, compile):
    if compile:
        build(root)
    data = Inventory(root)
    code = read_json(data.folder / "code.json")
    assert code["rust"] == stamp() and code["binary"]["libproof.so"] == hash_of(
        data.folder / "libproof.so"
    )
    for label in labels:
        names = list(data.config) if label == "fresh" else PANEL[label]
        assert all(data.config[k]["part"] == label for k in names)
        pending = [(root, mode, name) for mode in variants for name in names]
        out = {v: {} for v in variants}
        with Pool(workers) as p:
            for mode, name, result in p.imap_unordered(job, pending):
                out[mode][name] = result
        write(
            data.folder / (label + ".json"),
            dict(bank=data.sha, code=code, plans=PLANS, screens=SCREENS, results=out),
        )
        for mode, block in out.items():
            print(
                label,
                mode,
                Counter(
                    invalid=sum(r["invalid"] for r in block.values()),
                    changed=sum(r["moved"] for r in block.values()),
                ),
                np.sum([r["fail"] for r in block.values()], axis=0).tolist(),
                flush=True,
            )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--workers", type=int, default=6)
    p.add_argument(
        "--labels",
        nargs="+",
        choices=["val", "test", "final", "extra", "fresh"],
        default=["val", "test", "final"],
    )
    p.add_argument("--variants", nargs="+", choices=VARIANTS, default=list(VARIANTS))
    p.add_argument("--compile", action="store_true")
    scan(**vars(p.parse_args()))
