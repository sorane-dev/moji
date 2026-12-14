"""Set aside a second panel before the final compositor assessment.

Two independently hash-ordered strata, from the old training pool. This
tests a *new fit*, not an old checkpoint. The first 633 evaluation glyphs
and all earlier validation and display glyphs stay out of training.
Hold out exact and expanded formulas, GIDs and raster duplicates in either
face. The panel weights are not a model of textual frequency.
"""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from cast_data import cmap
from print_data import ORDER
from tree_data import Corpus, digest, inspect
from sources import ROOT, FACES, fonts, hash_of

SALT = b"inklab-outlines-20261215-v1"
N = 1024


def select(root, out):
    if root.resolve() == out.resolve():
        raise ValueError("a fresh directory is required")
    parts = out / "tree-data"
    parts.mkdir(parents=True, exist_ok=True)
    base = Corpus(root, check=True)
    src = base.rows["train"]
    mapping = [cmap(fonts(root)[f]) for f in FACES["content"]]
    a = base.ink("train")
    for name in ["sources", "fields"]:
        file = out / name
        if not file.exists():
            file.symlink_to((root / name).resolve(), target_is_directory=True)
        if file.resolve() != (root / name).resolve():
            raise ValueError(name)

    def key(i):
        return sha256(SALT + src[i][0].encode()).digest()

    known = set(ORDER)
    formula = set()
    plain = set()
    independent = set()
    occupied = [set(), set()]
    look = [set(), set()]

    def aliases(i, record=False):
        c, q, _ = src[i]
        x = base.rules.canonical(c)
        if x in formula or q in plain or c in independent:
            return "formula"
        gids = [m[c] for m in mapping]
        if any(gid in seen for gid, seen in zip(gids, occupied, strict=True)):
            return "gid"
        ink = [digest(m) for m in a[i]]
        if any(k in seen for k, seen in zip(ink, look, strict=True)):
            return "ink"
        if record:
            independent.add(c)
            formula.add(x)
            plain.add(q)
            for j in range(2):
                occupied[j].add(gids[j])
                look[j].add(ink[j])
        return None

    chosen = []
    strata = []
    for flag in (True, False):
        priority = sorted([i for i, x in enumerate(src) if (x[0] in known) == flag], key=key)
        picked = []
        for i in priority:
            if aliases(i, True) is None:
                picked.append(i)
                if len(picked) == N:
                    break
        assert len(picked) == N
        chosen.extend(picked)
        strata.append(
            dict(group="catalog" if flag else "extended", size=len(priority), n=len(picked))
        )
    eligible = []
    drop = Counter()
    exclude = set(chosen)
    for i in range(len(src)):
        if i in exclude:
            continue
        reason = aliases(i)
        if reason:
            drop[reason] += 1
        else:
            eligible.append(i)
    prior = parts / "corpus.json"
    layout = dict(test=chosen, train=eligible)
    note = dict(
        parent=base.version,
        salt=SALT.decode(),
        strata=strata,
        duplicates=dict(drop),
        training=len(eligible),
        panel=len(chosen),
        order=sha256("".join(src[i][0] for i in chosen).encode()).hexdigest(),
    )
    print(note, flush=True)
    if prior.exists():
        old = Corpus(out, check=True)
        if old.config.get("reserved") != note:
            raise FileExistsError(prior)
        return
    cfg = dict(
        table=base.config["table"], fonts=base.config["fonts"], splits={}, sources={}, reserved=note
    )
    for part, ids in layout.items():
        cfg["splits"][part] = [src[i] for i in ids]
        temp = parts / (part + ".partial")
        mem = np.lib.format.open_memmap(
            temp, mode="w+", dtype=a.dtype, shape=(len(ids), *a.shape[1:])
        )
        for j in range(0, len(ids), 256):
            mem[j : j + 256] = a[ids[j : j + 256]]
        mem.flush()
        del mem
        path = parts / (part + ".npy")
        temp.replace(path)
        cfg["sources"][part] = hash_of(path)
    for part in ["val", "gallery"]:
        cfg["splits"][part] = base.rows[part]
        cfg["sources"][part] = base.config["sources"][part]
        path = parts / (part + ".npy")
        ref = (root / "tree-data" / path.name).resolve()
        if not path.exists():
            path.symlink_to(ref)
        assert path.resolve() == ref
    prior.write_text(json.dumps(cfg, ensure_ascii=False, separators=(",", ":")) + "\n")
    inspect(out)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    select(a.root, a.out or a.root / "reserve")
