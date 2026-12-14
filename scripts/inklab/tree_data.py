"""A separate split covering all IDS operators observed in the two fonts.

Keep a held character out of every fitted whole-glyph table, including its
GID, exact raster duplicates and formulas expanded to their terminal keys.
As in actual extension work, the character may occur as a part of a larger
training glyph. It is never supplied as an image of an isolated component.
"""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from time import monotonic

import numpy as np

from cast_data import cmap
from ids_tree import Lexis, write, height
from pieces_data import FEATURED
from print_data import Face, field
from sources import ROOT, CHARS, FACES, fonts, hash_of

EXTRA = "回圃囲閃闘関庭過返鷹龍鬱壽露藤驚鸞競巣興榊森姦轟品爨焔蠢林囚向整間警趨誕辨福曖愛驟頑絆渋廻練図構業彙緣飴讃辻遠園街衡信侃濃雅峯語嗣"
LEARN = "train"


def digest(matrix):
    return sha256(matrix[..., 0].tobytes()).digest()


def generate(root):
    t = monotonic()
    target = root / "tree-data"
    target.mkdir(exist_ok=True, parents=True)
    src = root / "sources/IDS.TXT"
    table = Lexis(src)
    files = [fonts(root)[k] for k in FACES["content"]]
    maps = list(map(cmap, files))
    forms = list(map(Face, files))
    available = set.intersection(*(set(m) for m in maps))
    labels = available & set(table.entries)
    requested = {
        "test": CHARS["test"],
        "val": CHARS["val"],
        "gallery": CHARS["show"] + FEATURED + EXTRA,
    }
    held = set("".join(requested.values()))
    assigned = set()
    marks = set()
    protected = [set() for _ in forms]
    prints = [set() for _ in forms]
    skipped = {}
    records = {}
    sources = {}
    for key, text in [*requested.items(), (LEARN, sorted(labels - held))]:
        batch = []
        keep = list(dict.fromkeys(text))
        counter = Counter()
        temp = target / (key + ".partial")
        z = np.lib.format.open_memmap(
            temp, mode="w+", dtype=np.uint8, shape=(len(keep), 2, 128, 128, 2)
        )
        for c in keep:
            if c in assigned:
                counter["repeated"] += 1
                continue
            if c not in labels:
                counter["no_formula_or_font"] += 1
                continue
            node = table.one(c)
            k = table.canonical(c)
            if key == LEARN:
                if k in marks:
                    counter["same_expansion"] += 1
                    continue
                if any(m[c] in used for m, used in zip(maps, protected)):
                    counter["gid"] += 1
                    continue
            img = [b.draw(c) for b in forms]
            if any(x is None for x in img):
                counter["blank"] += 1
                continue
            ink = np.stack([field(x) for x in img])
            keys = list(map(digest, ink))
            if key == LEARN and any(f in seen for f, seen in zip(keys, prints)):
                counter["same_ink"] += 1
                continue
            if key != LEARN:
                marks.add(k)
            for m, seen, known, h in zip(maps, protected, prints, keys):
                seen.add(m[c])
                known.add(h)
            assigned.add(c)
            z[len(batch)] = ink
            batch.append((c, write(node), c in table.japan))
            if len(batch) % 4096 == 0:
                print(key, len(batch), round(monotonic() - t, 1), flush=True)
        z.flush()
        del z
        # The unused tail is zero-initialized and is never indexed.
        path = target / (key + ".npy")
        temp.replace(path)
        sources[key] = hash_of(path)
        records[key] = batch
        skipped[key] = dict(counter)
        print(key, len(batch), counter, round(monotonic() - t, 1), flush=True)
    meta = dict(
        table=hash_of(src),
        sources=sources,
        fonts=[hash_of(x) for x in files],
        skipped=skipped,
        splits=records,
    )
    (target / "corpus.json").write_text(
        json.dumps(meta, ensure_ascii=False, separators=(",", ":")) + "\n"
    )
    inspect(root)


class Corpus:
    def __init__(self, root, check=False):
        self.folder = root / "tree-data"
        self.rules = Lexis(root / "sources/IDS.TXT")
        self.path = self.folder / "corpus.json"
        self.config = json.loads(self.path.read_text())
        self.rows = self.config["splits"]
        assert hash_of(root / "sources/IDS.TXT") == self.config["table"]
        self.version = hash_of(self.path)
        if check:
            for name, digest in self.config["sources"].items():
                assert hash_of(self.folder / (name + ".npy")) == digest

    def ink(self, key):
        return np.load(self.folder / (key + ".npy"), mmap_mode="r")[: len(self.rows[key])]


def inspect(root):
    book = Corpus(root)
    reg = book.rules
    complete = {}
    for name, rows in book.rows.items():
        labels = {q for c, q, j in rows}
        hashes = {reg.canonical(c) for c, q, j in rows}
        complete[name] = hashes
        n = Counter(height(reg.one(c)) for c, q, j in rows)
        t = Counter(q[0] if len(q) > 1 else "atomic" for c, q, j in rows)
        print(name, len(labels), len(hashes), n, t, flush=True)
    training = complete.pop("train")
    for name, p in complete.items():
        assert not p & training, name


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--audit", action="store_true")
    a = ap.parse_args()
    if a.audit:
        inspect(a.root)
    else:
        generate(a.root)
