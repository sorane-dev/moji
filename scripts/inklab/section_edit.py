"""Edit measured stripe groups and black-island relations, not command IDs."""

from hashlib import sha256
from dataclasses import dataclass
import json

import numpy as np
from scipy.spatial import cKDTree
from scipy.sparse import csr_matrix, vstack, diags, hstack
from scipy.sparse.csgraph import connected_components
from scipy.sparse.linalg import spsolve
from scipy.special import expit

from cut_motion import positive_links
from cut_port import Opening
from shore_force import Graph
from shore import matched, plane
from stroke_fit import direction
from stroke_force import Edit, TRIALS, project, finish

TRIAL = TRIALS["bridge"]
FORMAT = "ink-lab-sections-1"


def ribbons(ink):
    # Group only consecutive, similar original measurements. Never guess
    # whether two aligned pieces belong to one stroke across an intersection.
    n = len(ink.width)
    if n == 0:
        return [], csr_matrix((0, ink.difference.shape[1]))
    sites = np.column_stack([ink.axes * 3.0, ink.sites, ink.width * 0.72])
    i, j = cKDTree(sites).query_pairs(1.17, output_type="ndarray").T
    count, index = connected_components(
        csr_matrix((np.ones(len(i)), (i, j)), shape=(n, n)), directed=False
    )
    groups = []
    changes = []
    for k in range(count):
        take = np.flatnonzero(index == k)
        if len(take) < 4:
            continue
        axis = int(ink.axes[take[0]])
        order = take[np.argsort(ink.sites[take, 1])]
        start, end = ink.sites[order[[0, -1]]]
        x, y = ink.sites[order[len(order) // 2]]
        if axis:
            x, y = y, x
            start, end = start[::-1], end[::-1]
        groups.append(
            dict(
                axis=axis,
                point=[x, y],
                start=start.tolist(),
                end=end.tolist(),
                width=float(ink.width[take].mean()),
                rise=float(ink.aim["learn"][take, 0].mean()),
                outer=float(ink.outer[take].mean()),
                n=len(take),
            )
        )
        changes.append(np.asarray(ink.difference[take].sum(0)).ravel())
    a = csr_matrix(np.asarray(changes).reshape(-1, ink.difference.shape[1]))
    return groups, TRIAL.width * a


def parse(data, meta):
    if data is None:
        return {}, {}
    if (
        not isinstance(data, dict)
        or set(data) - {"stamp", "contacts", "bands"}
        or data.get("stamp") != meta["stamp"]
    ):
        raise ValueError("編集の対象が変わっています。元の書体と設定を確認してください")

    def read(key):
        values = data.get(key, {})
        if not isinstance(values, dict):
            raise ValueError("不正な編集記録")
        out = {}
        for index, v in values.items():
            i = int(index)
            if (
                str(i) != index
                or not 0 <= i < len(meta[key])
                or type(v) not in (int, float)
                or not np.isfinite(v)
            ):
                raise ValueError("編集の番号または値に誤りがあります")
            if key == "contacts" and v not in (-1, 0, 1):
                raise ValueError("接触の指定は −1、0、1 です")
            if key == "bands" and abs(v) > 3.0:
                raise ValueError("線の増減は ±3 までです")
            if v:
                out[i] = v
        return out

    return read("contacts"), read("bands")


def prepare_joins(graph, step):
    q = graph.links
    desired, weight = graph.bounds(step, TRIAL)
    projected = q.r + graph.a @ step
    meta = []
    for k, ((a, b), score) in enumerate(zip(q.pair, graph.calls(TRIAL.contact), strict=True)):
        rows = np.flatnonzero(q.part == k)
        priority = projected[rows] + 0.09 * q.r[rows]
        i = int(rows[priority.argmin()])
        left, right = q.pos[q.i[i]], q.pos[q.j[i]]
        meta.append(
            dict(
                islands=[int(a), int(b)],
                index=i,
                point=((left + right) * 0.5).tolist(),
                a=left.tolist(),
                b=right.tolist(),
                original=float(q.r[i]),
                prob=float(expit(score)),
            )
        )
    return meta, weight, q.r - desired


def adjust(opts, meta, part, r, w, slack):
    for k, d in opts.items():
        hit = part == k
        if d > 0:
            w[hit] = 0.0
            i = meta[k]["index"]
            w[i] = -72.0
            slack[i] = r[i] + 0.64
        else:
            w[hit] = 16.0
            slack[hit] = r[hit] - np.minimum(2.40, 0.94 * r[hit] + 1.15)


@dataclass
class Session:
    edit: Edit
    graph: Graph
    lhs: csr_matrix
    rhs: np.ndarray
    raw: np.ndarray
    changes: csr_matrix
    info: dict
    weight: np.ndarray
    slack: np.ndarray

    @classmethod
    def setup(cls, item, c, rule, heads, profile, opening, ids=None):
        it = dict(item, geo=item["geo"].astype(np.float16).astype(np.float32))
        s = rule.condition
        op = direction(ids, c)
        pred = heads.motion(it, s, False)
        step = positive_links(it["x"].astype(float), it["adj"][:, 1], pred[:, :2])
        energy = Edit(it, op, heads.laws(rule, profile), opening, predict=Opening.predict)
        graph = Graph(
            it, heads.contacts, s, profile["beta"], contact=lambda net, q, style: net(q, style)
        )
        lhs, rhs = energy.objective({"blind": step}, TRIAL)
        raw = spsolve(lhs.tocsc(), rhs)
        groups, changes = ribbons(energy.ink)
        joins, weight, slack = prepare_joins(graph, raw)
        stamp = sha256(c.encode() + op.encode())
        for z in (it["x"], it["adj"][:, 1], s, graph.links.pair, graph.links.i, graph.links.j):
            stamp.update(np.asarray(z, dtype="<f4").tobytes())
        stamp.update(json.dumps(profile, sort_keys=True).encode())
        info = dict(stamp=stamp.hexdigest(), bands=groups, contacts=joins, op=op)
        return cls(energy, graph, lhs, rhs, raw, changes, info, weight, slack)

    def cross(self):
        q = self.graph.links
        take = np.array([k["index"] for k in self.info["contacts"]], int)
        b = q.m[q.j[take]] - q.m[q.i[take]]
        x, y = q.unit[take].T
        a = hstack([diags(-y) @ b, diags(x) @ b], format="csr")
        return a[:, np.arange(a.shape[1]).reshape(2, -1).T.ravel()]

    def outcome(self, data=None, *, tangent=18.0):
        contacts, bands = parse(data, self.info)
        e = self.edit
        q = self.graph.links
        w, left = self.weight.copy(), self.slack.copy()
        adjust(contacts, self.info["contacts"], q.part, q.r, w, left)
        rhs = self.rhs
        raw = self.raw
        if bands:
            v = np.zeros(self.changes.shape[0])
            for k, t in bands.items():
                v[k] = t
            rhs = rhs + self.changes.T @ v
            raw = spsolve(self.lhs.tocsc(), rhs)
        slack, cost = e.guard(TRIAL.guard)
        matrix = e.a
        take = np.flatnonzero(w)
        if len(take):
            sign = np.sign(w[take])
            matrix = vstack([matrix, self.graph.a[take].multiply(sign[:, None])], format="csr")
            slack = np.r_[slack, left[take] * sign]
            cost = np.r_[cost, abs(w[take])]
        # Approach along the initial normal. A single signed-distance
        # equation lets nearby corners simply slide past one another.
        close = [i for i, v in contacts.items() if v > 0]
        if tangent > 0.0 and close:
            b = self.cross()[close]
            # A two-sided zero target is an extra quadratic term.
            lhs = self.lhs + tangent * (b.T @ b)
            raw = spsolve(lhs.tocsc(), rhs)
        else:
            lhs = self.lhs
        solved = project(lhs, rhs, matrix, slack, cost, raw)
        step = finish(e.x, e.next, solved)
        if np.abs(step).max() > 96.0:
            raise ValueError("too large an edit")
        return step

    def audit(self, image):
        q = self.graph.links
        hits = matched(q.origin, plane(image))
        a, b = q.pair.T
        joined = (hits[a] & hits[b]).any(1)
        present = hits[a].any(1) & hits[b].any(1)
        return np.where(present, joined.astype(int), -1).tolist()
