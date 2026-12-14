"""Plan typography before drawing an old movable-type block.

Estimate the script (jibo), image aspect and low frequency spatial envelope
independently. Each joint 64*n x 64 ink field can cross internal cell boundaries.
No strokes, glyph outlines, KAGE codes or modern reference faces.
"""

from collections import Counter, defaultdict
from itertools import product
import json

import numpy as np
from sorts_data import LENS, data, lookup

INK_STATS = (0.067, 0.187)


def roles(n):
    return [0] if n == 1 else [1] + [2] * (n - 2) + [3]


def bodycode(h, n):
    return np.rint(h / 100).astype("int64") - n + 2


def codepoints(classes, y):
    return tuple("".join(classes[v - 1][k] for v in y) for k in range(2))


def training(root):
    for n in LENS:
        x, y, ix, h = data(root, n, "train", True)
        yield n, x, y, ix, bodycode(h, n)


def prepare(root, folder):
    """Compute training-only conditioned means and strict out-of-block hints.

    A single contributes only to other exemplars. Multi-character training
    words never contribute to their own templates, including re-impressions.
    """
    classes = lookup(root, True)["classes"]
    stats = defaultdict(lambda: [0, np.zeros((16, 16), "float64")])
    words = []
    for n, x, y, ix, b in training(root):
        maps = x.reshape(-1, n, 16, 4, 16, 4).mean((3, 5)) / 255
        for row in range(len(x)):
            t = codepoints(classes, y[row])[0]
            group = t if n > 1 else int(ix[row])
            ks = []
            for token, r, img in zip(y[row], roles(n), maps[row]):
                keys = [(token, -1, -1), (token, r, -1), (token, r, b[row])]
                ks.append(keys)
                for k in keys:
                    for item in (k, (group, k)):
                        values = stats[item]
                        values[0] += 1
                        values[1] += img
            words.append((n, y[row], b[row], group, ks))

    def template(keys, w=None):
        avg = np.zeros((16, 16))
        for i, k in enumerate(keys):
            ct, a = stats[k]
            if w is not None:
                same, s = stats[w, k]
                ct -= same
                a = a - s
            if ct == 0:
                continue
            prior = [0.0, 6.0, 10.0][i]
            avg = (a + prior * avg) / (ct + prior)
        return avg.astype("float32")

    hints = defaultdict(list)
    tokens = np.zeros((len(words), 3), "int32")
    bodies = np.zeros(len(words), "int32")
    for i, (n, y, b, w, ks) in enumerate(words):
        tokens[i, :n] = y
        bodies[i] = b
        hints[n].append(np.concatenate([template(keys, w) for keys in ks]))
    avg = np.zeros((len(classes) + 1, 4, 4, 16, 16), "float32")
    count = np.zeros(avg.shape[:3], "int32")
    for t in range(1, len(classes) + 1):
        for r in range(4):
            for b in [1, 2, 3]:
                avg[t, r, b] = template([(t, -1, -1), (t, r, -1), (t, r, b)])
                count[t, r, b] = stats[t, r, b][0]
    np.savez_compressed(
        folder / "bank.npz", avg=avg, count=count, classes=classes, y=tokens, b=bodies
    )
    return {k: np.stack(v) for k, v in hints.items()}


class Fount:
    def __init__(self, folder):
        with np.load(folder / "bank.npz") as z:
            self.avg = z["avg"]
            self.count = z["count"]
            self.classes = z["classes"].tolist()
            ys = z["y"]
            bs = z["b"]
        self.ids = defaultdict(list)
        for i, t in enumerate(self.classes, 1):
            self.ids[t[0]].append(i)
        self.freq = Counter()
        self.height = Counter()
        for row, b in zip(ys, bs):
            y = [int(k) for k in row if k]
            n = len(y)
            text, _ = self.decode(y)
            self.height[n, 0, 0, b] += 1
            for j, (t, r) in enumerate(zip(y, roles(n))):
                self.height[n, r, t, b] += 1
                self.freq[t] += 1
                self.freq[t, r] += 1
                self.freq[t, r, n] += 1
                if j > 0:
                    self.freq[t, r, -1, text[j - 1]] += 1
                if j < n - 1:
                    self.freq[t, r, 1, text[j + 1]] += 1

    def decode(self, y):
        return codepoints(self.classes, y)

    def choices(self, text, mode="context"):
        if not 1 <= len(text) <= 3:
            raise ValueError("一〜三文字の翻字を指定してください")
        out = []
        n = len(text)
        for j, (c, r) in enumerate(zip(text, roles(n))):
            if c not in self.ids:
                raise ValueError(f"古活字の学習外です　{c}")
            ix = self.ids[c]

            def freq(*args):
                return np.array([self.freq[(i, *args) if args else i] for i in ix], float)

            def update(p, v, alpha):
                return (v + alpha * p) / (v.sum() + alpha)

            p = update(1.0 / len(ix), freq(), 1.0)
            if mode != "plain":
                p = update(p, freq(r), 20.0)
            if mode in ("length", "context"):
                p = update(p, freq(r, n), 34.0)
            if mode == "context":
                both = np.zeros_like(p)
                if j > 0:
                    both += freq(r, -1, text[j - 1])
                if j < n - 1:
                    both += freq(r, 1, text[j + 1])
                p = update(p, both, 20.0)
            out.append(dict(zip(ix, p)))
        return out

    def lengths(self, y):
        n = len(y)

        def hist(r, t):
            return np.array([self.height[n, r, t, b] for b in (1, 2, 3)], float)

        base = hist(0, 0)
        p = base / base.sum()
        logit = np.zeros_like(p)
        for r, t in zip(roles(n), y):
            v = hist(r, t)
            logit += np.log((v + 21 * p + 0.0001) / (v.sum() + 21))
        # Average evidence. Same-block characteristics are correlated.
        q = np.exp(logit / n)
        if n == 1:
            q[0] = 0
        q /= q.sum()
        return {int(n + b - 1): float(v) for b, v in enumerate(q) if v > 0}

    def variants(self, text, mode="context"):
        options = self.choices(text, mode)
        result = []
        for y in product(*[v.keys() for v in options]):
            p = float(np.prod([v[t] for v, t in zip(options, y)]))
            result.append(dict(y=list(y), jibo=self.decode(y)[1], prob=p, body=self.lengths(y)))
        return sorted(result, key=lambda r: -r["prob"])

    def select(self, text, jibo="", body=0, mode="context"):
        variants = self.variants(text, mode)
        row = next((v for v in variants if not jibo or v["jibo"] == jibo), None)
        if row is None:
            raise ValueError(f"{text} の字母候補　" + ", ".join(v["jibo"] for v in variants))
        if not body:
            body = max(row["body"], key=row["body"].get)
        if body not in row["body"]:
            raise ValueError("縦の長さは文字数±1の範囲で1以上です")
        return row["y"], int(body)

    def plan(self, y, b, alone=False):
        """Input b is the class 1/2/3, not the absolute vertical advance."""
        n = len(y[0])
        v = np.asarray(y)
        r = [0] * n if alone else roles(n)
        shifts = np.asarray(b)[:, None] if not alone else 2
        return self.avg[v, r, shifts].reshape(len(v), 16 * n, 16)

    def export_index(self, path):
        path.write_text(
            json.dumps(
                {c: [self.classes[i - 1][1] for i in v] for c, v in self.ids.items()},
                ensure_ascii=False,
                indent=1,
            )
            + "\n"
        )
