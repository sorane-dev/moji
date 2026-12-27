"""Bind resumable predictions to the inputs and the precise GIDs that produced them."""

from __future__ import annotations

import hashlib
import json
import tempfile
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path

import cv2
import freetype as ft
import numpy as np


def fingerprint(model, font, binary, **settings):
    def sha(path):
        with Path(path).open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()

    return json.dumps(
        {
            "model": sha(model),
            "font": sha(font),
            "binary": sha(binary),
            "freetype": ft.version(),
            "cv2": cv2.__version__,
            "numpy": np.__version__,
            **settings,
        },
        sort_keys=True,
        allow_nan=False,
    )


@dataclass(frozen=True)
class Chunk:
    path: Path
    key: str
    gids: tuple[int, ...]
    lengths: tuple[int, ...] | None = None

    def __post_init__(self):
        if not self.gids or len(set(self.gids)) != len(self.gids) or min(self.gids) < 0:
            raise ValueError("Expected unique nonnegative GIDs")
        if self.lengths is not None and (
            len(self.lengths) != len(self.gids) or min(self.lengths) < 1
        ):
            raise ValueError("Expected point counts for all GIDs")

    def validate(self, data):
        if self.lengths is None:
            for name in ("src", "pred"):
                if (
                    data[name].shape != (len(self.gids), 256, 256)
                    or data[name].dtype != np.uint8
                ):
                    raise ValueError(f"Bad {name} in {self.path}")
        else:
            d = data["deltas"]
            if (
                d.shape != (sum(self.lengths), 3, 2)
                or d.dtype != np.float32
                or not np.isfinite(d).all()
            ):
                raise ValueError(f"Bad deltas in {self.path}")

    def read(self):
        try:
            with (
                self.path.open("rb") as stream,
                np.load(stream, allow_pickle=False) as z,
            ):
                if z["key"].item() != self.key or not np.array_equal(
                    z["gids"], self.gids
                ):
                    raise ValueError("Different inputs or GID order")
                if self.lengths is None:
                    data = {"src": z["src"], "pred": z["pred"]}
                else:
                    if not np.array_equal(z["lengths"], self.lengths):
                        raise ValueError("Different point counts")
                    data = {"deltas": z["deltas"]}
                self.validate(data)
                return data
        except (
            KeyError,
            ValueError,
            TypeError,
            EOFError,
            FileNotFoundError,
            zipfile.BadZipFile,
            zlib.error,
        ) as exc:
            raise ValueError(
                f"Incomplete or incompatible {self.path}, rerun infer: {exc}"
            ) from exc

    def ready(self):
        try:
            self.read()
        except ValueError:
            return False
        return True

    def write(self, **data):
        self.validate(data)
        self.path.parent.mkdir(exist_ok=True, parents=True)
        if self.lengths is not None:
            data["lengths"] = np.asarray(self.lengths, dtype=np.uint32)
        # A killed worker or a concurrent retry must never expose half of a zip file.
        with tempfile.TemporaryDirectory(dir=self.path.parent) as tmp:
            file = Path(tmp) / self.path.name
            np.savez_compressed(
                file, key=self.key, gids=np.asarray(self.gids, dtype=np.uint32), **data
            )
            file.replace(self.path)
