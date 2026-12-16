"""Open horizontal terminals beside stems. Measurements in units of 1000/em."""

import json
import os
from pathlib import Path

BASE = Path(os.environ.get("FRHOME", "work/inklab/frames")).parent
HOME = BASE / "bar"
FACES = ("Light", "Regular", "Medium")


def require(flag, reason):
    if not flag:
        raise ValueError(reason)


def pack(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def read(p):
    return json.loads(p.read_bytes())


def stream(p):
    with p.open() as f:
        yield from map(json.loads, f)
