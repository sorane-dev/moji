"""Predict corrections to stable shoulders from practice mistakes and
compare a frozen browser probe with PyTorch. Never read a target answer.
"""

from argparse import ArgumentParser
from pathlib import Path
import json
import numpy as np
import torch
from sources import ROOT
from tip_edge_model import restore, predict
from tip_joint_model import restore as reader_model, render
from tip_edge_read import read, details
from tip_edge_adapt import coaching, control_codes
from tip_joint_data import rails
from tip_joint_fit import fit, ridge
from tip_matrix import Matrix
from tip_serif import decode
from tip_wide import FONTS


def panel(root, name, m, reader):
    folder = root / "nibs/edge"
    s = read(folder, name + "-control")
    plain = read(root / "nibs/practice", name)
    s = dict(s, old=control_codes(m, s, plain))
    u = predict(reader, m, s, s) + coaching(root, m, name, reader)[s["kind"]]
    z = decode(m, u, s["f"])
    field = np.column_stack([s["x"], u, details(z, s["f"])]).astype(np.float32)
    return s, field, z


@torch.no_grad()
def generate(model, v, a, f, motion=None):
    u = torch.from_numpy(v)
    h = torch.from_numpy(a)
    c = torch.from_numpy(f)
    act = model(u, h)
    if motion is not None:
        act[:, : motion.shape[1], :2] += torch.tensor(motion / 27, dtype=act.dtype)
    return render(h, c, act)[0].numpy()


def field_map(p, field, f):
    x, y = p.transpose(2, 0, 1)
    w = f[:, 3]
    d = f[:, 2]
    bins = field[:, 16:272].reshape(-1, 16, 16)
    ink = field[:, 272:336].mean(1)
    density = field[:, 16:272].mean(1)
    col = bins[:, 5:11, 6:14].mean(1)
    occupied = (col + 0.32).clip(0, 1)
    empty = np.cumprod(1 - occupied[:, ::-1], axis=1).sum(1)
    above = bins[:, :6, 5:14].mean((1, 2))
    row = np.c_[
        (f[:, 0:2] - 500) / 300,
        d / 43,
        w / 15,
        -y.min(1) / 26 - w / 52,
        y.max(1) / 26 - w / 52,
        2 * f[:, [5, 7]],
        ink * 3,
        density * 3,
        empty / 3,
        above * 3,
    ]
    return row


def fit_response(folder, name, model, s, features, pts, rule):
    raw = json.loads((folder / "panel" / (name + ".json")).read_text())["pairs"]
    j = rule["used"]
    f = s["f"][j]
    g = s["g"][j]
    p = pts[j]
    v = features[j]
    coords = np.array([raw[i]["turns"] for i in j])
    rail = rails(p, f, rule)
    c = generate(model, v, rail, f)
    signs = rule["signs"]
    active = signs != 0
    side = rule["side"][active]
    true = coords[:, :, 1:3].copy()
    true[:, :, 0] += f[:, 2, None] - g[:, 2, None]
    true[:, :, 1] += (f[:, 3, None] - g[:, 3, None]) * 0.5 * side[None, :]
    control = c[:, : len(signs), -1][:, active]
    cm = field_map(p, v, f)
    return cm, true - control


def adapt(motion, sign):
    ctrl = np.zeros((len(motion), len(sign), 2))
    ctrl[:, sign != 0] = motion
    for j in np.flatnonzero(sign == 0):
        ctrl[:, j] = 0.5 * (
            (ctrl[:, j - 1] if j else 0) + (ctrl[:, j + 1] if j + 1 < len(sign) else 0)
        )
    return ctrl


def recover(path):
    c = []
    x = np.array(path[:2])
    j = 2
    while j < len(path):
        n = int(path[j])
        y = np.array(path[j + 1 : j + 1 + n * 2]).reshape(n, 2)
        parts = (
            np.stack([x, x + (y[0] - x) / 3, x + (y[0] - x) * 2 / 3, y[0]])
            if n == 1
            else np.vstack([x, y])
        )
        c.append(parts)
        x = y[-1]
        j += 1 + 2 * n
    return np.array(c)


def check(root, net, source):
    folder = root / "nibs/edge"
    m = Matrix(root)
    model = reader_model(folder / net)
    reader = restore(folder / source, m)
    result = []
    for name, _ in FONTS[:4]:
        item = json.loads((folder / (name + "-verify.json")).read_text())
        sheet, features, pts = panel(root, name, m, reader)
        a = read(folder / "rails" / source, name)
        with np.load(folder / (name + ".npz")) as d:
            tags = d["tags"][a["ids"]]
            f = d["f"][a["ids"]]
        table = {(cp, s, k): j for j, (cp, _, k, s, *_) in enumerate(tags)}
        diff = []
        counts = []
        for k, program in enumerate(item["programs"]):
            rule = fit(root, name, k, sheet)
            assert rule["count"] == program[0]
            assert np.array_equal(rule["signs"], program[1])
            spans = np.asarray(program[2])
            assert np.array_equal(rule["lines"], spans[:, 4])
            err = max(
                np.max(abs(program[3] - rule["mu"])),
                np.max(abs(rule["rotation"] - spans[:, :2])),
                np.max(abs(rule["lengths"] - spans[:, 2:4])),
            )
            assert err < 0.001, err
            ids = []
            paths = []
            for ch, stroke, kind, x, z, path in item["output"]:
                if k != kind or (ord(ch), stroke, k) not in table:
                    continue
                counts.append(int(path is not None))
                if path is None:
                    continue
                ids.append(table[ord(ch), stroke, k])
                paths.append(path)
            assert len(ids)
            v = a["field"][ids]
            r = a["rail"][ids]
            motion = None
            if k in (0, 3) and len(rule["signature"]) >= 3:
                design, delta = fit_response(folder, name, model, sheet, features, pts, rule)
                mu, bias, beta = ridge(design, delta, 1.1)
                curves = decode(m, v[:, 464:504], f[ids])
                x = field_map(curves, v, f[ids])
                z = ((x - mu) @ beta + bias).reshape(len(x), -1, 2)
                motion = adapt(np.clip(z, -22, 22), rule["signs"])
            ctrl = generate(model, v, r, f[ids], motion)
            for c, row, path in zip(ctrl, r, paths, strict=True):
                program = c[row[:, 12] > 0]
                result_js = recover(path)
                assert program.shape == result_js.shape
                diff.append(float(abs(program - result_js).max()))
        q = np.percentile(diff, [50, 95, 100])
        print(name, sum(counts), "of", len(counts), q.round(6), flush=True)
        result.append(dict(name=name, attempted=len(counts), used=sum(counts), error=q.tolist()))
    return result


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--net", default="ribbon")
    p.add_argument("--reader", default="glance")
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    report = check(a.root, a.net, a.reader)
    if a.out:
        a.out.write_text(json.dumps(report, allow_nan=False, indent=1) + "\n")
