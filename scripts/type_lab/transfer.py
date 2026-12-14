"""Frozen IPAex tests and actual 48/24/16 px measurements after context fitting."""

import argparse
import json
import subprocess
from io import BytesIO
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

import numpy as np
import torch
from fontTools.ttLib import TTFont
from prepare import EVAL_FACES, EXE, LAB, ROOT, digest
from reader import SIZES, Reader, read, render
from refine import insert, snapshot
from report import aggregate, compare
from rhythm import PRESETS, paths, shuffled, summary
from safetensors.torch import load_file
from texture import edges

URL = "https://moji.or.jp/wp-content/ipafont/IPAexfont/IPAexfont00401.zip"
IPAEX = "bcf8374ab3f9672c421120430dd19a51c99f5265cf06fc340d9a661ddfd7974b"
FACES = ("ipaexm", "ipaexg")


def inputs(root):
    raw = root / "sources/ipaex"
    raw.mkdir(exist_ok=True, parents=True)
    archive = raw / "IPAexfont00401.zip"
    if not archive.exists():
        with urlopen(URL, timeout=120) as response:
            content = response.read()
        archive.write_bytes(content)
    if digest(archive) != IPAEX:
        raise ValueError("unexpected IPAex package")
    with ZipFile(archive) as zipfile:
        for name in FACES:
            file = name + ".ttf"
            (raw / file).write_bytes(zipfile.read("IPAexfont00401/" + file))
    _, sources = paths(root)
    return {
        **{name: raw / (name + ".ttf") for name in FACES},
        **{k: sources[k] for k in EVAL_FACES},
    }


def prepare(root):
    files = inputs(root)
    folder = root / "transfer"
    folder.mkdir(exist_ok=True, parents=True)
    selected = shuffled(root, "test")
    extra = shuffled(root, "additional")
    both = folder / "both.txt"
    both.write_text(selected.read_text() + extra.read_text())

    def run(cmd, *args):
        subprocess.run(
            [EXE, cmd, "--dict", root / "dictionary.json", *args],
            cwd=ROOT,
            check=True,
            stdout=subprocess.DEVNULL,
        )

    for name in FACES:
        mincho = name == "ipaexm"
        profile = folder / (name + ".json")
        profile.write_bytes(
            subprocess.check_output(
                [
                    EXE,
                    "sample",
                    "--dict",
                    root / "dictionary.json",
                    "--font",
                    files[name],
                    *(["--mincho"] if mincho else []),
                ],
                cwd=ROOT,
            )
        )
        run(
            "score",
            "--chars",
            both,
            "--out",
            folder / "scores",
            "--genre",
            "mincho" if mincho else "gothic",
            files[name],
        )
        run(
            "draw",
            "--profile",
            profile,
            "--chars",
            root / "jis.txt",
            "--font-only",
            "--out",
            folder / name,
        )
    run(
        "rhythm",
        "--chars",
        selected,
        "--out",
        folder / "test",
        "--evaluate",
        PRESETS / "rhythm.safetensors",
        "--specimens",
        *files.values(),
    )
    run(
        "rhythm",
        "--chars",
        extra,
        "--out",
        folder / "extra",
        "--evaluate",
        PRESETS / "rhythm.safetensors",
        *[files[n] for n in FACES],
    )


def separation(left, right):
    # Pairs form a cyclic string, one neighbour at each end. The reader's
    # 16/24 px rasters have already been repeated to a 48x48 grid.
    width = np.minimum(left + np.roll(right, -1, axis=0), 24)
    return np.partition(width, 11, axis=-1)[:, :12].mean(-1) * (200 / 48)


def discrepancy(actual, proposed, vertical):
    if vertical:
        actual = actual.swapaxes(-1, -2)
        proposed = proposed.swapaxes(-1, -2)
    a, b = edges(actual)
    l, r = edges(proposed)
    truth = separation(b, a)
    return 0.5 * (
        np.abs(separation(r, a) - truth) + np.roll(np.abs(separation(b, l) - truth), 1)
    )


@torch.inference_mode()
def verify(root, device):
    folder = root / "transfer"
    files = inputs(root)
    base = root / "reader"
    classifier = base / "reader.safetensors"
    labels = (root / "common.txt").read_text()
    chars = (root / "rhythm/test.txt").read_text()
    extra = (root / "rhythm/additional.txt").read_text()
    assert (
        len(chars) == 633 and len(extra) == 3695 and not set(chars).intersection(extra)
    )
    net = Reader(len(labels)).to(device)
    net.load_state_dict(load_file(classifier))
    net.eval()
    y = torch.tensor([labels.index(c) for c in chars], device=device)
    results = {
        "ipaex": IPAEX,
        "reader": digest(classifier),
        "dictionary": digest(root / "dictionary.json"),
        "model": digest(PRESETS / "optics.safetensors"),
        "rhythm": digest(PRESETS / "rhythm.safetensors"),
        "queries": digest(root / "rhythm/test.txt"),
        "additional": digest(root / "rhythm/additional.txt"),
        "scores": {},
        "fitting": {},
        "strikes": {},
    }
    for task, text in (("test", chars), ("extra", extra)):
        optical = []
        fitted = []
        chosen = set(text)
        results["scores"][task] = {}
        results["fitting"][task] = {}
        for name in FACES:
            records = []
            for line in (
                (folder / "scores" / (name + ".jsonl")).read_text().splitlines()
            ):
                c, _, m, t, v = json.loads(line)
                if c in chosen:
                    records.append({k: compare(r, m, t) for k, r in v.items()})
            trials = [
                json.loads(s)
                for s in (folder / task / (name + ".jsonl")).read_text().splitlines()
            ]
            assert len(records) == len(text) == len(trials)
            results["scores"][task][name] = aggregate(records)
            results["fitting"][task][name] = summary(trials)
            optical.extend(records)
            fitted.extend(trials)
        results["scores"][task]["both"] = aggregate(optical)
        results["fitting"][task]["both"] = summary(fitted)
    observations = {}
    for name, path in files.items():
        src = (folder / name if name in FACES else base / name / "flow") / "proof.ttf"
        ref = render(path, chars, SIZES)
        orig = render(src, chars, SIZES)
        location = folder / "test" / name
        records = [
            json.loads(s)
            for s in (folder / "test" / (name + ".jsonl")).read_text().splitlines()
        ]
        assert "".join(r[0] for r in records) == chars
        for direction in ("initial", "horizontal", "vertical"):
            # Keep all other glyphs in the exported TTF. The initial re-insertion
            # must reproduce the original strikes, down to the last pixel.
            with TTFont(
                src, recalcBBoxes=False, recalcTimestamp=False, lazy=True
            ) as font:
                insert(font, location / direction, chars)
                view = render(BytesIO(snapshot(font)), chars, SIZES)
            if direction == "initial":
                if not np.array_equal(view, orig):
                    raise ValueError(f"{name} baseline changed")
                continue
            for i, n in enumerate(SIZES):
                metrics = []
                for strike in (orig[i], view[i]):
                    _, answer = read(net, torch.as_tensor(strike, device=device), y)
                    metrics.append(
                        (
                            discrepancy(ref[i], strike, direction == "vertical"),
                            answer[:, 0] == y.cpu().numpy(),
                        )
                    )
                observations[name, direction, n] = np.stack(
                    [v for pair in metrics for v in pair]
                )
        print("strikes", name, flush=True)
    for group, faces in (
        ("ipaex", FACES),
        ("eight", EVAL_FACES),
        ("biz", EVAL_FACES[4:]),
    ):
        by_dir = results["strikes"][group] = {}
        for direction in ("horizontal", "vertical"):
            by_dir[direction] = {}
            for n in SIZES:
                before, a, after, b = np.concatenate(
                    [observations[k, direction, n] for k in faces], axis=1
                )
                info = {
                    "n": len(before),
                    "mae": [round(float(e.mean()), 6) for e in (before, after)],
                    "recognized": [int(e.sum()) for e in (a, b)],
                    "gained": int((b > a).sum()),
                    "lost": int((a > b).sum()),
                }
                by_dir[direction][n] = info
                print(group, direction, n, info, flush=True)
    (folder / "results.json").write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=LAB)
    p.add_argument("--reuse", action="store_true")
    p.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    args = p.parse_args()
    if args.device == "cpu":
        torch.set_num_threads(6)
    if not args.reuse:
        prepare(args.root)
    verify(args.root, args.device)
