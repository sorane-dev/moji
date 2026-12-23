"""Diagnose source-version differences in the direct MJ audit.

Read-only checks of older GlyphWiki revisions against the archived OFL
release. PUA names in the temporary plain-text dump are local lookup handles
for the renderer. No historical selection enters a font or a training set.
"""

import argparse
import json
import shutil
import subprocess
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

import freetype as ft
import numpy as np
from pan_direct import HISTORY_SHA, PATCHES
from pan_expansion import SIZE, TOOL
from pan_open_check import soft
from pan_plan import FILES, digest, read, store
from pan_registry import DUMP_SHA, LINK, follow, links
from pan_trace import mask


def previous(dump, records):
    names = {q["key"] for q in records}
    latest = links(dump, names)
    routes = {k: follow(latest, k)[0] for k in names}
    wanted = {s.encode() for lst in routes.values() for s in lst}
    history = defaultdict(dict)
    with dump.with_name("dump_all_versions.txt").open("rb") as stream:
        for line in stream:
            key = line.partition(b"|")[0].strip()
            stem, sep, version = key.partition(b"\\@")
            if sep and stem in wanted and version.isdigit():
                history[stem.decode()][int(version)] = line.rsplit(b"|", 1)[1].strip().decode()
    todo = {}
    revisions = {}
    for name in sorted(names):
        versions = {}
        for member in routes[name]:
            for n, code in sorted(history[member].items(), reverse=True):
                if code == latest.get(member):
                    continue
                label = member + "@" + str(n)
                versions[label] = code
                if label not in todo:
                    todo[label] = f"u{0xF0000 + len(todo):x}"
        revisions[name] = list(versions)
    return dict(routes=routes, versions=revisions, handles=todo)


def draw(directory, dump, config):
    handles = config["handles"]
    if not 0 < len(handles) <= 0xFFFE:
        raise ValueError("unexpected number of historical roots")
    meta = directory / "history.json"
    raw = meta.with_suffix(".raw")
    if not meta.exists():
        with TemporaryDirectory(dir=directory) as folder:
            base = Path(folder)
            (base / "dump_all_versions.txt").symlink_to(dump.with_name("dump_all_versions.txt").resolve())
            tmp = base / dump.name
            used = {s.encode() for s in handles.values()}
            with dump.open("rb") as f:
                if any(l.partition(b"|")[0].strip() in used for l in f):
                    raise ValueError("temporary handle already exists")
            shutil.copyfile(dump, tmp)
            with tmp.open("a") as f:
                f.write("\n")
                for key, h in handles.items():
                    f.write(f" {h} | u3013 | {LINK}{key}\n")
            out = base / "history.raw"
            run = subprocess.run(
                [TOOL, "--book", "--dump", tmp, "--out", out, "--overlay", PATCHES, "--size", str(SIZE)],
                input=json.dumps(list(handles.values())),
                text=True,
                check=True,
                stdout=subprocess.PIPE,
            )
            log = json.loads(run.stdout.splitlines()[-1])
            if (
                not log["book"]
                or log["count"] != len(handles)
                or out.stat().st_size != len(handles) * SIZE * SIZE
            ):
                raise ValueError("unexpected historical drawings")
            out.replace(raw)
            store(meta, dict(config=config, dump=digest(tmp), sha=digest(raw), **log))
    result = read(meta)
    if result["config"] != config or result["sha"] != digest(raw):
        raise ValueError("different history trial")
    arr = np.memmap(raw, np.uint8, "r", shape=(len(handles), SIZE, SIZE))
    skip = {q["name"] for q in result["errors"]}
    return {k: (arr[j], 0, 0) for j, (k, h) in enumerate(handles.items()) if h not in skip}


def check(root):
    dump = root / "originals/glyphwiki/dump_newest_only.txt"
    d = root / "pan/evidence/named-mj"
    audit = read(d / "report.json")
    cfg = read(d / "inputs.json")
    release = root / FILES["Mincho"][0]
    if (
        digest(release) != FILES["Mincho"][1]
        or cfg["tool"] != digest(TOOL)
        or cfg["pins"][PATCHES.name] != digest(PATCHES)
        or audit["config"] != digest(d / "inputs.json")
        or digest(dump) != DUMP_SHA
        or digest(dump.with_name("dump_all_versions.txt")) != HISTORY_SHA
    ):
        raise ValueError("unknown audit")
    records = [q for q in audit["rows"] if q["expected"]["iou"] < 0.9]
    history = previous(dump, records)
    history.update(proof=digest(d / "report.json"), tool=digest(TOOL))
    print(len(records), len(history["handles"]), flush=True)
    images = draw(d, dump, history)
    font = ft.Face(str(release), index=0)
    results = []
    for r in records:
        candidates = history["versions"][r["key"]]
        target = mask(font, r["gid"], SIZE)
        scores = {k: soft(images[k], target) for k in candidates if k in images}
        best = max(scores, key=scores.get, default=None)
        results.append(
            dict(
                gid=r["gid"],
                label=r["key"],
                ivd=r["ivd"],
                before=r["previous"]["iou"],
                after=r["expected"]["iou"],
                candidate=best,
                historical=scores.get(best, 0),
                attempts=len(scores),
            )
        )
    stats = Counter()
    for item in results:
        category = "registered" if item["ivd"] else "extra"
        stats[category] += 1
        stats[category + "_preexisting"] += int(item["before"] < 0.9)
        stats[category + "_similar_97"] += int(item["historical"] >= 0.97)
    print("available", len(images), dict(stats), flush=True)
    store(d / "review.json", dict(counts=stats, history=digest(d / "history.json"), rows=results))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    check(parser.parse_args().root)
