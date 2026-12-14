"""Choose contextual references before reading their contents in a new style."""

import argparse
import json
from pathlib import Path
from time import monotonic

import numpy as np

from cast_data import Partition, PROBES, cmap
from cast_plan import Plan, version
from print_data import Face
from press import Space
from sources import FACES, ROOT, fonts, hash_of


def price(placed, goal, cost):
    delta = placed - goal
    return np.abs(delta).mean(-1) + 0.48 * np.abs(delta[..., 2:] - delta[..., :2]).mean(-1) + cost


def examples(codes, where, goal, anchors, penalty, available, take=3):
    """Find the first available examples in a stable source-only order.

    Return *global* training indices. Drop the entire query row and mask
    incomplete cases. This also guarantees that the two companions cannot
    be the same row, as all training formulas are distinct.
    """
    out = np.full((len(where), 2, take), -1, dtype="int32")
    for j in (0, 1):
        order = np.argsort(codes[:, j], kind="stable")
        terms = order[available[order]]
        if not len(terms):
            continue
        groups = np.split(terms, np.flatnonzero(np.diff(codes[terms, j])) + 1)
        pick = np.zeros(len(codes), np.int32) - 1
        pick[where] = np.arange(len(where))
        for ids in groups:
            if len(ids) < 2:
                continue
            ok = pick[ids]
            sel = ok[ok >= 0]
            if not len(sel):
                continue
            fee = price(anchors[ids, j][None], goal[sel, j, None], penalty[ids, j][None])
            fee[where[sel, None] == ids[None]] = 1.0e6
            k = np.argsort(fee, axis=1, kind="stable")[:, np.arange(take) % (len(ids) - 1)]
            out[sel, j] = ids[k]
    assert np.all(out != where[:, None, None])
    good = (out >= 0).all((1, 2))
    assert np.all(out[good, 0] != out[good, 1])
    assert np.array_equal(codes[out[good, 0, 0], 0], codes[where[good], 0])
    assert np.array_equal(codes[out[good, 1, 0], 1], codes[where[good], 1])
    return out


def training(root, names=None):
    names = names or FACES["train"]
    folder = root / "cast-guides"
    cfg = json.loads((folder / "config.json").read_text())
    assert cfg["sources"] == version(root)
    assert cfg["meta"] == hash_of(folder / "placement.npz")
    target = root / "cast-episodes"
    target.mkdir(exist_ok=True)
    with np.load(folder / "placement.npz") as z:
        guide = dict(z)
    codes = guide["paths"]
    where = guide["ids"]
    probes = []
    data = []
    source = []
    offset = 0
    t = monotonic()
    verify = Plan(root)
    for k, name in enumerate(names):
        p = root / "cast-bank" / name
        info = json.loads((p / "config.json").read_text())
        assert info["source"]["parts"] == verify.arr.bank.version
        source.append(hash_of(p / "config.json"))
        with np.load(p / "index.npz") as r:
            order = r["ids"]
            valid = r["valid"]
            probes.append(r["probe"][:, :, :, None])
            boxes = r["boxes"]
        slot = np.full(len(codes), -1, dtype="int32")
        slot[order[valid]] = np.flatnonzero(valid)
        present = slot >= 0
        chosen = examples(codes, where, guide["pos"], guide["source"], guide["price"], present)
        ok = np.flatnonzero((chosen >= 0).all((1, 2)) & present[where])
        # Check vectorized ranking against the one-letter inference path.
        use = {verify.letters[i]: int(i + 1) for i in np.flatnonzero(present)}
        for i in ok[::239]:
            c, q, _ = verify.rows[where[i]]
            ref = verify.choices(q, guide["pos"][i], use, c, take=3)
            assert np.array_equal(ref, chosen[i]), (name, c, i, ref, chosen[i])
        ids = where[ok]
        who = chosen[ok]
        self_entry = slot[ids]
        partners = slot[who]
        assert np.all((partners >= 0) & (partners != self_entry[:, None, None]))
        tag = np.array([verify.rows[j][1][0] == "⿱" for j in ids])
        arrays = dict(
            letters=ids,
            tasks=ok.astype("int32"),
            target=self_entry + offset,
            guides=partners + offset,
            box=boxes[partners, np.arange(2)[None, :, None]],
            base=guide["source"][who, np.arange(2)[None, :, None]],
            family=np.full(len(ok), k, dtype="int32"),
            vertical=tag,
        )
        data.append(arrays)
        offset += len(order)
        print(name, len(order), len(ok), round(monotonic() - t, 1), flush=True)
    result = {k: np.concatenate([d[k] for d in data]) for k in data[0]}
    result.update(face_names=np.array(names))
    charts = np.array(probes)
    space = Space.fit(charts, 20)
    space.save(target / "space.npz")
    result["style"] = np.stack([space.encode(x) for x in probes])
    np.savez(target / "train.npz", **result)
    cfg = dict(
        source=source,
        plan=hash_of(folder / "config.json"),
        n=len(result["target"]),
        library=offset,
        names=names,
        probes=PROBES,
        space=hash_of(target / "space.npz"),
        table=hash_of(target / "train.npz"),
    )
    (target / "training.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=1) + "\n")
    print("paired", cfg["n"], offset, round(monotonic() - t, 1), flush=True)


def query_slots(planner, formulas, images, boxes, glyphs, letters):
    # Held-out queries may be in the input font. Deny a probe or context
    # if its glyph ID matches any non-training output.
    blocked = {glyphs[c] for c in letters if c in glyphs}
    if not all(c in glyphs for c in PROBES):
        raise ValueError("書体を測る14字がそろっていません")
    if any(glyphs[c] in blocked for c in PROBES):
        raise ValueError("手本が出力字と同じグリフです")
    available = {c: g for c, g in glyphs.items() if g and g not in blocked}
    choices = []
    use = []
    for j, q in enumerate(formulas):
        take = planner.choices(q, boxes[j], available)
        if take is not None:
            choices.append(take[:, 0])
            use.append(j)
    a = np.asarray(use, np.int32)
    anchors = np.asarray(choices, np.int32).reshape(-1, 2)
    return dict(
        positions=a,
        content=images[a],
        layout=boxes[a],
        letters=anchors,
        base=planner.retina[anchors, np.arange(2)[None, :]],
    )


def observe(book, picks, draw):
    # Read only the 14 fixed probes and the two chosen contexts for a
    # single query. Cache repeated images when processing several queries.
    required = np.unique(picks)
    imgs = {}
    parsed = {}

    def fetch(c):
        if c not in imgs:
            imgs[c] = draw(c)
        if imgs[c] is None or int(imgs[c].sum()) < 1500:
            raise ValueError(c + " の手本が空白です")
        return imgs[c]

    chart = np.stack([fetch(c) for c in PROBES])[..., None]
    for start in range(0, len(required), 32):
        jobs = required[start : start + 32]
        x = [fetch(book.letters[i]) for i in jobs]
        for i, entry in zip(jobs, book.extract(x, jobs), strict=True):
            if entry is None:
                raise ValueError(book.letters[i] + " の部品を分けられません")
            parsed[i] = entry

    def both(row, k):
        return np.stack([parsed[i][k][j] for j, i in enumerate(row)])

    data = dict(
        samples=np.stack([both(r, 0) for r in picks]),
        box=np.stack([both(r, 1) for r in picks]),
        match=np.stack([both(r, 3) for r in picks]),
    )
    return chart, data, imgs, parsed


def prepare(root, split, group):
    """Extract support for each query. Target pages are a separate step."""
    target = root / "cast-episodes" / (group + "-" + split)
    target.mkdir(parents=True, exist_ok=True)
    plan = Plan(root)
    book = Partition(root)
    entries = json.loads((root / "pieces/ids.json").read_text())["splits"]
    held = {c for k in ["val", "test", "gallery"] for c, q, _ in entries[k]} - set(PROBES)
    questions = entries[split]
    usable = [
        r for r in questions if r[0] not in PROBES and min(plan.response.bank.support(r[1])) > 0
    ]
    text = [r[0] for r in usable]
    formula = [r[1] for r in usable]
    data = []
    slots = []
    for i in range(0, len(formula), 24):
        x, y = plan.request(formula[i : i + 24])
        data.append(x)
        slots.append(y)
    images = np.concatenate(data)
    boxes = np.concatenate(slots)
    t = monotonic()
    assert held.isdisjoint(PROBES)
    for name in FACES[group]:
        path = fonts(root)[name]
        gids = cmap(path)
        picks = query_slots(plan, formula, images, boxes, gids, held)
        where = picks["positions"]
        # Require target availability only for applications of the benchmark.
        use = np.array([i for i, j in enumerate(where) if text[j] in gids], np.int32)
        picks = {k: v[use] for k, v in picks.items()}
        where = picks["positions"]
        queries = [text[j] for j in where]
        forms = [formula[j] for j in where]
        source = Face(path)
        chart, data, seen, cache = observe(book, picks["letters"], source.draw)
        assert not set(seen) & held
        assert not set(gids[c] for c in queries) & set(gids[c] for c in seen)
        response = dict(
            queries=np.array(queries),
            formulas=np.array(forms),
            chart=chart,
            vertical=np.array([q[0] == "⿱" for q in forms]),
            read=np.array(sorted(seen)),
            **picks,
            **data,
        )
        np.savez(target / (name + ".npz"), **response)
        print(
            split,
            name,
            len(questions),
            len(queries),
            len(seen),
            round(monotonic() - t, 2),
            flush=True,
        )
    cfg = dict(
        group=group,
        split=split,
        source=plan.version,
        requested=len(questions),
        eligible=len(usable),
        probes=PROBES,
        files={name: hash_of(target / (name + ".npz")) for name in FACES[group]},
    )
    (target / "inputs.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--group", choices=["train", "val", "test", "final"], default="train")
    ap.add_argument("--split", choices=["val", "test", "gallery"], default="test")
    a = ap.parse_args()
    if a.group == "train":
        training(a.root)
    else:
        prepare(**vars(a))
