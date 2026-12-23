"""Rebuild the MJ trial from the OFL Bunsen release and Noto Serif only.

No IPAmj inputs, plans, metrics, masks, or trial fonts are read here. The
baseline is the released KAGE font. The only join keys for Noto are the
published Unicode scalar and variation sequences. Reject many-to-one and
one-to-many matches even if the nominal scalar alone would have matched.
"""

import argparse
import shutil
from collections import Counter
from pathlib import Path
from time import monotonic

import freetype as ft
from fontTools.ttLib import TTFont
from motion_teacher import LICENSE_SHA, SOURCE_SHA
from pan_plan import FILES, GROUPS, SIZES, digest, reach, read, store, vertical
from pan_shapes import WIDTH, chunk_read, chunk_write, make
from pan_teacher import faces
from pan_trace import TRACER

CANDIDATE = "bunsen-noto-mj-v1"
KAGE = "bunsen-kage-mj-v1"
NOTO = "pan/sources/serif/NotoSerifCJKjp-VF.otf"
INPUTS = {
    "release": FILES["Mincho"],
    "serif": (NOTO, SOURCE_SHA),
    "terms": ("pan/sources/serif/LICENSE", LICENSE_SHA),
}
WHITESPACE = {0x20, 0xA0, 0x2002, 0x2003, 0x3000}


def verified(root, edition=CANDIDATE):
    if edition not in (KAGE, CANDIDATE):
        raise ValueError("unknown source policy")
    paths = {
        key: root / path for key, (path, _) in INPUTS.items() if key == "release" or edition == CANDIDATE
    }
    for key, path in paths.items():
        if digest(path) != INPUTS[key][1]:
            raise ValueError("unverified input " + str(path))
    return paths


def select(rows, cmap, usage):
    """usage counts hits per Noto GID across *all* Bunsen volumes."""
    result = []
    for gid, codes in enumerate(rows):
        hits = [cmap[q] for q in codes if q in cmap]
        source = "release"
        ref = gid
        if not gid:
            reason = "notdef"
        elif codes and all(len(x) == 1 and x[0] in WHITESPACE for x in codes):
            source = reason = "space"
        elif not codes:
            reason = "vertical"
        elif not hits:
            reason = "unmapped"
        elif len(set(hits)) > 1:
            reason = "multiple_targets"
        elif len(hits) != usage[hits[0]]:
            reason = "shared_target"
        else:
            source = "serif"
            ref = hits[0]
            reason = "unique"
        result.append(dict(gid=gid, codes=codes, source=source, ref=ref, reason=reason))
    return result


def prepare(root, release, serif=None):
    edition = KAGE if serif is None else CANDIDATE
    if (root / "pan/plan-MJ.json").exists() and read(root / "pan/plan-MJ.json").get("edition") != edition:
        raise ValueError("use a new directory for this experiment")
    inputs = [("release", release)]
    if serif is not None:
        inputs += [("serif", serif), ("terms", serif.parent / "LICENSE")]
    for key, src in inputs:
        path, sha = INPUTS[key]
        if digest(src) != sha:
            raise ValueError("source has changed " + str(src))
        dest = root / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            shutil.copyfile(src, dest)
    files = verified(root, edition)
    cmap = {}
    if serif is not None:
        with TTFont(files["serif"], lazy=True) as f:
            cmap = reach(f)
    codes = [[] for _ in range(SIZES[0])]
    usage = Counter()
    for i, group in enumerate(GROUPS):
        with TTFont(files["release"], fontNumber=i, lazy=True) as f:
            if len(f.getGlyphOrder()) != SIZES[i]:
                raise ValueError("unexpected volume " + group)
            table = reach(f)
            usage.update(cmap[q] for q in table if q in cmap)
            if group == "MJ":
                vert = vertical(f)
                for seq, gid in sorted(table.items()):
                    codes[gid].append(seq)
    rows = select(codes, cmap, usage)
    blanks = [r["gid"] for r in rows if r["source"] == "space"]
    refs = [r["ref"] for r in rows if r["source"] == "serif"]
    if blanks != [1, 215, 280] or len(set(refs)) != len(refs) or bool(refs) != (edition == CANDIDATE):
        raise ValueError("unsafe mapping")
    if {x["gid"] for x in rows if x["reason"] == "vertical"} != set(vert.values()):
        raise ValueError("missing encoded character")
    stats = dict(Counter(r["reason"] for r in rows))
    plan = dict(
        edition=edition,
        face="MJ",
        index=0,
        rows=rows,
        vertical=vert,
        files={k: INPUTS[k] for k in files},
        summary=stats,
    )
    store(root / "pan/plan-MJ.json", plan)
    print(len(rows), stats, flush=True)


def trace(root, lane, lanes, start, stop):
    plan = root / "pan/plan-MJ.json"
    record = read(plan)
    files = verified(root, record["edition"])
    if record["face"] != "MJ":
        raise ValueError("unexpected plan")
    dest = root / "pan/Mincho/MJ/regular"
    dest.mkdir(parents=True, exist_ok=True)
    meta = dict(
        plan=digest(plan),
        compiler=digest(TRACER),
        width=WIDTH,
        recipe=1,
        style="Mincho",
        face="MJ",
        edition=record["edition"],
    )
    fonts = {"release": ft.Face(str(files["release"]), index=0)}
    if "serif" in files:
        fonts["serif"] = faces(files["serif"], "Mincho")[400]
    total = Counter()
    t = monotonic()
    for i in range(start + WIDTH * lane, min(stop, len(record["rows"])), WIDTH * lanes):
        path = dest / f"{i:05}.json.gz"
        batch = record["rows"][i : i + WIDTH]
        if path.exists():
            prev = chunk_read(path)
            if prev["config"] != meta:
                raise ValueError("stale camera parameters")
            data = prev["rows"]
        else:
            active = [r for r in batch if r["source"] != "space"]
            # EX camera settings apply to both KAGE and Noto, in 1000 units/em.
            pictures = make(active, fonts, "Mincho", "EX")
            drawings = {x["gid"]: x for x in pictures}
            data = []
            for row in batch:
                gid = row["gid"]
                if row["source"] == "space":
                    value = dict(gid=gid, kind="space", loops=[])
                else:
                    value = drawings[gid]
                    if value["kind"] == "retry":
                        raise ValueError(f"unresolved capture {gid} {row['source']}")
                    if value["kind"] == "bitmap":
                        value["kind"] = "serif" if row["source"] == "serif" else "kage"
                data.append(value)
            chunk_write(path, meta, data)
        if [x["gid"] for x in data] != [x["gid"] for x in batch]:
            raise ValueError("changed GIDs")
        total.update(x["kind"] for x in data)
        print("MJ", lane, i, dict(total), round(monotonic() - t, 2), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    sub = parser.add_subparsers(dest="mode", required=True)
    stage = sub.add_parser("prepare")
    stage.add_argument("release", type=Path)
    stage.add_argument("serif", type=Path, nargs="?")
    job = sub.add_parser("trace")
    job.add_argument("--lane", type=int, default=0)
    job.add_argument("--lanes", type=int, default=1)
    job.add_argument("--start", type=int, default=0)
    job.add_argument("--stop", type=int, default=65536)
    a = parser.parse_args()
    if a.mode == "trace" and (a.start % WIDTH or not 0 <= a.lane < a.lanes):
        parser.error("invalid start or lane")
    {"prepare": prepare, "trace": trace}[vars(a).pop("mode")](**vars(a))
