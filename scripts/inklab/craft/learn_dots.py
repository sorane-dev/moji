"""Learn placement *and* a whole contour for a detached point.

The pen reads neutral path/context features and other strokes printed
in the same hand. Curved and squared tips have separate close commands.
Coordinates are measured in 1/1000 em. No name or code point as input.
"""

import json
from argparse import ArgumentParser
from time import monotonic

import numpy as np
import torch
import torch.nn.functional as F
from safetensors.torch import load_file
from torch import nn

import cool
from blocks import save_weights, seed_all
from sources import ROOT, hash_of

base = ROOT / "nibs/craft/dots"


def data(key, device):
    name = base / (key + ".samples")
    info = json.loads((base / (key + ".json")).read_text())
    assert info["sha"] == hash_of(name)
    raw = np.fromfile(name, "<f4").reshape(-1, 104)
    book = json.loads((base / "book.json").read_text())
    m = max(len(b["match"]) for b in book.values())
    s = np.zeros((25, m, 99), np.float32)
    for index, label, count, _ in info["counts"]:
        if label not in book:
            assert count == 0
            continue
        a = book[label]["match"]
        s[index, : len(a)] = a
    return tuple(torch.as_tensor(a, device=device) for a in (raw, s))


def points(x, y):
    # Start at the hinted origin. A hint doesn't constrain pressure or
    # either end of the mark. The only fixed target is the writing system.
    a = y[:, :2]
    b = x[:, :2] * (x[:, 2:3] * (1000 / 3)) + y[:, 2:4]
    v = b - a
    w = y[:, 4:5]
    unit = F.normalize(v, dim=1, eps=1.0)
    normal = torch.stack([-unit[:, 1], unit[:, 0]], 1)
    t = y[:, 5:].reshape(-1, 18, 4)
    pos = a[:, None] + v[:, None] * t[:, :, :1] + (w * normal)[:, None] * t[:, :, 1:2]
    ang = unit[:, None] * t[:, :, 2:3] + normal[:, None] * t[:, :, 3:]
    return pos, F.normalize(ang, dim=-1, eps=0.10)


def feed(n, d, k):
    return nn.Sequential(
        nn.Linear(n, d), nn.SiLU(), nn.Linear(d, d), nn.SiLU(), nn.Linear(d, k)
    )


class Drop(nn.Module):
    def __init__(self):
        super().__init__()
        self.position = feed(24, 56, 5)
        self.choose = feed(20, 32, 1)
        for t in [self.position, self.choose]:
            nn.init.zeros_(t[-1].weight)
            nn.init.zeros_(t[-1].bias)

    def forward(self, x, kind, bank, prior=False):
        mask = bank[:, :, 24] > 0
        cnt = mask.sum(-1, keepdim=True).clamp_min(1)
        width = bank[:, :, 25].sum(-1, keepdim=True) / cnt
        turn = bank[:, :, 26].sum(-1, keepdim=True) / cnt
        poses = bank[:, :, :3]
        delta = x[:, None, :3] - poses
        orient = delta[:, :, :2].square().sum(-1)
        size = delta[:, :, 2]
        prior_score = -2.6 * orient - 2.25 * size.abs()
        weight = F.softmax(prior_score.masked_fill(~mask, -1000), 1)
        local = (weight[:, :, None] * bank[:, :, 19:24]).sum(1)
        f = torch.cat(
            [
                x,
                kind[:, None],
                width * 0.01,
                turn * 0.012,
                local[:, 4:5] * 0.01,
                x[:, 2:3] * 100 / width,
            ],
            -1,
        )
        aim = self.position(f)
        if prior:
            aim = aim * 0.0
        displacement = 86 * torch.tanh(aim[:, :4])
        proposed = width * (1 + 0.72 * torch.tanh(aim[:, 4:5]))
        gain = 0.43 if not prior else 1.0
        w = proposed + (local[:, 4:5] - width) * gain
        shift = torch.cat([displacement, w], 1)
        chord = (
            x[:, :2] * x[:, 2:3] * (1000 / 3)
            + displacement[:, 2:4]
            - displacement[:, :2]
        )
        length = torch.linalg.vector_norm(chord, dim=1, keepdim=True)
        axis = F.normalize(chord, dim=1, eps=1.0)
        trace = bank[:, :, 27:].reshape(*bank.shape[:2], 18, 4)
        u = bank[:, :, 24]
        rv = bank[:, :, 25]
        ratio = (length / u.clamp_min(10)).clamp(0.38, 2.65)
        shape = (width / 100)[:, None].expand(-1, bank.shape[1], -1)
        q = torch.cat([x[:, :3], kind[:, None], axis, length / 300, w / 100], 1)
        feature = torch.cat(
            [
                q[:, None].expand(-1, bank.shape[1], -1),
                poses,
                delta,
                ratio[:, :, None],
                (rv / 100)[:, :, None],
                (u / 300)[:, :, None],
                shape,
                trace[:, :, 0, 1:2],
                trace[:, :, 5, 1:2],
            ],
            -1,
        )
        logits = self.choose(feature).squeeze(-1)
        if prior:
            logits = logits * 0.0
        score = prior_score + logits.clamp(-16, 16)
        a = F.softmax(score.masked_fill(~mask, -1000), 1)
        return torch.cat([shift, (a[:, :, None] * bank[:, :, 27:]).sum(1)], 1)


def metrics(model, b, s, prior=False):
    x = b[:, 4:23]
    kind = b[:, 3]
    bank = s[b[:, 0].long()]
    y = torch.cat([b[:, 23:28], b[:, 31:103]], -1)
    q = model(x, kind, bank, prior)
    a, u = points(x, q)
    t, v = points(x, y)
    d = torch.sqrt((a - t).square().sum(-1) + 0.01).mean(-1)
    c = torch.sqrt(
        ((a - a.mean(1, keepdim=True)) - (t - t.mean(1, keepdim=True))).square().sum(-1)
        + 0.01
    ).mean(-1)
    g = (1 - (u * v).sum(-1)).mean(-1)
    w = (q[:, 4] - y[:, 4]).abs()
    e = (q[:, :4] - y[:, :4]).abs().mean(-1)
    loss = d + 0.65 * c + 11 * g + 0.59 * w + 0.30 * e
    return loss.mean(), torch.stack([d, c, w, e, g], -1).detach(), q


@torch.inference_mode()
def score(model, raw, s, o, prior=False, save=False):
    model.eval()
    res = []
    pred = []
    for b in raw.split(1536):
        _, m, q = metrics(model, b, s, prior)
        res.append(m)
        if save:
            pred.append(q)
        cool.pace(o.device)
    if save:
        np.savez_compressed(
            base / o.name / "outputs.npz",
            raw=raw.cpu().numpy(),
            q=torch.cat(pred).cpu().numpy(),
        )
    return torch.cat(res).cpu().numpy()


def run(o):
    dest = base / o.name
    dest.mkdir(exist_ok=True)
    seed_all(o.seed)
    model = Drop().to(o.device)
    if o.test:
        model.load_state_dict(load_file(dest / "model.safetensors"))
        raw, s = data("test", o.device)
        ids = raw[:, 0].cpu().numpy().astype(int)
        for prior in (True, False):
            e = score(model, raw, s, o, prior, not prior)
            for i in range(4):
                print(i, (ids == i).sum(), e[ids == i].mean(0).round(3))
            print("prior" if prior else "net", len(e), e.mean(0).round(3))

        def layers(net):
            return [
                [t.weight.detach().cpu().tolist(), t.bias.detach().cpu().tolist()]
                for t in net
                if isinstance(t, nn.Linear)
            ]

        out = {"position": layers(model.position), "choose": layers(model.choose)}
        (dest / "layers.json").write_text(
            json.dumps(out, separators=(",", ":"), allow_nan=False)
        )
        return
    train, bank = data("train", o.device)
    val, seen = data("validation", o.device)
    hold = val[:, 0].cpu().numpy() >= 18
    print(len(train), len(val), hold.sum(), sum(x.numel() for x in model.parameters()))

    def validate(prior=False):
        e = score(model, val, seen, o, prior)
        return np.stack([e[~hold].mean(0), e[hold].mean(0)]).astype(float)

    old = validate(True)
    print("prior", old.round(2))
    log = {
        "seed": o.seed,
        "steps": o.steps,
        "batch": o.batch,
        "every": o.every,
        "files": [hash_of(base / (s + ".samples")) for s in ["train", "validation"]],
        "book": hash_of(base / "book.json"),
        "prior": old.tolist(),
        "trace": [],
    }
    rng = np.random.default_rng(o.seed)
    opt = torch.optim.AdamW(model.parameters(), lr=0.002, weight_decay=0.032)
    rate = torch.optim.lr_scheduler.OneCycleLR(
        opt, max_lr=0.0026, total_steps=o.steps, pct_start=0.105, cycle_momentum=False
    )
    best = np.inf
    now = monotonic()
    for step in range(1, o.steps + 1):
        model.train()
        opt.zero_grad(set_to_none=True)
        idx = torch.as_tensor(rng.integers(len(train), size=o.batch), device=o.device)
        loss, _, _ = metrics(model, train[idx], bank)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0, error_if_nonfinite=True)
        opt.step()
        rate.step()
        cool.pace(o.device)
        if step % o.every and step != o.steps:
            continue
        v = validate()
        value = float(
            np.array([0.65, 0.35]) @ v @ np.array([0.65, 0.60, 0.40, 0.17, 3.0])
        )
        if value < best:
            save_weights(model, dest)
            log["step"] = step
            best = value
        log["trace"].append(
            {
                "step": step,
                "v": v.tolist(),
                "value": value,
                "loss": loss.detach().item(),
            }
        )
        log["sha"] = hash_of(dest / "model.safetensors")
        (dest / "log.json").write_text(json.dumps(log, allow_nan=False) + "\n")
        print(
            step,
            round(monotonic() - now),
            v[:, :3].flatten().round(2),
            round(value, 2),
            log["step"],
            flush=True,
        )


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("--device", default="cuda")
    p.add_argument("--name", default="drip")
    p.add_argument("--steps", type=int, default=4400)
    p.add_argument("--every", type=int, default=220)
    p.add_argument("--batch", type=int, default=512)
    p.add_argument("--test", action="store_true")
    p.add_argument("--seed", type=int, default=921037)
    run(p.parse_args())
