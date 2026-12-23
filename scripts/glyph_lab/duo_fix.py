"""Resolve Duo readback failures with per-glyph movement adjustments.

Never copy a sibling or alter the Regular master. At each step use an
independent compiled scratch face and exercise every integer weight.
"""

import argparse
from pathlib import Path

from duo_compile import records
from duo_master import MODEL_SHA, SPACES, TOTAL, paths
from pan_fix import suggest, validate
from pan_guard import defects
from pan_package import guard
from pan_plan import digest, read, store
from pan_shapes import WIDTH


def repair(root, masters, pub, report):
    _, plan, _ = paths(root)
    prev = read(report)
    cfg = prev["config"]
    recipe = read(masters / "Duo/MJ/recipe.json")
    guard(
        cfg["source"] == recipe["compiled"]["regular"] == digest(pub / "Duo/BunsenMinchoDuo-MJ.otf")
        and cfg["font"] == recipe["compiled"]["variable"] == digest(pub / "Duo/BunsenMinchoDuo-MJ-VF.otf")
        and cfg["tool"] == digest(root / "pan/pan_verify")
        and cfg["count"] == prev["count"] == TOTAL
        and prev["positions"] == (TOTAL - 1 - len(SPACES)) * 401
        and cfg["step"] == cfg["geometry"] == 1
        and recipe["plan"] == digest(plan),
        "stale readback report",
    )
    for key, token in prev["slices"].items():
        guard(digest(report.parent / key) == token, "changed readback fragment")
    bad = {int(i): issue for i, issue in prev["errors"].items()}
    if not bad:
        print("No corrections needed.")
        return
    target = root / "pan/Mincho/MJ/corrections.json"
    overlay = {}
    history = []
    if target.exists():
        guard(recipe.get("corrections") == digest(target), "unexpected correction ledger")
        before = read(target)
        overlay = {int(i): steps for i, steps in before["deltas"].items()}
        history = before["history"]
    chosen = {i // WIDTH * WIDTH for i in bad}
    glyphs = {}
    queue = {}
    for glyph, delta in records(root, plan, True, overlay, selected=chosen):
        i = glyph["gid"]
        if i in bad:
            guard(glyph["kind"] == "bitmap", "protected glyph")
            glyphs[i] = glyph
            queue[i] = suggest(glyph, delta, bad[i])
    guard(queue.keys() == bad.keys(), "missing glyphs")
    accepted = {}
    while queue:
        candidates = []
        for i, options in queue.items():
            choice = next(options, None)
            guard(choice is not None, f"unresolved GID {i}")
            label, steps, _ = choice
            candidates.append((i, label, steps))
        results = validate(root, [(glyphs[i], steps) for i, _, steps in candidates])
        for (i, label, steps), check in zip(candidates, results, strict=True):
            if not list(defects(check)):
                accepted[i] = {"strategy": label, "before": bad[i]}
                overlay[i] = steps.tolist()
                del queue[i]
        print("accepted", len(accepted), "pending", len(queue), flush=True)
    history.append({"variable": cfg["font"], "readback": digest(report), "changes": accepted})
    store(target, {"plan": digest(plan), "model": MODEL_SHA, "history": history, "deltas": overlay})


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    for name in ("root", "masters", "pub", "report"):
        ap.add_argument(name, type=Path)
    repair(**vars(ap.parse_args()))
