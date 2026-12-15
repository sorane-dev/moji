"""Compile the local CPU browser model, with a versioned numerical archive.

Only train-derived means and learned weights leave the training folders.
No validation/test pages or lookup table of generated outputs is included.
"""

from argparse import ArgumentParser
from base64 import b64encode
from dataclasses import asdict
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import zlib

import numpy as np
from safetensors.numpy import load_file
from jibo_data import read
from linked_draft import inventory
from linked_ink import CHOICES
from column_clarity import RELEASE
from column_bank import PITCH, AMOUNT, FACTOR
from sources import HERE, ROOT, hash_of

STEPS = 12


def binary(src, dir):
    output = []
    for i, feature in enumerate(["+simd128", "+simd128,+relaxed-simd"]):
        target = dir / ("field" + str(i) + ".wasm")
        subprocess.run(
            [
                "rustc",
                "--edition=2024",
                "--target",
                "wasm32-unknown-unknown",
                "--crate-type=cdylib",
                "-C",
                "target-feature=" + feature,
                "-C",
                "opt-level=3",
                "-C",
                "panic=abort",
                "-C",
                "lto=fat",
                "-C",
                "strip=symbols",
                str(src),
                "-o",
                str(target),
            ],
            check=True,
        )
        output.append(pack(target.read_bytes()))
    return output


def pack(data):
    return b64encode(zlib.compress(data, 9)).decode("ascii")


def quantize(x):
    # Single scale per output channel, symmetric round-to-nearest.
    s = np.abs(x).max(1).clip(1.0e-12) / 127.0
    c = np.rint(x / s[:, None]).clip(-127, 127).astype("i1")
    return s.astype("<f4"), c


def group(target, params, round_to_byte, casting):
    for name, x in sorted(params.items()):
        if casting and name == "code.parent":
            continue
        engine = casting and not name.startswith(("code.", "book.", "neighbor.", "link.", "pitch."))
        key = ("f/" if engine else "e/" if casting else "p/") + name
        if (
            round_to_byte
            and x.ndim == 2
            and name.endswith(".weight")
            and len(x) * x.shape[1] >= 8192
        ):
            s, c = quantize(x)
            target.append((key, list(x.shape), "int8", s.tobytes() + c.tobytes()))
        else:
            target.append((key, list(x.shape), "float", x.astype("<f4").tobytes()))


def archive(root, quant=True, model=None):
    group1 = root / "linked-bank"
    group2 = root / "linked-plan"
    group3 = model or root / "linked-ink"
    cfg = read(group1 / "config.json")
    flow = read(group3 / "config.json")
    plan = read(group2 / "config.json")
    sources = {
        "flow": hash_of(group3 / "model.safetensors"),
        "layout": hash_of(group2 / "model.safetensors"),
        "bank": hash_of(group1 / "bank.npz"),
    }
    assert sources["bank"] == cfg["bank"] == flow["bank"] == plan["source"]
    assert plan["width"] == 96 and flow["d"] == 64
    data = inventory(root)
    if not data:
        raise ValueError("連続字のモデルを先に準備してください")
    assert list(flow["forms"]) == [f["char"] for f in data["forms"]]
    assert list(map(chr, flow["classes"])) == list(data["chars"])
    entries = []
    group(entries, load_file(group2 / "model.safetensors"), False, False)
    group(entries, load_file(group3 / "model.safetensors"), quant, True)
    with np.load(group1 / "bank.npz") as z:
        count = z["count"]
        slot = count > 0
        indexes = slot.cumsum().reshape(slot.shape).astype("<i4") * slot
        for key, v in {"index": indexes, "size": count, "bias": z["bias"]}.items():
            entries.append(("b/" + key, list(v.shape), "float", v.astype("<f4").tobytes()))
        values = z["avg"][slot]
        if quant:
            buf = (values * 255.0).round().clip(0, 255).astype("u1")
            entries.append(("b/chart", list(buf.shape), "ink", buf.tobytes()))
        else:
            entries.append(("b/chart", list(values.shape), "float", values.astype("<f4").tobytes()))
    info = []
    raw = BytesIO()
    for n, sh, dtype, value in entries:
        raw.write(bytes((-raw.tell()) % 4))
        info.append((n, sh, dtype, raw.tell()))
        raw.write(value)
    payload = raw.getvalue()
    assert len(set(k for k, *_ in info)) == len(info)
    metadata = dict(
        schema=1,
        entries=info,
        sha=sha256(payload).hexdigest(),
        sources=sources,
        precision="W8A32" if quant else "FP32",
        pitch=np.exp(PITCH).tolist(),
        mass=np.exp(AMOUNT).tolist(),
        factors=list(FACTOR),
        numbers={k: flow["books"].index(k) + 1 for k in data["books"]},
        hooks={
            k: (asdict(v) | dict(gate=RELEASE.get(v.window)))
            for k, v in CHOICES.items()
            if v.paint == "spelled" and v.planner == "forms"
        },
    )
    return metadata, payload, data


def package(root, out, include_font=True, quant=True, model=None):
    out.mkdir(parents=True, exist_ok=True)
    files = binary(HERE / "field.rs", out)
    meta, payload, data = archive(root, quant, model)
    if not include_font:
        data.pop("font")
    blob = pack(payload)
    (out / "metadata.json").write_text(json.dumps(meta, ensure_ascii=False, separators=(",", ":")))
    print(meta["sha"], len(payload), len(blob), flush=True)
    return dict(wasm=files, params=blob, meta=meta, data=data, steps=STEPS)


def render(root, out):
    from spelling_viewer import numeric, json_safe

    base = root / "portable"
    doc = package(root, base)
    rules = numeric(root)
    assert sorted(rules["books"]) == sorted(doc["data"]["books"])
    assert [(f["char"], f["sound"]) for f in rules["forms"]] == [
        (f["char"], f["sound"]) for f in doc["data"]["forms"]
    ]
    folder = HERE / "web"
    src = (folder / "portable.html").read_text()
    zip_js = (folder / "native_write.js").read_text()
    zip_js = zip_js[zip_js.index("function formZip(") : zip_js.index("function validatePreset(")]
    assert "function formZip(files)" in zip_js
    for mark, value in {
        "/*ARCHIVE*/": json.dumps(
            doc, ensure_ascii=False, allow_nan=False, separators=(",", ":")
        ).replace("<", "\\u003c"),
        "/*ENGINE*/": (folder / "field.js").read_text(),
        "/*LANGUAGE*/": json_safe(rules),
        "/*RULES*/": (folder / "spelling.js").read_text(),
        "/*CSS*/": (folder / "common.css").read_text(),
        "/*PRINT*/": (folder / "field_print.js").read_text() + "\n" + zip_js,
        "/*UI*/": (folder / "portable.js").read_text(),
    }.items():
        assert src.count(mark) == 1, mark
        src = src.replace(mark, value)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(t.rstrip() for t in src.splitlines()) + "\n")
    print(out, out.stat().st_size, hash_of(out))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path, default=Path("presets/ink-lab/brush.html"))
    render(**vars(p.parse_args()))
