"""A transparent retrieval sanity check, not a human legibility score.

For each predicted glyph ask which unrelated IPAex glyph is closest using
histograms of oriented gradients. No fitting, pooling over test styles, or
adaptation of generator weights. Both IPAex cuts are used only for scoring.
"""

import numpy as np
import cv2

from print_data import ORDER, coverage, matrix, indices


class Retrieval:
    def __init__(self, root):
        y, x = np.indices((128, 128), dtype="int32")
        self.cells = (y // 8 * 16 + x // 8) * 8
        refs = ["ipaexg", "ipaexm"]
        assert coverage(root, refs).all()
        self.catalog = [self.describe(matrix(root, n)[..., 0]) for n in refs]

    def hist(self, im):
        a = cv2.GaussianBlur(np.ascontiguousarray(im), (5, 5), 0.9)
        gx = cv2.Sobel(a, cv2.CV_32F, 1, 0, ksize=3)
        gy = cv2.Sobel(a, cv2.CV_32F, 0, 1, ksize=3)
        v, w = cv2.cartToPolar(gx, gy)
        rot = w * (8 / np.pi)
        lo = rot.astype("int32")
        z = rot - lo
        left = np.bincount(
            (self.cells + lo % 8).ravel(), weights=(v * (1 - z)).ravel(), minlength=2048
        )
        right = np.bincount(
            (self.cells + (lo + 1) % 8).ravel(), weights=(v * z).ravel(), minlength=2048
        )
        return np.sqrt(left + right).astype("float32")

    def describe(self, images):
        a = np.stack([self.hist(im) for im in images])
        return a / np.maximum(1.0e-8, np.linalg.norm(a, axis=1, keepdims=True))

    def ranks(self, images, chars):
        if not len(images) == len(chars):
            raise ValueError("wrong query count")
        x = self.describe(images)
        best = []
        rank = []
        value = []
        margin = []
        for j in range(0, len(x), 256):
            q = x[j : j + 256]
            score = np.maximum(*(q @ a.T for a in self.catalog))
            row = np.arange(len(q))
            idx = indices(chars[j : j + len(q)])
            i = score.argmax(1)
            true = score[row, idx]
            best.append(i)
            value.append(true)
            rank.append((score > true[:, None]).sum(1) + 1)
            score[row, idx] = -1
            margin.append(true - score.max(1))
        return dict(
            label=np.concatenate(best),
            rank=np.concatenate(rank),
            similarity=np.concatenate(value),
            margin=np.concatenate(margin),
        )

    def top(self, images, chars):
        r = self.ranks(images, chars)
        return dict(
            retrieve=r["label"] == indices(chars), retrieve5=r["rank"] <= 5, margin=r["margin"]
        )

    @staticmethod
    def char(i):
        return ORDER[int(i)]
