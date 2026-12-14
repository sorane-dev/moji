"""Predeclared, character-disjoint tests on entire OTFs, including failures."""

import argparse
import json
from pathlib import Path
import numpy as np
from PIL import Image

from cubic import build_otf, svg
from fontout import credits
from frames import Frames, MODES
from letter import raster
from metrics import compare, interval, summarize
from print_data import Face
from sources import ROOT, hash_of, CHARS
from pieces_data import STYLES


def design(root, style, rows, folder):
    path = folder / "fonts" / style
    curves = {k: {} for k in MODES}
    outer = []
    metadata = []
    with Frames(root, style) as unit:
        note = credits([unit.file], path)
        for c, qs, explicit in rows:
            frame, versions, info = unit.design(qs[:2], qs[2])
            assert c != info["outer"]
            outer.append(frame)
            for choice in MODES:
                curves[choice][ord(c)] = frame + versions[choice]
            metadata.append(
                dict(
                    c=c,
                    q=qs,
                    explicit=explicit,
                    meta=info,
                    frame=svg(frame),
                    paths={k: svg(u) for k, u in versions.items()},
                )
            )
    blobs = {}
    for name in MODES:
        dest = path / ("InkLabFrame-" + name + ".otf")
        dest.write_bytes(
            build_otf(curves[name], "Ink Lab " + style.title() + " Frame " + name.title(), note)
        )
        blobs[name] = dest
    (folder / (style + ".json")).write_text(
        json.dumps(metadata, ensure_ascii=False, separators=(",", ":"))
    )
    return outer, blobs


def measure(folder, root, rows, style, outer, blobs, realfile):
    import cv2

    chars = [c for c, _, _ in rows]
    templates = raster(outer)
    external = templates >= 128
    # Hold the outer band fixed in the secondary diagnostic. Real foreground
    # more than two pixels from the chosen wall is compared as a separate score.
    free = np.stack(
        [cv2.distanceTransform((~t).astype("uint8"), cv2.DIST_L2, 5) > 2 for t in external]
    )

    def draw(file):
        face = Face(file)
        return np.stack([face.draw(c) for c in chars])

    refs = draw(realfile)
    audit = dict(chars=chars, real=refs, outer=templates)
    by = {}
    values = {}
    for k, path in blobs.items():
        x = draw(path)
        a = x >= 128
        b = refs >= 128
        metrics = compare(x, refs)
        metrics.update(
            core=(a & b & free).sum((1, 2)) / np.maximum(1, ((a | b) & free).sum((1, 2))),
            lost_wall=(external & ~a).sum((1, 2)) / external.sum((1, 2)).clip(1),
        )
        by[k] = dict(
            summary=summarize(metrics), sha=hash_of(path), path=path.relative_to(root).as_posix()
        )
        values[k] = metrics
        audit[k] = x
        for key, v in metrics.items():
            audit[k + "_" + key] = v
        print(
            style,
            k,
            *(
                m + "=" + str(round(float(metrics[m].mean()), 4))
                for m in ["iou", "core", "area_pp", "combined", "lost_wall"]
            ),
            flush=True,
        )
    preview = [np.hstack(ims) for ims in zip(audit["outer"], *[audit[k] for k in MODES], refs)]
    Image.fromarray(255 - np.vstack(preview[: min(len(preview), 32)])).save(
        folder / (style + ".png")
    )
    np.savez_compressed(folder / (style + ".npz"), **audit)
    return by, values


def run(root, split):
    from sources import fonts, FACES

    db = json.loads((root / "frames/parts.json").read_text())
    rows = db["splits"][split]
    folder = root / ("frame-" + split)
    folder.mkdir(exist_ok=True)
    bystyle = {}
    versions = {}
    for j, style in enumerate(STYLES):
        outer, blobs = design(root, style, rows, folder)
        bystyle[style], versions[style] = measure(
            folder, root, rows, style, outer, blobs, fonts(root)[FACES["content"][j]]
        )
    by = {}
    for mode in MODES:
        by[mode] = {
            k: np.mean([versions[t][mode][k].astype(float) for t in STYLES], 0)
            for k in versions[STYLES[0]][mode]
        }

    def summary(diff, where):
        return {
            k: dict(mean=float(np.mean(r[where])), ci=interval(r[where])) for k, r in diff.items()
        }

    stats = {}
    labels = {"all": np.ones(len(rows), bool), "jp": np.array([b for _, _, b in rows], bool)}
    if split == "test":
        labels["common"] = np.array([c in CHARS["test"] for c, q, _ in rows])
    for kind in sorted(set(q[:2] for _, q, _ in rows)):
        labels[kind] = np.array([q[:2] == kind for _, q, _ in rows])
    for label, where in labels.items():
        if not where.any():
            continue
        row = dict(n=int(where.sum()), scores={m: summary(v, where) for m, v in by.items()})
        for a, b in [
            ("clear", "slot"),
            ("learned", "slot"),
            ("clear", "ink"),
            ("ink", "learned"),
            ("pressure", "learned"),
            ("adaptive", "ink"),
            ("spaced", "clear"),
            ("spaced", "slot"),
        ]:
            row[a + "_minus_" + b] = summary({k: by[a][k] - by[b][k] for k in by[a]}, where)
        stats[label] = row
    for k in ("clear_minus_slot", "adaptive_minus_ink", "spaced_minus_clear", "spaced_minus_slot"):
        print(
            k, {m: stats["all"][k][m] for m in ("iou", "area_pp", "combined", "core")}, flush=True
        )
    out = dict(styles=bystyle, statistics=stats, split=split)
    (folder / "summary.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--split", choices=["val", "gallery", "test"], default="val")
    run(**vars(p.parse_args()))
