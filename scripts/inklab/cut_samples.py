"""Grouped native curves and disjoint reference/learning/validation pairs."""

from collections import defaultdict
import numpy as np
import torch

from cool import pace
from cut_data import file_for, REVISION, REFERENCE
from cut_design import SETS, subset, family
from cut_style import examples
from elastic_curves import render
from print_data import indices, matrix, KANA
from sources import fonts, hash_of

BUCKETS = [
    64,
    96,
    128,
    160,
    192,
    256,
    320,
    384,
    448,
    512,
    640,
    768,
    1024,
    1280,
    1536,
    2048,
    3072,
    4096,
]


def bucket(n):
    return next(k for k in BUCKETS if n <= k)


def unpack(z, cut, ids):
    offset = np.r_[0, np.cumsum(z["size"])]
    keys = ["x", "geo", "adj", "base", "view"]
    lengths = z["size"][ids]
    if not cut:
        assert np.diff(ids).min() == 1
        sl = slice(offset[ids[0]], offset[ids[-1] + 1])
    else:
        sl = np.concatenate([np.arange(offset[i], offset[i + 1]) for i in ids])
    arrays = {k: z[k][sl] for k in keys}
    pos = np.r_[0, np.cumsum(lengths)]
    return arrays, lengths, pos


def choose(seq, limit):
    ix = np.arange(len(REFERENCE), len(seq))
    if limit:
        kana = np.array([seq[j] in KANA for j in ix])
        wide = ix[~kana]
        reduced = wide[np.linspace(0, len(wide) - 1, min(limit, len(wide))).astype(int)]
        ix = np.sort(np.r_[reduced, ix[kana]])
    return ix


class Samples:
    def __init__(self, root, device, limit=0, valid=72):
        arrays = defaultdict(list)
        self.device = device
        self.train = [defaultdict(list), defaultdict(list)]
        self.probe = defaultdict(list)
        self.letter = []
        self.provenance = {}
        fields = []
        refs = []
        count = 0
        pairs = 0
        prints = 0
        files = fonts(root)
        for split in ("train", "val"):
            for name in SETS[split]:
                src, *targets = family(name)
                entry = self.provenance[name] = {
                    key: hash_of(files[key]) for key in [src, *targets]
                }
                styles = examples(root, name)
                with np.load(file_for(root, name)) as z:
                    assert int(z["version"]) == REVISION and str(z["sha"]) == entry[src]
                    seq = str(z["chars"])
                    assert seq == REFERENCE + subset(root, name)
                    cut = valid if split == "val" else limit
                    ids = choose(seq, cut)
                    letters = "".join(seq[j] for j in ids)
                    arrays0, size, offset = unpack(z, cut, ids)
                for key, a in arrays0.items():
                    arrays[key].append(a)
                ids = indices(letters)
                source_id = prints
                if split == "train":
                    fields.append(matrix(root, src)[ids, :, :, 1].copy())
                    prints += len(letters)
                kana = np.array([c in KANA for c in letters], int)
                print(split, name, len(letters), int(kana.sum()), len(targets), flush=True)
                for key in targets:
                    values = styles[key]
                    ref = len(refs)
                    refs.extend([values[x] for x in ("kanji", "kana", "four")])
                    target = matrix(root, key)[ids, :, :, int(split == "train")].copy()
                    if split == "train":
                        fields.append(target)
                    for j, (c, n) in enumerate(zip(letters, size, strict=True)):
                        b = bucket(n)
                        start = offset[j]
                        script = int(kana[j])
                        row = [
                            count + start,
                            int(n),
                            ref + script,
                            script,
                            source_id + j,
                            prints + j,
                        ]
                        if split == "train":
                            self.train[script][b].append(row)
                            pairs += 1
                        else:
                            tag = (2 - arrays0["geo"][start : start + n, 0]).astype(np.uint8)
                            right = arrays0["adj"][start : start + n, 1]
                            end = np.flatnonzero(right <= np.arange(n)).astype(np.int16)
                            self.probe[b].append((row, len(self.letter)))
                            self.letter.append((tag, end, target[j]))
                    if split == "train":
                        prints += len(letters)
                count += offset[-1]
        self.pairs = pairs
        self.shapes = []
        for db in self.train:
            keys = sorted(db)
            lengths = np.array([len(db[k]) for k in keys])
            for k in keys:
                db[k] = np.asarray(db[k], np.int64)
            self.shapes.append((keys, lengths / lengths.sum()))
        print("points", count, "pairs", pairs, "probe", len(self.letter), flush=True)
        for k in list(arrays):
            v = np.concatenate(arrays.pop(k))
            if k == "adj":
                v = v.astype(np.int16)
            setattr(self, k, torch.from_numpy(v).to(device))
        self.styles = torch.from_numpy(np.stack(refs)).to(device)
        self.images = torch.from_numpy(np.concatenate(fields)).to(device)
        assert len(self.images) == prints

    def get(self, cap, rows):
        values = torch.as_tensor(rows, dtype=torch.long, device=self.device)
        ar = torch.arange(cap, device=self.device)[None]
        mask = ar < values[:, 1:2]
        ix = values[:, :1] + torch.where(mask, ar, 0)
        return (
            self.x[ix],
            self.geo[ix].float(),
            self.adj[ix].long(),
            mask,
            self.view[ix],
            self.base[ix],
            self.styles[values[:, 2]],
            values[:, 3].float(),
        ), values

    def sample(self, rng, batch):
        script = int(rng.random() < 0.26)
        shapes, prob = self.shapes[script]
        cap = int(rng.choice(shapes, p=prob))
        pool = self.train[script][cap]
        n = max(4, min(batch, 12288 // cap))
        rows = pool[rng.integers(0, len(pool), size=n)]
        if script:
            rows[:, 2] += (rng.random(n) < 0.35).astype(int)
        args, v = self.get(cap, rows)
        return args, self.images[v[:, 4]], self.images[v[:, 5]]


@torch.inference_mode()
def check(model, data, batch):
    model.eval()
    scores = [[], []]
    for cap, pack in data.probe.items():
        for start in range(0, len(pack), batch):
            group = pack[start : start + batch]
            args, _ = data.get(cap, np.asarray([row for row, _ in group]))
            result = (args[0] + model(*args)).cpu().numpy()
            if data.device == "cuda":
                pace("cuda")
            for x, (row, j) in zip(result, group, strict=True):
                tag, end, target = data.letter[j]
                img = render(x[: len(tag)], tag, end)
                a, b = img >= 128, target >= 128
                scores[row[3]].append(np.sum(a & b) / max(1, np.sum(a | b)))
    kanji, kana = map(np.mean, scores)
    return dict(kanji=float(kanji), kana=float(kana), score=float((kanji + kana) * 0.5))
