"""Evaluate the optional 16 px contrast adjustments with a separate reader."""

import argparse
import json
import subprocess
from io import BytesIO
from pathlib import Path

import numpy as np
import torch
from fontTools.ttLib import TTFont
from prepare import EXE, LAB, ROOT, digest
from reader import EVAL_FACES, SIZES, Reader, evaluation_chars, read, render
from refine import insert, snapshot
from safetensors.torch import load_file


def assess(args):
    root = args.root
    run = root / "reader"
    directory = root / "screen16"
    codes = (root / "common.txt").read_text()
    text = run / "queries.txt"
    chars = evaluation_chars(root)
    assert text.read_text() == chars
    labels = torch.tensor([codes.index(c) for c in chars])
    net = Reader(len(codes))
    weights = run / "reader.safetensors"
    net.load_state_dict(load_file(weights))
    net.eval()
    report = {
        "size": 16,
        "queries": digest(text),
        "reader": digest(weights),
        "generator": digest(ROOT / "presets/type-lab/optics.safetensors"),
        "faces": {},
    }
    all_rows = []
    for face in EVAL_FACES:
        out = directory / face
        if not args.reuse:
            subprocess.run(
                [
                    EXE,
                    "draw",
                    "--chars",
                    text,
                    "--dict",
                    root / "dictionary.json",
                    "--face",
                    face,
                    "--screen-size",
                    "16",
                    "--font-only",
                    "--out",
                    out,
                ],
                cwd=ROOT,
                check=True,
            )
        data = json.loads((out / "screen.json").read_text())
        assert data["size"] == 16
        edits = json.loads((out / "proof.json").read_text())["edits"]
        base = run / face / "flow"
        with np.load(base / "test.npz") as ref:
            assert (
                str(ref["sha"]) == digest(base / "proof.ttf")
                and str(ref["queries"]) == report["queries"]
            )
            original = ref["x"]
        fixed = [i for i, c in enumerate(chars) if c not in edits]
        with TTFont(
            base / "proof.ttf", recalcTimestamp=False, recalcBBoxes=False, lazy=True
        ) as font:
            # Check that replacing all unmodified glyphs alone has zero effect.
            insert(font, out, "".join(chars[i] for i in fixed))
            assert np.array_equal(
                render(BytesIO(snapshot(font)), chars, SIZES), original
            )
            insert(font, out, edits)
            candidate = render(BytesIO(snapshot(font)), chars, SIZES)
        # Changing some glyphs may also change the auto-hinter's reference
        # measurements. Count that effect separately for unchanged outlines.
        changed = np.any(original[:, fixed] != candidate[:, fixed], axis=(2, 3))
        rows = []
        for c in chars:
            sample = data["samples"][c]
            rates = []
            for key in ["before", "after"]:
                obs = sample[key]
                rates.extend(
                    k / max(1, n)
                    for k, n in zip(obs["low"], obs["tested"], strict=True)
                )
            x, y = sample["ink"]
            rows.append([float(c in edits), *rates, abs(x - y)])
        for i in range(len(SIZES)):
            for imgs in [original, candidate]:
                _, top = read(net, torch.as_tensor(imgs[i]), labels)
                for row, right in zip(rows, top[:, 0] == labels.numpy(), strict=True):
                    row.append(int(right))
        report["faces"][face] = summary(rows)
        for i, n in enumerate(SIZES):
            report["faces"][face][n]["unchanged_raster_changes"] = int(changed[i].sum())
        print(face, report["faces"][face], flush=True)
        all_rows += rows
    report["all"] = summary(all_rows)
    print("all", report["all"], flush=True)
    (directory / "results.json").write_text(json.dumps(report, indent=2) + "\n")


def summary(rows):
    x = np.asarray(rows)
    stats = {
        "cases": len(rows),
        "adjusted": int(x[:, 0].sum()),
        "mean_absolute_ink_change": round(float(x[:, 5].mean()), 6),
    }
    for lo, key in [(1, "before"), (3, "after")]:
        stats[key] = [round(float(v), 6) for v in x[:, lo : lo + 2].mean(0)]
    for i, n in enumerate(SIZES):
        a, b = x[:, 6 + i * 2 : 8 + i * 2].astype(bool).T
        stats[n] = {
            "correct": [int(a.sum()), int(b.sum())],
            "lost": int((a & ~b).sum()),
            "gained": int((b & ~a).sum()),
        }
    return stats


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=LAB)
    p.add_argument("--reuse", action="store_true")
    torch.set_num_threads(5)
    assess(p.parse_args())
