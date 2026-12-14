"""Score reconstructed CFF outlines in exactly the same em and glyph split."""

import argparse
import json
from pathlib import Path
import time
import numpy as np
from PIL import Image

from sources import ROOT, FACES, fonts, hash_of
from cubic import Contours, build_otf
from letter import raster
from fontout import credits
from print_data import REF, KREF, matrix, indices, Face
from prior import to_mask
from press import load_press, generate
from press_proof import project_group, profiles
from score_press import report
from ink_budget import Budget, mass


def trial(root, split, name, model, books, source, out, method, full, limit, mixed):
    table = json.loads((source / (name + ".json")).read_text())
    text = table["chars"]
    chosen = np.arange(len(text))
    if mixed:
        chosen = np.flatnonzero([ord(c) < 0x3400 for c in text])
    if limit and not mixed:
        kanji = [i for i, t in enumerate(text) if ord(t) >= 0x3400]
        chosen = np.r_[
            np.linspace(0, len(kanji) - 1, min(len(kanji), limit), dtype=int),
            np.arange(len(kanji), len(text)),
        ]
    chars = "".join(text[i] for i in chosen)
    idx = indices(chars)
    key = "mixed" if mixed else "refined"
    amount = len(REF + KREF) if mixed else len(REF)
    code = np.asarray(table["params"][key], "float32")
    refs = np.array(matrix(root, name)[:amount])
    assert not (idx < amount).any()
    bases = np.stack([matrix(root, k)[:amount] for k in FACES["content"]], 1)
    modes = profiles(model, bases, refs, code)
    x = np.stack([matrix(root, k)[idx] for k in FACES["content"]], 1)
    pred, _, flow = generate(model, x, code, details=True)

    def paths(j, k):
        return books[k].read(chars[j])

    methods = (
        [
            "control",
            "net",
            "warp",
            "guided",
            "adapt",
            "soft",
            "rigid",
            "mass",
            "equal",
            "profile",
            "balance",
            "budget",
        ]
        if full
        else list(dict.fromkeys(["control", "warp", method]))
    )
    scripts = [int(ord(c) < 0x3400) for c in chars]
    amount, constant = Budget(root, bases, refs).choose(x, scripts)
    output, blend = project_group(paths, x, modes, scripts, pred, flow, methods, amount)
    frames = {key: to_mask(pred), "blend": to_mask(blend)}
    if not mixed and method == "budget":
        # Same data, same ink budget, same correction model. Only the
        # contour prior changes, testing visual overlap against terminal cues.
        if modes[0].nearest != modes[0].anchor:
            alternative = profiles(model, bases, refs, code, "overlap")
            other, _ = project_group(paths, x, alternative, scripts, pred, flow, (method,), amount)
            frames["overlap"] = raster(other[method])
    archive = {}
    with np.load(source / (name + ".npz")) as v:
        if np.abs(v[key][chosen].astype("int32") - frames[key]).max() > 1:
            raise ValueError(f"predictor changed since the field run {name}")
    for variant, loops in output.items():
        if variant == method and not limit and split != "final":
            folder = out / "fonts" / name
            label = "Ink Lab Proof " + str(FACES[split].index(name) + 1).zfill(2)
            notices = credits([fonts(root)[f] for f in [*FACES["content"], name]], folder)
            file = folder / "InkLabProof.otf"
            file.write_bytes(
                build_otf({ord(c): q for c, q in zip(chars, loops, strict=True)}, label, notices)
            )
            face = Face(file)
            frames[variant] = np.stack([face.draw(c) for c in chars])
            archive = dict(path=str(file.relative_to(root)), sha256=hash_of(file))
        else:
            frames[variant] = raster(loops)
    if not mixed and method == "budget":
        frames.setdefault("overlap", frames[method])
    ref = matrix(root, name)[idx, ..., 0]
    metrics = report(name, chars, frames, ref)
    errs = {}
    for part in (0, 1):
        mask = np.array(scripts) == part
        if mask.any():
            errs[["kanji", "kana"][part]] = {
                k: float(np.mean(np.abs(v[mask] - mass(ref)[mask])) * 100 / 16384)
                for k, v in [("uniform", constant), ("estimated", amount)]
            }
    np.savez_compressed(out / (name + ".npz"), idx=idx, amount=amount, constant=constant, **frames)
    select = np.linspace(0, len(idx) - 1, 8, dtype=int)
    images = [x[:, modes[0].anchor, ..., 0], *frames.values(), ref]
    im = np.vstack([np.hstack(a[select]) for a in images])
    Image.fromarray(255 - im).save(out / (name + ".png"))
    info = dict(
        chars=chars,
        profiles=[t.description() for t in modes],
        metrics=metrics,
        areas=errs,
        archive=archive,
        style=key,
    )
    (out / (name + ".json")).write_text(json.dumps(info, ensure_ascii=False, indent=1) + "\n")
    return info


def run(a):
    root = a.root
    source = root / ("press-" + a.split)
    out = a.out or root / (("press-mixed-" if a.mixed else "press-proof-") + a.split)
    out.mkdir(exist_ok=True, parents=True)
    tic = time.monotonic()
    books = [Contours(fonts(root)[v]) for v in FACES["content"]]
    model = load_press(root / "press", a.device)[0]
    summary = {}
    for name in FACES[a.split]:
        if a.names and name not in a.names:
            continue
        cache = out / (name + ".json")
        if cache.exists() and a.reuse:
            info = json.loads(cache.read_text())
        else:
            info = trial(
                root, a.split, name, model, books, source, out, a.method, a.all, a.limit, a.mixed
            )
        summary[name] = info
        print(
            "prior, reliance",
            [(v["anchor"], round(v["reliance"], 2)) for v in info["profiles"]],
            round(time.monotonic() - tic, 2),
            flush=True,
        )
    for book in books:
        book.close()
    (out / "summary.json").write_text(
        json.dumps(dict(method=a.method, faces=summary), ensure_ascii=False, indent=1) + "\n"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--split", default="val", choices=["val", "test", "final"])
    p.add_argument("--device", default="cpu")
    p.add_argument("--names", nargs="+")
    p.add_argument("--out", type=Path)
    p.add_argument(
        "--method",
        default="budget",
        choices=[
            "net",
            "warp",
            "guided",
            "adapt",
            "soft",
            "rigid",
            "mass",
            "equal",
            "profile",
            "balance",
            "budget",
        ],
    )
    p.add_argument("--mixed", action="store_true")
    p.add_argument("--all", action="store_true")
    p.add_argument("--reuse", action="store_true")
    p.add_argument("--limit", type=int, default=0)
    a = p.parse_args()
    if a.limit and not a.out:
        p.error("use --out with --limit")
    run(a)
