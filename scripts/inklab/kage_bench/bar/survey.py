"""Bind the Rust survey to the glyph inventory, three cuts and trained model.

Run this from the ink-lab worktree. Use the same working tree for all
CLI and Python checks except when verifying a pinned earlier artifact.
"""

import argparse
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from sources import hash_of

from . import BASE, FACES, HOME, pack, read, require, stream

INPUT = BASE / "audit/next/current/quality_glyphs.jsonl"
VOLUMES = {"MJ": ("Ipamj", ""), "GJ": ("Acgjm", "-gj")}
LABELS = ("original", "median", "joint")
MODES = {"original": "", "median": "BookBarFixed-", "joint": "BookBar-"}
PROBES = {"jmj-013151": [[480.0, 355.0], [480.0, 633.0]]}
SOURCES = Path("work/inklab/sources")
ARCHIVES = {
    "MJ": SOURCES / "ipamj-reference-font/ipamjm00601.zip",
    "GJ": SOURCES / "gj-reference-font/acgjm-20260818.zip",
}
TTF = {"MJ": "ipamjm.ttf", "GJ": "acgjm.ttf"}
REPO = Path("work/inklab-next")
RELATIVE = Path("crates/moji-kage-engine/src/finish/crossbar.json")
VISIBLE = (
    "jmj-047991",
    "jmj-013478",
    "jmj-013151",
    "jmj-026595",
    "jmj-025650",
    "jmj-008887",
)


def sites():
    numbers = {n: {} for n in VOLUMES}
    code = {s: v for v, (s, _) in VOLUMES.items()}
    for r in stream(INPUT):
        if r["valid"]:
            by_name = numbers[code[r["source"]]]
            name = r["name"]
            require(name and name not in by_name, "ambiguous root")
            by_name[name] = [r["gid"], r["cp"]]
    return numbers


def prepare():
    for v, rows in sites().items():
        start = [k for k in VISIBLE if k in rows]
        names = start + [k for k in rows if k not in start]
        (HOME / f"names{VOLUMES[v][1]}.txt").write_text("\n".join(names) + "\n")
        with ZipFile(ARCHIVES[v]) as z:
            (k,) = [k for k in z.namelist() if k.split("/")[-1] == TTF[v]]
            (HOME / TTF[v]).write_bytes(z.read(k))


def combined():
    result = read(HOME / "fit/joint.json")
    result.update(read(HOME / "fit/median.json"))
    return result


def verify(repo, bundled=False):
    from .learn import limit, predict

    model = read(repo / RELATIVE)
    if not bundled:
        require(combined() == model, "bundled pen differs")
    meta = {
        "model": hash_of(repo / RELATIVE),
        "inventory": hash_of(INPUT),
        "traces": {},
        "volumes": {},
    }
    for v, rows in sites().items():
        src = HOME / f"samples{VOLUMES[v][1]}.jsonl"
        seen = set()
        stats = Counter()
        counts = Counter()
        examples = {}
        maximum = 0.0
        for r in stream(src):
            name = r["name"]
            require(not r.get("missing"), f"missing {name}")
            require(name in rows and name not in seen, "unknown or duplicate")
            seen.add(name)
            stats["glyphs"] += 1
            for _, _, opened in r["bars"]:
                stats["free" if opened else "connected"] += 1
            stats["withFreeHead2"] += int("cuts" in r)
            if name in PROBES:
                require(
                    not any(c["measures"] for c in r.get("cuts", [])),
                    "closed control touched",
                )
                examples[name] = {"key": rows[name], "control": PROBES[name]}
            if not any(c["measures"] for c in r.get("cuts", [])):
                continue
            stats["eligible"] += 1
            cuts = r["cuts"]
            require(sorted(c["weight"] for c in cuts) == [-1, 0, 1], "missing cut")
            variants = {}
            for c in cuts:
                w = c["weight"]
                face = FACES[w + 1]
                q = {}
                for m in c["measures"]:
                    room = m["room"]
                    x = np.array([room["cues"]], dtype=float)
                    j = room["index"]
                    require(
                        j not in q and r["strokes"][j][2] == 0 and x[0, 0] == w,
                        "wrong target",
                    )
                    q[j] = m
                    for label, p in zip(LABELS[1:], m["proposals"], strict=True):
                        require(
                            p and p["report"]["room"] == room, "unreplayable output"
                        )
                        y = (
                            predict(model, x)
                            if label == "joint"
                            else [model["prior"][w + 1]]
                        )
                        d = np.abs(limit(y, x)[0] - p["report"]["parameters"]).max()
                        require(d < 1e-7, "Python/Rust disagreement")
                        maximum = max(maximum, float(d))
                        decision = p["report"]["decision"]
                        counts[f"{face}/{label}/{decision}"] += 1
                        before = p["report"]["before"]["diameter"]
                        after = p["report"]["after"]["diameter"]
                        if decision == "Changed":
                            require(after > before + 0.02, "no clearance gain")
                stats["rooms" + face] += len(q)
                variants[face] = q
            examples[name] = {"key": rows[name], "cuts": variants}
        require(seen == set(rows), "omitted survey rows")
        print(v, dict(stats), dict(sorted(counts.items())), maximum)
        meta["traces"][v] = hash_of(src)
        meta["volumes"][v] = {
            "stats": stats,
            "choices": counts,
            "maxError": maximum,
            "cases": examples,
        }
    (HOME / "inventory.json").write_text(pack(meta) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "export", "verify"))
    parser.add_argument("--repo", type=Path, default=REPO)
    parser.add_argument(
        "--bundled",
        action="store_true",
        help="verify the published pen without retraining",
    )
    args = parser.parse_args()
    if args.action == "prepare":
        prepare()
    if args.action == "export":
        (HOME / "fit/crossbar.json").write_text(pack(combined()) + "\n")
    if args.action == "verify":
        verify(args.repo, args.bundled)
