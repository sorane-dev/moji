"""Package a native-outline composer as a local page.

This exports FP32 weights, a dictionary of role programs and symbolic IDS
lookups. No target font or predicted target image is used at runtime.
"""

from argparse import ArgumentParser
from base64 import b64encode
from io import BytesIO
import json
from pathlib import Path
import subprocess
import tempfile

import numpy as np
from fontTools.ttLib import TTFont

from counterform import restore
from counterform_edit import METHODS
from cubic import build_otf
from ids_tree import write
from pieces_data import STYLES
from portable_field import pack
from rays_inventory import ROLES, SCALE, VECTOR_MODE
from role_notice import notices
from sources import ROOT, HERE, hash_of
from tree_data import Corpus
from viewer import WEB, stylesheet

PAGE = Path("presets/ink-lab/compose.html")


def brief(x):
    return json.dumps(x, ensure_ascii=False, separators=(",", ":"), allow_nan=False).replace(
        "<", r"\u003c"
    )


def binary(folder):
    target = folder / "pair.wasm"
    subprocess.run(
        [
            "rustc",
            "--target",
            "wasm32-unknown-unknown",
            "--edition=2024",
            "-Ctarget-feature=+simd128",
            "-Copt-level=3",
            "-Cpanic=abort",
            "-Clto=fat",
            "-Cstrip=symbols",
            "--crate-type=cdylib",
            str(HERE / "sort_pair.rs"),
            "-o",
            str(target),
        ],
        check=True,
    )
    return pack(target.read_bytes())


def parameters(path):
    net, cfg = restore(path)
    assert cfg["structure"]["vector"] and not cfg["structure"]["plain"]
    weights = net.state_dict()
    mats = {k.removesuffix(".weight") for k, x in weights.items() if x.ndim == 2}
    fields = []
    raw = []
    for key, t in weights.items():
        x = t.detach().numpy().astype("<f4")
        assert np.isfinite(x).all()
        base, flag = key.rsplit(".", 1)
        if base in mats:
            key = base
        if base == "head.3":
            x = np.pad(x, [(0, 4)] + [(0, 0)] * (x.ndim - 1))
        shape = list(x.shape) if x.ndim == 2 else [0, len(x)]
        fields.append([key, *shape])
        raw.append(x.tobytes())
    return dict(
        model=hash_of(path / "model.safetensors"),
        cfg=cfg,
        layers=cfg["structure"]["layers"],
        fields=fields,
        blob=pack(b"".join(raw)),
    )


def catalogue(root, args):
    corpus = Corpus(root, check=False)
    sets = {row[0]: name for name, rows in corpus.rows.items() for row in rows}
    books = {}
    entries = {}
    for name in STYLES:
        loc = root / "rays" / name
        d = json.loads((loc / "inventory.json").read_text())
        f = root / "rays-data" / name / "features.json"
        assert hash_of(f) == args["cfg"]["sources"][name]
        assert json.loads(f.read_text())["rays"] == hash_of(HERE / "rays.rs")
        assert d["style"] == name and d["scale"] == SCALE
        assert d["sha"] == hash_of(loc / "shape.bin")
        keys = set()
        for op, j, key, *_ in d["items"]:
            keys.add((op, j, key))
        assert len(keys) == d["roles"]
        entries[name] = keys
        books[name] = dict(
            meta=pack(brief(d).encode()),
            shapes=pack((loc / "shape.bin").read_bytes()),
            roles=d["roles"],
        )
    recipes = []
    for c, v in corpus.rules.entries.items():
        if isinstance(v, str) or v[0] not in ROLES:
            continue
        op, children = v
        a, b = map(write, children)
        keys = {(op, 0, a), (op, 1, b)}
        present = sum(1 << i for i, s in enumerate(STYLES) if keys <= entries[s])
        if present:
            recipes.append(
                [c, op, a, b, sets.get(c, "outside"), int(c in corpus.rules.japan), present]
            )
    print(
        "roles",
        {name: len(entry) for name, entry in entries.items()},
        "lookup",
        len(recipes),
        "both",
        sum(row[-1] == 3 for row in recipes),
        flush=True,
    )
    return dict(
        books=books,
        table=corpus.config["table"],
        count=len(recipes),
        register=pack(brief(recipes).encode()),
        version=corpus.version,
    )


def package(root, model, choice):
    args = parameters(model)
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work)
        wasm = binary(folder)
        notices(root, folder)
        credit = {p.name: p.read_text() for p in sorted(folder.glob("*.txt"))}
    credit["IDS.txt"] = (
        "Ideographic Description Sequences (Unicode 16.0)\n"
        "Andrew West (BabelStone), 2025-06-27\nhttps://babelstone.co.uk/CJK/IDS.HTML\n"
        "https://babelstone.co.uk/CJK/IDS.TXT\n"
        "Selected formulas for structural lookup. Prefer J when available.\n"
    )
    with TTFont(BytesIO(build_otf({}))) as seed:
        template = {
            k: b64encode(seed.getTableData(k)).decode("ascii")
            for k in ["head", "hhea", "maxp", "OS/2", "post", "vhea"]
        }
    return dict(
        wasm=wasm,
        params=args,
        credits=credit,
        template=template,
        modes=METHODS,
        mode=choice,
        **catalogue(root, args),
    )


def emit(root, model, out, mode, core=False):
    web = package(root, model or root / "rays-model", mode)
    writer = (WEB / "native_write.js").read_text().split("function validatePreset(")[0]
    runtime = (WEB / "pair_net.js").read_text()
    src = (
        "<script id=pair-data type=application/json>"
        + brief(web)
        + "</script>\n<script>\n"
        + writer
        + "\n"
        + runtime
        + "\n</script>"
    )
    if core:
        page = (
            '<!doctype html><meta charset="utf-8">'
            + src
            + "<script>const pairReady=PairEngine.open();</script>"
        )
    else:
        page = (WEB / "compose.html").read_text()
        page = page.replace(
            "<!--STYLE-->",
            "<style>" + stylesheet() + "\n" + (WEB / "compose.css").read_text() + "</style>",
        )
        page = page.replace(
            "<!--PAIR-->", src + "\n<script>\n" + (WEB / "compose.js").read_text() + "\n</script>"
        )
    out.parent.mkdir(exist_ok=True, parents=True)
    out.write_text(page)
    print(out, out.stat().st_size, hash_of(out), web["params"]["model"])


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path, default=PAGE)
    p.add_argument("--model", type=Path)
    p.add_argument("--core", action="store_true")
    p.add_argument("--mode", choices=list(METHODS), default=VECTOR_MODE)
    a = p.parse_args()
    if a.out == PAGE and (a.model or a.core):
        p.error("choose a separate --out for development builds")
    emit(**vars(a))
