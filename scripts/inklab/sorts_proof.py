"""Print the generated test blocks. Measure the actual font, including GSUB."""

import argparse
from collections import Counter
from io import BytesIO
import json
from pathlib import Path
import time

import cv2
from fontTools.ttLib import TTFont
import numpy as np
from PIL import Image

from metrics import topology
from recognize import make_reader
from repeated_ink import load, clean
from sorts import Fount
from sorts_data import ROOT
from sorts_font import font, proof, verify
from sorts_score import evaluate, per_type
from sources import hash_of


def groups(items, upto=52):
    counter = Counter()
    bundle = []
    for item in items:
        if counter[item["text"]] >= 20 or len(bundle) >= upto:
            yield bundle
            bundle = []
            counter.clear()
        bundle.append(item)
        counter[item["text"]] += 1
    if bundle:
        yield bundle


def prove(items, detail, threshold, cache):
    # Only the combined form is scored. Fallback glyphs in these temporary
    # test fonts are inexpensive, identical fixtures. Released fonts use
    # separately generated single-character designs.
    placeholder = np.zeros((64, 64), "uint8")
    placeholder[8:56, 24:40] = 180
    out = []
    cache.mkdir(exist_ok=True, parents=True)
    for i, rows in enumerate(groups(items)):
        part = cache / f"{i:04d}.npz"
        if part.is_file():
            with np.load(part) as z:
                out.extend(zip(z["big"], z["small"], z["points"], z["edge"]))
            continue
        start = len(out)
        extras = [
            dict(ink=placeholder, text=c, body=1)
            for c in sorted(set("".join(r["text"] for r in rows)))
        ]
        blob, _ = font(rows + extras, detail=detail, threshold=threshold)
        stack = verify(blob, rows + extras)
        with TTFont(BytesIO(blob)) as f:
            for r, g in zip(rows, stack):
                name = r["glyph"]
                assert g["vertical"][0]["name"] == name
                assert g["vertical"][0]["dy"] == -1000 * r["body"]
                height = 64 * len(r["text"])
                stamps = []
                for size in [64, 24]:
                    stamp = proof(blob, r["text"], size, True, r["set"])
                    assert stamp.shape == (size * r["body"], size)
                    # Undo length compression only to query the same independent reader.
                    stamps.append(cv2.resize(stamp, (64, height), interpolation=cv2.INTER_LINEAR))
                glyph = f["glyf"][name]
                edge = int(
                    glyph.xMin < 0
                    or glyph.xMax > 1000
                    or glyph.yMax > 880
                    or glyph.yMin < 880 - 1000 * r["body"]
                )
                out.append((stamps[0], stamps[1], len(glyph.coordinates), edge))
        big, small, points, edge = map(np.asarray, zip(*out[start:]))
        tmp = part.with_suffix(".part.npz")
        np.savez(tmp, big=big, small=small, points=points, edge=edge)
        tmp.replace(part)
    return tuple(map(np.asarray, zip(*out)))


def run(a):
    root = a.root
    reader, _ = make_reader(root / "flex-reader", "cpu")
    book = Fount(root / "sorts")
    prior = load(root)
    folder = root / ("sorts-" + a.split)
    output = root / ("sorts-proof-" + a.split)
    output.mkdir(parents=True, exist_ok=True)
    stats = {}
    keys = []
    t = time.monotonic()
    report = dict(
        threshold=a.threshold,
        detail=a.detail,
        split=a.split,
        recurring=hash_of(root / "recurring/model.safetensors"),
    )
    for n in (2, 3):
        if not (folder / f"{n}-audit.npz").exists() and a.provisional:
            break
        with np.load(folder / f"{n}-audit.npz") as z:
            y = z["y"]
            b = z["b"]
            words = z["text"]
        keys.extend(words)
        with np.load(folder / f"{n}-joint.npz") as z:
            assert np.array_equal(y, z["y"])
            joint = z["ink"]
        common, _ = clean(prior, joint)
        audit = dict(y=y, b=b, words=words)
        base = joint >= a.threshold
        target = np.asarray([topology(x) for x in base])
        fields = dict(input=joint, common=common)
        for name, ink in list(fields.items()):
            rows = [
                dict(ink=x, text=str(word), body=int(h + n - 2))
                for x, word, h in zip(ink, words, b, strict=True)
            ]
            from hashlib import sha256

            key = sha256(
                ink.tobytes()
                + b.tobytes()
                + words.tobytes()
                + str((a.detail, a.threshold)).encode()
            )
            for file in ["curves.py", "sorts_font.py", "mask_vector.py", "fontout.py"]:
                key.update(Path(__file__).with_name(file).read_bytes())
            big, small, points, edge = prove(
                rows, a.detail, a.threshold, output / "cache" / key.hexdigest()
            )
            fields[name + "64"] = big
            fields[name + "24"] = small
            audit[name + "_points"] = points
            audit[name + "_overflow"] = edge
        for name, ink in fields.items():
            m, _ = evaluate(ink, y, book, reader, y)
            mask = ink >= (128 if name[-1].isdigit() else a.threshold)
            structure = np.asarray([topology(x) for x in mask])
            result = dict(
                full=m["ok"].all(1),
                read=m["read"].all(1),
                bridge=m["line"][:, :, 0].mean(1),
                contours=structure.sum(1),
                parts=structure[:, 0],
                holes=structure[:, 1],
                mismatch=(target != structure).any(1),
                ink=m["ink"],
                iou=(mask & base).sum((1, 2)) / np.maximum(1, (mask | base).sum((1, 2))),
            )
            if name.endswith("64"):
                result["points"] = audit[name[:-2] + "_points"]
                result["overflow"] = audit[name[:-2] + "_overflow"]
            for k, v in result.items():
                stats.setdefault(name, {}).setdefault(k, []).extend(v)
            audit[name + "_top"] = m["top"]
            audit[name + "_bridge"] = m["line"][:, :, 0]
            audit[name + "_ink"] = ink
            print(
                n,
                name,
                round(float(result["full"].mean()), 4),
                round(time.monotonic() - t, 1),
                flush=True,
            )
        np.savez_compressed(output / f"{n}-audit.npz", **audit)
        pic = np.vstack([np.hstack(v[:16]) for v in fields.values()])
        Image.fromarray(255 - pic).save(output / f"{n}-panel.png")
    if a.provisional:
        return
    report["all"] = {
        name: {k: per_type(keys, v) for k, v in s.items()} for name, s in stats.items()
    }
    for name in stats:
        r = report["all"][name]
        print(name, " ".join(f"{k}={v['mean']:.5f}" for k, v in r.items()), flush=True)
    report["vs_input"] = {
        name: {
            k: per_type(keys, np.asarray(s[k], float) - np.asarray(v, float))
            for k, v in stats["input"].items()
        }
        for name, s in stats.items()
        if name != "input"
    }
    (output / "summary.json").write_text(json.dumps(report, indent=1) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument(
        "--provisional",
        action="store_true",
        help="populate the proof cache while the remaining samples run",
    )
    p.add_argument("--threshold", type=int, default=106)
    p.add_argument("--detail", type=float, default=1.0)
    p.add_argument("--split", choices=["val", "test", "smoke"], default="test")
    run(p.parse_args())
