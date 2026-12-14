"""Nonlinear decoder for unseen *combinations* of seen role tokens."""

import argparse
import copy
import json
import math
from pathlib import Path
import time

import numpy as np
from PIL import Image
import torch

from blocks import ema_update, save_weights, seed_all
from cool import pace
from role_data import Lexicon, Pieces
from roles import (
    Reader,
    attach,
    model_name,
    context,
    direct_loss,
    flow_loss,
    format_codes,
    as_ink,
    nearest,
)
from sources import ROOT, hash_of


class Corpus:
    def __init__(self, root, device, witness=False, transport=False):
        data = Pieces(root)
        bank = Lexicon(root)
        self.version = bank.version
        if hash_of(data.folder / "ids.json") != bank.meta["origin"]:
            raise ValueError("lexicon split mismatch")
        self.device = device

        def tensor(x):
            return torch.from_numpy(np.ascontiguousarray(x)).to(device)

        def targets(rows):
            ids = np.array([data.index[c] for c, q, j in rows])
            return tensor(np.stack([stream[ids] for stream in data.source], 1))

        rows = data.rows["train"]
        comp = [q for c, q, _ in rows]
        counts = np.asarray([bank.support(q) for q in comp]) - 1
        use = np.flatnonzero((counts > 0).all(1))
        self.train_x = tensor(np.load(root / "role-data/excluded.npy", mmap_mode="r")[use])
        self.train_y = targets([rows[j] for j in use])
        self.train_labels = tensor(context(counts, comp)[use])
        self.letters = len(use)
        # Fixed uniformly sampled validation questions, same in both cuts.
        v = [r for r in data.rows["val"] if min(bank.support(r[1])) > 0]
        chosen = np.random.default_rng(124851).permutation(len(v))[:160]
        selected = [v[i] for i in chosen]
        formulas = [q for c, q, _ in selected]
        terms, counts0 = bank.role(formulas)
        self.check_x = tensor(terms.astype(np.float16))
        self.check_labels = tensor(context(counts0, formulas))
        self.check_y = targets(selected)
        self.witness = None
        self.sections = None
        if witness:
            from role_witness import Witness

            table = Witness(root, bank)
            cfg = json.loads((root / "role-witness/config.json").read_text())
            if cfg["rows"] != bank.meta["origin"]:
                raise ValueError("target split mismatch")
            self.witness = table.version
            self.examples = tensor(np.load(root / "role-witness/records.npy"))
            picks = np.load(root / "role-witness/picks.npy")[use]
            if (picks < 0).any() or (picks == use[:, None, None]).any():
                raise ValueError("self reference")
            self.picks = tensor(picks.astype(np.int64))
            self.check_examples = tensor(table.query(formulas)[0])
            if transport:
                from sections import Sections

                extra = Sections(root, bank, table)
                self.sections = extra.version
                self.lines = tensor(np.load(root / "role-sections/excluded.npy")[use])
                self.sdf = tensor(np.load(root / "role-sections/dist.npy"))
                counted, source = extra.query(formulas)
                self.check_lines = tensor(counted)
                self.check_sdf = tensor(source)

    def choose(self, n):
        dev = self.device
        pick = torch.randint(self.letters, (n,), device=dev)
        styles = torch.randint(2, (n,), device=dev)
        feat, flags = format_codes(self.train_x[pick], self.train_labels[pick], styles)
        if self.witness is not None:
            # 75% central, 12.5% second, 12.5% third for each role.
            rank = (torch.randint(8, (n, 2, 1), device=dev) - 5).clamp_min(0)
            chosen = self.picks[pick].gather(2, rank).squeeze(2)
            feat = attach(feat, self.examples[chosen], styles)
        inputs = (feat, flags)
        if self.sections is not None:
            from transport import ordered

            inputs += ordered(self.lines[pick], self.sdf[chosen], styles)
        return inputs, self.train_y[pick, styles]

    def batches(self, n):
        for s in range(2):
            for i in range(0, len(self.check_x), n):
                cut = slice(i, i + n)
                z = self.check_x[cut]
                ids = torch.full((len(z),), s, device=z.device)
                feat, flags = format_codes(z, self.check_labels[cut], ids)
                if self.witness is not None:
                    feat = attach(feat, self.check_examples[cut], ids)
                inputs = (feat, flags)
                if self.sections is not None:
                    from transport import ordered

                    inputs += ordered(self.check_lines[cut], self.check_sdf[cut], ids)
                yield inputs, self.check_y[cut, s]


@torch.inference_mode()
def assess(net, data, n, path):
    losses = []
    proofs = []
    rng = torch.Generator(device=data.device).manual_seed(417582)
    for j, (inp, y) in enumerate(data.batches(n)):
        feat = inp[0]
        if data.sections is None:
            code = net.prepare(*inp)
        if net.flow:
            losses.append(float(flow_loss(net, code, y, rng)))
        else:
            if data.sections is None:
                pred = as_ink(net(*code))
            else:
                pred = as_ink(net(*inp)[0])
            target = y[..., 0].float() / 255.0
            a = pred >= 0.5
            b = target >= 0.5
            losses.extend((-((a & b).sum((1, 2)) / (a | b).sum((1, 2)).clamp_min(1))).tolist())
            if j % math.ceil(len(data.check_x) / n) == 0:
                k = min(7, len(a))
                stack = torch.stack([nearest(feat[:k]), pred[:k], target[:k]], 1)
                proofs.append(stack.cpu().numpy().transpose(1, 2, 0, 3).reshape(3 * 128, -1))
        pace(data.device)
    if proofs:
        Image.fromarray(np.rint(255.0 - 255.0 * np.vstack(proofs)).astype("uint8")).save(
            path / "proof.png"
        )
    return float(np.mean(losses))


def run(a):
    seed_all(a.seed)
    if a.device == "cpu":
        torch.set_num_threads(a.threads)
    if a.transform:
        if a.flow:
            raise ValueError("flow and transport are separate experiments")
        a.witness = True
    folder = a.out or a.root / model_name(a.flow, a.witness, a.transform)
    folder.mkdir(exist_ok=True)
    if a.transform:
        from transport import Transfer, loss as transfer_loss

        net = Transfer(a.d, warp=a.transform != "counted", counts=a.transform != "moved").to(
            a.device
        )
        if a.initialize:
            from blocks import load_weights

            warm = load_weights(
                Reader(a.d, False, True), a.initialize / "model.safetensors", a.device
            )
            net.load_state_dict(warm.state_dict(), strict=False)
            del warm
    else:
        net = Reader(a.d, a.flow, a.witness).to(a.device)
    corpus = Corpus(a.root, a.device, a.witness, bool(a.transform))
    ema = copy.deepcopy(net).eval().requires_grad_(False)
    cfg = dict(
        flow=a.flow,
        seed=a.seed,
        steps=a.steps,
        d=a.d,
        lr=a.lr,
        batch=a.batch,
        letters=corpus.letters,
        params=sum(p.numel() for p in net.parameters()),
        lexicon=corpus.version,
        check=a.check,
    )
    if a.witness:
        cfg["witness"] = corpus.witness
    if a.transform:
        cfg.update(
            transform=a.transform,
            sections=corpus.sections,
            penalty=a.penalty if net.counts else 0.0,
            init=hash_of(a.initialize / "model.safetensors") if a.initialize else None,
        )
    opt = torch.optim.AdamW(
        net.parameters(), lr=a.lr, betas=(0.9, 0.978), weight_decay=0.021, foreach=True
    )
    index = 0
    best = 1.0e8
    state = folder / "resume.pt"
    if a.resume and state.exists():
        payload = torch.load(state, map_location=a.device, weights_only=True)
        if cfg != payload["config"]:
            raise ValueError("resume settings changed")
        net.load_state_dict(payload["model"])
        ema.load_state_dict(payload["ema"])
        opt.load_state_dict(payload["opt"])
        torch.set_rng_state(payload["rng"].cpu())
        if a.device == "cuda" and payload["gpu"] is not None:
            torch.cuda.set_rng_state(payload["gpu"].cpu())
        best = payload["best"]
        index = payload["index"]
        del payload
    print(cfg, "from", index, flush=True)
    (folder / "config.json").write_text(json.dumps(cfg, indent=1) + "\n")
    now = time.monotonic()
    total = 0.0
    count = 0
    for i in range(index + 1, a.steps + 1):
        for pg in opt.param_groups:
            pg["lr"] = (
                a.lr
                * min(1.0, 0.05 + i / 380.0)
                * (0.12 + 0.88 * math.cos(i / a.steps * math.pi * 0.5) ** 2)
            )
        inputs, y = corpus.choose(a.batch)
        if a.transform:
            loss = transfer_loss(net(*inputs), y, cfg["penalty"] * min(1.0, i / 800.0))
        else:
            code = net.prepare(*inputs)
            loss = flow_loss(net, code, y) if a.flow else direct_loss(net(*code), y)
        opt.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), 1.2)
        opt.step()
        if i % 3 == 0:
            ema_update(ema, net, min(0.981, 1 - 6 / (i + 8)))
        pace(a.device)
        total += float(loss.detach())
        count += 1
        if i % 120 == 0 or i in (1, 10, 40, a.steps):
            if not np.isfinite(total):
                raise ValueError("loss diverged")
            print(
                i,
                "loss",
                round(total / count, 6),
                "elapsed",
                round(time.monotonic() - now, 1),
                flush=True,
            )
            total = 0.0
            count = 0
        if i % a.check == 0 or i == a.steps:
            score = assess(ema, corpus, a.batch, folder)
            if score < best:
                save_weights(ema, folder)
                best = score
                (folder / "best.json").write_text(json.dumps(dict(step=i, value=best)) + "\n")
            print("validation", i, round(score, 7), round(best, 7), flush=True)
            with (folder / "history.jsonl").open("a") as f:
                print(json.dumps(dict(step=i, value=score)), file=f)
            tmp = state.with_suffix(".partial")
            torch.save(
                dict(
                    index=i,
                    best=best,
                    config=cfg,
                    rng=torch.get_rng_state(),
                    gpu=torch.cuda.get_rng_state() if a.device == "cuda" else None,
                    model=net.state_dict(),
                    ema=ema.state_dict(),
                    opt=opt.state_dict(),
                ),
                tmp,
            )
            tmp.replace(state)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--steps", type=int, default=19200)
    ap.add_argument("--seed", type=int, default=411082)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--d", type=int, default=40)
    ap.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    ap.add_argument("--lr", type=float, default=0.00049)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--check", type=int, default=480)
    ap.add_argument("--witness", action="store_true")
    ap.add_argument("--transform", choices=["transport", "moved", "counted"], default="")
    ap.add_argument("--penalty", type=float, default=0.16)
    ap.add_argument("--initialize", type=Path)
    ap.add_argument("--flow", action="store_true")
    ap.add_argument("--resume", action="store_true")
    run(ap.parse_args())
