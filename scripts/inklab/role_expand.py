"""Expand a symbolic dictionary without admitting the held-out glyphs.

The conservative pieces split removes any compound that *uses* a held-out
character as a component. That is necessary when opening a real font to
read a constituent. This experiment only observes the two symbols and an
unrelated training output, so a held-out character can be named in an IDS.
No held-out letter may be the output of a training row or a stand-alone
example. Re-audit both fonts' GIDs, formulas and 128-square raster aliases.
"""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import time

import numpy as np
from fontTools.ttLib import TTFont

from pieces_data import Pieces, STYLES
from print_data import Face, field
from role_data import GRID, keys, linear, make_index, indicator, ORIENT
from sources import ROOT, hash_of, FACES, fonts


def symbol(key):
    return key[1] if key[-1] == "*" else key[2]


def role(key):
    return ORIENT.index(key[0]) * 2 + (key[1] == "*")


def spell(c, pos):
    return ORIENT[pos // 2] + ("*" + c if pos % 2 else c + "*")


def shapes(root):
    result = []
    for file in FACES["content"]:
        with TTFont(fonts(root)[file], fontNumber=0, lazy=True) as f:
            result.append({chr(k): f.getGlyphID(v) for k, v in f.getBestCmap().items()})
    return result


def formulas(root):
    for row in (root / "sources/IDS.TXT").read_text(encoding="utf-8-sig").splitlines():
        if not row.startswith("U+"):
            continue
        _, c, *items = row.split("\t")
        candidates = [v for v in items if "J" in v.partition("$")[2]]
        q = (candidates or items)[0].removeprefix("^").partition("$")[0]
        if len(q) != 3 or q[0] not in ORIENT or c in q[1:]:
            continue
        if any(
            ord(a) < 0x2E80 or 0x2FF0 <= ord(a) <= 0x2FFF or 0xFE00 <= ord(a) <= 0xFE0F
            for a in q[1:]
        ):
            continue
        yield c, q, bool(candidates)


def rows(root, data, books):
    maps = shapes(root)
    allowed = set.intersection(*[set(z) for z in maps])
    avoided = [r for k, group in data.rows.items() if k != "train" for r in group]

    def identity(m, chs):
        return (chs[0], m.get(chs[1], chs[1]), m.get(chs[2], chs[2]))

    held = [{m[c] for c, q, _ in avoided} for m in maps]
    used = [{identity(m, q) for c, q, _ in avoided} for m in maps]

    def digest(x):
        return sha256(x.tobytes()).digest()

    checks = [{digest(data.get(i, c)[..., 0]) for c, q, _ in avoided} for i in range(2)]
    hashes = [set(h) for h in checks]
    base = data.rows["train"]
    result = []
    skipped = Counter()
    extra = {}
    for n, (c, q, j) in enumerate([*base, *formulas(root)]):
        if c not in allowed:
            continue
        if any(m[c] in h or identity(m, q) in u for m, h, u in zip(maps, held, used)):
            skipped["gid_or_composition"] += 1
            continue
        if n < len(base):
            raw = [data.get(i, c)[..., 0] for i in range(2)]
        else:
            raw = [b.draw(c) for b in books]
        if any(x is None for x in raw):
            continue
        finger = list(map(digest, raw))
        if any(x in h for x, h in zip(finger, hashes)):
            if any(x in h for x, h in zip(finger, checks)):
                raise_or_skip = "test_alias"
            else:
                raise_or_skip = "repeated_training_alias"
            if n >= len(base) or raise_or_skip == "test_alias":
                skipped[raise_or_skip] += 1
                continue
        for x, h in zip(finger, hashes):
            h.add(x)
        for m, h, u in zip(maps, held, used):
            h.add(m[c])
            u.add(identity(m, q))
        result.append([c, q, j])
        if n >= len(base):
            extra[c] = np.stack([field(x) for x in raw])
    if result[: len(base)] != base:
        raise ValueError("split conflict in expansion")
    return result, extra, skipped


def reduced(data, group, extra):
    out = np.empty((len(group), 2, GRID, GRID, 2), np.float32)
    for j in range(0, len(out), 192):
        items = group[j : j + 192]
        value = np.stack(
            [
                extra[c] if c in extra else np.stack([data.get(i, c) for i in range(2)])
                for c, q, _ in items
            ]
        )
        t = value.reshape(len(items), 2, GRID, 2, GRID, 2, 2).mean((3, 5), dtype=np.float32)
        t[..., 0] *= 1 / 255.0
        t[..., 1] = (t[..., 1] - 128) / 96.0
        out[j : j + len(t)] = t
    return out


def fit(root, ridge):
    out = root / "role-more"
    out.mkdir(exist_ok=True)
    data = Pieces(root)
    books = [Face(fonts(root)[f]) for f in FACES["content"]]
    t = time.monotonic()
    group, extra, audited = rows(root, data, books)
    print("expanded", len(group), len(extra), audited, round(time.monotonic() - t, 2), flush=True)
    labels, index, z, count = make_index(group)
    symbols = sorted({symbol(k) for k in labels if len(k) > 1})
    solo = {c: i for i, (c, q, _) in enumerate(group)}
    reports = {}
    for k, part in data.rows.items():
        if k == "train":
            continue
        subsets = Counter()
        for c, q, _ in part:
            assert c not in solo
            tests = [
                all(v in index for v in keys(q)),
                all(v in symbols for v in q[1:]),
                all(v in symbols or v in solo for v in q[1:]),
            ]
            subsets[
                ["exact", "other", "single", "absent"][
                    next((i for i, v in enumerate(tests) if v), 3)
                ]
            ] += 1
        reports[k] = dict(subsets)
    print(reports, flush=True)
    h = indicator(z, len(labels))
    solve = linear(h, np.array([0.001 if len(k) == 1 else ridge for k in labels]))
    y = reduced(data, group, extra)
    flat = y.reshape(len(group), -1)
    est = np.empty((len(labels), flat.shape[1]), np.float32)
    for i in range(0, flat.shape[1], 1024):
        est[:, i : i + 1024] = solve(h.T @ flat[:, i : i + 1024])
        if i % 4096 == 0:
            print("column", i, round(time.monotonic() - t, 2), flush=True)
    value = est.reshape(len(labels), 2, GRID, GRID, 2)
    # Only fitted coefficients are persisted, never individual impressions.
    np.savez(
        out / "lexicon.npz", terms=np.asarray(labels), counts=count, effects=value.astype("float16")
    )
    manifest = dict(
        terms=len(labels),
        count=len(group),
        ridge=ridge,
        styles=STYLES,
        grid=GRID,
        inputs=[hash_of(root / "sources/IDS.TXT"), hash_of(data.folder / "ids.json")],
        added=len(extra),
        skips=dict(audited),
        splits=reports,
        sha=hash_of(out / "lexicon.npz"),
    )
    (out / "config.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n")
    (out / "training.json").write_text(json.dumps(group, ensure_ascii=False, separators=(",", ":")))
    print(manifest, round(time.monotonic() - t, 2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--ridge", type=float, default=0.37)
    fit(**vars(p.parse_args()))
