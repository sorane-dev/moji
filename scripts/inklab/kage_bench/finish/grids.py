"""Measure the exported files on independent FreeType grids.

The native guard does not use these grids, FreeType, or a reference face.
Resolve each region between pre/post using the original one-to-one matcher.
"""

import json
from argparse import ArgumentParser
from multiprocessing import Pool
from tempfile import TemporaryDirectory

import freetype as ft
from sources import hash_of

from ..hires import FORMATS, read_ref
from ..signals import ROOT, lines, single
from ..weight.challenge import GRIDS, scan
from ..weight.gates import compare_control, summarize
from .fonts import DEST, VARIANTS, ZIP, controls, font, params

DESIGNS = VARIANTS[:4]


def names():
    files = {}
    pairs = {}
    for name in DESIGNS:
        record = single(DEST / (name + "-files.json"))
        assert record["archive"] == hash_of(ZIP)
        for fmt in FORMATS:
            p = font(name, "GJ", fmt)
            raw = controls(name, "GJ", fmt)
            assert record["files"][p.name]["sha"] == hash_of(p)
            key = name + "/" + fmt
            ref = "base-" + params(name)["weight"] + "/" + fmt
            files[ref] = raw
            files[key] = p
            pairs[key] = ref
    return files, pairs


def evaluate(jobs, force):
    data = [(z["gj"], chr(z["cp"])) for z in lines(ROOT / "audit.jsonl")]
    assert len(data) == 2706
    files, pairs = names()
    digest = {k: hash_of(p) for k, p in files.items()}
    entry = {}
    with TemporaryDirectory() as tmp, Pool(jobs) as pool:
        ref = read_ref(tmp)
        for grid in GRIDS:
            cache = DEST / f"grid-{grid[0]}.json"
            if cache.is_file() and not force:
                obj = single(cache)
                assert (
                    obj["grid"] == list(grid)
                    and obj["sha"] == digest
                    and obj["freetype"] == list(ft.version())
                )
                found = obj["checks"]
            else:
                work = [(ref, grid, files, j, data[j::jobs]) for j in range(jobs)]
                results = pool.map(scan, work)
                found = {key: cases for shard in results for key, cases in shard}
                obj = {
                    "freetype": ft.version(),
                    "grid": grid,
                    "sha": digest,
                    "checks": {k: found[k] for k, _ in data},
                }
                cache.write_text(json.dumps(obj, separators=(",", ":")) + "\n")
            assert len(found) == len(data)
            for key, base in pairs.items():
                cells = {
                    gj: compare_control(doc.get(base, []), doc.get(key, []))
                    for gj, doc in found.items()
                }
                report = summarize(cells.values())
                print(grid, key, report, flush=True)
                entry.setdefault(key, {})[grid[0]] = {
                    "counts": report,
                    "added": sorted(gj for gj, s in cells.items() if s["new"]),
                    "sites": sorted(gj for gj, s in cells.items() if s["addedSite"]),
                    "cleared": sorted(gj for gj, s in cells.items() if s["clear"]),
                }
    doc = {
        "freetype": ft.version(),
        "hashes": digest,
        "archive": hash_of(ZIP),
        "grids": GRIDS,
        "count": len(data),
        "statistics": entry,
    }
    (DEST / "grids.json").write_text(json.dumps(doc, indent=1) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--jobs", type=int, default=3)
    p.add_argument("--force", action="store_true")
    args = p.parse_args()
    evaluate(args.jobs, args.force)
