"""Freeze native outlines for held-out formulas. Re-open fonts to score."""

import argparse
import json
from pathlib import Path
from time import monotonic

import numpy as np

from cubic import build_otf
from loop_model import Lexicon
from loop_press import Draft, Unsupported, METHODS
from pieces_data import STYLES
from loop_flex import fit

from print_data import Face
from role_notice import notices
from sources import ROOT, hash_of

ADVANCED = ["ordered", "seated", "rare"]


def predictions(root, split, style):
    base = root / ("tree-" + split)
    record = json.loads((base / "backoff.json").read_text())
    assert record["signature"][0] == hash_of(root / "tree/model.safetensors")
    path = base / "backoff.npz"
    assert record["sha"] == hash_of(path)
    with np.load(base / "queries.npz") as z:
        rows = dict(z)
    assert rows["backoff"].all()
    with np.load(path) as z:
        k = STYLES.index(style)
        return rows, z["raw"][:, k], z[style], record


def freeze(folder, style, name, shapes, record, credit, *, preserve=False):
    valid = [i for i, letter in enumerate(record["chars"]) if ord(letter) in shapes]
    assert valid and len(valid) == len(shapes)
    title = "Ink Lab Loops " + style.title() + " " + name.replace("_", " ").title()
    file = folder / (name + ".otf")
    file.write_bytes(build_otf(shapes, title, credit, preserve=preserve))
    points = np.array([sum(len(p) for _, p in paths) for paths in shapes.values()])
    return dict(path=file.name, sha=hash_of(file), indices=valid, points=points.tolist())


def verify(record, folder):
    file = folder / record["path"]
    if hash_of(file) != record["sha"]:
        raise ValueError("font checksum mismatch")
    return file


def save(folder, job):
    (folder / "manifest.json").write_text(
        json.dumps(job, ensure_ascii=False, separators=(",", ":")) + "\n"
    )


def draft(a, folder):
    t = monotonic()
    folder.mkdir(exist_ok=True, parents=True)
    book = Lexicon(a.root, a.style)
    c, raw, _, rec = predictions(a.root, a.split, a.style)
    n = a.limit or len(raw)
    job = dict(
        style=a.style,
        split=a.split,
        book=book.stamp,
        guide=rec["sha"],
        chars="".join(c["chars"][:n]),
        ids=c["ids"][:n].tolist(),
        fonts={},
        notes=[],
    )
    shapes = {method: {} for method in a.methods}
    for j, (letter, q) in enumerate(zip(job["chars"], job["ids"], strict=True)):
        try:
            g = Draft(book, q, raw[j])
        except Unsupported as e:
            job["notes"].append(dict(failure=str(e)))
            continue
        for method in shapes:
            shapes[method][ord(letter)] = [p for part in fit(g, method) for p in part]
        job["notes"].append(g.describe())
        if j % 100 == 0:
            print(a.style, "sketch", j, round(monotonic() - t, 2), flush=True)
    credit = notices(a.root, folder)
    for name, layer in shapes.items():
        job["fonts"][name] = freeze(folder, a.style, name, layer, job, credit)
        print(name, len(layer), round(monotonic() - t, 2), flush=True)
    save(folder, job)


def draws(folder, job, name):
    data = job["fonts"][name]
    face = Face(verify(data, folder))
    sel = np.zeros(len(job["chars"]), bool)
    sel[data["indices"]] = True
    result = np.zeros((len(sel), 128, 128), np.uint8)
    for j in data["indices"]:
        result[j] = face.draw(job["chars"][j])
    return sel, result


def scores(a, folder):
    from identity import Retrieval
    from tree_data import Corpus
    from score_roles import assessment

    t = monotonic()
    job = json.loads((folder / "manifest.json").read_text())
    assert job["style"] == a.style and job["split"] == a.split
    c, _, baseline, rec = predictions(a.root, a.split, a.style)
    assert job["guide"] == rec["sha"]
    n = len(job["chars"])
    c = {k: v[:n] for k, v in c.items()}
    assert "".join(c["chars"]) == job["chars"] and job["ids"] == c["ids"].tolist()
    for entry in job["fonts"].values():
        verify(entry, folder)
    book = Corpus(a.root)
    assert job["chars"] == "".join(r[0] for r in book.rows[a.split][:n])
    goal = book.ink(a.split)[:n, STYLES.index(a.style), :, :, 0].copy()
    reader = Retrieval(a.root)
    measures = {}
    report = {}

    def add(name, valid, ink):
        feats = assessment(c, dict(valid=valid, ink=ink), goal, reader)
        measures.update({name + "_" + key: x for key, x in feats.items()})
        measures[name + "_valid"] = valid
        summary = {k: float(np.nanmean(v)) for k, v in feats.items() if np.isfinite(v).any()}
        report[name] = dict(n=int(valid.sum()), **summary)
        print(
            a.style,
            name,
            int(valid.sum()),
            *(
                round(summary.get(k, -1.0), 5)
                for k in ["iou", "right", "gap_error", "robust", "area_pp", "cross_error"]
            ),
            round(monotonic() - t, 1),
            flush=True,
        )

    masks = []
    for name in job["fonts"]:
        valid, ink = draws(folder, job, name)
        masks.append(valid)
        add(name, valid, ink)
    add("tree", np.logical_and.reduce(masks), baseline[:n])
    np.savez_compressed(folder / "scores.npz", **measures)
    stamp = dict(
        manifest=hash_of(folder / "manifest.json"),
        corpus=book.version,
        table=report,
        scores=hash_of(folder / "scores.npz"),
    )
    (folder / "report.json").write_text(json.dumps(stamp, indent=1) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--style", required=True, choices=STYLES)
    p.add_argument("--split", default="val", choices=["val", "test", "gallery"])
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--methods", nargs="+", default=METHODS, choices=METHODS + ADVANCED)
    p.add_argument("--out", type=Path)
    p.add_argument("--reuse", action="store_true")
    p.add_argument("--limit", type=int)
    a = p.parse_args()
    if a.limit and not a.out:
        p.error("--limit requires --out")
    folder = (a.out or a.root / ("loop-" + a.split)) / a.style
    if not a.reuse:
        draft(a, folder)
    scores(a, folder)
