"""At 9..18 ppem, can the printed glyphs still be told apart by pixels?

Look at all base+selector groups that contain one of our study characters,
using every directly exposed (and aliased) sequence. No body-text or
subjective judgement is implied. Links across different base characters
such as 日 and 曰 are reported separately.
"""

import argparse
from collections import Counter, defaultdict
from itertools import combinations

import freetype as ft
import numpy as np

from ..hint_read import SIZES, Native, padding
from . import FACES, HOME, pack, read, require
from .proof import assignment, book, hash_of
from .survey import LABELS, VOLUMES


def groups(sequences, targets):
    cohort = defaultdict(set)
    aliases = defaultdict(list)
    for (code, vs), gid in sequences.items():
        cohort[code].add(gid)
        aliases[gid].append([code, vs])
    pairs = {}
    for code, gids in sorted(cohort.items()):
        for a, b in combinations(sorted(gids), 2):
            if a in targets or b in targets:
                pairs.setdefault((a, b), []).append(code)
    return pairs, aliases


def diff(a, b):
    d = np.abs(a.astype(np.int32) - b)
    return [int(d.sum()), int(d.max())]


def read_images(face, form, volume):
    report = read(HOME / f"proofs/{face}-{form}-{volume}.json")
    details = report["details"]
    targets = {v["gid"]: n for n, v in details.items()}
    paths = [book(face, label, volume, form) for label in LABELS]
    require(
        all(report["meta"]["files"][p.name] == hash_of(p) for p in paths),
        "unverified files",
    )
    seq = assignment(paths[0])
    pairs, aliases = groups(seq, targets)
    if volume == "MJ":
        variants = [(0x65E5, None), (0x65E5, 0xE0102), (0x66F0, None)]
        names = ["jmj-013151", "jmj-013152", "jmj-013478"]
        ids = [seq[v] for v in variants]
        require(
            [targets[k] for k in ids] == names and tuple(ids[:2]) in pairs,
            "unexpected day aliases",
        )
        for g in ids[:2]:
            peers = (g, ids[-1])
            require(peers not in pairs, "independent base expected")
            pairs[peers] = []
    needed = set(targets) | {i for pair in pairs for i in pair}
    records = []
    tables = {}
    for size in SIZES:
        rendered = {}
        for label, path in zip(LABELS, paths, strict=True):
            f = Native(path, size)
            entries = {gid: f.draw(gid, nohint=True) for gid in sorted(needed)}
            for gid, (img, advance) in entries.items():
                require(advance == size * 64, f"unexpected advance {gid} {advance}")
            if size not in tables:
                tables[size] = {}
            rendered[label] = {k: v[0] for k, v in entries.items()}
            tables[size][label] = {
                g: a.tolist() for g, a in rendered[label].items() if g in targets
            }
        for (i, j), codes in pairs.items():
            rec = {k: diff(bitmaps[i], bitmaps[j]) for k, bitmaps in rendered.items()}
            records.append({"size": size, "gids": [i, j], "codes": codes, "diff": rec})
    summary = describe([r for r in records if r["codes"]], LABELS)
    print(face, form, volume, len(pairs), summary, flush=True)
    if volume == "MJ":
        (HOME / f"proofs/pairs-{face}-{form}.json").write_text(
            pack(
                {
                    "face": face,
                    "form": form,
                    "volume": volume,
                    "sizes": SIZES,
                    "ids": targets,
                    "aliases": {k: aliases[k] for k in sorted(needed)},
                    "summary": summary,
                    "pairs": records,
                    "ft": ".".join(map(str, ft.version())),
                }
            )
            + "\n"
        )
    (HOME / f"proofs/pixels-{face}-{form}-{volume}.json").write_text(
        pack(
            {
                "padding": [padding(n) for n in SIZES],
                "ids": targets,
                "sizes": SIZES,
                "tables": tables,
            }
        )
        + "\n"
    )


def describe(records, labels):
    result = {}
    for k in labels:
        c = Counter()
        for r in records:
            a, b = r["diff"]["original"]
            x, y = r["diff"][k]
            c["all"] += 1
            c["identical"] += int(x == 0)
            c["underHalf"] += int(x < 128)
            c["peakBelow32"] += int(y < 32)
            c["lost"] += int(x < 128 <= a)
            c["gained"] += int(a < 128 <= x)
            c["lostPeak"] += int(y < 32 <= b)
            c["gainPeak"] += int(b < 32 <= y)
            c["gray"] += x
        result[k] = c
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("face", choices=FACES)
    args = p.parse_args()
    for form in ("ttf", "otf"):
        for volume in VOLUMES:
            read_images(args.face, form, volume)
