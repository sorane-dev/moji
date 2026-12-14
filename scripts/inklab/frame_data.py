"""Enclosing ideographs, in-family composition with unseen contents.

All enclosures occur with several contents. The design being tested is how
to place a new inner part, not how to learn an unknown external component.
"""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import numpy as np
import cv2
from fontTools.ttLib import TTFont

from cubic import Contours, samples
from print_data import Face
from sources import ROOT, FACES, CHARS, fonts, hash_of
from pieces_data import STYLES

OP = "⿴⿵⿶⿷⿸⿹⿺"
SHOW = "国図園因団田囚回囲聞閑関閉開間問闘闇闖匠匹医院病痛疲店広庭府底床屋局尾居戻歴房厚庁席虎痒遺迂違語近速進通道遊起超赴逃運連建処風麓"


def forms(root):
    path = root / "sources/IDS.TXT"
    mappings = []
    for font in FACES["content"]:
        with TTFont(fonts(root)[font], fontNumber=0, lazy=True) as f:
            mappings.append({chr(code): f.getGlyphID(k) for code, k in f.getBestCmap().items()})
    ok = set(mappings[0]) & set(mappings[1])
    entries = []
    for s in path.read_text(encoding="utf-8-sig").splitlines():
        if not s.startswith("U+"):
            continue
        code, c, *values = s.split("\t")
        preferred = [v for v in values if "J" in v.partition("$")[2]]
        expression = (preferred or values)[0].removeprefix("^").partition("$")[0]
        if c not in ok or len(expression) != 3 or expression[0] not in OP:
            continue
        if c in expression[1:] or not set(expression[1:]) <= ok:
            continue
        entries.append([c, expression, bool(preferred)])
    return mappings, entries


def partitions(root, seed):
    maps, rows = forms(root)
    banned = [set(), set()]
    seen = [set(), set()]
    labels = [set(), set()]
    byrole = defaultdict(list)
    # Prefer ordinary test characters when two codes are aliases.
    order = sorted(
        rows,
        key=lambda row: (
            row[0] not in CHARS["test"],
            row[0] not in SHOW,
            row[0] not in CHARS["val"],
            row[0],
        ),
    )
    for c, q, j in order:
        pair = [(q[0], m[q[1]], m[q[2]]) for m in maps]
        if any(m[c] in g or p in h for m, g, p, h in zip(maps, labels, pair, seen, strict=True)):
            continue
        byrole[q[:2]].append([c, q, j])
        for m, g, p, h in zip(maps, labels, pair, seen, strict=True):
            g.add(m[c])
            h.add(p)
    a = defaultdict(list)
    rng = np.random.default_rng(seed)
    for key, items in sorted(byrole.items()):
        if len(items) < 10:
            continue
        for c, q, j in items:
            split = (
                "test"
                if c in CHARS["test"]
                else "gallery"
                if c in SHOW + CHARS["show"]
                else "val"
                if c in CHARS["val"]
                else "other"
            )
            if split == "other":
                r = rng.random()
                split = "test" if r < 0.154 else "val" if r < 0.238 else "train"
            a[split].append([c, q, j])
            if split != "train":
                for b, m in zip(banned, maps):
                    b.add(m[c])
    train = [
        (c, q, j)
        for c, q, j in a["train"]
        if not any(m[t] in b for m, b in zip(maps, banned) for t in c + q[1:])
    ]
    count = Counter(q[:2] for c, q, j in train)
    a["train"] = train
    result = {k: [w for w in values if count[w[1][:2]] >= 6] for k, values in a.items()}
    report = {k: dict(Counter(q[:2] for c, q, j in v)) for k, v in result.items()}
    for k in result:
        print(k, len(result[k]), report[k], flush=True)
    assert all(c != q[-1] and c != q[1] for r in result.values() for c, q, j in r)
    # Distinct GID is not sufficient if a second glyph has the same shape.
    for key in FACES["content"]:
        face = Face(fonts(root)[key])

        def check(c):
            return sha256(face.draw(c).tobytes()).digest()

        used = {check(t) for c, q, j in result["train"] for t in c + q[1:]}
        overlap = [c for k in result if k != "train" for c, q, j in result[k] if check(c) in used]
        if overlap:
            raise ValueError("raster aliases " + "".join(overlap))
        copies = [
            (c, q)
            for k in result
            for c, q, j in result[k]
            if check(c) in [check(q[1]), check(q[2])]
        ]
        if copies:
            raise ValueError(f"trivial formula {copies}")
    return dict(
        seed=seed,
        inputs=[
            hash_of(root / "sources/IDS.TXT"),
            *[hash_of(fonts(root)[n]) for n in FACES["content"]],
        ],
        offered=len(rows),
        report=report,
        splits=result,
    )


def boundary(paths):
    return np.vstack(samples(paths))


def rectangle(points):
    return np.r_[points.min(0), points.max(0)]


def mask(loops, n=128):
    img = np.zeros((2 * n, 2 * n), np.uint8)
    if loops:
        integer = [np.rint(p * (2 * n / 128) - 0.5).astype("int32") for p in loops]
        cv2.fillPoly(img, integer, 255)
    return cv2.resize(img, (n, n), interpolation=cv2.INTER_AREA)


def edge(points):
    img = np.zeros((128, 128), np.uint8)
    x, y = points.astype("int32").clip(0, 127).T
    img[y, x] = 1
    return cv2.distanceTransform(1 - img, cv2.DIST_L2, 5)


def comparable(ink):
    x, y, w, h = cv2.boundingRect((ink >= 96).astype(np.uint8))
    if w <= 2 or h <= 2:
        return np.zeros((32, 32), np.float32)
    alpha = cv2.resize(ink[y : y + h, x : x + w], (32, 32), interpolation=cv2.INTER_AREA).astype(
        "float32"
    )
    z = cv2.GaussianBlur(alpha, (5, 5), 1.0)
    z -= z.mean() * 0.67
    return z / np.maximum(1, np.linalg.norm(z))


def dot_count(loops):
    # A categorical alternative for the upper-left detached marks of 辶.
    # This does not classify the target glyph.
    total = 0
    for p in loops:
        x, y, u, v = rectangle(p)
        total += int(u < 43 and v < 62 and v - y > 3)
    return total


def partitions_of(s):
    order = np.argsort(s)
    cuts = set()

    def choose(bits):
        if 0 < sum(bits) < len(bits):
            cuts.add(tuple(map(bool, bits)))

    for size in range(1, len(order)):
        m = np.ones(len(order), bool)
        m[order[:size]] = False
        choose(m)
    for level in (0.44, 0.57, 0.71):
        m = s >= level
        for j in range(len(m)):
            bits = m.copy()
            bits[j] = ~bits[j]
            choose(bits)
    if len(order) <= 5:
        for r in range(1, 2 ** len(order) - 1):
            choose([r & (1 << j) != 0 for j in range(len(order))])
    return sorted(cuts)


def recover(k, loops, s, rank, shell_sig, core_sig):
    # Cross-check the assignment of rings against the isolated witnesses.
    # This is training only. The test answer is neither split nor aligned.
    top = None
    best = -1.0e8
    lengths = np.sqrt(np.asarray(list(map(len, loops))))
    coord = np.vstack(loops)
    for bits in partitions_of(s):
        selected = np.asarray(bits)
        shell = [p for p, c in zip(loops, bits) if c]
        center = [p for p, c in zip(loops, bits) if not c]
        box = rectangle(np.vstack(center))
        outer = rectangle(np.vstack(shell))
        if min(box[2:] - box[:2]) < 3 or min(outer[2:] - outer[:2]) < 27:
            continue
        a = mask(shell)
        b = mask(center)
        if not a.any() or not b.any() or np.minimum(a, b).sum() > 0.02 * min(a.sum(), b.sum()):
            continue
        u = float((comparable(a) * shell_sig).sum())
        v = float((comparable(b) * core_sig).sum())
        p = np.vstack(shell)
        x, y = p.astype("int32").clip(0, 127).T
        agreement = float(rank[y, x].mean())
        margin = (np.where(selected, s - 0.52, 0.52 - s) * lengths).sum() / lengths.sum()
        outside = np.maximum(
            0, rectangle(coord)[2:] - rectangle(coord)[:2] - (outer[2:] - outer[:2])
        )
        score = 0.61 * u + v + 1.15 * margin - 0.003 * outside.sum()
        if score > best:
            best = score
            top = dict(
                id=k,
                rings=np.flatnonzero(selected).tolist(),
                outer=a,
                inner=b,
                box=box.tolist(),
                agreement=agreement,
                shell_score=u,
                inner_score=v,
                dots=dot_count(shell),
            )
    return top


def recurrent(paths, shell_sig, cores):
    """Unsupervised recurrence of whole CFF rings across training glyphs.

    Isolated witnesses may have a stretched 口, 辶, etc. We never assume a
    geometric map from that witness to the actual enclosing form.
    """
    outlines = [samples(u) for u in paths]
    evidence = np.stack([edge(np.vstack(p)) for p in outlines])
    support = np.exp(-np.square(evidence / 2.9)).mean(0)
    n = len(paths)
    bags = []
    for loops in outlines:
        scored = []
        for p in loops:
            x, y = p.astype("int32").clip(0, 127).T
            q = (support[y, x] * n - 1) / max(1, n - 1)
            scored.append(float(q.mean() * 0.56 + np.quantile(q, 0.21) * 0.44))
        bags.append(scored)
    indexes = []
    for k, loops in enumerate(outlines):
        s = np.asarray(bags[k])
        rec = recover(k, loops, s, support, shell_sig, cores[k])
        if rec is not None:
            indexes.append(rec)
    if not indexes:
        raise ValueError("no recurring contours")
    avg = np.mean([p["outer"] for p in indexes], 0)
    for p in indexes:
        a = p["outer"]
        p["similarity"] = float(np.minimum(a, avg).sum() / np.maximum(a, avg).sum())

    def quality(p):
        return (
            p["similarity"]
            + 0.10 * p["agreement"]
            + 0.12 * p["shell_score"]
            + 0.23 * p["inner_score"]
        )

    chosen = max(indexes, key=quality)
    # Low-recurrence cases are omitted from training only. Evaluation keeps
    # every row, including every failure of frame or interior placement.
    return chosen, indexes, quality


def collect(root, db, style):
    marks = Contours(fonts(root)[FACES["content"][STYLES.index(style)]])
    source = Face(fonts(root)[FACES["content"][STYLES.index(style)]])
    grouped = defaultdict(list)
    for c, q, _ in db["splits"]["train"]:
        grouped[q[:2]].append((c, q))
    records = {}
    image = []
    for label, rows in sorted(grouped.items()):
        paths = [marks.read(c) for c, _ in rows]
        core_sigs = [comparable(source.draw(q[2])) for _, q in rows]
        try:
            medoid, all_parts, priority = recurrent(
                paths, comparable(source.draw(label[1])), core_sigs
            )
        except ValueError as e:
            raise ValueError(label) from e

        def info(rec):
            return dict(
                letter=rows[rec["id"]][0],
                inside=rows[rec["id"]][1][2],
                **{k: v for k, v in rec.items() if k not in ("id", "outer", "inner")},
            )

        a = medoid["outer"]
        records[label] = dict(frame=info(medoid), cases=[info(p) for p in all_parts])
        if label == "⿺辶":
            for n in (1, 2):
                options = [rec for rec in all_parts if rec["dots"] == n]
                donor = max(options, key=priority)
                records[label][str(n)] = info(donor)
                print("dots", n, len(options), rows[donor["id"]][0], flush=True)
        image.append(
            np.hstack(
                [
                    source.draw(rows[medoid["id"]][0]),
                    a,
                    medoid["inner"],
                    source.draw(rows[medoid["id"]][1][2]),
                ]
            )
        )
        print(
            style,
            label,
            len(all_parts),
            "/",
            len(rows),
            records[label]["frame"]["letter"],
            round(medoid["similarity"], 3),
        )
    marks.close()
    folder = root / "frames"
    (folder / (style + ".json")).write_text(
        json.dumps(records, ensure_ascii=False, indent=1) + "\n"
    )
    preview = np.vstack(image)
    cv2.imwrite(str(folder / (style + "-recurrent.png")), 255 - preview)


def run(root, seed=183944):
    folder = root / "frames"
    folder.mkdir(exist_ok=True)
    db = partitions(root, seed)
    (folder / "parts.json").write_text(json.dumps(db, ensure_ascii=False, indent=1) + "\n")
    for name in STYLES:
        collect(root, db, name)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--seed", type=int, default=183944)
    run(**vars(p.parse_args()))
