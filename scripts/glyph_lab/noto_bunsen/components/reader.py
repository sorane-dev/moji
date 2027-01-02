"""Run blind component recognition over previously aligned specimens.

The registry is used by this adapter, not passed to the recognizer. Only the
semantic tree is needed to ask for a different shape in another font.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import cv2
import fontTools
import freetype as ft
import numpy as np
from bunsen_gothic.gothic_quality import render
from noto_parts import check, sha

from .. import figure_checks as fc
from .. import figure_left, figure_posts, plates
from ..mincho.quickproof import scope
from ..repertoire import sequence
from . import model, recognizer, records


def registered(sample, path, selection=None):
    entries = scope.registry(path, {})
    if selection:
        check(set(selection) <= entries.keys(), "Unknown figure in requested list")
        check(
            all(
                entries[k].member == "MJ" and not k.startswith("MJ09")
                for k in selection
            ),
            "Only the primary MJ figures are supported",
        )
    for key, entry in sorted(entries.items()):
        if selection and key not in selection:
            continue
        if entry.member != "MJ" or key.startswith("MJ09"):
            continue
        item = entry.item
        gid, route = fc.resolve(item, sample.names, sample.lookup)
        if sample.digest == plates.IPA:
            check(route == "post", "No exact IPAmj figure " + key)
        if route != "post" and gid in sample.named_gids:
            gid, route = None, "conflict"
        yield key, sequence(item.codes), gid, route


def raw(sample):
    """Dictionary of this exact font. Never use CID/GID as a cross-font ID."""
    for gid in range(sample.face.num_glyphs):
        yield f"gid{gid:05d}", "", gid, "local"


def recognize(args):
    sample = fc.Sample(args.font, args.member, args.weight)
    requested = scope.figure_list(args.selection) if args.selection else None
    specs = (
        registered(sample, args.registry, requested) if args.registry else raw(sample)
    )
    figures = []
    results = []
    counts = Counter()
    shapes = Counter()
    with records.destination(args.dest, "recognize") as (out, meta):
        for key, text, gid, route in specs:
            found = None
            if gid is None:
                state = route
            else:
                image = render(sample.face, gid, 160, pad=4, baseline=145)
                found = recognizer.read(image)
                state = "read" if found else "unclassified"
            counts[state] += 1
            if not found:
                results.append([key, text, gid, route, state, "", "", "", "", "", ""])
                continue
            s = found.shape
            figures.append({"id": key, "tree": s.tree()})
            shapes[s.describe()] += 1
            results.append(
                [
                    key,
                    text,
                    gid,
                    route,
                    state,
                    s.left,
                    s.head,
                    found.bar,
                    "-".join(map(str, found.stem)),
                    found.junction,
                    found.rise,
                ]
            )
        records.lines(out / "structures.jsonl", figures)
        header = [
            "figure",
            "sequence",
            "gid",
            "via",
            "status",
            "part",
            "head",
            "bar_y",
            "stem_x",
            "junction_y",
            "rise",
        ]
        records.table(out / "observations.tsv", header, results)
        records.table(out / "read.tsv", header, (v for v in results if v[4] == "read"))
        code = [model, recognizer, figure_left, figure_posts, fc]
        meta.update(
            font=sample.digest,
            member=sample.member,
            weight=sample.weight,
            registry=sha(args.registry) if args.registry else None,
            selection=sha(args.selection) if args.selection else None,
            examined=len(results),
            counts=dict(counts),
            shapes=dict(shapes),
            ppem=160,
            algorithms={m.__name__: sha(Path(m.__file__)) for m in code},
            versions={
                "freetype": ft.version(),
                "opencv": cv2.__version__,
                "fonttools": fontTools.__version__,
                "numpy": np.__version__,
            },
        )
    print("Examined", len(results), "recognized", len(figures), dict(shapes))
