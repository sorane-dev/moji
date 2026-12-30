"""An optional derivative of Study Sans 0.004. No reference MJ face is opened."""

from __future__ import annotations

import csv
import json
import multiprocessing
import shutil
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from io import TextIOWrapper
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import cv2
import freetype as ft
import numpy as np
from fontTools.ttLib import TTFont

from bunsen_gothic.gothic_geometry import library
from bunsen_gothic.gothic_quality import render, soft_iou
from bunsen_gothic.proof_metrics import verify_geometry
from compact_collection import combine
from noto_parts import check, original, sha

from ..geometry import tiny_face
from ..plates import STUDY, tsv
from ..repertoire import KAGE, decode
from ..static import EM, ORIGIN, replace
from . import VERSION, parts
from .curves import recut
from .measure import native, pen_width, profiles

FILENAME = "BunsenStudySans-Regular.otc"
SIZES = (256, 128, 64, 48, 32, 24, 16)


def ideograph(key):
    cp = decode(key.split()[0])
    return (
        0x3400 <= cp <= 0x4DBF
        or 0x4E00 <= cp <= 0x9FFF
        or 0xF900 <= cp <= 0xFAFF
        or 0x20000 <= cp <= 0x323AF
    )


def targets(folder, dist):
    """Some 0.004 'base' entries already have Noto drawings. Protect them too."""
    archive = dist / "BunsenKAGEGothic-v0.14.0.zip"
    check(sha(archive) == KAGE["Sans"][1], "Unexpected KAGE archive")
    with ZipFile(archive) as z, z.open(archive.stem + "/sources.tsv") as src:
        sources = {
            int(r["gid"]): set(r["sequences"].split(" | "))
            for r in csv.DictReader(TextIOWrapper(src, encoding="utf8"), delimiter="\t")
            if r["face"] == "MJ" and r["source"] == "BunsenGothic-0.9.0-MJ"
        }
    admin = {
        r["key"]: r["id"]
        for r in tsv(folder / "DATA/Sans-GJ.tsv")
        if r["sample"] == "other"
    }
    targets = {"MJ": [], "GJ": []}
    for r in tsv(folder / "DATA/Sans.tsv"):
        g, keys = int(r["gid"]), r["keys"]
        if r["face"] == "MJ" and r["method"] == "base" and g in sources:
            if any(ideograph(k) for k in sources[g].intersection(keys.split(" | "))):
                targets["MJ"].append((g, ""))
        elif r["face"] == "GJ" and r["method"] == "gj-proof" and keys in admin:
            targets["GJ"].append((g, admin[keys]))
    check(
        set(parts.recipes()) <= {name for _, name in targets["GJ"]},
        "Lost an approved GJ",
    )
    return targets


def components(a):
    return (
        cv2.connectedComponents((a >= 128).astype(np.uint8), connectivity=8)[0] - 1,
        cv2.connectedComponents((a < 128).astype(np.uint8), connectivity=4)[0] - 2,
    )


def screen(before, gid, after, num):
    """Preserve black components and enclosed whites at three inspection
    sizes. Also reject losses in small text. This is one sampling phase."""
    for size in SIZES:

        def draw(font, index, size=size):
            return render(
                font, index, size, pad=size // 16, baseline=round(0.88 * size)
            )

        a, b = draw(before, gid), draw(after, num)
        old, new = components(a), components(b)
        if old != new and (size >= 64 or new[0] < old[0] or new[1] < old[1]):
            return size, 0.0
        if size == 256:
            score = soft_iou(a, b)
    return 0, score


def candidate(g, ends, label, source):
    extra = ""
    if label in parts.recipes():
        g, ring, extra = parts.rebuild(g, label, source)
        if label in parts.RIGHT:
            return g, [], extra + " " + parts.RIGHT[label]
        ends = [e for e in ends if e.ring != ring]
    if label == "GJ000089":
        g = parts.top_bar(g)
        extra = "横画"
    return (*recut(g, ends), extra)


@lru_cache(maxsize=2)
def reader(path, index):
    return (TTFont(path, fontNumber=index, lazy=True), ft.Face(str(path), index=index))


def chunk(job):
    path, index, ids, donors = job
    font, face = reader(path, index)
    pending = []
    counts = Counter()
    for gid, label in ids:
        n = font.getGlyphName(gid)
        g = font["glyf"][n]
        if g.numberOfContours <= 0:
            continue
        ends = [e for e in profiles(g, pen_width(face, gid)) if e.tapered()]
        if not ends and label not in parts.recipes() and label != "GJ000089":
            continue
        check(
            font["hmtx"][n] == (EM, g.xMin)
            and font["vmtx"][n] == (EM, ORIGIN - g.yMax),
            f"Unexpected bearings for {n}",
        )
        counts["proposals"] += 1
        result, tips, other = candidate(g, ends, label, donors)
        if tips or other:
            verify_geometry(result)
            pending.append((gid, label, result, tips, other))
        else:
            counts["geometry"] += 1
    if not pending:
        return [], counts
    face2 = tiny_face([p[2] for p in pending])
    accepted = []
    for j, (gid, label, g, tips, extra) in enumerate(pending, 1):
        size, iou = screen(face, gid, face2, j)
        if size:
            counts[f"hold_{size}"] += 1
            continue
        check(
            iou >= (0.60 if label in parts.RIGHT else 0.80 if extra else 0.93),
            f"Drift in {label} / {gid}",
        )
        accepted.append((gid, g, label, tips, extra, round(iou, 6)))
        counts["changed"] += 1
        counts["terminals"] += len(tips)
        counts["components"] += int(bool(extra) and extra != "横画")
    return accepted, counts


def protected(font):
    # Editing a simple base would also silently change every composite
    # referencing it, including otherwise untouched IVS alternates.
    table = font["glyf"]
    return {
        font.getGlyphID(name)
        for glyph in table.glyphs.values()
        if glyph.isComposite()
        for name in glyph.getComponentNames(table)
    }


def version(f):
    f["head"].fontRevision = float(VERSION)
    for r in f["name"].names:
        if r.nameID in (3, 5):
            s = r.toUnicode()
            check("0.004" in s, "Unexpected source version")
            r.string = s.replace("0.004", VERSION).encode(r.getEncoding())


def compile_sans(folder, dist, noto, out, jobs):
    path = folder / FILENAME
    check(sha(path) == STUDY["Sans"], "Unexpected Study Sans")
    check(jobs >= 1, "Positive number of jobs required")
    out.mkdir(exist_ok=False, parents=True)
    data = out / "DATA"
    data.mkdir()
    cv2.setNumThreads(1)
    eligible = targets(folder, dist)
    with original(noto, "Sans") as donor:
        source = parts.donors(donor)
    native()
    library()
    counts = {}
    with (
        (data / "sweeps.tsv").open("w", encoding="utf8", newline="") as fp,
        TemporaryDirectory(dir=out) as tmp,
        ProcessPoolExecutor(
            max_workers=jobs, mp_context=multiprocessing.get_context("fork")
        ) as pool,
    ):
        writer = csv.writer(fp, delimiter="\t", lineterminator="\n")
        writer.writerow(("face", "gid", "gj", "tips", "parts", "iou_256"))
        files = []
        for index, face in enumerate(("MJ", "GJ")):
            with TTFont(path, fontNumber=index, lazy=True) as original_font:
                shared = protected(original_font)
            ids = [(gid, label) for gid, label in eligible[face] if gid not in shared]
            print("Checking", face, len(ids), "candidates", flush=True)
            stats = Counter()
            work = [
                (path, index, ids[j : j + 256], source if index else None)
                for j in range(0, len(ids), 256)
            ]
            with TTFont(path, fontNumber=index, recalcTimestamp=False) as f:
                for group, stat in pool.map(chunk, work):
                    stats.update(stat)
                    for gid, g, label, tips, extra, iou in group:
                        replace(f, f.getGlyphName(gid), g)
                        writer.writerow(
                            (
                                face,
                                gid,
                                label,
                                " ".join(f"{x},{y}" for x, y in tips),
                                extra,
                                f"{iou:.6f}",
                            )
                        )
                version(f)
                files.append(Path(tmp) / (face + ".ttf"))
                f.save(files[-1])
            counts[face] = dict(stats)
            print(face, stats, flush=True)
        combine(files, out / FILENAME)
    for name in ("OFL.txt", "NOTICE.txt"):
        shutil.copyfile(folder / name, out / name)
    shutil.copytree(folder / "UPSTREAM", out / "UPSTREAM")
    shutil.copyfile(folder / "DATA/Sans.tsv", data / "base-0.004.tsv")
    shutil.copyfile(Path(__file__).with_name("ninben.tsv"), data / "ninben.tsv")
    with (out / "NOTICE.txt").open("a", encoding="utf8") as fp:
        fp.write(
            "\nStudy Sans 0.005. Local edits to left sweeps and terminals.\n"
            "Recomposed selected GJ radicals and strokes with Noto Sans CJK JP Regular.\n"
        )
    report = {
        "version": VERSION,
        "sha256": sha(out / FILENAME),
        "base": STUDY["Sans"],
        "counts": counts,
        "sizes": SIZES,
        "sources": {
            name: sha(folder / "DATA" / name) for name in ("Sans.tsv", "Sans-GJ.tsv")
        },
    }
    (out / "QA.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf8"
    )
    return report
