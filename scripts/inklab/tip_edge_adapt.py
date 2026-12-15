"""Optimize a small residual in pen space on the reader's own type sample.

This is independent of learning an attention network. Only the 32 paired
practice letters are involved. No strokes from the text being set.
"""

import numpy as np
import torch
from tip_edge_loss import Bounds
from tip_edge_read import features, read
from tip_practice import adjust, guide, taper


def control_codes(m, panel, plain):
    fits = [guide(m, panel if k == 0 else plain, k) for k in range(4)]
    return adjust(panel["kind"], panel["z"], panel["z1"], fits)


def widths(d):
    return np.c_[d["f"][:, 2:4], d["g"][:, 3]]


def coach(m, sheet, prior, steps=60, penalty=160.0, weight=1.0, lr=0.011, fade=None):
    bounds = Bounds(m, "cpu")
    fade = torch.tensor(taper(m), dtype=torch.float32) if fade is None else fade.detach().cpu()
    d = {**sheet, "old": prior}
    x = torch.tensor(features(m, d))
    ids = torch.tensor(d["kind"]).long()
    w = torch.tensor(widths(d))
    y = torch.tensor(d["goal"])
    z = torch.tensor(prior)
    part = torch.zeros(4, 40, requires_grad=True)
    opt = torch.optim.Adam([part], lr=lr)
    rate = torch.optim.lr_scheduler.CosineAnnealingLR(opt, steps)
    for _ in range(steps):
        code = z + part[ids] @ fade
        error, _ = bounds.error(x, w, y, code, weight=weight)
        obj = error + penalty * part.square().mean()
        opt.zero_grad()
        obj.backward()
        opt.step()
        rate.step()
    return (part.detach() @ fade).numpy()


def coaching(root, m, name, model=None):
    from tip_edge_model import predict

    folder = root / "nibs/edge"
    blank = read(folder, name + "-control")
    plain = read(root / "nibs/practice", name)
    prior = control_codes(m, blank, plain)
    guess = prior
    if model is not None:
        guess = predict(model, m, {**blank, "old": prior}, blank)
    return coach(m, blank, guess, fade=model.fade if model is not None else None)
