"""Exhaustive integer-size renderability screen of the finished static CFF.

This catches raster-overflow failures at sizes between the regular display
checks. No target masks above the original thirteen images are supplied.
A successful render is not a claim of fidelity at that size.
"""

import argparse
import gzip
import json
from pathlib import Path
from time import monotonic

import freetype as ft
from adaptive_study import acquire
from comparison import read
from display_fit import compiled, improve, scan
from display_study import plan as previous
from metrics import save_json
from precision import PROFILES
from precision_study import audit
from prepare import digest
from qa_data import load

SIZES = tuple(range(2048, 15, -1))
CHUNK = 32
PROFILE = "press13"


def plan(root, create=False):
    config = {
        "prior": previous(root),
        "first": min(SIZES),
        "last": max(SIZES),
        "step": 1,
        "freetype": list(ft.version()),
        "winner": PROFILE,
        "inputs": list(PROFILES["precise13"]),
    }
    path = root / "press/selection.json"
    if create and not path.exists():
        path.parent.mkdir(exist_ok=True)
        save_json(path, config)
    if read(path) != config:
        raise ValueError("changed print verification")
    return digest(path)


def sweep(font, n, dest=None, identity=None, sizes=SIZES):
    """Checkpoint each descending interval against this precise input font."""
    start = monotonic()
    if dest is not None:
        if not identity:
            raise ValueError("missing source signature")
        dest.mkdir(parents=True, exist_ok=True)
    result = {}
    for j in range(0, len(sizes), CHUNK):
        panel = sizes[j : j + CHUNK]
        expected = {
            "font": identity,
            "count": n,
            "library": list(ft.version()),
            "sizes": list(panel),
        }
        file = dest / f"{panel[0]}-{panel[-1]}.json" if dest else None
        if file and file.exists():
            log = read(file)
            if log["config"] != expected:
                raise ValueError("different source for an existing display interval")
            failures = {int(i): v for i, v in log["failures"].items()}
        else:
            if hasattr(font, "seek"):
                font.seek(0)
            failures = scan(font, n, panel)
            if file:
                tmp = file.with_suffix(".tmp")
                save_json(tmp, {"config": expected, "failures": failures})
                tmp.replace(file)
        for pos, problems in failures.items():
            result.setdefault(pos, []).extend(problems)
        if dest:
            print(
                dest.parent.name,
                dest.name,
                panel[-1],
                len(result),
                sum(map(len, result.values())),
                round(monotonic() - start, 2),
                flush=True,
            )
    return result


def complete(path):
    font = compiled({"side": 2048, "paths": [path]})
    return not scan(font, 1, SIZES, early=True)


def repair(batch, incoming, fetch, *, risks=None):
    n = len(batch["paths"])
    if len(incoming["paths"]) != n or batch["side"] != 2048 or incoming["side"] != 2048:
        raise ValueError("expected parallel outlines in 2048 units")
    if risks is None:
        risks = scan(compiled(batch), n, SIZES)
    paths = batch["paths"].copy()
    changes = {}
    for j, failures in sorted(risks.items()):
        t = fetch(j)
        if set(t) != set(PROFILES["precise13"]):
            raise ValueError("incorrect input sizes for print")
        paths[j], event = improve(paths[j], t, incoming["paths"][j], accepts=complete)
        changes[j] = {"sizes": failures, **event}
    return {"paths": paths, "side": batch["side"]}, changes


def revise(root, part):
    selection = plan(root)
    _, teacher, order = load(root, part)
    folder = root / "display" / part
    dest = root / "press" / part
    src = folder / "display13.json.gz"
    trace = read(folder / "display13-moves.json")
    if (
        trace["ordering"] != order
        or trace["selection"] != previous(root)
        or trace["paths"] != digest(src)
    ):
        raise ValueError("changed base font")
    with gzip.open(src, "rt") as f:
        batch = json.load(f)
    with gzip.open(root / "scale4" / part / "selected.json.gz", "rt") as f:
        incoming = json.load(f)
    font = compiled(batch)
    risks = sweep(font, len(teacher.ids), dest / "preflight", trace["paths"])
    print(
        part,
        "initial failures",
        {teacher.ids[i]: len(v) for i, v in risks.items()},
        flush=True,
    )

    def fetch(i):
        return acquire(teacher, {s: [i] for s in PROFILES["precise13"]})

    result, changes = repair(batch, incoming, fetch, risks=risks)
    events = {}
    moved = []
    remaining = []
    for i, item in changes.items():
        name = teacher.ids[i]
        events[name] = item
        if item["kind"] == "unresolved":
            remaining.append(name)
        else:
            moved.append(name)
            trace["correction"][i] = 8000
    output = dest / f"{PROFILE}.json.gz"
    with gzip.open(output, "wt", compresslevel=1) as f:
        json.dump(result, f)
    save_json(
        dest / f"{PROFILE}-moves.json",
        {
            "selection": selection,
            "paths": digest(output),
            "ordering": order,
            "events": events,
            "remaining": remaining,
            "moved": moved,
            "correction": trace["correction"],
        },
    )
    print(
        part,
        "fixed",
        len(moved),
        "of",
        len(changes),
        "remaining",
        remaining,
        flush=True,
    )
    if remaining:
        raise ValueError(f"unresolved display issues for {remaining}")


def verify(root):
    folder = root / f"proof-{PROFILE}"
    font = folder / "gj-local-preview.otf"
    doc = read(folder / "manifest.json")
    if doc["selection"] != plan(root) or doc["font"] != digest(font):
        raise ValueError("changed output font")
    failures = sweep(str(font), doc["glyphs"], root / "press/gj/final", doc["font"])
    result = {
        "glyphs": doc["glyphs"],
        "first": min(SIZES),
        "last": max(SIZES),
        "step": 1,
        "library": list(ft.version()),
        "font": doc["font"],
        "count": len(SIZES) * doc["glyphs"],
        "failures": failures,
    }
    save_json(folder / "display.json", result)
    print(PROFILE, "final", result["count"], "failures", len(failures), flush=True)
    if failures:
        raise ValueError("print errors in exported CFF")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument("stage", choices=["prepare", "retry", "audit", "verify"])
    ap.add_argument(
        "--parts", nargs="+", default=["gj"], choices=["gj", "ivs", "scale_gj"]
    )
    a = ap.parse_args()
    if a.stage == "prepare":
        plan(a.root, True)
    elif a.stage == "verify":
        verify(a.root)
    else:
        for part in a.parts:
            if a.stage == "retry":
                revise(a.root, part)
            else:
                audit(
                    a.root,
                    part,
                    PROFILE,
                    source="display",
                    parent="display13",
                    selection=plan(a.root),
                )
