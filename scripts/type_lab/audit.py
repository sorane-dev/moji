"""Check the actual TrueType output and index recognition disagreements for review."""

import argparse
import json
from pathlib import Path

import numpy as np
import torch
from prepare import LAB, digest
from reader import SIZES, Reader, read, render
from safetensors.torch import load_file

FACES = {"Mincho": "NotoSerifCJK-Regular", "Gothic": "NotoSansCJK-Regular"}


def audit(args):
    root, device = args.root, args.device
    reader = root / "reader" / "reader.safetensors"
    chars = (root / "common.txt").read_text()
    labels = torch.arange(len(chars), device=device)
    net = Reader(len(chars)).to(device)
    net.load_state_dict(load_file(reader))
    report = {"reader": digest(reader), "classes": len(chars), "fonts": {}}
    items = []
    jis = (root / "jis.txt").read_text()
    for style, face in FACES.items():
        path = root / "fonts" / ("MojiDraft-" + style + ".ttf")
        details = json.loads(
            (root / "fonts" / style.lower() / "proof.json").read_text()
        )
        # Render the additional kanji too, but never assign labels outside
        # the reader's repertoire. render() rejects empty bitmap strikes.
        known = set(chars)
        unique = chars + "".join(c for c in jis if c not in known)
        assert len(set(unique)) == len(unique) == 10050
        images = render(path, unique, SIZES)
        stats = {
            "face": face,
            "sha256": digest(path),
            "rendered": len(unique),
            "ttf": details["ttf"],
            "raster": details["raster"],
            "scores": {},
        }
        flagged = set()
        for n, images_at_size in zip(SIZES, images, strict=True):
            x = torch.as_tensor(images_at_size[: len(chars)], device=device)
            score, top = read(net, x, labels)
            stats["scores"][n] = score
            for i in np.flatnonzero(top[:, 0] != np.arange(len(chars))):
                j = top[i, 0]
                items.append([style, chars[i], chars[j], n])
                flagged.add(chars[i])
        stats["flagged"] = len(flagged)
        print(style, stats["scores"], "flagged", len(flagged), flush=True)
        report["fonts"][style] = stats
    report["disagreements"] = items
    (root / "fonts" / "audit.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    p.add_argument("--root", type=Path, default=LAB)
    args = p.parse_args()
    if args.device == "cpu":
        torch.set_num_threads(6)
    audit(args)
