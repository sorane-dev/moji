"""Compare KAGE paths for an MJ number and its registered IVS.

Make no per-glyph choices. The two paths can be independently maintained,
even when the IVD registry relates them to the same collection member.
No IPAmj input, release patches or Unicode PDF glyphs are involved.
"""

import argparse
import csv
from collections import Counter
from pathlib import Path

import freetype as ft
import numpy as np
from fontTools.ttLib import TTFont
from pan_direct import HISTORY_SHA, PARAMS, PROFILE
from pan_expansion import SIZE, TOOL, render
from pan_full import verified_base
from pan_open_check import soft
from pan_package import guard
from pan_plan import digest, reach, read, store
from pan_registry import DUMP_SHA, IVD_SHA, follow, links, registrations
from pan_snapshot import FRESH
from pan_trace import mask


def both_paths(lines, lookup):
    stats, names, labels = registrations(lines, lookup)
    guard(stats["mapped"]["Moji_Joho"] == stats["total"]["Moji_Joho"], "unmapped registrations")
    paths = []
    for key, entries in sorted(labels.items()):
        for group, name in sorted(entries):
            if group != "Moji_Joho":
                continue
            gid = lookup[key]
            guard(
                names[gid] == name
                and len(name) == 8
                and name.startswith("MJ")
                and name[2:].isascii()
                and name[2:].isdigit(),
                "incorrect registration",
            )
            paths.append((gid, "jmj-" + name[2:], "-".join(f"u{v:04x}" for v in key)))
    guard(len(paths) == len({q[2] for q in paths}) == stats["mapped"]["Moji_Joho"], "ambiguous IVS")
    return paths


def classify(table, mj, ivs):
    a, ca = follow(table, mj)
    b, cb = follow(table, ivs)
    guard(ca and cb, "missing referenced glyph")
    status = "same_root" if a[-1] == b[-1] else "same_body" if ca == cb else "different"
    return a, b, status


def snapshot(evidence, paths, actual, prior, date, dump, expected, regular):
    pins = {p.name: digest(p) for p in (dump, dump.parent / "dump_all_versions.txt", PARAMS, PROFILE)}
    guard(all(pins[k] == v for k, v in expected.items()), "different snapshot")
    keys = sorted({k for _, a, b in paths for k in (a, b)})
    config = dict(keys=keys, pins=pins, ivd=IVD_SHA, regular=digest(regular), tool=digest(TOOL), size=SIZE)
    folder = evidence / "ivd-paths" / date
    folder.mkdir(exist_ok=True, parents=True)
    manifest = folder / "inputs.json"
    if manifest.exists():
        guard(read(manifest) == config, "different IVS check, use a fresh directory")
    store(manifest, config)
    table = links(dump, set(keys))
    raw, failures = render(folder, config, dump, False)
    guard(not failures, "incomplete IVS render")
    index = {s: i for i, s in enumerate(keys)}
    output = []
    for gid, mj, ivs in paths:
        ma, va, status = classify(table, mj, ivs)
        m = raw[index[mj]]
        v = raw[index[ivs]]
        pair = soft((m, 0, 0), (v, 0, 0))
        exact = np.array_equal(m, v)
        # The decimal approximation of a score is not evidence of equality.
        same_binary = np.array_equal(m >= 128, v >= 128)
        a = mask(actual, gid, SIZE)
        b = mask(prior, gid, SIZE)
        row = dict(
            gid=gid,
            mj=mj,
            ivs=ivs,
            mj_chain=" > ".join(ma),
            ivs_chain=" > ".join(va),
            status=status,
            identical=int(exact),
            same_binary=int(same_binary),
            overlap=pair,
            mj_vs_proof=soft((m, 0, 0), a),
            ivs_vs_proof=soft((v, 0, 0), a),
            mj_vs_release=soft((m, 0, 0), b),
            ivs_vs_release=soft((v, 0, 0), b),
        )
        output.append(row)
    stats = dict(
        pairs=len(paths),
        routes=dict(Counter(r["status"] for r in output)),
        identical=sum(row["identical"] for row in output),
        same_binary=sum(row["same_binary"] for row in output),
        below_90=sum(row["overlap"] < 0.90 for row in output),
        below_50=sum(row["overlap"] < 0.50 for row in output),
        mj_closer_1pp=sum(row["mj_vs_proof"] - row["ivs_vs_proof"] > 0.01 for row in output),
        ivs_closer_1pp=sum(row["ivs_vs_proof"] - row["mj_vs_proof"] > 0.01 for row in output),
    )
    store(
        folder / "report.json",
        dict(inputs=digest(manifest), render=digest(folder / "direct.json"), stats=stats),
    )
    print(date, stats, flush=True)
    return output, stats


def check(root):
    evidence = root / "pan/evidence"
    ivd = evidence / "IVD_Sequences.txt"
    guard(digest(ivd) == IVD_SHA, "different registration data")
    regular, info, files, _, _ = verified_base(root / "kage")
    with TTFont(regular, lazy=True) as font:
        paths = both_paths(ivd.read_text().splitlines(), reach(font))
    guard(len(paths) == 11392 and len({i for i, _, _ in paths}) == 11390, "unexpected identities")
    actual = ft.Face(str(regular))
    prior = ft.Face(str(files["release"]), index=0)
    dest = root / "review"
    dest.mkdir(exist_ok=True)
    stats = {}
    pairs = []
    for date, folder, pins in [
        (
            "20261214",
            root / "originals/glyphwiki",
            {"dump_newest_only.txt": DUMP_SHA, "dump_all_versions.txt": HISTORY_SHA},
        ),
        ("20261222", evidence / "20261222", FRESH),
    ]:
        check_files = {k: pins[k] for k in ("dump_newest_only.txt", "dump_all_versions.txt")}
        rows, stats[date] = snapshot(
            evidence, paths, actual, prior, date, folder / "dump_newest_only.txt", check_files, regular
        )
        pairs.extend(dict(snapshot=date, **row) for row in rows)
    table = dest / "IVD-routes.tsv"
    with table.open("w", encoding="utf8", newline="") as f:
        out = csv.DictWriter(f, fieldnames=list(pairs[0]), delimiter="\t", lineterminator="\n")
        out.writeheader()
        out.writerows(pairs)
    store(
        dest / "IVD-routes.json",
        dict(sha256=digest(table), aggregation="per IVS", proof=info["sha"], stats=stats),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    check(parser.parse_args().root)
