"""Combine predicted stroke widths, native brush edits and paper intervals."""

from dataclasses import dataclass
import cv2
import numpy as np
from scipy.sparse import diags
from scipy.sparse.linalg import spsolve

from cut_motion import positive_links
from cut_space import smooth_energy, pairs
from stroke_fit import terms


@dataclass(frozen=True)
class Trial:
    start: str = "adapt"
    guard: str = "air"
    width: float = 0.12
    slide: float = 0.0
    rule: str = "learn"
    contact: str = ""
    join: float = 0.0
    space: float = 1.75
    penalty: float = 3.4
    bias: float = 0.0


TRIALS = {
    "airref": Trial(width=0.0),
    "broad": Trial(guard="broad", width=0.0),
    "thin": Trial(width=0.035),
    "normal": Trial(),
    "thick": Trial(width=0.48),
    "shift": Trial(slide=0.8),
    "linear": Trial(rule="linear"),
    "body": Trial(rule="body"),
    "hidden": Trial(rule="blind"),
    "bare": Trial(guard="none"),
    "paper": Trial(guard="broad"),
    "shore": Trial(guard="shore"),
    "unseen": Trial(guard="shore", start="blind"),
    "soft": Trial(start="blend"),
    "shore0": Trial(guard="shore", width=0.0),
    "shore2": Trial(guard="shore", start="blend"),
    "clear": Trial(guard="clear", start="blend"),
    "clear0": Trial(guard="clear", start="blend", width=0.0),
    "hand": Trial(guard="shore", start="checked"),
    "blindair": Trial(start="blind", width=0.0),
    "blindwidth": Trial(start="blind"),
    "blend0": Trial(start="blend", width=0.0),
    "blendcenter": Trial(start="blend", slide=0.8),
    "brush": Trial(start="blend", contact="brush", join=14.0),
    "all": Trial(start="blend", contact="kept"),
    "watch": Trial(start="blend", contact="full"),
    "watchref": Trial(start="blend", contact="fullref"),
    "connect": Trial(start="blend", contact="full", join=14.0),
    "connectref": Trial(start="blend", contact="fullref", join=14.0),
    "connectplain": Trial(start="blend", contact="plain", join=14.0),
    "together": Trial(start="blend", contact="both", join=14.0),
    "preserve": Trial(start="blend", contact="both", join=8.0, bias=-0.55),
    "join": Trial(start="blend", contact="both", join=22.0, bias=0.30),
    "stripes": Trial(start="blend", contact="both", join=14.0, slide=0.8),
    "light": Trial(start="blend", contact="both", join=14.0, penalty=1.2, space=1.4),
    "heavy": Trial(start="blend", contact="both", join=14.0, penalty=8.0, space=2.0),
    "bridge": Trial(start="blind", contact="both", join=14.0),
    "join0": Trial(start="blend", contact="both", join=14.0, width=0.0),
    "joinbody": Trial(start="blend", contact="both", join=14.0, rule="body"),
    "joinlinear": Trial(start="blend", contact="both", join=14.0, rule="linear"),
    "noair": Trial(start="blend", guard="none", contact="both", join=14.0),
}


def islands(info, white):
    # Compare the black components on both shores in the unedited print.
    c, u, _, _, r, mask = info
    c, u, r = c[white], u[white], r[white]

    def read(plane, pos):
        x, y = np.floor(pos).astype(int).T + 1
        return plane[y.clip(0, len(plane) - 1), x.clip(0, len(plane) - 1)]

    ink = np.pad((mask >= 128).astype(np.uint8), 1)
    black = cv2.connectedComponents(ink, connectivity=8)[1]
    paper = cv2.connectedComponents(1 - ink, connectivity=4)[1]

    def bank(sign):
        a = read(black, c + sign * u * (0.5 * r[:, None] + 0.76))
        b = read(black, c + sign * u * (0.5 * r[:, None] + 1.34))
        return np.where(a > 0, a, b)

    left, right = bank(-1), bank(1)
    separate = (left != right) & (left != 0) & (right != 0)
    home = read(paper, c)
    inside = (home != 0) & (home != paper[0, 0])
    return separate, inside


class Edit:
    def __init__(self, item, op, model, net, *, predict=None):
        if predict is None:
            from gap_model import predict

        self.x = item["x"].astype(float)
        self.next = item["adj"][:, 1]
        self.ink = terms(item, op, model)
        self.energy = smooth_energy(item)
        self.a, self.r, self.white, self.info = pairs(item, detail=True)
        self.separate, self.inside = islands(self.info, self.white)
        self.diameter, self.prob = predict(net, self.info, self.white, model[0].style, False)
        self.memo = {}

    def guard(self, key):
        if key in self.memo:
            return self.memo[key]
        light = self.white
        r = self.r
        y = np.minimum(1.35, 0.63 * r)
        cost = np.full_like(y, 2.6)
        d, p = self.diameter, self.prob
        q = r[light]
        if key == "broad":
            y[light] = np.minimum(1.6, 0.56 * q)
            cost[:] = 3.5
        elif key in ("air", "shore", "clear"):
            length = np.minimum(np.minimum(1.70, 0.68 * q), 0.87 * d.clip(0.05))
            weight = 2.60 * ((p - 0.32) / 0.53).clip(0.0, 1.0)
            if key != "air":
                # A short exterior channel between separate black islands
                # is easier to lose than white within one connected shape.
                commit = self.separate
                fragile = self.inside & ~commit
                gain = np.where(commit, 1.0, np.where(fragile, 0.50, 0.16))
                if key == "clear":
                    gain = np.maximum(0.65, gain)
                length = np.maximum(length, np.minimum(0.64 * q, 1.86 * gain))
                weight = np.maximum(weight, 4.2 * gain)
            y[light] = length
            cost[light] = weight
        else:
            raise KeyError(key)
        self.memo[key] = r - y, cost
        return self.memo[key]

    def objective(self, seed, trial):
        graph = self.energy
        rhs = seed[trial.start].ravel()
        if trial.width and self.ink.difference.shape[0]:
            key = (trial.rule, trial.slide)
            if key not in self.memo:
                self.memo[key] = self.ink.energy(*key)
            lhs, b = self.memo[key]
            graph = graph + trial.width * lhs
            rhs = rhs + trial.width * b
        return graph, rhs

    def run(self, seed, trial, contacts=None):
        graph, rhs = self.objective(seed, trial)
        raw = spsolve(graph.tocsc(), rhs)
        if trial.guard != "none" or trial.contact:
            matrix = self.a
            if trial.guard == "none":
                matrix = matrix[:0]
                slack, cost = np.empty(0), np.empty(0)
            else:
                slack, cost = self.guard(trial.guard)
            if trial.contact:
                matrix, slack, cost = contacts.add(matrix, slack, cost, raw, trial)
            raw = project(graph, rhs, matrix, slack, cost, raw)
        return finish(self.x, self.next, raw)


def finish(x, nxt, raw):
    if not np.isfinite(raw).all():
        raise FloatingPointError("nonfinite stroke solution")
    return positive_links(x, nxt, raw.reshape(x.shape), strength=0.0)


def project(graph, rhs, matrix, slack, cost, raw):
    for _ in range(3):
        take = np.flatnonzero(((matrix @ raw + slack) < 0.0) & (cost > 0.0))
        if not len(take):
            break
        a = matrix[take]
        at = a.T @ diags(cost[take])
        update = spsolve((graph + at @ a).tocsc(), rhs - at @ slack[take])
        raw = 0.15 * raw + 0.85 * update
    return raw
