"""Separate characters AND type families before constructing training tensors."""

import argparse
import json
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path

import numpy as np
from prepare import LAB, PROBES, SPECIMENS

WITHHELD = {"NotoSansCJK-Medium", "NotoSerifCJK-Medium"}


def split(rows):
    # A character in a different font, or a second name for the very same
    # expanded skeleton, must never become a training example for a test query.
    groups = defaultdict(list)
    for ch, _, strokes in rows:
        groups[json.dumps(strokes, sort_keys=True, separators=(",", ":"))].append(ch)
    assignment = {}
    for chars in groups.values():
        key = min(chars)
        bucket = int(sha256(("moji-optics-1/" + key).encode()).hexdigest()[:8], 16) % 10
        if any(c in PROBES for c in chars):
            part = "probes"
        elif bucket == 0 or any(c in SPECIMENS for c in chars):
            part = "test"
        elif bucket == 1:
            part = "val"
        else:
            part = "train"
        for ch in chars:
            assignment[ch] = part
    return assignment


def build(root):
    samples = root / "samples"
    with (samples / "structure.jsonl").open() as fh:
        scale = np.asarray(json.loads(next(fh)), np.float32)
        rows = [json.loads(line) for line in fh]
    assignment = split(rows)
    assert set(PROBES).issubset(assignment)
    index = {ch: i for i, (ch, _, _) in enumerate(rows)}
    for part in ("train", "val", "test"):
        chars = "".join(ch for ch in index if assignment[ch] == part)
        (root / f"{part}.txt").write_text(chars, encoding="utf-8")

    n = len(rows)
    length = max(len(strokes) for _, _, strokes in rows)
    length = (length + 7) // 8 * 8
    x = np.zeros((n, length, 56), np.float32)
    rel = np.zeros((n, length, length), np.uint8)
    mask = np.zeros((n, length), np.bool_)
    for i, (_, structure, strokes) in enumerate(rows):
        k = len(strokes)
        x[i, :k] = structure["tokens"]
        rel[i, :k, :k] = np.asarray(structure["relations"]).reshape(k, k)
        mask[i, :k] = True
    del rows

    files = sorted(samples.glob("*-*.jsonl"))
    profiles = {}
    conditions, bases, observed, ids, train = [], [], [], [], []
    local = np.zeros((len(files) * n, length, 5), np.float32)
    nominal = np.ones_like(local)
    summary = {"chars": dict(Counter(assignment.values())), "fonts": {}}
    counts = Counter()
    for file in files:
        name = file.stem
        with file.open() as fh:
            profile = profiles[name] = json.loads(next(fh))
            if name in WITHHELD or name.startswith("BIZUD"):
                summary["fonts"][name] = "held-out"
                continue
            cnt = Counter()
            for line in fh:
                ch, inputs, base, target, measurements, pressure = json.loads(line)
                if assignment[ch] in ("test", "probes"):
                    continue
                cnt[assignment[ch]] += 1
                i = index[ch]
                j = len(ids)
                k = len(measurements)
                assert mask[i].sum() == k
                local[j, :k, :2] = measurements
                local[j, :k, 2:] = pressure
                nominal[j, :k, 0] = np.where(
                    x[i, :k, 0] > 0, profile["horizontal"], profile["vertical"]
                )
                nominal[j, :k, 1] = profile["uroko"]
                conditions.append(inputs)
                bases.append(base)
                observed.append(target)
                ids.append(i)
                train.append(assignment[ch] == "train")
            summary["fonts"][name] = dict(cnt)
            counts.update(cnt)

    b, y = np.asarray(bases, np.float32), np.asarray(observed, np.float32)
    delta = y - b
    delta[:, 0] = np.log(y[:, 0] / b[:, 0])
    # A missing complete white run does not specify a gap width.
    delta[:, 7:] *= (y[:, 7:] > 0) & (b[:, 7:] > 0)
    target = np.clip(delta / scale, -3, 3)
    ratio = local[: len(ids)] / np.maximum(nominal[: len(ids)], 1)
    keep = (
        (ratio > [0.46, 0.32, 0.43, 0.43, 0.43])
        & (ratio < [1.48, 1.72, 2.15, 2.15, 2.15])
        & (nominal[: len(ids)] > 0)
    )
    bars = np.log(np.clip(ratio, 0.32, 2.15)) / np.array(
        [0.16, 0.29, 0.25, 0.25, 0.25], np.float32
    )
    train = np.asarray(train, np.bool_)
    for name, count in zip(
        ("stems", "tips", "entry", "middle", "exit"), keep[train].sum(axis=(0, 1))
    ):
        counts[name] = int(count)
    summary["observations"] = dict(counts)
    for key, data in {"profiles": profiles, "split": summary}.items():
        (root / f"{key}.json").write_text(
            json.dumps(data, indent=2, ensure_ascii=False) + "\n"
        )
    np.savez(
        root / "train.npz",
        x=x,
        rel=rel,
        mask=mask,
        cond=np.asarray(conditions, np.float32),
        ids=np.asarray(ids),
        target=target,
        bars=bars,
        keep=keep,
        train=train,
    )
    print(summary["chars"], summary["observations"])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", default=LAB, type=Path)
    build(p.parse_args().root)
