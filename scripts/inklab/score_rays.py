"""Construct held-out compound letters given two roles only.

Only IDS queries and the learned role banks go to the constructor. After
freezing the font, compare against the same available subset of glyphs,
including the previous, larger model which uses a predicted image.
"""

from argparse import ArgumentParser
import json
from pathlib import Path
from time import monotonic

import numpy as np
from counterform_edit import METHODS
from loop_model import Lexicon
from pieces_data import STYLES
from rays_inventory import Inventory, ROLES, VECTOR_MODE, contextual, corrections
from role_notice import notices
from score_loops import freeze, save, scores
from sources import ROOT, hash_of

BASIS = ("center", "regress")


def run(a):
    t = monotonic()
    out = (a.out or a.root / ("rays-" + a.split)) / a.style
    if not a.reuse:
        out.mkdir(parents=True, exist_ok=True)
        source = a.root / "tree-data" / "corpus.json"
        rows = json.loads(source.read_text())["splits"][a.split]
        stock = Inventory(a.root, a.style)
        table = {}
        for i, (_, q, _) in enumerate(rows):
            if q[0] not in ROLES:
                continue
            pair = stock.pair(q)
            if pair:
                table[i] = pair
        names = "".join(c for c, _, _ in rows)
        choices = list(a.methods)
        print(a.style, len(names), len(table), choices, flush=True)
        book = Lexicon(a.root, a.style) if "regress" in choices else None
        record = dict(
            style=a.style,
            split=a.split,
            chars=names,
            ids=[q for _, q, _ in rows],
            inventory=hash_of(stock.path),
            corpus=hash_of(source),
            fonts={},
            order=list(table),
            counts=[[p.count for p in pair] for pair in table.values()],
            groups=[[p.group for p in pair] for pair in table.values()],
            weights={},
            mode=VECTOR_MODE,
        )
        credits = notices(a.root, out)
        papers = {name: {} for name in choices}

        def keep(name, i, layers):
            key = ord(names[i])
            x = [v for layer in layers for v in layer]
            assert len(x) == sum(int(((p.data[:, 2] & 2) > 0).sum()) for p in table[i])
            assert all(np.isfinite(value).all() for _, value in x)
            papers[name][key] = x

        for i, pair in table.items():
            if "center" in choices:
                keep("center", i, [v.paths() for v in pair])
            if "regress" in choices:
                keep("regress", i, contextual(book, pair))
        for plain in (False, True):
            modes = [k for k in choices if k not in BASIS and (k == "plain") == plain]
            if not modes:
                continue
            model = (
                (a.plain or a.root / "rays-plain") if plain else (a.model or a.root / "rays-model")
            )
            record["weights"]["plain" if plain else "profile"] = dict(
                model=hash_of(model / "model.safetensors"), config=hash_of(model / "config.json")
            )
            for i, options in corrections(model, a.style, table, modes, plain):
                for name, (layers, _) in options.items():
                    keep(name, i, layers)
        for name, paper in papers.items():
            ordered = {ord(names[i]): paper[ord(names[i])] for i in table}
            record["fonts"][name] = freeze(
                out, a.style, name, ordered, record, credits, preserve=True
            )
            print("OTF", name, len(paper), round(monotonic() - t, 2), flush=True)
        # Reference to the control for score_loops. Its pixels are read
        # for comparison only after all these fonts have been written.
        record["guide"] = hash_of(a.root / ("tree-" + a.split) / "backoff.npz")
        save(out, record)
    scores(a, out)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--style", choices=STYLES, required=True)
    p.add_argument("--split", choices=["val", "test"], default="val")
    p.add_argument("--model", type=Path)
    p.add_argument("--plain", type=Path)
    p.add_argument(
        "--methods",
        nargs="+",
        choices=[*BASIS, *METHODS, "affine", "plain"],
        default=[*BASIS, "affine", "contour", VECTOR_MODE, "plain"],
    )
    p.add_argument("--out", type=Path)
    p.add_argument("--reuse", action="store_true")
    run(p.parse_args())
