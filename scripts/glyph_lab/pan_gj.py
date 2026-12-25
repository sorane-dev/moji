"""Merge the accepted 2,709 slots with newly recovered GJ images by identity."""

import argparse
from collections import Counter
from pathlib import Path

import freetype as ft
import numpy as np
from motion_data import curves
from motion_select import unpack as displacements
from pan_plan import digest, read, sources
from pan_shapes import WIDTH, chunk_read, chunk_write, drawing, make, pack
from pan_trace import compile_faces


def approved(root):
    lab = root.parent / "lab2"
    folder = lab / "motion/variable-g"
    index = read(folder / "index.json")
    verified = read(folder / "outlines-1-40.json")
    static = lab / "proof-vertex13/gj-local-preview.otf"
    proof = read(root / "proof2706/font-check.json")
    if (
        verified["source"] != proof["variable"]
        or proof["static"] != digest(static)
        or read(folder / "font.json")["recipe"] != digest(folder / "index.json")
        or verified["bad"]
        or [x["id"] for x in verified["rows"]] != index["ids"]
    ):
        raise ValueError("unpaired approved motion")
    moves = displacements(folder, index["ids"])
    if len(set(index["ids"])) != 2709:
        raise ValueError("bad study identities")
    return ft.Face(str(static)), {
        k: (i, v) for i, (k, v) in enumerate(zip(index["ids"], moves, strict=True))
    }


def build(root, available):
    pan = root / "pan"
    plan = pan / "plan-GJ.json"
    rows = read(plan)["rows"]
    paths = sources(root)
    template, locked = approved(root)
    captures = {}
    for p in sorted((pan / "gj-captures").glob("slice-*.json.gz")):
        doc = chunk_read(p)
        if doc["source"]["source"] != digest(paths["gj"]) or doc["source"]["side"] != 2048:
            raise ValueError("unexpected batch")
        for r in doc["rows"]:
            if r["id"] in captures or r["id"] in locked:
                raise ValueError("duplicate glyph")
            captures[r["id"]] = r
    if not available and len(captures) != 6711:
        raise ValueError("incomplete GJ")
    release = ft.Face(str(paths["Mincho"]), index=1)
    ref = ft.Face(str(paths["gj"]))
    folder = pan / "Mincho/GJ/regular"
    folder.mkdir(exist_ok=True, parents=True)
    counts = Counter()
    for j in range(0, len(rows), WIDTH):
        part = rows[j : j + WIDTH]
        out = folder / f"{j:05}.json.gz"
        if available and any(
            r["gid"] >= 2 and r["id"] not in captures and r["id"] not in locked for r in part
        ):
            continue
        recs = {}
        traces = []
        retry = []
        for r in part:
            i = r["gid"]
            name = r["id"]
            if i < 2:
                recs[i] = dict(
                    gid=i, kind="space" if i else "notdef", loops=[] if i else pack(curves(release, 0))
                )
            elif name in locked:
                slot, delta = locked[name]
                item = curves(template, template.get_char_index(0xF0000 + slot))
                if sum(np.count_nonzero(t == 1) for t, p in item) != len(delta):
                    raise ValueError("unpaired vertex")
                recs[i] = dict(gid=i, kind="approved", loops=pack(item), slot=slot)
            else:
                data = captures[name]
                if data["gid"] != r["ref"]:
                    raise ValueError("mismatched source GID")
                if "path" in data:
                    traces.append((r, data["path"]))
                else:
                    retry.append(r)
        if traces:
            face, gids = compile_faces([p for r, p in traces], 2048)
            for (r, path), gid in zip(traces, gids, strict=True):
                shape = drawing(curves(face, gid))
                if shape:
                    recs[r["gid"]] = dict(gid=r["gid"], kind="vertex13", loops=shape)
                else:
                    retry.append(r)
        if retry:
            for row in make(retry, dict(gj=ref), "Mincho", "GJ"):
                recs[row["gid"]] = row
        batch = [recs[r["gid"]] for r in part]
        if out.exists():
            if chunk_read(out)["rows"] != batch:
                raise ValueError("previous GJ geometry changed")
        else:
            chunk_write(
                out,
                dict(face="GJ", style="Mincho", plan=digest(plan), width=WIDTH, recipe="vertex13+approved"),
                batch,
            )
        counts.update(r["kind"] for r in batch)
    print("GJ", dict(counts), "captured", len(captures), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--available", action="store_true")
    build(**vars(p.parse_args()))
