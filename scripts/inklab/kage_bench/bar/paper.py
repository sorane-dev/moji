"""Distinguish a merger of two enclosed white regions from a missing spot.

Use the exact 24px grid of quality-audit, retaining the two-pixel rule
and border flood. Repeat using the real, separately assigned font gids.
Do not export the source font glyphs or their masks.
"""

import argparse
import json
import subprocess
from collections import Counter, defaultdict

import cv2
import numpy as np

from . import FACES, HOME, pack, read, require, stream
from .proof import book
from .survey import LABELS, TTF, VOLUMES


def query(volume, requests, path=None):
    command = [HOME / "masks", path or HOME / TTF[volume]]
    rows = [
        {"key": key, **({"gid": v} if isinstance(v, int) else {"path": v})}
        for key, v in requests.items()
    ]
    q = subprocess.run(
        command,
        text=True,
        capture_output=True,
        check=False,
        input="".join(pack(r) + "\n" for r in rows),
    )
    require(q.returncode == 0, q.stderr[:512])
    result = {}
    for key, line in zip(requests, q.stdout.splitlines(), strict=True):
        item = json.loads(line)
        require(item.pop("key") == key, "wrong image")
        result[key] = item
    return result


def decode(info, side, level=128):
    alpha = np.array(info[str(side)]["alpha"], np.uint8).reshape(side, side)
    n, labels, stats, _ = cv2.connectedComponentsWithStatsWithAlgorithm(
        (alpha < level).astype("B"), 4, cv2.CV_32S, cv2.CCL_WU
    )
    skip = {0, *labels[0], *labels[-1], *labels[:, 0], *labels[:, -1]}
    keys = [
        j
        for j in range(1, n)
        if j not in skip and stats[j, 4] >= max(2, side * side // 2500)
    ]
    table = np.zeros(n, np.int32)
    table[keys] = np.arange(1, 1 + len(keys))
    boxes = [
        [int(a), int(b), int(a + w), int(b + h), int(size)]
        for a, b, w, h, size in stats[keys]
    ]
    if level == 128:
        require(boxes == info[str(side)]["boxes"], "different white regions")
    return alpha, table[labels], boxes


def relate(left, right):
    # Actual pixel intersection. Keep a note of ambiguous changes as well.
    m, n = int(left.max()), int(right.max())
    counts = np.bincount(
        (left * (n + 1) + right).ravel(), minlength=(m + 1) * (n + 1)
    ).reshape(m + 1, n + 1)
    a = counts.sum(axis=1)[1:]
    b = counts.sum(axis=0)[1:]
    overlap = counts[1:, 1:]
    links = 2 * overlap >= np.minimum(a[:, None], b[None, :])
    return {
        "pairs": [
            [int(i + 1), int(j + 1), int(overlap[i, j])]
            for i, j in zip(*np.nonzero(links), strict=True)
        ],
        "lost": (1 + np.flatnonzero(~links.any(1))).tolist(),
        "new": (1 + np.flatnonzero(~links.any(0))).tolist(),
        "joined": (1 + np.flatnonzero(links.sum(0) >= 2)).tolist(),
        "split": (1 + np.flatnonzero(links.sum(1) >= 2)).tolist(),
    }


def compare(old, new, source, side, level=128):
    a, b, boxes = decode(old, side, level)
    p, q, after = decode(new, side, level)
    _, reference, target = decode(source, side, level)
    change = relate(b, q)
    ref = relate(reference, b)
    trial = relate(reference, q)
    x, y = np.nonzero(p != a)
    rect = (
        None
        if not len(x)
        else [int(y.min()), int(x.min()), int(y.max() + 1), int(x.max() + 1)]
    )
    same = not any(change[k] for k in ("lost", "new", "joined", "split"))
    status = "stable" if same else "other"
    if (
        len(change["joined"]) == 1
        and not change["split"]
        and not change["lost"]
        and not change["new"]
    ):
        status = "join"
    elif change["lost"] and not change["joined"]:
        status = "loss"
    elif change["split"] and not change["lost"]:
        status = "split"
    elif change["new"] and not change["lost"]:
        status = "new"
    return {
        "state": status,
        "change": change,
        "rect": rect,
        "sourceBefore": ref,
        "sourceAfter": trial,
        "counts": [len(target), len(boxes), len(after)],
        "before": boxes,
        "after": after,
    }


def series(face, volume, full):
    entries = read(HOME / "inventory.json")["volumes"][volume]["cases"]
    subset = {n: r for n, r in entries.items() if "cuts" in r}
    orig = query(volume, {n: r["key"][0] for n, r in subset.items()})
    feed = {}
    for row in stream(HOME / f"samples{VOLUMES[volume][1]}.jsonl"):
        name = row["name"]
        if name not in subset:
            continue
        (c,) = [q for q in row["cuts"] if FACES[1 + q["weight"]] == face]
        for i, label in enumerate(LABELS):
            source = c["source"].copy()
            if i:
                for m in c["measures"]:
                    prop = m["proposals"][i - 1]
                    if prop["report"]["decision"] == "Changed":
                        source[m["room"]["index"]] = prop["path"]
            feed[name + "~" + label] = " ".join(source)
    trials = query(volume, feed)
    paths = {"engine": {k: {n: trials[n + "~" + k] for n in subset} for k in LABELS}}
    if full:
        for form in ("ttf", "otf"):
            index = read(HOME / f"proofs/{face}-{form}-{volume}.json")["details"]
            ids = {n: index[n]["gid"] for n in subset}
            paths[form] = {
                k: query(volume, ids, book(face, k, volume, form)) for k in LABELS
            }
    return orig, paths


def scan(face, full):
    cv2.setNumThreads(1)
    target = HOME / "paper"
    target.mkdir(exist_ok=True)
    rows = {}
    outcomes = defaultdict(Counter)
    for volume in VOLUMES:
        origin, paths = series(face, volume, full)
        for name, src in origin.items():
            rows[name] = {}
            for form, versions in paths.items():
                old = versions["original"][name]
                result = rows[name][form] = {}
                for label in LABELS[1:]:
                    new = versions[label][name]
                    obj = result[label] = {
                        str(side): compare(old, new, src, side) for side in (24, 128)
                    }
                    obj["smallLevels"] = {
                        str(t): compare(old, new, src, 24, t)["state"]
                        for t in (77, 102, 153)
                    }
                    outcomes[(form, label)][obj["24"]["state"]] += 1
                    if face == "Regular" and form == "engine" and name == "jmj-047991":
                        print(label, obj["24"], flush=True)
                result["pixels"] = {k: versions[k][name]["24"]["alpha"] for k in LABELS}
    print(face, dict(outcomes), flush=True)
    (target / (face + ("" if full else "-engine") + ".json")).write_text(
        pack(rows) + "\n"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("face", choices=FACES)
    p.add_argument("--full", action="store_true")
    a = p.parse_args()
    scan(a.face, a.full)
