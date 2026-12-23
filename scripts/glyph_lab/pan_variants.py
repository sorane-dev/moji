"""Keep visible KAGE distinctions if different Noto glyphs draw alike.

No glyphs or scores from an external comparator are consulted. Candidate
pairs are selected with shared scalar + selector lists from the OFL font.
Use independent captures at several resolutions before switching sources.
"""

import argparse
from collections import defaultdict
from itertools import combinations
from pathlib import Path

import freetype as ft
from pan_extra import write_edit
from pan_open import CANDIDATE, verified
from pan_open_check import soft
from pan_open_extra import EXTRA, effective
from pan_plan import digest, read, store
from pan_shapes import WIDTH, chunk_read, chunk_write, make
from pan_teacher import faces
from pan_trace import mask

SUB = "separated"
RAW = "variant-camera"
MOTION = "variant-motion"


def families(rows):
    groups = defaultdict(set)
    for r in rows:
        if r["source"] == "space":
            continue
        for key in r["codes"]:
            groups[key[0]].add(r["gid"])
    return {k: sorted(v) for k, v in groups.items() if len(v) > 1}


def plan(root):
    path = root / "pan/plan-MJ.json"
    doc = read(path)
    if doc["edition"] != CANDIDATE:
        raise ValueError("expected the mixed edition")
    files = verified(root)
    data = effective(root, doc, [EXTRA])
    font = root / "pan/Mincho/fonts/BunsenMinchoStudy-MJ.otf"
    info = read(font.with_suffix(".json"))
    if info["sha"] != digest(font) or info["plan"] != digest(path) or list(info["edits"]) != [EXTRA]:
        raise ValueError("expected the initial mixed edition")
    original = ft.Face(str(files["release"]), index=0)
    new = ft.Face(str(font))
    cameras = {"release": original, "serif": faces(files["serif"], "Mincho")[400]}
    summary = []
    tested = set()
    changes = set()
    groups = families(data)
    for cp, gids in groups.items():
        if all(data[i]["source"] == "release" for i in gids):
            continue
        previously = {i: mask(original, i, 128) for i in gids}
        proposed = {i: mask(new, i, 128) for i in gids}
        for i, j in combinations(gids, 2):
            if (i, j) in tested:
                continue
            tested.add((i, j))
            chosen = [k for k in (i, j) if data[k]["source"] == "serif"]
            if not chosen:
                continue
            score = soft(proposed[i], proposed[j])
            if score < 0.975:
                continue
            old = soft(previously[i], previously[j])
            if old > 0.995:
                continue
            record = dict(base=cp, pair=[i, j], old=old, new=score)

            def compare(size):
                xs, ys = [], []
                for gid in (i, j):
                    r = data[gid]
                    xs.append(mask(original, gid, size))
                    ys.append(mask(cameras[r["source"]], r["ref"], size))
                return [soft(*xs), soft(*ys)]

            at512 = compare(512)
            record["s512"] = at512
            # A near-duplicate does not by itself mean visual identity. Use
            # the final optical density test only for near-identical pairs.
            if at512[1] > 0.995 and at512[0] < 0.99:
                at2000 = compare(2000)
                record["s2000"] = at2000
                if at2000[1] > 0.995 and at2000[0] < 0.99:
                    changes.update(chosen)
                    record["revert"] = chosen
            summary.append(record)
    folder = root / "pan/Mincho/MJ" / RAW
    folder.mkdir(exist_ok=True, parents=True)
    meta = dict(
        source=info["sha"],
        plan=info["plan"],
        pairs=len(tested),
        groups=len(groups),
        changes=sorted(changes),
        details=summary,
    )
    store(folder / "report.json", meta)
    print("checked", len(groups), len(tested), len(summary), "restore", sorted(changes), flush=True)
    entries = [dict(doc["rows"][i], source="release", ref=i) for i in sorted(changes)]
    for k in range(0, len(entries), WIDTH):
        rows = make(entries[k : k + WIDTH], {"release": original}, "Mincho", "EX")
        for row in rows:
            if row["kind"] != "bitmap":
                raise ValueError("failed to restore a character")
            row["kind"] = "kage"
        chunk_write(folder / f"{k:05}.json.gz", dict(report=digest(folder / "report.json")), rows)


def merge(root):
    directory = root / "pan/Mincho/MJ"
    report = read(directory / RAW / "report.json")
    entries = {}
    inputs = {}
    cfg = dict(
        style="Mincho",
        group="MJ",
        plan=digest(root / "pan/plan-MJ.json"),
        reverted=report["changes"],
        report=digest(directory / RAW / "report.json"),
    )
    for name in (EXTRA, MOTION):
        folder = directory / name
        idx = read(folder / "index.json")
        if idx["config"]["plan"] != cfg["plan"] or idx["summary"]["failed"]:
            raise ValueError("invalid source overlay")
        if cfg.setdefault("model", idx["config"]["model"]) != idx["config"]["model"]:
            raise ValueError("different weights")
        inputs[name] = digest(folder / "index.json")
        edited = {}
        for key, sha in idx["files"].items():
            if digest(folder / key) != sha:
                raise ValueError("stale overlay")
            for glyph in chunk_read(folder / key)["rows"]:
                edited[glyph["gid"]] = glyph
        if name == MOTION and set(edited) != set(report["changes"]):
            raise ValueError("missing changes")
        entries.update(edited)
    cfg["inputs"] = inputs
    target = directory / SUB
    target.mkdir(exist_ok=True, parents=True)
    blocks = write_edit(target, list(entries.values()), cfg)
    store(target / "index.json", dict(config=cfg, files=blocks, summary=dict(count=len(entries))))
    print("applied", len(entries), "reverted", len(report["changes"]), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("mode", choices=["plan", "merge"])
    a = parser.parse_args()
    {"plan": plan, "merge": merge}[a.mode](a.root)
