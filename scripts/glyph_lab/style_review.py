"""Check candidate programs against existing naturalness and family safeguards.

The existing audit receives only throwaway items in a private temporary file.
The actual GJ catalogue is never supplied as its write target.
"""

import json
import os
import subprocess
import tempfile
from pathlib import Path

from metrics import iou
from outline import compile_otf
from prepare import ROOT
from quality import SIZES, metrics

AUDITOR = ROOT / "target/release/moji-kage-ai"
STYLES = ((400, False), (300, False), (700, False), (400, True))


def grammar(programs, deps):
    items = [
        {"figure_name": f"candidate-{i}", "quality": {}, "kage": p}
        for i, p in enumerate(programs)
    ]
    with tempfile.TemporaryDirectory() as temp:
        target = Path(temp) / "temporary.json"
        target.write_text(json.dumps({"items": items, "dependencies": deps}))
        subprocess.run(
            [AUDITOR, "audit-naturalness", "--catalog", target, "--write-catalog"],
            check=True,
            capture_output=True,
            env={**os.environ, "RAYON_NUM_THREADS": "2"},
        )
        rows = json.loads(target.read_text())["items"]
    if len(rows) != len(items) or any(
        r["kage"] != p or r["figure_name"] != f"candidate-{i}"
        for i, (r, p) in enumerate(zip(rows, programs, strict=True))
    ):
        raise ValueError("modified source during assessment")
    return [r["quality"]["naturalness"] for r in rows]


def family(programs, deps, style, path=None):
    w, gothic = style
    return compile_otf(
        {"glyphs": programs, "dependencies": deps, "weight": w, "gothic": gothic},
        SIZES,
        font_output=path,
    )


def naturalness(a, b):
    return not b["p0_count"] and all(
        b[k] <= a[k] for k in a if k != "naturalness_score"
    )


def similarity(ref, x):
    a, b = ref >= 128, x >= 128
    q = metrics(ref, x)
    return float(iou(ref, x)), float((a & b).sum() / max(1, (a | b).sum())), q


def compare_pair(base, proposal, over, sources, index):
    unchanged = True
    lost = False
    worse = []
    fits = {}
    for s in SIZES:
        a, b = base[s][index], proposal[s][index]
        clipped = 2 * index + 1 in over[s] or 2 * index + 2 in over[s]
        delta = metrics(a, b)
        unchanged &= not (clipped or delta["changed"])
        lost |= bool(clipped or delta["lost"])
        pair = {
            "different": bool(delta["changed"]),
            "lost": bool(delta["lost"]),
            "clipped": clipped,
        }
        if sources is not None:
            v = sources[s][index]
            x0, y0, p = similarity(v, a)
            x1, y1, q = similarity(v, b)
            if x1 + 1e-12 < x0 or y1 + 1e-12 < y0:
                worse.append(s)
            pair.update(
                iou=x1 - x0,
                binary=y1 - y0,
                before=bool(p["changed"]),
                after=bool(q["changed"]),
                missing=q["lost"] - p["lost"],
            )
        fits[str(s)] = pair
    return {"same": unchanged, "lost": lost, "worse": worse, "sizes": fits}


def audit(pairs, deps, guide=None):
    if not pairs or any(len(x) != 2 for x in pairs):
        raise ValueError("need a list of program pairs")
    flat = [p for row in pairs for p in row]
    reports = grammar(flat, deps)
    result = [
        {"before": a, "after": b, "grammar": naturalness(a, b), "faces": {}}
        for a, b in zip(reports[::2], reports[1::2], strict=True)
    ]
    for style in STYLES:
        full, _, clip = family(flat, deps, style)
        base = {s: x[::2] for s, x in full.items()}
        proposal = {s: x[1::2] for s, x in full.items()}
        for i, d in enumerate(result):
            key = "gothic" if style[1] else str(style[0])
            d["faces"][key] = compare_pair(
                base, proposal, clip, guide if style == STYLES[0] else None, i
            )
    for d in result:
        d["stable"] = all(x["same"] for x in d["faces"].values())
        d["loss"] = any(x["lost"] for x in d["faces"].values())
        if guide is not None:
            face = d["faces"]["400"]
            d["pixels"] = not face["worse"] and all(
                face["sizes"][s]["iou"] > 0 for s in ("128", "256")
            )
            d["safe"] = d["grammar"] and d["stable"] and d["pixels"]
    return result
