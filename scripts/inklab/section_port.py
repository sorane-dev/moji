"""Small NumPy inference heads for the width and contact experiment."""

from dataclasses import dataclass
import numpy as np

from cut_port import Net, Pressure, silu
from cut_geometry import prepare
from shore import Links
from shore_force import shift
from stroke_section import NAMES, series
from stroke_fit import direction
from stroke_tasks import features


class Frame(Pressure):
    plain = True


class Contact(Net):
    def __init__(self, path, plain=False):
        super().__init__(path)
        self.plain = plain

    def __call__(self, q, s):
        if not len(q.pair):
            return np.empty(0), np.empty(0)
        x, y, h = q.describe()
        s = np.array(s, np.float32)
        a = self.affine
        r = y[:, :, 0] * 5.0
        u = y[:, :, 2:4] ** 2
        scale = r * (1.0 + (u * s[4:6]).sum(-1) / 64.0)
        ref = scale - 2.0 * (u * s[:2]).sum(-1)
        miter = scale + 2.0 * (y[:, :, -2:] * s[:2]).sum(-1)
        context = a("context", x)
        style = np.broadcast_to(a("style", s[None]), context.shape)
        if not self.plain:
            context += a("ink", h.reshape(len(h), -1).astype(np.float32) / 127.5 - 1.0)
        inp = np.concatenate(
            [y, ref[:, :, None] / 4.0, miter[:, :, None].clip(-12.0, 12.0) / 4.0], axis=-1
        )
        z = silu(a("stroke", inp) + style[:, None, :])
        z = a("local.3", silu(a("local.1", z)))
        prior = ref.min(1)
        concat = np.column_stack(
            [style, context, z.max(1), prior / 3.0, miter.min(1).clip(-12.0, 12.0) / 4.0]
        )
        logits = a("merge.5", silu(a("merge.3", silu(a("merge.1", self.norm("merge.0", concat))))))
        return (logits[:, 0] + (0.70 - prior)).astype(float), (0.70 - prior).astype(float)


class Width(Net):
    def encode(self, x, location):
        a = self.affine
        u = silu(a("encoder.0", np.column_stack([x, x - location])))
        return np.tanh(a("encoder.4", silu(a("encoder.2", u))))

    def calibrate(self, examples, axis):
        if not examples:
            return None
        rows = np.vstack(examples)
        v = dict(zip(NAMES, rows[:, 1:].T, strict=True))
        valid = v["match"] > 0.0
        if not valid.any():
            return None
        x = features(v, axis)[valid]
        goal = np.column_stack([v["change"], v["slide"]])[valid]
        ix = rows[valid, 0].astype(int)
        w = (1.0 / np.bincount(ix)[ix]).astype(np.float32)
        w = w[:, None] / w.sum()
        location = (x * w).sum(0)
        phi = self.encode(x, location)
        prior = np.eye(phi.shape[1], dtype=np.float32) * 0.06
        a = w
        for i in range(2):
            u = (phi * a).sum(0)
            b = (goal * a).sum(0)
            z = phi - u
            right = (z * a).T
            beta = np.linalg.solve(right @ z + prior, right @ (goal - b))
            if i == 0:
                e = z @ beta + b - goal
                a = w / np.sqrt(1.0 + (e[:, :1] / 0.45) ** 2 + 0.28 * (e[:, 1:] / 0.55) ** 2)
                a = a / a.sum()
        return [t.tolist() for t in (location, u, b, beta)]


@dataclass
class Law:
    style: np.ndarray
    net: Width
    axis: int
    fit: object
    methods = ("learn",)

    def predict(self, d):
        j = self.axis
        width = d["width"]
        basic = 2.0 * self.style[j] + width * self.style[4 + j] / 64.0
        body = np.column_stack([basic, np.zeros_like(basic)])
        z = body
        if self.fit is not None:
            loc, u, b, beta = (np.asarray(k, dtype=np.float32) for k in self.fit)
            z = (self.net.encode(features(d, j), loc) - u) @ beta + b
        return dict(body=body, learn=z)


class Heads:
    def __init__(self, path):
        self.width = Width(path / "width.safetensors")
        self.contacts = {
            "full": Contact(path / "pair.safetensors"),
            "plain": Contact(path / "pair-plain.safetensors", True),
        }
        self.motion = Frame(path / "frame.safetensors")

    def calibrate(self, style, letters, paths, regular, target, images=None, ids=None):
        curves = []
        for axis in (0, 1):
            examples = []
            for i, c in enumerate(letters):
                r, t = (regular[i], target[i]) if images is None else images[i]
                op = direction(ids, c)
                z = series(r, t, style, axis, op == "⿰⿱"[axis])
                if len(z):
                    examples.append(np.column_stack([np.full(len(z), i, np.float32), z]))
            curves.append(self.width.calibrate(examples, axis))
        q = [Links.trace(prepare(p)) for p in paths]
        y = np.concatenate([g.truth(v) for g, v in zip(q, target, strict=True)])
        correction = {}
        for k, net in self.contacts.items():
            z = np.concatenate([net(link, style)[0] for link in q])
            correction[k] = shift(z, y)
        return dict(curves=curves, beta=correction, links=len(y), support=letters)

    def laws(self, rule, profile):
        if rule.letters != profile["support"]:
            raise ValueError("inconsistent supports")
        return tuple(Law(rule.condition, self.width, j, z) for j, z in enumerate(profile["curves"]))
