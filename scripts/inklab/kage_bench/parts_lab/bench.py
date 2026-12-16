"""Two controls for a structural search. Same library for every method.

Report single-component search separately from the end-to-end task. A
correct structural result must recover BOTH ordered child identities and
the layout. Incorrect but visually equivalent KAGE aliases are still errors.
"""

import argparse
import json
import time
from collections import Counter

import numpy as np
from sources import hash_of

from . import HOME
from .divide import both, evidence, gutter
from .lookup import METHODS, Library, unique_labels
from .pairs import CODE, trim
from .partition import infer, restore


def score(found, expected, axis):
    good = axis[:, 0] == axis[:, 1]
    stats = {"count": len(expected), "axis": int(good.sum())}
    for k in (1, 5):
        ok = (found[:, :, :k] == expected[:, :, None]).any(2)
        stats[f"children{k}"] = int(ok.sum())
        stats[f"both{k}"] = int((ok.all(1) & good).sum())
    return stats


def stats(value):
    return {k: int(v) for k, v in value.items()}


def evaluate(lib, split, name, letters, ink, entries, methods):
    code = np.array([ord(c) for c in letters])
    # Search the entire library, never a shortlist defined by the test.
    chips = np.stack([trim(x) for x in ink])
    plain = {}
    whole = {}
    for m, (idx, _v) in lib.ranks(chips, methods).items():
        plain[m] = unique_labels(idx, lib, 5)
        ok = plain[m] == code[:, None]
        whole[m] = {
            "count": len(code),
            "hit1": int(ok[:, 0].sum()),
            "hit5": int(ok.any(1).sum()),
        }
    present = {v: i for i, v in enumerate(code)}
    chosen = np.asarray([row for row in entries if row[7] and row[1] in present])
    assert len(set(chosen[:, 1])) == len(chosen)
    pix = ink[[present[t] for t in chosen[:, 1]]]
    decision, weights = infer(split, np.stack([evidence(pic) for pic in pix]))
    predicted = decision.argmax(1)
    samples = [list(both(pic, p)) for pic, p in zip(pix, weights, strict=True)]
    candidates = np.array([[v for box, v in item] for item in samples])
    geometric = [gutter(pic) for pic in pix]
    baseline = np.stack([pair[1] for axis, pair in geometric])
    sides = {
        "rule": np.array([axis for axis, _ in geometric]),
        "net": predicted,
        "given": chosen[:, 2],
    }
    results = {}
    ranks = {}
    for policy, axes in sides.items():
        axis = np.column_stack([chosen[:, 2], axes])
        crop = baseline if policy == "rule" else candidates[np.arange(len(pix)), axes]
        query = crop.reshape((-1, *crop.shape[-2:]))
        results[policy] = {}
        for method, (ids, s) in lib.ranks(query, methods).items():
            found = unique_labels(ids, lib, 5).reshape(len(pix), 2, 5)
            ranks[policy + "_" + method] = found
            results[policy][method] = score(found, chosen[:, 4:6], axis)
    report = {
        "font": name,
        "whole": whole,
        "parts": results,
        "axes": stats(Counter(map(int, chosen[:, 2]))),
        "missing": int((~np.isin(chosen[:, 4:6], lib.items[:, 1])).sum()),
    }
    print(
        name,
        len(code),
        "whole and both",
        [(m, whole[m]["hit1"], results["net"][m]["both1"]) for m in sorted(methods)],
        "of",
        len(pix),
        "layout",
        int((chosen[:, 2] == predicted).sum()),
        flush=True,
    )
    return report, {
        "truth": chosen[:, :6],
        "code": code,
        "prob": decision,
        **sides,
        **ranks,
        **plain,
    }


def run(a):
    t = time.monotonic()
    lib = Library(a.device)
    split = restore(HOME / "split", a.device)
    entries = np.load(HOME / "layout.npz")["entry"]
    out = HOME / "benchmark" / a.set
    out.mkdir(parents=True, exist_ok=True)
    reports = {
        "split": a.set,
        "entries": len(lib.items),
        "types": len(set(lib.items[:, 1])),
        "params": {
            m: hash_of(HOME / m / "model.safetensors") for m in ("model", "split")
        },
        "scores": {},
    }
    for name in a.fonts:
        with np.load(HOME / "teachers" / (name + ".npz")) as font:
            codes = font["c"]
            ok = np.array(
                [CODE[c] == {"val": 1, "test": 2, "extra": 3}[a.set] for c in codes]
            )
            result, ranks = evaluate(
                lib, split, name, codes[ok], font["ink"][ok], entries, a.methods
            )
            result["teacher"] = str(font["hash"])
        reports["scores"][name] = result
        np.savez_compressed(out / (name + ".npz"), **ranks)
        (out / "metrics.json").write_text(json.dumps(reports, indent=1) + "\n")
        print("time", round(time.monotonic() - t, 1), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--device", default="cuda")
    p.add_argument("--set", choices=("test", "val", "extra"), default="val")
    p.add_argument("--fonts", nargs="+", default=["noto", "biz", "sans", "shippori"])
    p.add_argument("--methods", nargs="+", choices=METHODS, default=list(METHODS))
    run(p.parse_args())
