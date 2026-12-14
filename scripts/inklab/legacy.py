"""Re-render the earlier KAGE proofs. This is a separate scoring step.

None of these files can enter the generators. The requested letters and
canvas are the same as in score_press.py, the input budgets are different.
"""

import argparse
import hashlib
import json
from pathlib import Path
import numpy as np

from identity import Retrieval
from print_data import Face, indices, matrix
from metrics import compare, summarize, optical
from sources import ROOT, CHARS, FACES

FONTS = [k for k in FACES["test"] if k.startswith("BIZUD")]
METHODS = ["standard", "probes", "flow"]


def run(root, legacy):
    chars = CHARS["test"]
    assert len(chars) == 633
    ids = indices(chars)
    folder = root / "legacy"
    folder.mkdir(exist_ok=True)
    book = {}
    summary = {}
    reader = Retrieval(root)
    for name in FONTS:
        record = {}
        ref = matrix(root, name)[ids, ..., 0]
        base = legacy / "reader" / name
        images = {}
        file_info = {}
        for method in METHODS:
            path = base / method / "proof.ttf"
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            audit = path.with_name("test.npz")
            if audit.is_file():
                with np.load(audit) as info:
                    assert info["sha"].item() == digest
            face = Face(path, 128)
            file_info[method] = dict(sha256=digest, ascent=face.ascent)
            strokes = [face.draw(ch) for ch in chars]
            if any(im is None for im in strokes):
                raise ValueError(f"absent glyph in {path}")
            images[method] = np.stack(strokes)
        for key in FACES["content"]:
            images[key] = matrix(root, key)[ids, ..., 0]
        for method, ink in images.items():
            v = compare(ink, ref, stem=True) | optical(ink, ref) | reader.top(ink, chars)
            record[method] = summarize(v)
            book.setdefault(method, []).append(v)
        print(
            name,
            {
                k: [round(v[t], 3) for t in ("iou", "combined", "area_pp", "retrieve")]
                for k, v in record.items()
            },
            flush=True,
        )
        summary[name] = dict(results=record, files=file_info)
        np.savez_compressed(folder / (name + ".npz"), **images, ids=ids)
    aggregate = {
        k: summarize({key: np.concatenate([r[key] for r in rows]) for key in rows[0]})
        for k, rows in book.items()
    }
    (folder / "summary.json").write_text(
        json.dumps(
            dict(chars=chars, per_face=summary, pooled=aggregate), indent=1, ensure_ascii=False
        )
        + "\n"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--legacy", type=Path, default=Path("work/type-lab"))
    run(**vars(p.parse_args()))
