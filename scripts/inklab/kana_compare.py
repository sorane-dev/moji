"""Compare optical controls on identical letters, references and shape models."""

from argparse import ArgumentParser
from pathlib import Path
from shutil import copyfile
from time import monotonic

import numpy as np
import cv2

from atlas_notice import copy
from cubic import build_otf
from elastic_curves import Contours
from panel_context import PLATES, read_json, write
from kana_data import QUERY, PANEL, read, index, positions, files
from kana_fit import Composer, METHODS, FOLDER, KANA, SOURCE, Press
from panel_estimate import averages, stats
from panel_fonts import stamps, score
from print_data import Face
from shape_guard import counts
from sources import ROOT, hash_of


def leading(folder, src):
    info = read_json(src / "edition.json")
    assert info["letters"] == QUERY and info["variant"] == "gentle"
    for row in info["inventory"]["base"]:
        file = src / row["file"]
        for f in (file, file.with_suffix(".json")):
            copyfile(f, folder / f.name)
    return info["inventory"]["base"]


def generate(root, split, ref, folder, methods, steps, solver=None):
    folder.mkdir(exist_ok=True, parents=True)
    start = monotonic()
    plan, bank = stamps(root, split, ref)
    refs = PLATES[ref]
    assert not set(refs) & set(QUERY)
    old = folder.parent / (ref + "-gentle")
    credit = copy(root, folder)
    files = dict(base=leading(folder, old))
    training = Composer(root) if solver is None else solver
    src = read(root)
    rows = []
    chars = [KANA.index(c) for c in QUERY]
    with np.load(bank) as z:
        for i, seq in enumerate(positions(split)):
            g, b, w = training.plan(refs, src[seq, index(refs)])
            # The causal comparisons use exactly the same reference signals.
            assert np.max(np.abs(z["base"][i] - g[chars])) < 1.0e-5
            common = w["old"] if isinstance(w, dict) else w
            assert np.max(np.abs(z["base_mixture"][i] - common[None])) < 1.0e-5
            rows.append((g[chars], b[chars], w))
    header = dict(
        steps=steps,
        engine=hash_of(SOURCE),
        drawing=training.library.stamp,
        source=plan["files"][ref],
        table=hash_of(root / FOLDER / "width.json"),
        version=training.atlas.version,
    )
    if solver is not None:
        header.update(solver.stamp(methods))
    for key in methods:
        outputs = files[key] = []
        mode = METHODS.index(key) if solver is None else key
        for i, (g, ratio, w) in enumerate(rows):
            glyphs = {}
            items = []
            slug = f"{ref}-{key}-{i:02}"
            dest = folder / (slug + ".otf")
            for c, y, r in zip(QUERY, g, ratio, strict=True):
                shape, note = training.fit(c, y, r, w, mode, steps=steps)
                glyphs[ord(c)] = shape
                items.append(note)
            dest.write_bytes(build_otf(glyphs, "Ink Lab Kana Study " + slug, credit))
            proof = dest.with_suffix(".json")
            entry = dict(
                settings=dict(header, index=i, kind=key, design=PANEL[split][i]),
                sha=hash_of(dest),
                items=items,
            )
            write(proof, entry)
            outputs.append(dict(file=dest.name, sha=entry["sha"], manifest=hash_of(proof)))
        print(split, ref, key, len(outputs), round(monotonic() - start, 1), flush=True)
    write(
        folder / "edition.json",
        dict(
            inputs=plan["files"][ref],
            split=split,
            letters=QUERY,
            refs=refs,
            variant="cubic" if solver is None else solver.label,
            config=header,
            inventory=files,
            license=hash_of(folder / "Training-OFL.txt"),
        ),
    )


def erosion(ink):
    # Integral over the widths of binary openings along rows and columns.
    # The kernel makes no use of Bézier normals or contour correspondence.
    a = (ink >= 128).astype("uint8")

    def axis(row):
        counts = []
        for k in (5, 9, 13, 17, 23, 31, 41):
            template = np.ones((1, k) if row else (k, 1), dtype="uint8")
            u = cv2.morphologyEx(
                a, cv2.MORPH_OPEN, template, borderType=cv2.BORDER_CONSTANT, borderValue=0
            )
            counts.append(u.sum())
        return np.array(counts) / max(float(a.sum()), 1.0)

    return np.concatenate((axis(True), axis(False)))


def facts(press, file):
    f = Contours(file)
    try:
        ratios = np.stack([press.measure(f.get(c)) for c in QUERY])
    finally:
        f.close()
    face = Face(file, 256)
    blocks = np.stack([erosion(face.draw(c)) for c in QUERY])
    return ratios[:, 6] - ratios[:, 7], blocks


def audit(root, split, ref, folder):
    press = Press(root / FOLDER)
    paths = files(root)
    faces = PANEL[split]
    info = read_json(folder / "edition.json")
    assert info["config"]["engine"] == hash_of(SOURCE)
    genuine = [facts(press, paths[name]) for name in faces]
    contrasts = np.stack([x for x, _ in genuine])
    opened = np.stack([x for _, x in genuine])
    result = {}
    groups = {}
    for method, book in info["inventory"].items():
        data = {}

        def add(k, v):
            data.setdefault(k, []).append(float(v))

        for j, row in enumerate(book):
            file = folder / row["file"]
            assert hash_of(file) == row["sha"]
            ratios, ink = facts(press, file)
            meta = read_json(file.with_suffix(".json"))["items"]
            assert "".join(m["char"] for m in meta) == QUERY
            chosen = np.array([m["topology"] for m in meta])
            plate = counts(file, QUERY, [64, 128, 256])
            add("ratio", np.abs(contrasts[j] - ratios).mean())
            add("opens", np.abs(opened[j] - ink).mean())
            for k, a in plate.items():
                add("break_" + k, (chosen != a).any(-1).mean())
            if method == "base":
                continue
            predicted = np.array([m["ratio"] for m in meta])
            add("predicted_ratio", np.abs(contrasts[j] - predicted).mean())
            add("delta_ratio", np.abs(predicted - ratios).mean())
            add("invalid", np.mean([not m["valid"] for m in meta]))
            add("rough", np.mean([not m["clean"] for m in meta]))
            add("damped", np.mean([m["damping"] != 1.0 for m in meta]))
            add("guard", np.mean([m["taper"] < 0.999 for m in meta]))
            goals = np.array([m["goal"] for m in meta])
            out = np.array([m["result"] for m in meta])
            difference = np.abs(out[:, :6] - goals)
            add("area_delta", np.abs(np.exp(out[:, 0]) - np.exp(goals[:, 0])).mean() * 100)
            add("pose_delta", difference[:, 1:].mean())
        by = averages({k: np.array(a) for k, a in data.items()}, faces)
        groups[method] = by
        result[method] = stats(by)
        print(split, ref, method, *(round(a.mean(), 5) for a in by.values()), flush=True)
    write(
        folder / "audit.json",
        dict(
            edition=hash_of(folder / "edition.json"),
            metrics=result,
            groups={m: {k: v.tolist() for k, v in a.items()} for m, a in groups.items()},
        ),
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--split", choices=["val", "test", "extra", "final"], nargs="+", default=["val"])
    p.add_argument("--refs", choices=list(PLATES), nargs="+", default=["four"])
    p.add_argument("--methods", choices=METHODS, nargs="+", default=METHODS)
    p.add_argument("--steps", type=int, default=6)
    p.add_argument("--dest", default="cubic")
    p.add_argument("--generate", action="store_true")
    p.add_argument("--score", action="store_true")
    p.add_argument("--audit", action="store_true")
    a = p.parse_args()
    if not (a.generate or a.score or a.audit):
        p.error("need --generate, --score or --audit")
    for split in a.split:
        for ref in a.refs:
            folder = a.root / ("panel-" + split) / (ref + "-" + a.dest)
            if a.generate:
                generate(a.root, split, ref, folder, a.methods, a.steps)
            if a.score:
                score(a.root, split, ref, folder)
            if a.audit:
                audit(a.root, split, ref, folder)
