"""Freeze a portable design rule from the training portion of the panel only."""

from argparse import ArgumentParser
from pathlib import Path
from hashlib import sha256
from subprocess import run

import numpy as np

from design_kit import brief, pack
from kana_data import HIRA, KATA, OFFER
from panel_context import PLATES, read_json, write
from ribbon_eye import FOLDER
from ribbon_exam import STEPS
from ribbon_families import SCALE, GATE
from ribbon_forecast import Forecast
from ribbon_runtime import tensor_data
from ribbon_turn import POLY, partners, design_shift
from ribbon_traits import TRAITS
from sources import ROOT, hash_of, HERE

ENGINES = {
    "desk": ["desk", "read", "dense", "optics", "search"],
    "warp": ["warp", "balance", "edge", "release"],
}
OUT = "portable-marks"


def build(root, skip_native=False):
    folder = root / FOLDER
    folder.mkdir(exist_ok=True, parents=True)
    signatures = {}
    for engine, files in ENGINES.items():
        src = HERE / ("ribbon_" + engine + ".rs")
        flags = ["rustc", "-O", "--edition=2024", "-D", "warnings", "--crate-type=cdylib"]
        if not skip_native:
            run([*flags, str(src), "-o", str(folder / (engine + ".so"))], check=True)
        loc = folder / (engine + ".wasm")
        wasm = [
            "--target",
            "wasm32-unknown-unknown",
            "-Clto=fat",
            "-Cpanic=abort",
            "-Cstrip=symbols",
        ]
        if engine == "desk":
            wasm.extend(["-Ctarget-feature=+simd128"])
        run([*flags, *wasm, str(src), "-o", str(loc)], check=True)
        signatures[engine] = dict(
            code=hash_of(loc), rust={k: hash_of(HERE / ("ribbon_" + k + ".rs")) for k in files}
        )
    write(folder / "engines.json", signatures)


def peers(f):
    # Only license a turn-on/turn-off decision when the affinity is high
    # against every other letter in the complete reference plate. A single
    # custom glyph should not produce a new partner by eliminating rivals.
    affinity = {}
    for c in HIRA + KATA:
        a = partners(f, c, PLATES["both"])
        if a is None or a.score < 0.46 or len(a.partners) < 3:
            continue
        pairs = {}
        for k, t in a.partners.items():
            shift = None
            if f.m.axis[k] and f.m.axis[t]:
                delta = design_shift(f.m, k, t)
                if delta is not None:
                    shift = [delta[0].tolist(), delta[1].tolist(), float(delta[2, 0])]
            pairs[str(k)] = [int(t), float(a.weights[k]), shift]
        affinity[c] = dict(peer=a.peer, score=a.score, pairs=pairs)
    return affinity


def quantize(links):
    # The constant across a row of attention logits disappears under
    # softmax. Use a common signed scale for slopes and offsets.
    size = [12.0, 52.0, 56.0]
    clips = []
    for z, g in enumerate(size):
        v = links[..., z]
        if z == 0:
            a = np.rint((v.max(axis=2, keepdims=True) - v) * g)
        else:
            a = 128 + np.rint(v * g)
        clips.append(a.clip(0, 255).astype(np.uint8))
    return size, b"".join(a.tobytes() for a in clips)


def make(root, name, reader):
    folder = root / FOLDER
    engines = read_json(folder / "engines.json")
    for k, info in engines.items():
        assert info["code"] == hash_of(folder / (k + ".wasm"))
        assert all(v == hash_of(HERE / ("ribbon_" + s + ".rs")) for s, v in info["rust"].items())
    f = Forecast(root, name)
    m = f.m
    inp = np.flatnonzero(m.group(OFFER))
    out = np.flatnonzero(m.group(HIRA + KATA))
    by = quantize(f.links[out][:, :, inp])
    chunks = {
        "relations": by[1],
        "net": tensor_data(root, reader).tobytes(),
        "mean": f.mean.astype("<f4").tobytes(),
        "sd": f.sd.astype("<f4").tobytes(),
        **{k: (folder / (k + ".wasm")).read_bytes() for k in engines},
    }
    tasks = dict(
        stats=TRAITS,
        gain=by[0],
        r=inp.tolist(),
        q=out.tolist(),
        scale=SCALE.tolist(),
        gate=GATE,
        marks=[[t.c, t.axis, t.location.tolist(), int(m.n[i])] for i, t in enumerate(m.table)],
        peers=peers(f),
        fit=POLY.tolist(),
        opt=STEPS["all"].settings().tolist(),
        reader=reader,
    )
    h = sha256(brief(tasks).encode())
    print(f"{len(out)} marks x {len(inp)} references", flush=True)
    for k, v in chunks.items():
        h.update(v)
        tasks[k] = pack(v)
        print(k, len(v), len(tasks[k]), flush=True)
    tasks["revision"] = h.hexdigest()
    return tasks


def prepare(root, name, reader, compile):
    if compile:
        build(root)
    folder = root / OUT
    folder.mkdir(exist_ok=True, parents=True)
    f = folder / (reader + ".json")
    tasks = make(root, name, reader)
    f.write_text(brief(tasks))
    print(f, f.stat().st_size, hash_of(f), flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--name", default="shared")
    p.add_argument("--reader", default="mixture")
    p.add_argument("--compile", action="store_true")
    prepare(**vars(p.parse_args()))
