"""Deterministic Ridge cross-font projection for 512D orientation features.

Maps source-font (e.g. IPAmj / acgjm) 512D descriptors into Noto Serif CJK's
512D descriptor space using a closed-form L2-regularized linear map fitted
strictly on verified character pairs disjoint from any evaluation set.

Designed for Stage-1 candidate retrieval only: final variant verification
should always use an unlearned Stage-2 check (fine.shift_score / fine.discrepancy)
so localized rare variant details are never smoothed away.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from noto_parts import check


@dataclass(frozen=True)
class Projection:
    """Closed-form Ridge map: y_hat = (x - src_mean) @ weights + tgt_mean."""

    src_mean: np.ndarray
    tgt_mean: np.ndarray
    weights: np.ndarray
    soft: bool
    alpha: float
    train_count: int
    train_digest: str

    def __post_init__(self):
        check(
            self.src_mean.shape == (512,)
            and self.tgt_mean.shape == (512,)
            and self.weights.shape == (512, 512),
            "Expected 512D cross-font projection",
        )

    def apply(self, features: np.ndarray) -> np.ndarray:
        """Project (N, 512) descriptors and round to float32 integers for exact dot products."""
        x = np.asarray(features, dtype=np.float64)
        check(x.ndim == 2 and x.shape[1] == 512, "Expected (N, 512) feature matrix")
        mapped = (x - self.src_mean.astype(np.float64)) @ self.weights.astype(
            np.float64
        ) + self.tgt_mean.astype(np.float64)
        # Keep non-negative integer-rounded descriptors compatible with profiles.distances
        return np.rint(np.maximum(mapped, 0.0)).astype(np.float32)

    def save(self, path: Path) -> None:
        meta = {
            "soft": self.soft,
            "alpha": self.alpha,
            "train_count": self.train_count,
            "train_digest": self.train_digest,
        }
        np.savez_compressed(
            path,
            src_mean=self.src_mean.astype(np.float32),
            tgt_mean=self.tgt_mean.astype(np.float32),
            weights=self.weights.astype(np.float32),
            meta=np.array(json.dumps(meta, sort_keys=True)),
        )

    @classmethod
    def load(cls, path: Path) -> Projection:
        with np.load(path, allow_pickle=False) as data:
            meta = json.loads(str(data["meta"]))
            return cls(
                src_mean=data["src_mean"].astype(np.float32),
                tgt_mean=data["tgt_mean"].astype(np.float32),
                weights=data["weights"].astype(np.float32),
                soft=bool(meta["soft"]),
                alpha=float(meta["alpha"]),
                train_count=int(meta["train_count"]),
                train_digest=str(meta["train_digest"]),
            )


def fit(
    src_features: np.ndarray,
    tgt_features: np.ndarray,
    *,
    soft: bool = True,
    alpha: float = 0.1,
    train_ids: list[str] | None = None,
) -> Projection:
    """Fit a closed-form Ridge projection from aligned (src, tgt) 512D pairs."""
    check(
        src_features.shape == tgt_features.shape
        and src_features.ndim == 2
        and src_features.shape[1] == 512
        and len(src_features) >= 64,
        "Need at least 64 aligned 512D training pairs",
    )
    n, d = src_features.shape
    mu_s = src_features.mean(axis=0, dtype=np.float64)
    mu_t = tgt_features.mean(axis=0, dtype=np.float64)
    xs = src_features.astype(np.float64) - mu_s
    xt = tgt_features.astype(np.float64) - mu_t
    gram = xs.T @ xs
    scale = float(np.trace(gram)) / d
    reg = alpha * scale
    weights = np.linalg.solve(gram + reg * np.eye(d), xs.T @ xt)
    digest_payload = (
        ",".join(train_ids).encode("utf8")
        if train_ids is not None
        else hashlib.sha256(src_features.tobytes()).hexdigest().encode("utf8")
    )
    return Projection(
        src_mean=mu_s.astype(np.float32),
        tgt_mean=mu_t.astype(np.float32),
        weights=weights.astype(np.float32),
        soft=soft,
        alpha=alpha,
        train_count=n,
        train_digest=hashlib.sha256(digest_payload).hexdigest(),
    )


def fit_cli(args):
    """Fit a deterministic IPAmj -> Noto Serif CJK projection on verified body.txt pairs."""
    import csv

    import freetype as ft
    from fontTools.ttLib import TTFont

    from ..mincho.quickproof.run import impression
    from . import identify, orientation, profiles

    mincho_dir = Path(__file__).resolve().parents[1] / "mincho"
    compat = set()
    with (mincho_dir / "compatibility.tsv").open(encoding="utf8") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            compat.add(row["char"])
    body = [
        ch
        for line in (mincho_dir / "body.txt").read_text(encoding="utf8").splitlines()
        for ch in line.strip()
        if ch not in compat
    ]

    with TTFont(args.font, fontNumber=0, lazy=True) as nf:
        noto_map = dict(identify.alphabet(nf))
    with TTFont(args.source, lazy=True) as sf:
        src_cmap = sf.getBestCmap()
        src_rev = sf.getReverseGlyphMap()

    pairs = [
        (ch, src_rev[src_cmap[ord(ch)]], noto_map[ch])
        for ch in body
        if ch in noto_map and ord(ch) in src_cmap
    ]
    if args.max_train and len(pairs) > args.max_train:
        stride = max(1, len(pairs) // args.max_train)
        pairs = pairs[::stride][: args.max_train]
    check(len(pairs) >= 64, "Insufficient verified pairs for cross-font projection")

    src_ft = ft.Face(str(args.source), index=0)
    noto_ft = ft.Face(str(args.font), index=0)
    src_tiles = np.stack([profiles.crop(impression(src_ft, sg)) for _, sg, _ in pairs])
    tgt_tiles = np.stack([profiles.crop(impression(noto_ft, ng)) for _, _, ng in pairs])
    src_f = orientation.encode(src_tiles, soft=args.soft)
    tgt_f = orientation.encode(tgt_tiles, soft=args.soft)

    proj = fit(
        src_f,
        tgt_f,
        soft=args.soft,
        alpha=args.alpha,
        train_ids=[ch for ch, _, _ in pairs],
    )
    args.dest.parent.mkdir(parents=True, exist_ok=True)
    proj.save(args.dest)
    print(
        f"Saved cross-font projection ({proj.train_count} pairs, soft={proj.soft}, alpha={proj.alpha}) -> {args.dest}",
        flush=True,
    )
