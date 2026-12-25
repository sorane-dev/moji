"""End-to-end renderability of the exported CFF with local-only corrections."""

import argparse
import gzip
import json
from pathlib import Path

import freetype as ft
from adaptive_study import acquire
from comparison import read
from display_fit import HEIGHT, LARGE, LENGTH, MAX_CHANGE, STEPS, retry, scan
from lattice_study import plan as previous
from metrics import save_json
from precision import PROFILES
from precision_study import audit
from prepare import digest
from qa_data import load

PARENT = {"display13": "lattice13", "signedDisplay13": "signed13"}


def plan(root, create=False):
    config = {
        "prior": previous(root),
        "large": list(LARGE),
        "profiles": PARENT,
        "length": LENGTH,
        "height": HEIGHT,
        "limit": MAX_CHANGE,
        "steps": list(STEPS),
        "freetype": list(ft.version()),
        "winner": "display13",
    }
    path = root / "display/selection.json"
    if create and not path.exists():
        path.parent.mkdir(exist_ok=True)
        save_json(path, config)
    if read(path) != config:
        raise ValueError("display test profile changed")
    return digest(path)


def revisions(root, part, mode):
    selection = plan(root)
    _, teacher, signature = load(root, part)
    prev = PARENT[mode]
    base = root / "lattice" / part
    dest = root / "display" / part
    dest.mkdir(parents=True, exist_ok=True)
    trace = read(base / f"{prev}-moves.json")
    key = base / f"{prev}.json.gz"
    if (
        trace["selection"] != previous(root)
        or trace["ordering"] != signature
        or trace["paths"] != digest(key)
    ):
        raise ValueError("inconsistent input")
    with gzip.open(key, "rt") as f:
        batch = json.load(f)
    with gzip.open(root / "scale4" / part / "selected.json.gz", "rt") as f:
        incoming = json.load(f)

    def fetch(i):
        return acquire(teacher, {s: [i] for s in PROFILES["precise13"]})

    result, events = retry(batch, incoming, fetch)
    moved = []
    remains = []
    for i, event in events.items():
        k = teacher.ids[i]
        if event["kind"] == "unresolved":
            remains.append(k)
        else:
            moved.append(k)
            trace["correction"][i] = 4000
    out = dest / f"{mode}.json.gz"
    with gzip.open(out, "wt", compresslevel=1) as f:
        json.dump(result, f)
    save_json(
        dest / f"{mode}-moves.json",
        {
            "selection": selection,
            "paths": digest(out),
            "ordering": signature,
            "events": {teacher.ids[i]: e for i, e in events.items()},
            "remaining": remains,
            "correction": trace["correction"],
            "moved": moved,
        },
    )
    print(
        part,
        mode,
        "improved",
        len(moved),
        "out of",
        len(events),
        "remaining",
        remains,
        flush=True,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("task", choices=["prepare", "retry", "audit", "verify"])
    p.add_argument("--parts", nargs="+", default=["gj", "ivs", "scale_gj"])
    p.add_argument("--profiles", nargs="+", choices=PARENT, default=["display13"])
    a = p.parse_args()
    if a.task == "prepare":
        plan(a.root, True)
    else:
        for label in a.profiles:
            if a.task == "verify":
                folder = a.root / f"proof-{label}"
                font = folder / "gj-local-preview.otf"
                record = read(folder / "manifest.json")
                if record["selection"] != plan(a.root) or record["font"] != digest(
                    font
                ):
                    raise ValueError("font identity changed")
                failures = scan(str(font), record["glyphs"])
                if failures:
                    raise ValueError(f"display errors at {failures}")
                save_json(
                    folder / "display.json",
                    {
                        "n": record["glyphs"],
                        "large": list(LARGE),
                        "failures": {},
                        "library": list(ft.version()),
                        "font": digest(font),
                    },
                )
                print(
                    label,
                    "checked",
                    record["glyphs"] * len(LARGE),
                    "large display renders",
                    flush=True,
                )
                continue
            for name in a.parts:
                if a.task == "retry":
                    revisions(a.root, name, label)
                else:
                    audit(
                        a.root,
                        name,
                        label,
                        source="lattice",
                        parent=PARENT[label],
                        selection=plan(a.root),
                    )
