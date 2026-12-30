"""Build both fixed-weight, two-face component studies from independent OFL inputs."""

from __future__ import annotations

import argparse
import csv
import json
import shutil
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import cv2
import freetype as ft
import uharfbuzz as hb

from compact_collection import combine
from noto_parts import HASHES, check, notices, original, sha

from . import supplements
from .audit import validate
from .donors import draw
from .geometry import normalize
from .gj_check import compare_face
from .repertoire import FACES, HINTS, Baseline, aliases, read_ivs, sequence
from .routes import select
from .static import VERSION, prepare, share_pup

HERE = Path(__file__).parent


def ledger(out, base, targets, changes, pups, gj_changes):
    """One row per reachable glyph. Distinguish fallback even in mixed families."""
    counts = {}
    choice = dict(changes)
    for cp in HINTS:
        choice[targets[0][cp,]] = ("hint", "Apple Japanese")
    for cp, ids in pups.items():
        choice[targets[0][cp,]] = ("kana", " + ".join(ids))
        if base.style == "Sans":
            gj_changes[targets[1][cp,]] = choice[targets[0][cp,]]
    with (out / f"{base.style}.tsv").open("w", encoding="utf8", newline="") as fp:
        w = csv.writer(fp, delimiter="\t", lineterminator="\n")
        w.writerow(["face", "gid", "keys", "method", "source"])
        for i, font in enumerate([base.mj, base.gj]):
            by_name = aliases(targets[i])
            stats = Counter()
            records = gj_changes if i else choice
            for gid, name in enumerate(font.getGlyphOrder()):
                if name not in by_name:
                    continue
                method, origin = records.get(name, ("base", base.family))
                stats[method] += 1
                keys = " | ".join(map(sequence, by_name[name]))
                w.writerow([FACES[i], gid, keys, method, origin])
            check(stats.total() == len(by_name), "Ledger incomplete")
            counts[FACES[i]] = dict(stats)
    return counts


def compile_style(folder, dist, ivd, extra, out, style):
    cv2.setNumThreads(1)
    print(style, "reading sources", flush=True)
    source = folder / f"Noto{style}CJK-Regular.ttc"
    noto = original(folder, style)
    shaper = hb.Font(hb.Face(source.read_bytes(), 0))
    base = Baseline(dist, style)
    targets = base.target(ivd, noto)
    approved = select(style, noto, targets[0], read_ivs(ivd))
    old_ids = base.mj.getReverseGlyphMap().copy()
    pairs = prepare(base, targets, noto, shaper)
    changed = draw(base, targets[0], noto, approved)
    marked = supplements.hentaigana(base, targets[0], changed, extra)
    share_pup(base, targets, pairs)
    gj_changes = supplements.administrative(base, targets[1], extra)
    if style == "Sans":
        gj_changes.update({targets[1][cp,]: desc for cp, desc in marked.items()})
    print(style, "using 286 kana and 9420 administrative glyphs", flush=True)
    checks, corrected = normalize(base, out)
    by_gid = {base.mj.getGlyphID(n): desc for n, desc in changed.items()}
    prior = {
        i: old_ids[n] for i, n in enumerate(base.mj.getGlyphOrder()) if n in old_ids
    }
    file = out / f"BunsenStudy{style}-Regular.otc"
    with TemporaryDirectory(dir=out) as scratch:
        members = [Path(scratch) / f"{face}.ttf" for face in FACES]
        for font, member in zip([base.mj, base.gj], members, strict=True):
            font.save(member)
        combine(members, file)
    counts = ledger(out / "DATA", base, targets, changed, pairs, gj_changes)
    for name, payload in base.notices.items():
        p = out / "UPSTREAM" / base.family / name
        p.parent.mkdir(exist_ok=True, parents=True)
        p.write_bytes(payload)
    print(style, "checking saved collection", counts, flush=True)
    result = validate(file, base, targets, noto, source, by_gid, prior, corrected)
    result["coverage"] = counts
    result["special"] = supplements.audit(file, extra, style)
    result["gj_reference"] = compare_face(
        extra, file, style, out / "DATA" / f"{style}-GJ.tsv"
    )
    result["geometry"] = checks
    result["sources"] = {p.name: sha(p) for p in (base.path, source, ivd)}
    result["source_version"] = noto["name"].getDebugName(5)
    print(style, "passed", result["sha256"], flush=True)
    return result


def archive(out):
    paths = sorted(p for p in out.rglob("*") if p.is_file())
    sums = out / "SHA256SUMS.txt"
    sums.write_text(
        "".join(f"{sha(p)}  {p.relative_to(out).as_posix()}\n" for p in paths),
        encoding="utf8",
    )
    path = out.parent / (out.name + ".zip")
    with ZipFile(path, "x") as z:
        for src in [*paths, sums]:
            zi = ZipInfo(
                src.relative_to(out.parent).as_posix(), (2026, 12, 29, 15, 0, 0)
            )
            zi.external_attr = 0o100644 << 16
            z.writestr(zi, src.read_bytes(), ZIP_DEFLATED, compresslevel=9)
    print(path, sha(path), flush=True)


def run(folder, dist, ivd, extra, parent, jobs):
    supplements.verify_inputs(extra)
    out = parent / ("BunsenStudy-v" + VERSION)
    out.mkdir(parents=True, exist_ok=False)
    (out / "DATA").mkdir()
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        runs = {
            style: pool.submit(compile_style, folder, dist, ivd, extra, out, style)
            for style in HASHES
        }
        reports = {style: r.result() for style, r in runs.items()}
    from .cursive_specimen import proof
    from .specimen import typeset

    for file in ("aliases.tsv", "Sans.tsv", "Serif.tsv", "gj-cursive.json"):
        shutil.copyfile(HERE / file, out / "DATA" / ("source-" + file))
    notices(folder, out)
    supplements.notices(extra, out)
    shutil.copyfile(HERE / "README.txt", out / "README.txt")
    report = {
        "version": VERSION,
        "FreeType": ft.version(),
        "HarfBuzz": hb.version_string(),
        "styles": reports,
        "supplements": supplements.DIGESTS,
        "gj_cursive_sha256": supplements.CURSIVE_SHA,
    }
    (out / "QA.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf8"
    )
    typeset(folder, out, reports)
    proof(folder, extra, out)
    archive(out)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "noto",
        type=Path,
        help="directory containing the two Noto CJK Regular TTC files",
    )
    p.add_argument(
        "kage", type=Path, help="directory containing both Bunsen KAGE v0.14.0 ZIPs"
    )
    p.add_argument("ivd", type=Path, help="IVD_Sequences.txt, 2026-08-03")
    p.add_argument("output", type=Path)
    p.add_argument(
        "--supplements",
        type=Path,
        required=True,
        help="Noto Serif Hentaigana, acgjm and the independent Gothic GJ source with notices",
    )
    p.add_argument("--jobs", type=int, choices=(1, 2), default=1)
    a = p.parse_args()
    run(a.noto, a.kage, a.ivd, a.supplements, a.output, a.jobs)
