"""Provenance join for Zeng, Chau & Atkins (2026), doi:10.5281/zenodo.18765466.

CC BY-SA 4.0. Use the new annotations, retaining the pixels, splits and
filters of our already prepared CODH pages. Never match by shape or by
nearest position. The ordinary reading, the variant code and the source
hanzi in MJ are distinct and are all kept.
"""

from argparse import ArgumentParser
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import struct
from unicodedata import normalize
from urllib.request import Request, urlopen
from zipfile import ZipFile

import numpy as np

from archive import records, gather, PAGE, U, X, Y, W, H
from outline_data import mj_rows
from sources import ROOT, hash_of

DOI = "10.5281/zenodo.18765466"
ACK = (
    "Michael R. Zeng, Herman Chau, and Paul S. Atkins (2026). Jibo-labeled classical hiragana image dataset. "
    "https://doi.org/" + DOI + "　『日本古典籍くずし字データセット』（国文研ほか所蔵／CODH加工）"
    "https://doi.org/10.20676/00000340　CC BY-SA 4.0 https://creativecommons.org/licenses/by-sa/4.0/"
)
BASE = "https://zenodo.org/records/18765466/files/"
ARCHIVE = "Jibo-labeled%20Hentaigana%20Image%20Dataset.zip"
TOTAL = 1402606881
INDEX = 1309604300
INDEX_SHA = "e26b1285df0f68fa3bb2ca913ce673c1ca440b482180866d7d5620cd65083527"
MD5 = "fa49df49868436c6bbb2bf3996e62d8c"
README = "adb4814845c40a6eb2c6da6ffc65829e010a2dca6b76a3cc00050e661a58c8e5"
SPLITS = ("train", "val", "test")
KEY = re.compile(r"^U\+([0-9a-f]{4,6})_(.+)_X(\d+)_Y(\d+)\.jpg$", re.I)
LABEL = re.compile(r"^U\+([0-9a-f]{4,6})(.*)$", re.I)
HEAD = struct.Struct("<4s6H3L5H2L")


def source(root):
    return root / "sources/jibo"


def read(f):
    return json.loads(f.read_text())


def checksum(file):
    with file.open("rb") as f:
        if file.stat().st_size != TOTAL or hashlib.file_digest(f, "md5").hexdigest() != MD5:
            raise ValueError("the Jibo archive does not match the published checksum")


def fetch(root):
    directory = source(root)
    directory.mkdir(exist_ok=True, parents=True)
    for name, path in [("README.md", "README.md"), ("classical.zip", ARCHIVE)]:
        file = directory / name
        if not file.exists():
            temp = file.with_suffix(file.suffix + ".part")
            start = temp.stat().st_size if temp.exists() else 0
            req = Request(
                BASE + path + "?download=1",
                headers={"Range": "bytes=" + str(start) + "-"} if start else {},
            )
            with urlopen(req, timeout=240) as response:
                if start and response.status == 206:
                    assert response.headers["content-range"].startswith("bytes " + str(start) + "-")
                    mode = "ab"
                elif response.status == 200:
                    mode = "wb"
                else:
                    raise ValueError("unexpected response for archive")
                with temp.open(mode) as f:
                    while block := response.read(1024 * 1024):
                        f.write(block)
            if name == "README.md":
                assert hash_of(temp) == README
            else:
                checksum(temp)
            temp.replace(file)
        if name == "README.md":
            assert hash_of(file) == README
        else:
            checksum(file)


def central(root, provisional=False):
    directory = source(root)
    if provisional:
        info = (directory / "central.zip").read_bytes()
    else:
        file = directory / "classical.zip"
        checksum(file)
        with file.open("rb") as f:
            f.seek(INDEX)
            info = f.read()
    if len(info) != TOTAL - INDEX:
        raise ValueError("missing central directory")
    if hashlib.sha256(info).hexdigest() != INDEX_SHA:
        raise ValueError("unexpected index digest")
    if info[-98:-94] != b"PK\x06\x06":
        raise ValueError("not the expected ZIP64 archive")
    return info


def entries(info):
    # Stream just the central directory instead of allocating 670k ZipInfo
    # objects to retrieve the labels. No file path from the archive is ever
    # passed to the filesystem. Skip folders and other auxiliary files.
    pos = 0
    count = 0
    while pos < len(info) - 98:
        head = HEAD.unpack_from(info, pos)
        assert head[0] == b"PK\x01\x02"
        length, extra, comment = head[10:13]
        pos += HEAD.size
        chunk = info[pos : pos + length]
        pos += length + extra + comment
        count += 1
        if not chunk.lower().endswith(b".jpg"):
            continue
        try:
            name = chunk.decode("utf8")
        except UnicodeDecodeError:
            name = chunk.decode("cp437")
        yield count - 1, normalize("NFC", name)
    assert pos == len(info) - 98 and count == 670594


def plain(sound):
    return normalize("NFD", sound)[0]


def parse(name):
    tokens = name.rsplit("/", 3)
    if len(tokens) != 4 or not tokens[1].startswith("U+"):
        return
    root, sound, form, file = tokens
    hit = KEY.fullmatch(file)
    if not hit or not LABEL.fullmatch(sound):
        return
    first, page, x, y = hit.groups()
    uid = int(first, 16)
    top = int(sound[2:], 16)
    entry = LABEL.fullmatch(form)
    if entry:
        code = int(entry[1], 16)
    elif form.casefold() == "other":
        code = 0
    else:
        code = -1
    return page, int(x), int(y), uid, top, code, form


def split_positions(root):
    db, sh, all_rows, _, split = records(root)
    # Positions are unique only within one page; collisions disqualify all
    # records at the same coordinate even if the classes differ.
    keys = (
        all_rows[:, PAGE].astype(np.int64) * 2**40
        + all_rows[:, X].astype(np.int64) * 2**20
        + all_rows[:, Y]
    )
    assert (all_rows[:, [X, Y]] >= 0).all() and (all_rows[:, [X, Y]] < 2**20).all()
    unique, counts = np.unique(keys, return_counts=True)
    dup = unique[counts > 1]
    return db, sh, all_rows, split, keys, dup


def tally(root, provisional=False):
    d = root / "jibo"
    d.mkdir(exist_ok=True, parents=True)
    data = central(root, provisional)
    assert hash_of(source(root) / "README.md") == README
    db, _, rows, split, keys, dups = split_positions(root)
    mj = mj_rows(root)
    page = {p["id"]: j for j, p in enumerate(db["pages"])}
    assert len(page) == len(db["pages"])
    index = {int(k): i for i, k in enumerate(keys)}
    for k in dups:
        index.pop(int(k))
    bad = defaultdict(list)
    tab = Counter()
    codes = defaultdict(set)
    readings = defaultdict(set)
    n = len(rows)
    sound = np.zeros(n, dtype=np.int32)
    variant = np.zeros(n, dtype=np.int32)
    origin = np.full(n, -1, dtype=np.int32)
    seen = np.zeros(n, dtype=np.int16)
    valid = np.zeros(n, dtype=bool)
    table = Counter()

    def reject(k, name):
        tab[k] += 1
        if len(bad[k]) < 4:
            bad[k].append(name)

    for i, name in entries(data):
        tab["images"] += 1
        found = parse(name)
        if found is None:
            reject("unparsed", name)
            continue
        p, x, y, file, u, v, group = found
        table[chr(u), group] += 1
        if v > 0:
            codes[u, v].add(group)
            readings[v].add(chr(u))
        if p not in page:
            reject("page_absent", name)
            continue
        key = (page[p] << 40) + (x << 20) + y
        hit = index.get(key)
        if hit is None:
            reject("not_in_crops_or_duplicate", name)
            continue
        seen[hit] += 1
        if v <= 0:
            reject("unassigned" if v == 0 else "unknown_folder", name)
            continue
        if plain(chr(file)) != chr(u):
            reject("folder_disagrees", name)
            continue
        if plain(chr(rows[hit, U])) != chr(u):
            reject("transcription_disagrees", name + " vs " + chr(rows[hit, U]))
            continue
        if v != u:
            if v not in mj:
                reject("not_in_mj", name)
                continue
            if chr(u) not in mj[v]["readings"]:
                reject("reading_not_in_mj", name)
                continue
        origin[hit] = i
        valid[hit] = True
        sound[hit] = u
        variant[hit] = v
    tab["duplicate_binding"] = int((valid & (seen != 1)).sum())
    valid &= seen == 1
    tab["confirmed"] = int(valid.sum())
    variants = []
    for (u, v), names in sorted(codes.items()):
        rec = dict(sound=chr(u), code=f"U+{v:04X}", char=chr(v), folders=sorted(names))
        if v in mj:
            rec.update(base=mj[v]["base"], mj=mj[v]["mj"], readings=mj[v]["readings"])
            rec["names_agree"] = all(
                not LABEL.fullmatch(s)[2].strip() or LABEL.fullmatch(s)[2].strip() == mj[v]["base"]
                for s in names
            )
        rec["images"] = sum(table[chr(u), g] for g in names)
        variants.append(rec)
    print(dict(tab), flush=True)
    print(
        "labels",
        len(codes),
        "different codes",
        len(readings),
        "multi-sound",
        {hex(k): sorted(v) for k, v in readings.items() if len(v) > 1},
        flush=True,
    )
    scopes = {}
    hist = Counter()
    for k in SPLITS:
        idx = split[k]
        idx = idx[valid[idx]]
        a, b = rows[idx, U], sound[idx]
        scope = dict(
            n=len(idx),
            exact=int((a == b).sum()),
            distinct=len(set(variant[idx])),
            books=sorted(db[k]),
            pages=len(set(rows[idx, PAGE])),
        )
        counts = Counter(zip(b.tolist(), variant[idx].tolist()))
        hist.update(counts)
        for item in variants:
            item[k] = counts[ord(item["sound"]), ord(item["char"])]
        scopes[k] = scope
        print(k, scope["n"], scope["exact"], scope["distinct"], scope["pages"], flush=True)
    np.savez_compressed(
        d / "links.npz",
        valid=valid,
        sound=sound,
        variant=variant,
        origin=origin,
        marked=(rows[:, U] != sound) & valid,
    )
    catalog = dict(
        doi=DOI,
        credit=ACK,
        index=hashlib.sha256(data).hexdigest(),
        size=TOTAL,
        versions=dict(pages=db["revision"], mj=hash_of(root / "sources/MJIH00201-xlsx.zip")),
        maps=hash_of(d / "links.npz"),
        provisional=provisional,
        joins=dict(tab),
        excluded_examples=dict(bad),
        splits=scopes,
        variants=variants,
        sources=[dict(sound=s, folder=g, count=n) for (s, g), n in sorted(table.items())],
    )
    (d / "catalog.json").write_text(json.dumps(catalog, ensure_ascii=False, indent=1) + "\n")


def links(root):
    d = root / "jibo"
    meta = read(d / "catalog.json")
    path = d / "links.npz"
    assert hash_of(path) == meta["maps"]
    with np.load(path) as z:
        return meta, dict(z)


def verify(root, samples=768):
    # Two independently prepared versions of the pages. Audit the map
    # using images only after the exact key match has been committed.
    import cv2
    from crops import crop

    db, shards, rows, _, _ = records(root)
    catalog, z = links(root)
    assert not catalog["provisional"]
    rng = np.random.default_rng(172564)
    eligible = np.flatnonzero(z["valid"])
    pick = rng.choice(eligible, size=min(samples, len(eligible)), replace=False)
    pos = pick[np.argsort(z["origin"][pick])]
    x = gather(root, False, shards, pos)
    ids = np.flatnonzero(z["valid"])
    values = []
    examples = []
    dimensions = 0
    count = 0
    unseen = Counter()
    with ZipFile(source(root) / "classical.zip") as repo:
        index = repo.infolist()
        for i, t in enumerate(pos):
            r = rows[t]
            ref = index[z["origin"][t]]
            org = parse(normalize("NFC", ref.filename))
            assert (
                org and org[0] == db["pages"][r[PAGE]]["id"] and org[1] == r[X] and org[2] == r[Y]
            )
            assert org[4] == z["sound"][t] and org[5] == z["variant"][t]
            if not 0 < ref.file_size < 4000000:
                raise ValueError("unexpected JPEG size")
            raw = repo.read(ref)
            pic = cv2.imdecode(
                np.frombuffer(raw, np.uint8), cv2.IMREAD_GRAYSCALE | cv2.IMREAD_IGNORE_ORIENTATION
            )
            if pic is None:
                unseen["decode"] += 1
                continue
            h, w = pic.shape
            dimensions += int(h == r[H] and w == r[W])
            rendered = crop(pic, (0, 0, w, h), 0, 0)
            if rendered is None:
                unseen["normalization"] += 1
                continue
            a, b = x[i] >= 128, rendered[0] >= 128
            iou = float(np.logical_and(a, b).sum() / max(1, np.logical_or(a, b).sum()))
            count += 1
            values.append(iou)
            if iou < 0.7 and len(examples) < 10:
                examples.append(
                    dict(
                        page=org[0],
                        position=list(org[1:3]),
                        shape=[w, h],
                        measured=r[[W, H]].tolist(),
                        iou=iou,
                    )
                )
    report = dict(
        selector=172564,
        total=len(ids),
        n=len(pos),
        compared=count,
        excluded=dict(unseen),
        extent_matches=dimensions,
        same_ink_90=sum(t >= 0.9 for t in values),
        median_iou=float(np.median(values)),
        q05=float(np.quantile(values, 0.05)),
        mean_iou=float(np.mean(values)),
        exceptions=examples,
        archive=hash_of(source(root) / "classical.zip"),
    )
    (root / "jibo/control.json").write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n")
    print(report, flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--fetch", action="store_true")
    p.add_argument(
        "--provisional",
        action="store_true",
        help="inspect only the public index pending a full archive check",
    )
    p.add_argument("--images", action="store_true")
    a = p.parse_args()
    if a.fetch:
        fetch(a.root)
    if a.images and a.provisional:
        p.error("--images needs the complete archive")
    tally(a.root, a.provisional)
    if a.images:
        verify(a.root)
