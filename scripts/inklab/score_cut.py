"""Freeze the edited font, then compare reprints on a disjoint family."""

from argparse import ArgumentParser
import json
from pathlib import Path
from time import monotonic
import numpy as np

from cubic import build_otf
from cut_design import SETS, family, subset
from cut_infer import load_panel, options
from cut_model import read_model
from cut_style import REFERENCES
from cut_space import angular, LEARNED, MODES
from elastic_curves import Contours, polygon
from fontout import credits
from identity import Retrieval
from print_data import Face, KANA, indices, matrix
from score_roles import assessment
from sources import ROOT, fonts, hash_of
from structure import spatial

STUDY = [
    "initial",
    "uniform",
    "body",
    "freetype",
    "checked",
    "direct",
    "safe",
    "projected",
    "blind",
    "cross",
    "four",
    "manual",
    "adapt",
    "adapt4",
    "split",
    "splitfit",
    "tangent",
    "elastic",
    "fitted",
    "broad",
    "meet",
    "airref",
    "meetref",
    "meetblind",
    "meetbody",
    "air",
    "airblind",
    "airmanual",
    "meetmanual",
    "airbody",
]
MULTI = {
    "initial",
    "freetype",
    "checked",
    "safe",
    "projected",
    "adapt",
    "blind",
    "meet",
    "meetref",
    "broad",
    "meetbody",
    "manual",
    "meetmanual",
    "airmanual",
    "air",
    "airref",
    "fitted",
    "tangent",
}


def title(name, method):
    return "Ink Lab Trial " + str(sum(SETS.values(), []).index(name) + 1) + " " + method.title()


def write(a, name, folder):
    tick = monotonic()
    paths = fonts(a.root)
    face, *dest = family(name)
    folder.mkdir(parents=True, exist_ok=True)
    credit = credits([paths[key] for key in [face, *dest]], folder / "Sources")
    model = read_model(a.model)
    alt = read_model(a.plain) if "blind" in a.methods else None
    stamps = [hash_of(a.model / "model.safetensors")]
    if alt is not None:
        stamps.append(hash_of(a.plain / "model.safetensors"))
    if LEARNED.intersection(a.methods):
        stamps.extend(hash_of(a.root / k / "model.safetensors") for k in ("gap-model", "gap-blind"))
    panel = load_panel(a.root, name, a.limit)
    original = Contours(paths[face])
    forms = []
    for c, item in zip(panel.chars, panel.items, strict=True):
        contours = original.get(c)
        x, _, _, _, _, take = polygon(contours)
        assert np.max(abs(x - item["x"])) < 1.0e-4
        forms.append((contours, take))
    original.close()
    for key in dest:
        support = panel.supports[key]
        manifest = dict(
            chars=panel.chars,
            name=name,
            source=panel.source,
            goal=hash_of(paths[key]),
            models=stamps,
            refs={k: dict(text=REFERENCES[k], measure=v.tolist()) for k, v in support.items()},
            methods={},
        )
        for method, steps in options(panel, model, key, a.methods, alt):
            shapes = {}
            audit = []
            for i, c in enumerate(panel.chars):
                row = panel.items[i]
                start = row["x"].astype(float)
                q = start + steps[i]
                j = row["adj"][:, 1]
                s = start[j] - start
                after = np.rint(q / 0.128)
                d = after[j] - after
                back = ((s * d).sum(-1) < 0) & (np.linalg.norm(d, axis=1) * 0.128 > 0.25)
                unaligned = (s == 0) & (d != 0)
                erased = (s != 0).any(1) & (d == 0).all(1)
                if method in (
                    "safe",
                    "projected",
                    "blind",
                    "checked",
                    "adapt",
                    "manual",
                    "cross",
                    "four",
                    "adapt4",
                    "split",
                    "splitfit",
                    *MODES,
                ):
                    if unaligned.any() or np.any(s * d < 0):
                        raise ValueError((c, method, "signed order changed"))
                joins, broken = angular(start, row["adj"], row["geo"][:, 0] > 0, after * 0.128)
                audit.append(
                    [int(back.sum()), int(unaligned.sum()), int(erased.sum()), joins, broken]
                )
                layers, take = forms[i]
                shapes[ord(c)] = [(cmd, q[g]) for (cmd, _), g in zip(layers, take, strict=True)]
            output = folder / (key + "-" + method + ".otf")
            output.write_bytes(build_otf(shapes, title(name, method), credit, preserve=True))
            record = folder / (key + "-" + method + "-motion.npy")
            np.save(record, np.asarray(audit, dtype=np.int32))
            manifest["methods"][method] = dict(otf=hash_of(output), movement=hash_of(record))
            print(key, method, len(shapes), round(monotonic() - tick, 1), flush=True)
        (folder / (key + ".json")).write_text(
            json.dumps(manifest, ensure_ascii=False, indent=1) + "\n"
        )


def reprint(file, chars, n):
    face = Face(file, n=n)
    return np.stack([face.draw(c) for c in chars])


def extents(image):
    mask = image >= 128
    span = []
    midpoint = []
    for axis in (1, 2):
        line = mask.any(axis)
        start = line.argmax(1)
        end = line.shape[1] - line[:, ::-1].argmax(1)
        span.append(end - start)
        midpoint.append((start + end) * 0.5)
    return np.stack(span, 1), np.stack(midpoint, 1)


def scales(values, raw, goal, n):
    a = raw >= 128
    b = goal >= 128
    cases = [spatial(i, j) for i, j in zip(a, b, strict=True)]
    values["iou" + str(n)] = (a & b).sum((1, 2)) / (a | b).sum((1, 2)).clip(1)
    for k in ("gap_error", "merged", "lost_counter"):
        values[k + str(n)] = np.asarray([v[k] for v in cases], dtype=np.float32)


def audit(a, name, folder, reader):
    files = fonts(a.root)
    origin, *targets = family(name)
    known = json.loads((a.root / "cut-audit.json").read_text()) if not a.limit else {}
    for key in targets:
        manifest = folder / (key + ".json")
        meta = json.loads(manifest.read_text())
        chars = meta["chars"]
        if not a.limit:
            assert chars == subset(a.root, name)
        assert meta["name"] == name
        assert hash_of(files[key]) == meta["goal"] and hash_of(files[origin]) == meta["source"]
        record = {}
        ans = dict(
            manifest=hash_of(manifest), methods={}, scales=[128] if a.single else [32, 128, 256]
        )
        goal = matrix(a.root, key)[indices(chars), :, :, 0]
        if not a.single:
            other = {n: reprint(files[key], chars, n) for n in (32, 256)}
        if known:
            match = known[key]
            assert match["src"] == meta["source"] and match["dst"] == meta["goal"]
            for k in ("changed", "same_print", "same"):
                record[k] = np.array([match["rows"][c][k] for c in chars], bool)
        record["kana"] = np.array([c in KANA for c in chars])
        c = dict(chars=np.array(list(chars)))
        valid = np.ones(len(chars), bool)
        for method, stamps in meta["methods"].items():
            file = folder / (key + "-" + method + ".otf")
            move = folder / (key + "-" + method + "-motion.npy")
            assert hash_of(file) == stamps["otf"] and hash_of(move) == stamps["movement"]
            image = reprint(file, chars, 128)
            z = assessment(c, dict(valid=valid, ink=image), goal, reader)
            z["signed_pp"] = (image.mean((1, 2)) - goal.mean((1, 2))) / 2.55
            size, mid = extents(image)
            base, origin_box = extents(goal)
            z["span_x"], z["span_y"] = abs(size - base).T
            z["mid_x"], z["mid_y"] = abs(mid - origin_box).T
            if not a.single and method in MULTI:
                for n, truth in other.items():
                    scales(z, reprint(file, chars, n), truth, n)
            motion = np.load(move).T
            for j, values in enumerate(motion[:3]):
                z[("turned", "unlocked", "collapsed")[j]] = values > 0
            z["joins"], z["broken"] = motion[3:]
            z["any_broken"] = z["broken"] > 0
            record.update({method + "_" + k: v for k, v in z.items()})
            means = {k: float(np.mean(v)) for k, v in z.items()}
            ans["methods"][method] = means
            print(
                key,
                method,
                *(round(means[k], 5) for k in ["iou", "area_pp", "gap_error", "right", "turned"]),
                flush=True,
            )
        stats = folder / (key + "-metrics.npz")
        np.savez_compressed(stats, **record)
        ans["numbers"] = hash_of(stats)
        (folder / (key + "-report.json")).write_text(
            json.dumps(ans, indent=1, allow_nan=False) + "\n"
        )


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--model", type=Path)
    p.add_argument("--plain", type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--family", choices=SETS["val"] + SETS["test"], required=True)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--single", action="store_true")
    p.add_argument("--reuse", action="store_true")
    p.add_argument("--methods", nargs="+", default=STUDY)
    a = p.parse_args()
    if not a.out and (a.single or a.limit or a.family in SETS["val"]):
        p.error("pass --out for a validation or reduced run")
    if a.model is None:
        a.model = a.root / "cut-model"
    if a.plain is None:
        a.plain = a.root / "cut-plain"
    folder = (a.out or a.root / "cut-test") / a.family
    if not a.reuse:
        write(a, a.family, folder)
    audit(a, a.family, folder, Retrieval(a.root))


if __name__ == "__main__":
    main()
