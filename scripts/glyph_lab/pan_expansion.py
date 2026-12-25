"""Check MJ shapes against independent, direct GlyphWiki rendering.

Only consumes IVD_Sequences.txt, the KAGE proof and published KAGE data
in the default mode. The optional extended audit also uses identifier strings
from the lab roster, never an image. No audit data is read by the font build.
"""

import argparse
import json
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

import freetype as ft
import numpy as np
from fontTools.ttLib import TTFont
from pan_direct import GID, HISTORY_SHA, PARAMS, PATCHES, PROFILE
from pan_full import verified_base
from pan_open_check import soft
from pan_plan import digest, reach, read, store
from pan_registry import DUMP_SHA, IVD_SHA, registrations
from pan_trace import mask

TOOL = Path("target/release/examples/glyph_mj_reference")
SIZE = 256
ROSTER = "621e216c5b311836f3ef7931191a19bcd9c4633ceca959c4d71dc733e1f5b18d"


def inputs(root, extended):
    evidence = root / "pan/evidence"
    directory = evidence / ("named-mj" if extended else "ivd-mj")
    directory.mkdir(exist_ok=True)
    regular, info, files, plan, _ = verified_base(root / "kage")
    dump = root / "originals/glyphwiki/dump_newest_only.txt"
    ivd = evidence / "IVD_Sequences.txt"
    proof = read(evidence / "unpatched/capture.json")
    pins = {
        p.name: digest(p) for p in [dump, dump.parent / "dump_all_versions.txt", PARAMS, PROFILE, PATCHES]
    }
    if (
        any(proof[k] != v for k, v in pins.items())
        or pins[dump.name] != DUMP_SHA
        or pins["dump_all_versions.txt"] != HISTORY_SHA
        or digest(ivd) != IVD_SHA
    ):
        raise ValueError("inconsistent references")
    with TTFont(regular, lazy=True) as f:
        lookup = reach(f)
    stats, mj, _ = registrations(ivd.read_text().splitlines(), lookup)
    if stats["mapped"]["Moji_Joho"] != 11392 or len(mj) != 11390:
        raise ValueError("IVD coverage changed")
    direct = {i: "jmj-" + v[2:] for i, v in mj.items()}
    if extended:
        roster = root / "pan/plan-MJ.json"
        if digest(roster) != ROSTER:
            raise ValueError("unexpected names")
        keys = {r["gid"]: "jmj-" + r["id"][2:] for r in read(roster)["rows"] if r["id"].startswith("mj")}
        if (
            len(set(keys.values())) != 59129
            or len(keys) != 59129
            or any(keys[i] != v for i, v in direct.items())
        ):
            raise ValueError("unverified MJ labels")
        pins["roster"] = ROSTER
    else:
        keys = direct
    manifest = root / "source/release-manifest.json"
    release_id = "1bd75b89422ba48b108711a4cd3a04d948a5f33fa8660cf9a5333f930b2731c1"
    build = read(manifest)["build_config"]
    if (
        digest(manifest) != release_id
        or build["mincho_finish"] != {"mode": "book", "feet": True, "crossbar": True}
        or build["mincho_preset"] != "mincho-v10-bunsen"
        or build["parts_profile"] != "bunsen-aesthetic"
    ):
        raise ValueError("wrong release settings")
    # An absent jmj- identifier can be represented by a unique scalar.
    # Keep these separate and refuse silent fallback for any IVD key.
    missing = {v.encode() for v in keys.values()}
    with dump.open("rb") as stream:
        for line in stream:
            missing.discard(line.partition(b"|")[0].strip())
    via_scalar = {}
    for i, name in keys.items():
        if name.encode() in missing:
            codes = plan["rows"][i]["codes"]
            if i in mj or len(codes) != 1 or len(codes[0]) != 1:
                raise ValueError("no unambiguous root")
            via_scalar[str(i)] = name
            keys[i] = f"u{codes[0][0]:04x}"
    if len(via_scalar) != (648 if extended else 0):
        raise ValueError("different scalar fallback set")
    cfg = dict(
        manifest=release_id,
        via_scalar=via_scalar,
        pins=pins,
        ivd=IVD_SHA,
        proof=info["sha"],
        tool=digest(TOOL),
        size=SIZE,
        gids=sorted(keys),
        keys=[keys[i] for i in sorted(keys)],
    )
    dest = directory / "inputs.json"
    if dest.exists() and read(dest) != cfg:
        raise ValueError("separate the new run")
    store(dest, cfg)
    return directory, cfg, dump, plan["rows"], set(mj), regular, files["release"]


def render(directory, cfg, dump, patched):
    label = "overlaid" if patched else "direct"
    result = directory / (label + ".json")
    data = result.with_suffix(".raw")
    if not result.exists():
        tmp = data.with_suffix(".new")
        tmp.unlink(missing_ok=True)
        args = [TOOL, "--book", "--dump", dump, "--size", str(SIZE), "--out", tmp]
        if patched:
            args.extend(["--overlay", PATCHES])
        completed = subprocess.run(
            args, check=True, input=json.dumps(cfg["keys"]), text=True, stdout=subprocess.PIPE
        )
        log = json.loads(completed.stdout.splitlines()[-1])
        if (
            not log["book"]
            or log["size"] != SIZE
            or log["count"] != len(cfg["keys"])
            or tmp.stat().st_size != SIZE**2 * log["count"]
        ):
            raise ValueError("wrong output")
        tmp.replace(data)
        store(
            result,
            dict(config=digest(directory / "inputs.json"), tiles=digest(data), patched=patched, **log),
        )
    status = read(result)
    if (
        status["config"] != digest(directory / "inputs.json")
        or status["tiles"] != digest(data)
        or status["patched"] != patched
    ):
        raise ValueError("stale direct drawing")
    failures = {a["name"]: a["error"] for a in status["errors"]}
    tiles = np.memmap(data, np.uint8, "r", shape=(len(cfg["keys"]), SIZE, SIZE))
    for i, k in enumerate(cfg["keys"]):
        if (k in failures) == bool(tiles[i].any()):
            raise ValueError("inconsistent glyph log")
    print(
        label,
        status["count"],
        "incomplete",
        len(failures),
        dict(Counter(s.split()[0] for s in failures.values())),
        flush=True,
    )
    return tiles, failures


def siblings(rows):
    by_code = defaultdict(set)
    for row in rows:
        for seq in row["codes"]:
            by_code[seq[0]].add(row["gid"])
    return {r["gid"]: sorted({i for seq in r["codes"] for i in by_code[seq[0]]} - {r["gid"]}) for r in rows}


def rank(tile, matched, alternates):
    here = soft(tile, matched)
    if not alternates:
        return dict(iou=here)
    best, peer = max((soft(tile, other), -g) for g, other in alternates.items())
    return dict(iou=here, sibling=-peer, margin=here - best)


def statistics(records):
    stats = {}
    for kind in ("direct", "overlaid", "previous", "expected"):
        scores = [r[kind] for r in records if kind in r]
        if not scores:
            continue
        values = np.array([s["iou"] for s in scores])
        margins = np.array([s["margin"] for s in scores if "margin" in s])
        stats[kind] = dict(
            n=len(values),
            mean=float(values.mean()),
            minimum=float(values.min()),
            p01=float(np.percentile(values, 1)),
            below90=int(sum(values < 0.9)),
            competing=len(margins),
            closer=int(sum(margins < -1e-6)),
            closer_1pp=int(sum(margins < -0.01)),
            tied=int(sum(abs(margins) <= 1e-6)),
        )
    return stats


def evaluate(data):
    directory, cfg, dump, rows, registered, regular, release = data
    old = ft.Face(str(release), index=0)
    actual = ft.Face(str(regular))
    direct, lost = render(directory, cfg, dump, False)
    overlaid, missing = render(directory, cfg, dump, True)
    adjacent = siblings(rows)
    reports = []
    for k, (i, name) in enumerate(zip(cfg["gids"], cfg["keys"], strict=True)):
        matched = mask(actual, i, SIZE)
        alternatives = {j: mask(actual, j, SIZE) for j in adjacent[i]}
        row = dict(gid=i, key=name, ivd=i in registered, altered=False, scalar=str(i) in cfg["via_scalar"])
        if name not in lost:
            row["direct"] = rank((direct[k], 0, 0), matched, alternatives)
        if name not in missing:
            tile = (overlaid[k], 0, 0)
            row["altered"] = name not in lost and not np.array_equal(direct[k], overlaid[k])
            row["overlaid"] = (
                row["direct"]
                if "direct" in row and not row["altered"]
                else rank(tile, matched, alternatives)
            )
            # The v0.9.0 release has a patch at GID 59353. The proof
            # deliberately bypasses that patch for the registered variant.
            if i == GID:
                from pan_direct import RAW, pixels, sample

                original = pixels(directory.parent / "unpatched" / RAW)
                row["expected"] = rank(sample(original, SIZE), matched, alternatives)
            else:
                row["expected"] = row["overlaid"]
            row["previous"] = rank(tile, mask(old, i, SIZE), {j: mask(old, j, SIZE) for j in adjacent[i]})
        reports.append(row)
        if k % 10000 == 0:
            print(k, i, flush=True)
    if lost or missing:
        raise ValueError("incomplete KAGE definitions")
    stats = statistics(reports)
    count = sum(x["altered"] for x in reports)
    evidence = directory.parent / "ivd-mj/report.json"
    if directory.name == "named-mj":
        official = [q for q in reports if q["ivd"]]
        if official != read(evidence)["rows"]:
            raise ValueError("official results differ on replay")
    store(
        directory / "report.json",
        dict(
            config=digest(directory / "inputs.json"),
            changed=count,
            direct=digest(directory / "direct.json"),
            overlaid=digest(directory / "overlaid.json"),
            registered=len(registered),
            stats=stats,
            rows=reports,
        ),
    )
    print("changed by public patches", count, stats, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--extended", action="store_true", help="additional lab labels, after IVD audit")
    args = p.parse_args()
    evaluate(inputs(args.root, args.extended))
