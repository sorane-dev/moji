"""Prove that the first GJ proof is visually unmodified in the expanded face."""

import argparse
from pathlib import Path

import freetype as ft
from fit_integrity import signature
from pan_guard import files
from pan_plan import digest, read, store


def verify(root):
    lab = root.parent / "lab2/motion/variable-g"
    info = read(root / "proof2706/font-check.json")
    previous = lab / "MojiOutlineStudy-VF.otf"
    trace = read(lab / "font.json")
    if (
        digest(previous) != info["variable"]
        or digest(lab / "index.json") != trace["recipe"]
        or trace["font"] != info["variable"]
        or digest(root / "serve/fit-gap/data/index.tsv") != info["index"]
    ):
        raise ValueError("unknown preview")
    target = files(root, "Mincho", "GJ")[1]
    a, b = ft.Face(str(previous)), ft.Face(str(target))
    mapping = read(root / "pan/plan-GJ.json")["rows"]
    ids = {e["id"]: e["gid"] for e in mapping}
    order = read(lab / "index.json")["ids"]
    if (
        len(set(order)) != 2709
        or len(set(order) - set(info["omitted"])) != 2706
        or not set(order).issubset(ids)
    ):
        raise ValueError("missing protected identities")
    pairs = [(a.get_char_index(0xF0000 + i), ids[k]) for i, k in enumerate(order)]
    if any(not x or not y for x, y in pairs):
        raise ValueError("missing glyph")
    for w in range(300, 701):
        a.set_var_design_coords([w])
        b.set_var_design_coords([w])
        for before, after in pairs:
            if signature(a, before) != signature(b, after):
                raise ValueError(f"changed protected outline {after} at {w}")
        if w % 100 == 0:
            print(w, len(pairs), flush=True)
    result = dict(
        checked=len(order) * 401,
        count=len(order),
        filtered_count=info["count"],
        protected=digest(previous),
        font=digest(target),
        matched=True,
    )
    store(target.with_suffix(".locked.json"), result)
    print(result, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    verify(p.parse_args().root)
