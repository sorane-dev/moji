"""Read sealed predictions; count errors per query, including the embarrassing ones."""

from argparse import ArgumentParser
import json
from pathlib import Path
from time import monotonic

import numpy as np

from compose_proof import BIZ, CUTS, read
from identity import Retrieval
from metrics import compare, optical, summarize, interval
from print_data import Face, indices, matrix, coverage
from sources import ROOT, CHARS, hash_of
from structure import spatial


def render(folder, meta, chars):
    file = folder / meta["file"]
    if meta["sha"] != hash_of(file):
        raise ValueError(f"changed output {file}")
    face = Face(file)
    return np.stack([face.draw(c) for c in chars])


def frames(root, out, meta, split, face, baseline=True):
    target = meta["fonts"][face]
    folder = out / face
    chars = meta["chars"]
    rows = indices(chars)
    mask = coverage(root, [face])[0, rows]
    text = "".join(c for i, c in enumerate(chars) if mask[i])
    all_rows = rows[mask]
    results = {k: render(folder, v, text) for k, v in target["cff"].items()}
    if "sha" in target:
        src = folder / "network.npz"
        assert target["sha"] == hash_of(src)
        with np.load(src) as z:
            results["network"] = z["raw"][mask]
    if baseline:
        if face in BIZ and split == "test":
            with np.load(root / "legacy" / (face + ".npz")) as z:
                assert np.array_equal(z["ids"], rows)
                results["kage"] = z["flow"][mask]
        path = root / ("press-proof-" + split) / (face + ".npz")
        if path.is_file():
            with np.load(path) as z:
                positions = dict(zip(z["idx"], range(len(z["idx"])), strict=True))
                index = [positions[r] for r in all_rows]
                results["intact"] = z["budget"][index]
    results["target"] = matrix(root, face)[all_rows, ..., 0]
    return text, mask, results


class Audit:
    def __init__(self, root, split):
        self.reader = Retrieval(root) if split == "test" else None
        if self.reader is not None:
            from blocks import load_weights
            from score_style import select
            from style_rank import Reader, GALLERY, prototypes
            import torch

            file = root / "style-rank/model.safetensors"
            assert not set(GALLERY[:-2]) & set(read(file.with_name("config.json"))["faces"])
            self.net = load_weights(Reader(), file, "cpu").to(memory_format=torch.channels_last)
            self.refs = select(root)
            self.prototypes = prototypes(self.net, root, GALLERY, self.refs)

    def measure(self, name, text, frame, target):
        v = compare(frame, target, stem=True) | optical(frame, target)
        ext = [spatial(a >= 128, b >= 128) for a, b in zip(frame, target, strict=True)]
        v.update({k: np.asarray([r[k] for r in ext]) for k in ext[0]})
        if self.reader is not None:
            from style_rank import features, GALLERY
            from score_style import outcomes

            v.update(self.reader.top(frame, text))
            v["legible_shape"] = v["retrieve"] & ~v["gap_error"]
            if name in GALLERY:
                score = features(self.net, frame) @ self.prototypes.T
                out = outcomes(score, GALLERY.index(name))
                v.update({"style_" + k: x for k, x in out.items() if k != "winner"})
        return v


def subsets(data):
    n = len(data["chars"])
    exact = np.array(data["direct"])
    group = dict(all=np.ones(n, bool), direct=exact, special=~exact)
    if "styles" in data:
        available = np.ones(n, bool)
        traced = np.zeros(n, bool)
        for key in CUTS:
            record = data["styles"][key]
            use = np.zeros(n, bool)
            use[record["strong_indices"]] = True
            traced[record["traced"]] = True
            available &= use
        group.update(curves=~traced & exact)
        if available.any():
            group.update(pair=available, others=~available)
        if data["recipe"] == "named":
            chosen = np.any([data["styles"][k]["chosen"] for k in CUTS], axis=0)
            eligible = np.zeros(n, bool)
            eligible[data["styles"][CUTS[0]]["inverse"]] = True
            assert not (chosen & ~eligible).any()
            # In the named run "direct" means an ordinary formula exists,
            # NOT that the formula was the sole conditioning information.
            group.update(eligible=eligible, chosen=chosen, unavailable=~eligible)
    if "uses_reference" in data:
        has = np.asarray(data["uses_reference"])
        group.update(unrelated=exact & ~has, related=exact & has)
    group["overlap"] = np.array([s.startswith("⿻") for s in data["ids"]])
    return {k: v for k, v in group.items() if v.any()}


def pool(meta, book, folder, main):
    sets = subsets(meta)
    names = list(book)
    methods = list(book[names[0]])
    result = {}
    for group, take in sets.items():
        table = {}
        for method in methods:
            all_scores = {}
            for face in names:
                if method not in book[face]:
                    continue
                for key, x in book[face][method].items():
                    values = x[take]
                    keep = np.isfinite(values)
                    if keep.any():
                        all_scores.setdefault(key, []).append(values[keep])
            if all_scores:
                table[method] = summarize({k: np.concatenate(v) for k, v in all_scores.items()})
                table[method]["faces"] = len(all_scores["iou"])
        paired = {}
        for method in methods:
            if method in (main, "target") or take.sum() < 25:
                continue
            diffs = {}
            for face in names:
                if method not in book[face]:
                    continue
                for k, v in book[face][method].items():
                    if k not in (
                        "iou",
                        "gap_error",
                        "area_pp",
                        "retrieve",
                        "legible_shape",
                        "style_first",
                        "style_margin",
                        "white_pp",
                        "center",
                    ):
                        continue
                    diffs.setdefault(k, []).append(book[face][main][k][take] - v[take])
            paired[method] = {}
            for k, v in diffs.items():
                a = np.stack(v)
                count = np.isfinite(a).sum(0)
                q = np.nansum(a, 0)[count > 0] / count[count > 0]
                paired[method][k] = dict(n=len(q), delta=round(float(q.mean()), 6), ci=interval(q))
        result[group] = dict(n=int(take.sum()), scores=table, paired=paired)
    sizes = {k: np.flatnonzero(v).tolist() for k, v in sets.items()}
    (folder / "groups.json").write_text(json.dumps(sizes) + "\n")
    return result


def score(root, out, split, main, reuse=False, baseline=True):
    t = monotonic()
    meta = read(out / "generated.json")
    assert CHARS[split] == meta["chars"]
    check = Audit(root, split)
    book = {}
    records = {}
    for face in meta["fonts"]:
        text, mask, views = frames(root, out, meta, split, face, baseline)
        records[face] = {}
        book[face] = {}
        for method, screen in views.items():
            cache = out / face / ("score-" + method + ".npz")
            if reuse and cache.is_file():
                with np.load(cache) as z:
                    assert np.array_equal(screen, z["ink"]) and np.array_equal(
                        z["index"], indices(text)
                    )
                    outcomes = {k: z[k] for k in z.files if k not in ("ink", "index")}
            else:
                outcomes = check.measure(face, text, screen, views["target"])
                np.savez_compressed(cache, ink=screen, index=indices(text), **outcomes)
            records[face][method] = summarize(outcomes)
            scores = {}
            for k, v in outcomes.items():
                raw = np.full(len(mask), np.nan)
                raw[mask] = v
                scores[k] = raw
            book[face][method] = scores
            print(
                face,
                method,
                round(outcomes["iou"].mean(), 4),
                round(outcomes["gap_error"].mean(), 4),
                round(monotonic() - t, 1),
                flush=True,
            )
    groups = pool(meta, book, out, main)
    results = dict(
        source=hash_of(out / "generated.json"),
        refs=meta["refs"],
        main=main,
        per_face=records,
        groups=groups,
        style_gallery=getattr(check, "refs", None),
    )
    (out / "summary.json").write_text(
        json.dumps(results, ensure_ascii=False, allow_nan=False, indent=1) + "\n"
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument("--split", choices=["test", "val"], default="test")
    p.add_argument("--recipe", choices=["soft", "both", "named"], default="both")
    p.add_argument("--main", default="press")
    p.add_argument("--reuse", action="store_true")
    p.add_argument("--only", action="store_true")
    a = p.parse_args()
    path = a.out or a.root / f"composed-{a.split}-{a.recipe}"
    score(a.root, path, a.split, a.main, a.reuse, not a.only)
