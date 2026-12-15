"""A continuous column field conditioned on spelling in addition to sound.

A known form carries both the regular transcription embedding and an
additive variant. Unknown forms keep their parent embedding. Start from
the entire-column model and warm-start only the residuals from isolated
forms. All letter and boundary pixels are drawn together.
"""

from pathlib import Path
import torch
from torch import nn

from blocks import load_weights
from column_ink import Line, net_from
from jibo_data import read
from jibo_model import restore as isolated
from sources import hash_of


class SpelledCode(nn.Module):
    def __init__(self, base, parents):
        super().__init__()
        self.count = base.num_embeddings - 1
        self.base = base
        self.register_buffer("parent", torch.as_tensor(parents, dtype=torch.long))
        self.delta = nn.Embedding(len(parents) - self.count, base.embedding_dim, padding_idx=0)

    def forward(self, y):
        return self.base(self.parent[y]) + self.delta((y - self.count).clamp(min=0))


def setup(root, device):
    field, cfg = net_from(root, device)
    single = isolated(root, device=device)
    meta = read(root / "linked-bank/config.json")
    table = read(root / "jibo/groups.json")
    assert table["classes"] == meta["forms"]
    assert cfg["classes"] == meta["classes"] and cfg["bank"] == meta["base"]
    assert hash_of(root / "linked-bank/bank.npz") == meta["bank"]
    assert hash_of(root / "linked-bank/total.npy") == meta["total"]
    labels = list(range(len(cfg["classes"]) + 1)) + [r["label"] for r in meta["forms"]]
    field.code = SpelledCode(field.code, labels).to(device)
    field.code.delta.load_state_dict(single.variant.state_dict())
    field.train()
    field.requires_grad_(True)
    desc = {k: cfg[k] for k in ("classes", "books", "train_books", "d")}
    desc.update(
        parent=labels,
        forms=[r["char"] for r in meta["forms"]],
        bank=meta["bank"],
        base=meta["base"],
        source=hash_of(root / "column-ink/model.safetensors"),
        inputs={k: meta["splits"][k]["hash"] for k in ("train", "val")},
        delta=hash_of(root / "jibo-model/model.safetensors"),
    )
    return field, desc


def restore(root, device="cpu", folder=None):
    base = Path(folder or root / "linked-ink")
    cfg = read(base / "config.json")
    net = Line(len(cfg["classes"]), len(cfg["books"]), cfg["d"])
    net.code = SpelledCode(net.code, cfg["parent"])
    return load_weights(net, base / "model.safetensors", device), cfg
