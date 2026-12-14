"""Aligned reading context, marked forms and source records of complete columns.
Column IDs are accepted only on pages whose list covers every object once.
No reconstructed line order is mixed into this table.
"""

import argparse
from collections import Counter
import json
from pathlib import Path
import numpy as np
import pyarrow.parquet as pq

from archive import A, U, records
from column_bank import load as load_links
from jibo_data import read, SPLITS
from jibo_records import open_set
from sources import ROOT, hash_of

N = 100000
RADIUS = 4


def lookup(source, query):
    p = np.searchsorted(source, query)
    return np.where(source[p.clip(max=len(source) - 1)] == query, p, -1)


def key(a):
    return a[:, 0].astype("int64") * N + a[:, 1]


def context(c, index, position, length, r=RADIUS):
    off = np.arange(-r, r + 1)
    ix = index[:, None] + off
    good = (position[:, None] + off >= 0) & (position[:, None] + off < length[:, None])
    x = c[ix.clip(0, len(c) - 1)]
    # 0 is a boundary, 1 is an unassigned or unknown transcription.
    return np.where(good, x, 0).astype("int32")


def groups(root, db):
    p = 0
    totals = Counter()
    batches = []
    for file in sorted((root / "sources/codh/data").glob("train-*.parquet")):
        pf = pq.ParquetFile(file)
        for batch in pf.iter_batches(
            48, columns=["image_id", "objects.category", "columns.char_ids"], use_threads=False
        ):
            for row in batch.to_pylist():
                pg = p
                p += 1
                pinfo = db["pages"][pg]
                assert pinfo["id"] == row["image_id"]
                src = row["columns"]["char_ids"]
                if not src:
                    totals["empty"] += 1
                    continue
                code = [
                    int(k[2:], 16) if k.startswith("U+") else 1 for k in row["objects"]["category"]
                ]
                seq = [[int(v[1:]) - 1 for v in a] for a in src]
                if sorted(e for line in seq for e in line) != list(range(len(code))):
                    totals["invalid"] += 1
                    continue
                totals["complete"] += 1
                totals["characters"] += len(code)
                totals["lines"] += len(src)
                if not pinfo["unique"]:
                    totals["duplicate"] += 1
                    continue
                for j, col in enumerate(seq):
                    for i, k in enumerate(col):
                        batches.append((pg, k, j, i, len(col), code[k]))
    assert p == len(db["pages"])
    return np.asarray(batches, "int32"), dict(totals)


def prepare(root):
    out = root / "spelling"
    out.mkdir(exist_ok=True, parents=True)
    db, _, raw, books, sets = records(root)
    h = key(raw)
    assert (np.diff(h) > 0).all() and raw[:, A].max() < N
    lines, stats = groups(root, db)
    dest = lookup(h, key(lines))
    ok = dest >= 0
    assert np.array_equal(lines[ok, -1], raw[dest[ok], U])
    print(stats, flush=True)
    summary = dict(
        revision=db["revision"],
        column=read(root / "column-bank/config.json")["bank"],
        jibo=read(root / "jibo/groups.json")["source"],
        books=db["books"],
        stats=stats,
        splits={},
        radius=RADIUS,
    )
    lcfg = read(root / "column-bank/config.json")
    c = np.array([0] + lcfg["classes"])
    line_pos = np.full(len(h), -1, np.int32)
    line_pos[dest[ok]] = np.flatnonzero(ok)
    assert len(np.unique(dest[ok])) == int(ok.sum())
    for split in SPLITS:
        g, catalog = open_set(root, split, False)
        # No appearance input, only page, text, position and verified label.
        old = load_links(root, split)
        i = old["id"]
        aligned = lookup(h, key(i))
        valid = aligned >= 0
        assert np.array_equal(c[old["y"][valid]], raw[aligned[valid], U])
        mapping = np.full(len(h), -1, np.int32)
        mapping[aligned[valid]] = np.flatnonzero(valid)
        assert len(np.unique(aligned[valid])) == int(valid.sum())
        where = line_pos[g["ids"]]
        ix = np.flatnonzero(where >= 0)
        at = where[ix]
        offset = lines[at, 3]
        size = lines[at, 4]
        text = context(lines[:, 5], at, offset, size)
        v = g["y"][ix, 0]
        b = g["b"][ix]
        page = g["page"][ix]
        assert np.array_equal(text[:, RADIUS], raw[g["ids"][ix], U])
        assert np.array_equal(lines[at, 0], page)
        assert np.array_equal(books[g["ids"][ix]], b)
        # Zero-based global tile number, -1 for characters with no
        # reliable aligned crop in the earlier connected-character study.
        tile = mapping[g["ids"][ix]]
        segment = np.full(len(i), 0, np.int32)
        segment[tile[tile >= 0]] = v[tile >= 0]
        assert np.all(tile[tile >= 0] < len(i))
        joined = segment > 0
        assert np.array_equal(
            np.array([0] + [ord(m["sound"]) for m in catalog["classes"]])[segment[joined]],
            c[old["y"][joined]],
        )
        nforms = np.bincount(np.array([k["label"] for k in catalog["classes"]]))
        is_multi = nforms[g["sound"][ix]] >= 2
        # Book-exclusive, fixed page support pool for the secondary
        # transductive test. It will never be used for model fitting.
        reference = np.zeros(len(v), bool)
        counts = {}
        for number in np.unique(b):
            take = b == number
            pages = np.unique(page[take])
            k = min(len(pages) // 3, max(1, round(0.12 * len(pages))))
            sample = np.random.default_rng(9202 + int(number)).permutation(pages)[:k]
            reference |= np.isin(page, sample)
            main = take & is_multi
            counts[db["books"][number - 1]] = dict(
                n=int(take.sum()),
                multi=int(main.sum()),
                pages=len(pages),
                support=int((take & reference).sum()),
                support_pages=k,
                queries=int((main & ~reference).sum()),
            )
        assert not set(page[reference]) & set(page[~reference])
        file = out / (split + ".npz")
        np.savez_compressed(
            file,
            source=g["ids"][ix],
            text=text,
            v=v,
            b=b,
            page=page,
            slot=lines[at, 1],
            col=lines[at, 2],
            offset=offset,
            size=size,
            reference=reference,
            multi=is_multi,
            tile=tile,
            segment=segment,
        )
        info = dict(
            total=len(v),
            multi=int(is_multi.sum()),
            pages=len(set(page)),
            classes=len(set(v)),
            columns=len(set(zip(page.tolist(), lines[at, 2].tolist()))),
            tiles=int(joined.sum()),
            references=int(reference.sum()),
            hash=hash_of(file),
            books=counts,
        )
        summary["splits"][split] = info
        print(split, {k: r for k, r in info.items() if k != "books"}, flush=True)
    (out / "config.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1) + "\n")


def load(root, split):
    cfg = read(root / "spelling/config.json")
    data = root / "spelling" / (split + ".npz")
    assert cfg["splits"][split]["hash"] == hash_of(data)
    with np.load(data) as z:
        return dict(z)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    prepare(**vars(p.parse_args()))
