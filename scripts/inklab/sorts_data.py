"""Old movable type. Treat each printed block as a unit, retaining its jibo.

『そあん（soan）データセット』（カラーヌワット・タリン／CODH作成）
原資料『徒然草』国立国会図書館蔵。CC BY 4.0. Old 36,869-block snapshot,
not the corrected version 2. We transform pixels, filter and split locally.
"""

import argparse
from collections import Counter
from hashlib import sha1, sha256
import io
import json
from pathlib import Path
import re
import tarfile
from urllib.request import urlopen

from PIL import Image
import numpy as np
from sources import ROOT, hash_of

REV = "e1f77c415744b8b2a5c9e96bef60013192618bb5"
FILES = {
    "001.json": (
        "https://raw.githubusercontent.com/nakamura196/codh-mirror/"
        + REV
        + "/soan/dataset/001.json",
        "2f5a230ce8543ea58e82831fb33d649ebf27609375265f2d99ae8e8cbddb1158",
    ),
    "snap.tgz": (
        "https://codeload.github.com/nakamura196/codh-mirror/tar.gz/" + REV,
        "a548054f3808ac047e6fdbf6fc0dab1ca6d9fea445b8187f68951d05e3e804ce",
    ),
}
UNDER = "codh-mirror-" + REV + "/soan/"
LENS = (1, 2, 3)
FOLD = {"train": 0, "val": 1, "test": 2}


def acquire(root):
    base = root / "sources/omt"
    base.mkdir(parents=True, exist_ok=True)
    for name, (url, digest) in FILES.items():
        path = base / name
        if not path.is_file():
            tmp = path.with_suffix(".part")
            with urlopen(url, timeout=240) as f, tmp.open("wb") as out:
                while data := f.read(1 << 20):
                    out.write(data)
                    if out.tell() > 300_000_000:
                        raise ValueError("unexpected file size")
            if hash_of(tmp) != digest:
                raise ValueError(f"checksum mismatch {name}")
            tmp.replace(path)
        if hash_of(path) != digest:
            raise ValueError(f"checksum mismatch {name}")
    raw = json.loads((base / "001.json").read_text())
    assert len(raw["data"]) == 36869
    return raw["data"], base / "snap.tgz"


def partition(text):
    if len(text) == 1:
        return "train"
    if text in ("はかり", "人の"):
        return "test"
    k = int(sha1(("lot/v1/" + text).encode()).hexdigest(), 16) % 100
    return "test" if k < 15 else "val" if k < 25 else "train"


def blocks(rows, archive):
    urls = {r["url"]: i for i, r in enumerate(rows)}
    assert len(urls) == len(rows)
    seen = set()
    with tarfile.open(archive, "r|gz") as t:
        for m in t:
            if not m.name.startswith(UNDER):
                continue
            uri = m.name[len(UNDER) :]
            if uri not in urls:
                continue
            if not (
                m.isfile()
                and re.fullmatch(r"dataset/001/001_\d{3}_\d_\d\d_\d\d_\d{6}\.png", uri)
                and 0 < m.size < 1_000_000
                and uri not in seen
            ):
                raise ValueError(uri)
            seen.add(uri)
            i = urls[uri]
            with Image.open(io.BytesIO(t.extractfile(m).read()), formats=["PNG"]) as im:
                if im.width != 100 or im.height > 2000 or im.mode != "L":
                    raise ValueError(uri)
                yield i, im
    assert len(seen) == len(urls)


def build(root, variable=False):
    rows, archive = acquire(root)
    out = root / ("sorts-flex" if variable else "sorts-data")
    aspects = {}
    out.mkdir(parents=True, exist_ok=True)
    usable = {}
    found = Counter()
    reasons = Counter()
    hist = Counter()
    for i, im in blocks(rows, archive):
        r = rows[i]
        text, j = r["char"], r["jibo"]
        n = len(text)
        hist[n, round(im.height / im.width)] += 1
        if n not in LENS:
            reasons["length"] += 1
            continue
        if n != len(j) or any(c.isspace() for c in text + j):
            reasons["unaligned"] += 1
            continue
        body = round(im.height / 100)
        if abs(im.height / 100 - body) > 0.32 or body < 1 or abs(body - n) > int(variable):
            reasons["non_square_cells"] += 1
            continue
        aspects[i] = im.height
        # Rescale the entire block once. Never segment the ground truth into
        # isolated characters before diffusion training.
        x = 255 - np.asarray(im.resize((64, 64 * n), Image.Resampling.LANCZOS))
        if (x > 110).mean() < 0.006:
            reasons["empty"] += 1
            continue
        key = sha256(x.tobytes()).hexdigest()
        if key in found:
            reasons["duplicate"] += 1
            continue
        found[key] += 1
        usable[i] = (x, key)
    held = {
        rows[i]["char"]
        for i in usable
        if len(rows[i]["char"]) == 2 and partition(rows[i]["char"]) != "train"
    }
    records = []
    for i in sorted(usable):
        r = rows[i]
        text = r["char"]
        segment = partition(text)
        if segment == "train" and len(text) == 3 and (text[:2] in held or text[1:] in held):
            reasons["overlap"] += 1
            continue
        tokens = [a + b for a, b in zip(text, r["jibo"], strict=True)]
        records.append((i, segment, tokens))
    # Prune by training counts only. Require an actual independent single for
    # every token to make an equally informed comparison with direct setting.
    bank = {t for _, s, ts in records if s == "train" and len(ts) == 1 for t in ts}
    while True:
        count = Counter(
            t for i, s, ts in records if s == "train" and bank.issuperset(ts) for t in ts
        )
        good = {t for t in bank if count[t] >= 18}
        if good == bank:
            break
        bank = good
    classes = sorted(bank)
    items = [row for row in records if bank.issuperset(row[-1])]
    reasons["insufficient"] = len(records) - len(items)
    assert len(items) + sum(reasons.values()) == len(rows)
    vocab = {t: k + 1 for k, t in enumerate(classes)}
    strings = {s: set() for s in FOLD}
    counts = {}
    for n in LENS:
        chunk = [r for r in items if len(r[2]) == n]
        x = np.stack([usable[i][0] for i, _, _ in chunk])
        y = np.array([[vocab[t] for t in ts] for _, _, ts in chunk])
        ix = np.array([i for i, _, _ in chunk])
        split = np.array([FOLD[s] for _, s, _ in chunk])
        for i, s, _ in chunk:
            strings[s].add(rows[i]["char"])
        counts[n] = {s: int((split == v).sum()) for s, v in FOLD.items()}
        np.savez(out / f"{n}.npz", x=x, y=y, ix=ix, split=split, height=[aspects[i] for i in ix])
    for s in ("val", "test"):
        assert not any(
            c in strings[s] or c[:2] in strings[s] or c[1:] in strings[s] for c in strings["train"]
        )
    assert not strings["val"].intersection(strings["test"])
    manifest = [
        dict(**rows[i], id=i, height=aspects[i], sha256=usable[i][1], split=s) for i, s, ts in items
    ]
    (out / "index.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n")
    info = dict(
        rev=REV,
        inputs={k: v[1] for k, v in FILES.items()},
        classes=classes,
        count=len(rows),
        excluded=reasons,
        kept=len(items),
        counts=counts,
        types={s: len(v) for s, v in strings.items()},
        index_sha256=hash_of(out / "index.json"),
        grid={f"{k[0]}:{k[1]}": v for k, v in sorted(hist.items())},
    )
    (out / "config.json").write_text(json.dumps(info, indent=1, ensure_ascii=False) + "\n")
    print(
        "classes",
        len(classes),
        "readings",
        len(set(x[0] for x in classes)),
        "".join(t[0] for t in classes),
    )
    print(counts, info["types"], reasons)


def lookup(root, variable=False):
    return json.loads(
        (root / ("sorts-flex" if variable else "sorts-data") / "config.json").read_text()
    )


def data(root, n, split, variable=False):
    with np.load(root / ("sorts-flex" if variable else "sorts-data") / f"{n}.npz") as all:
        m = all["split"] == FOLD[split]
        return tuple(
            all[k][m] for k in (["x", "y", "ix", "height"] if variable else ["x", "y", "ix"])
        )


def tiles(root, split, variable=False):
    x, y = [], []
    for n in LENS if split == "train" else LENS[1:]:
        b, labels, *_ = data(root, n, split, variable)
        x.append(b.reshape(-1, 64, 64))
        y.append(labels.flatten())
    return np.concatenate(x), np.concatenate(y)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--variable", action="store_true")
    a = p.parse_args()
    build(a.root, a.variable)
