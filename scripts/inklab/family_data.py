"""Episodic changes of design. Each task includes entire letters and whole fonts.

Cache only control graphs of training letters of the two reference cuts.
The target supplies a distance image for each covered letter. The independent
validation pass takes previously synthesized CFFs as input.
"""

from hashlib import sha256

import numpy as np
import torch

from compose_proof import inputs
from compose_strokes import select, plate
from cool import pace
from cut_data import REVISION, file_for
from cut_geometry import prepare
from cut_motion import outline_info, positive_links
from cut_samples import bucket
from elastic_curves import render
from family_model import pad, blend
from print_data import REF, indices, matrix, coverage
from sources import CHARS, FACES, fonts, hash_of
from structure import spatial


def charts(root):
    return [matrix(root, key)[: len(REF), ..., 0] for key in FACES["content"]]


def distinct(root):
    """Compare every aligned training ideograph including the probes.
    A shared identifier for two cuts keeps one copy, preferring validation.
    The list of test faces and their renders play no part in this decision.
    """
    rows = indices(REF + CHARS["train"])
    seen, aliases, keep = {}, {}, []
    for name in FACES["val"] + FACES["train"]:
        key = sha256()
        alpha = matrix(root, name)
        for j in np.array_split(rows, 32):
            key.update(alpha[j, ..., 0].tobytes())
        digest = key.hexdigest()
        if name in FACES["train"]:
            if digest in seen:
                aliases[name] = seen[digest]
            else:
                keep.append(name)
        seen.setdefault(digest, name)
    return keep, aliases


class Train:
    def __init__(self, root, dev, size=0):
        self.device = dev
        files = fonts(root)
        self.hashes = {}
        self.plates = []
        self.faces = [[], []]
        ink = charts(root)
        chars = REF + CHARS["train"][: size or None]
        assert not set(chars) & set(CHARS["test"] + CHARS["val"])
        self.chars = chars
        ix = indices(chars)
        self.fields = []
        self.area = []
        self.available = []
        self.corpus = []
        for k, src in enumerate(FACES["content"]):
            file = file_for(root, src.split("-")[0])
            with np.load(file) as z:
                self.hashes[src] = hash_of(files[src])
                assert self.hashes[src] == str(z["sha"]) and int(z["version"]) == REVISION
                full = str(z["chars"])
                rows = np.array([full.index(c) for c in chars])
                ptr = np.r_[0, z["size"].cumsum()]
                take = np.concatenate([np.arange(ptr[j], ptr[j + 1]) for j in rows])
                lengths = z["size"][rows]
                data = [
                    torch.as_tensor(z[key][take], device=dev)
                    for key in ("x", "geo", "adj", "view", "base")
                ]
                data[2] = data[2].long()
                self.plates.append((data, lengths, np.r_[0, lengths.cumsum()]))
                self.corpus.append(torch.as_tensor(matrix(root, src)[ix, ..., 1], device=dev))
        self.names, self.aliases = distinct(root)
        train = self.names
        for j, name in enumerate(train):
            self.hashes[name] = hash_of(files[name])
            patch = matrix(root, name)[ix]
            k = select(ink, patch[: len(REF), ..., 0])
            has = coverage(root, [name])[0, ix]
            assert has[: len(REF)].all()
            self.faces[k].append(j)
            self.available.append(has)
            self.area.append(patch[..., 0].sum((-2, -1)).astype(np.float32) / 255.0)
            self.fields.append(torch.as_tensor(patch[..., 1], device=dev))
            pace(dev)
        self.available = np.stack(self.available)
        self.area = torch.as_tensor(np.stack(self.area), device=dev)
        self.fields = torch.stack(self.fields)
        assert not set(train) & set(FACES["val"] + FACES["test"] + FACES["final"])

    def piece(self, k, ix):
        fields, size, offsets = self.plates[k]
        width = bucket(size[ix].max())
        r = np.arange(width)
        ok = r < size[ix, None]
        ids = np.minimum(r, size[ix, None] - 1) + offsets[ix, None]
        keys = torch.as_tensor(ids, device=self.device)
        x, geo, adj, view, base = [z[keys] for z in fields]
        mask = torch.as_tensor(ok, device=self.device)
        # Unused padding must not point to a control in the next letter.
        return x, geo.float(), adj, mask, view, base

    def sample(self, rng, batch, count, refs):
        k = int(rng.integers(2))
        chosen = rng.choice(self.faces[k], count, replace=False)
        ok = self.available[chosen].all(0)
        ok[: len(REF)] = False
        # One anchor geometry, multiple independently held cuts. Alternating
        # random and prescribed support discourages memorizing a 16-glyph chart.
        ids = rng.choice(np.flatnonzero(ok), batch + refs, replace=False)
        if rng.random() < 0.33:
            ids[:refs] = rng.choice(len(REF), refs, replace=False)
        g = self.piece(k, ids)
        j = torch.as_tensor(ids, device=self.device)
        f = torch.as_tensor(chosen[:, None], device=self.device)
        return g, self.corpus[k][j], self.fields[f, j], self.area[f, j]


class Validate:
    def __init__(self, root, count):
        doc, items = inputs(root, "val")
        self.characters = doc["chars"]
        sel = indices(doc["chars"])
        ink = charts(root)
        self.items = []
        self.probes = []
        self.examples = []
        for k, name in enumerate(FACES["content"]):
            examples = [prepare(row) for row in plate(fonts(root)[name])]
            self.probes.append((examples, np.array(matrix(root, name)[: len(REF), ..., 1])))
            self.items.append({})
        for name in FACES["val"]:
            refs = np.array(matrix(root, name)[: len(REF)])
            k = select(ink, refs[..., 0])
            valid = np.flatnonzero(coverage(root, [name])[0, sel])
            pick = valid[np.linspace(0, len(valid) - 1, min(count, len(valid)), dtype=int)]
            buf = []
            for i in pick:
                if i not in self.items[k]:
                    self.items[k][i] = prepare(items[k][i]["paths"][0])
                buf.append(self.items[k][i])
            target = matrix(root, name)[sel[pick], ..., 0]
            self.examples.append((name, k, refs[..., 1], buf, target))

    @torch.inference_mode()
    def evaluate(self, net, fit, simple=False):
        dev = next(net.parameters()).device
        acc = {}
        for name, k, ref, items, compare in self.examples:
            clean, images = self.probes[k]
            g = pad(clean, dev)
            modes = net(*g, simple=simple)
            coef = fit(
                g,
                modes,
                torch.as_tensor(images, device=dev),
                torch.as_tensor(ref[None], device=dev),
            )
            pace(dev)
            preds = []
            for j in range(0, len(items), 24):
                group = items[j : j + 24]
                out = blend(net(*pad(group, dev), simple=simple), coef)[0].cpu().numpy()
                pace(dev)
                for row, pred in zip(group, out, strict=True):
                    x = row["x"].astype(float)
                    u = positive_links(x, row["adj"][:, 1], pred[: len(x)])
                    y = np.rint((x + u) / 0.128) * 0.128
                    preds.append(render(y, *outline_info(row)))
            frames = np.stack(preds)
            a, b = frames >= 128, compare >= 128
            iou = np.mean((a & b).sum((1, 2)) / (a | b).sum((1, 2)))
            gap = np.mean([spatial(s, t)["gap_error"] for s, t in zip(a, b, strict=True)])
            tone = abs(frames.mean((1, 2)) - compare.mean((1, 2))).mean() * (100 / 255)
            acc[name] = dict(iou=float(iou), gap=float(gap), tone=float(tone))
        return acc
