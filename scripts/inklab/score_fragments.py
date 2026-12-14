"""Materialize and audit every assembled glyph before reading the answer."""

import argparse
import json
from pathlib import Path
from time import monotonic

import numpy as np

from cubic import svg, build_otf
from elastic_axes import imprint
from fontout import credits
from fragment_fit import vocabulary, separator_args
from fragment_print import Workshop, VARIANTS
from metrics import compare
from pieces_data import STYLES
from print_data import Face
from sources import ROOT, hash_of
from structure import spatial


def rows_of(book, split):
    if split == "examples":
        rows = [r for r in book.pieces.rows["val"] if r[0] in "員唄"]
    else:
        rows = book.pieces.rows[split]
    return rows


def evaluate(root, split, book, methods, destination=None, limit=0):
    start = monotonic()
    style = book.style
    out = destination or root / ("roles-" + split)
    out.mkdir(exist_ok=True, parents=True)
    folder = out / "fonts" / style
    folder.mkdir(exist_ok=True, parents=True)
    rows = rows_of(book, split)[: limit or None]
    valid = np.array([bool(min(book.model.bank.support(q))) for c, q, _ in rows])
    ids = np.flatnonzero(valid)
    selected = [rows[i] for i in ids]
    held = {c for name, group in book.pieces.rows.items() if name != "train" for c, _, _ in group}
    letters = "".join(c for c, q, j in selected)
    credits([book.source_file], folder)
    built = {k: {} for k in methods}
    archive = dict(valid=valid, formulas=np.array([q for c, q, _ in rows]))
    rows_out = []
    flags = {k: [] for k in methods}
    for i in range(0, len(selected), 18):
        part = selected[i : i + 18]
        output = book.generate([q for c, q, _ in part], methods)
        for (c, q, j), r in zip(part, output, strict=True):
            item = dict(
                char=c, formula=q, sd=r["deviation"], count=r["count"], origin={}, curves={}
            )
            for name, (curves, rec) in r["versions"].items():
                assert not any(x["letter"] in held for x in rec)
                assert all(
                    x["formula"][0] == q[0] and x["formula"][s + 1] == q[s + 1]
                    for s, x in enumerate(rec)
                )
                item["origin"][name] = rec
                item["curves"][name] = [svg(p) for p in curves]
                # Count overlap between the two components separately from
                # agreement with the topology of the eventual reference.
                a, b = (imprint(p) for p in curves)
                flags[name].append(
                    [
                        int(np.minimum(a, b).sum()) / 255.0,
                        int(np.any((a > 127) & (b > 127))),
                        sum(t["traced"] for t in rec),
                    ]
                )
                built[name][ord(c)] = sum(curves, [])
            rows_out.append(item)
        if i % 90 == 0:
            print(split, style, i, len(ids), round(monotonic() - start, 1), flush=True)
    notice = credits([book.source_file], folder)
    for name in methods:
        family = "Ink Lab Part " + style.title() + " " + name.title()
        font = folder / f"InkLabRole-{style}-{name}.otf"
        font.write_bytes(build_otf(built[name], family, notice))
        actual = Face(font)
        prints = np.zeros((len(rows), 128, 128), dtype=np.uint8)
        prints[valid] = np.stack([actual.draw(ch) for ch in letters])
        archive[name] = prints
        archive[name + "_seams"] = np.array(flags[name])
    truth = np.stack([book.pieces.get(book.k, c)[..., 0] for c in letters])
    report = {}
    for key in methods:
        ink = archive[key][valid]
        v = compare(ink, truth)
        spatial_info = [spatial(x >= 128, y >= 128) for x, y in zip(ink, truth, strict=True)]
        errors = {k: np.mean([s[k] for s in spatial_info]) for k in spatial_info[0]}
        flags0 = archive[key + "_seams"]
        summary = {k: round(float(x.mean()), 6) for k, x in v.items()}
        summary.update({k: round(float(x), 6) for k, x in errors.items()})
        summary.update(
            overlap=round(float(flags0[:, 0].mean()), 6),
            collisions=int(flags0[:, 1].sum()),
            traced=int(flags0[:, 2].sum()),
            n=len(ink),
        )
        report[key] = summary
        print(
            style,
            key,
            *(
                str(k) + "=" + str(summary[k])
                for k in [
                    "iou",
                    "area_pp",
                    "gap_error",
                    "combined",
                    "lost_counter",
                    "collisions",
                    "traced",
                ]
            ),
            flush=True,
        )
    file = out / (style + "-fragments")
    np.savez_compressed(file.with_suffix(".npz"), **archive)
    cfg = dict(
        source=hash_of(book.source_file),
        model=book.model.fingerprint,
        lexicon=book.bank.version,
        place=book.arrange.version,
    )
    file.with_suffix(".json").write_text(
        json.dumps(
            dict(config=cfg, report=report, rows=rows_out),
            ensure_ascii=False,
            separators=(",", ":"),
        )
        + "\n"
    )
    print("saved", file, round(monotonic() - start, 1), flush=True)


def main(root, split, style, methods, out, limit, cross=False):
    if (limit and not out) or (len(split) > 1 and out):
        raise ValueError("choose a separate location for one subset")
    for name in style:
        book = Workshop(root, name, cross=cross)
        try:
            for subset in split:
                target = out or (root / (vocabulary(cross) + "-" + subset) if cross else None)
                evaluate(root, subset, book, methods, target, limit)
        finally:
            book.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument(
        "--split", nargs="+", choices=["val", "examples", "test", "gallery"], default=["val"]
    )
    p.add_argument("--style", nargs="+", choices=STYLES, default=STYLES)
    p.add_argument("--methods", nargs="+", choices=VARIANTS, default=VARIANTS)
    p.add_argument("--out", type=Path)
    p.add_argument("--limit", type=int, default=0)
    separator_args(p)
    main(**vars(p.parse_args()))
