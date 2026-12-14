"""Share a trajectory between a full-column model and its single-letter prior.

Do not attach pre-drawn letters: every update is applied to the same field.
The center weights and boundary masks are held fixed over denoising time and
are the same for conditional and unconditional guidance.
"""

import numpy as np
import torch
from torch import nn

from kuzu import load_scribe
from modes import Bank

# Center weight given to the single-letter model. The last two numbers are
# the radius in which the joint model can predict a closed/open boundary.
STRATEGIES = {
    "center": (0.58, 0.0, 15.0, 6.0),
    "aligned": (0.68, 0.82, 15.0, 6.0),
    "cores": (0.89, 1.0, 14.0, 5.0),
    "narrow": (0.89, 1.0, 9.0, 3.0),
    "broad": (0.89, 1.0, 20.0, 8.0),
}


class Affinity:
    def __init__(self, root, scroll):
        self.net, cfg = load_scribe(root / "modes", scroll.device)
        if any(cfg[q] != scroll.cfg[q] for q in ("classes", "books")):
            raise ValueError("incompatible training splits")
        single = Bank(root / "modes")
        self.maps = np.zeros_like(scroll.avg)
        # Match a short segment of a column to its most compatible individual
        # letter form, without the border where incoming strokes can confuse it.
        for cls in range(1, len(cfg["classes"]) + 1):
            key = np.flatnonzero(single.cls == cls)
            table = single.avg[key]

            def normalize(v):
                a = v[:, 2:-2, 1:-1].reshape(len(v), -1)
                a = a - 0.5 * a.mean(1, keepdims=True)
                return a / np.maximum(0.00001, np.linalg.norm(a, axis=1, keepdims=True))

            scores = normalize(scroll.avg[cls]) @ normalize(table).T
            choice = np.argmax(scores + 0.022 * np.log(single.freq[key])[None, :], 1)
            self.maps[cls] = table[choice]

    def pair(self, line, y, tags, emb, method):
        center, align, yes, no = STRATEGIES[method]
        net = Concert(line, self.net, center, yes, no)
        # The nearest form is a function of the same sampled chart choice.
        # The target book, transcription and original images never enter
        # this matching step. The letter label restricts compatible forms.
        charts = self.maps[y, tags[:, :, 1].clip(0)].reshape(*y.shape, 256)
        return net, np.concatenate(
            (emb, charts, tags[:, :, 0:1] + 1, np.full((*y.shape, 1), align, "float32")), 2
        ).astype("float32")


class Concert(nn.Module):
    def __init__(self, line, one, center, yes, no):
        super().__init__()
        self.line = line
        self.one = one
        # -1 before first and after last: no part of a join is expected there.
        r = torch.tensor([-6.0, no, yes])[:, None]
        d = torch.arange(64, dtype=torch.float32)[None, :] + 0.5
        z = (0.5 + (r - d) / 10.0).clamp(0.0, 1.0)
        gate = center * (1.0 - z * z * (3.0 - 2 * z))
        self.register_buffer("gate", gate.to(next(one.parameters()).device))

    def code(self, y):
        normal = self.line.code(y)
        return torch.cat((normal, normal.new_zeros((*y.shape, 258))), 2)

    def forward(self, x, t, y, b, chart, embedding, contact=None):
        n, k = y.shape
        codes = embedding[:, :, :-258]
        data = embedding[:, :, -258:-2].reshape(n, k * 16, 16)
        links = embedding[:, :, -2].long()
        weight = embedding[:, :, -1:]
        # When sampling with classifier-free guidance, all tags in the
        # second half are zero. A non-null row has k-1 positive links.
        if n % 2 == 0:
            half = n // 2
            uncond = links[half:, :1] == 0
            links = torch.cat([links[:half], torch.where(uncond, links[:half], links[half:])], 0)
        prev = torch.cat((torch.zeros_like(links[:, :1]), links[:, :-1]), 1)
        boundary = torch.minimum(self.gate[prev], self.gate[links].flip(2)).reshape(n, k * 64, 1)
        combined = torch.lerp(chart.reshape(n, k, 256), data.reshape(n, k, 256), weight)
        alone = self.one(
            x.reshape(-1, 64, 64),
            t.repeat_interleave(k),
            y.reshape(-1, 1),
            b.repeat_interleave(k),
            combined.reshape(-1, 16, 16),
        ).reshape_as(x)
        line = self.line(x, t, y, b, chart, codes)
        return torch.lerp(line, alone, boundary)
