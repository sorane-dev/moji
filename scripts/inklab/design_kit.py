"""Build model data for the standalone cross-design editor and its checks."""

from base64 import b64encode
import json
from pathlib import Path
import subprocess
import tempfile
import zlib

import numpy as np

from sources import HERE, hash_of


def accepted(kit):
    # The preview shared locally before publication was byte-identical
    # apart from trailing blanks in four license files.
    current = hash_of(kit / "config.json")
    if current == "a0a660a5c0ad4945857b396b50b212ab9c7f82904ad65e862e5b58556be547da":
        return [current, "29900ab87d1e3a8fafccc0781b7601bc03287d80066592e536a67fec42509095"]
    return [current]


def brief(x):
    return json.dumps(x, ensure_ascii=False, separators=(",", ":"), allow_nan=False).replace(
        "<", "\\u003c"
    )


def pack(data):
    return b64encode(zlib.compress(data, 9)).decode("ascii")


def compile_net(path, web=True):
    flags = (
        [
            "--target",
            "wasm32-unknown-unknown",
            "-Ctarget-feature=+simd128",
            "-Clto=fat",
            "-Cpanic=abort",
            "-Cstrip=symbols",
        ]
        if web
        else []
    )
    subprocess.run(
        [
            "rustc",
            "--edition=2024",
            "--crate-type=cdylib",
            "-O",
            *flags,
            str(HERE / "design.rs"),
            "-o",
            str(path),
        ],
        check=True,
    )


def wasm():
    with tempfile.TemporaryDirectory() as work:
        target = Path(work) / "design.wasm"
        compile_net(target)
        return pack(target.read_bytes())


def parameters(net):
    mats = {
        name.removesuffix(".weight")
        for name, v in net.weights.items()
        if v.ndim == 2 and name.endswith(".weight")
    }
    assert net.setup == dict(d=80, layers=3, width=24, blind=False)
    assert np.allclose(net.weights["axes"], np.diag([1.45, 1.45, 1.20, 1.20, 2.30, 2.30]))
    assert np.array_equal(net.weights["eyes"], np.eye(2))
    for key in sorted(net.weights):
        if key in ("eyes", "axes"):
            continue
        x = net.weights[key].astype("<f4")
        base = key.rsplit(".", 1)[0]
        name = base if base in mats else key
        yield name, list(x.shape) if x.ndim == 2 else [0, len(x)], x.ravel()


def triplets(paths):
    from elastic_curves import polygon

    pos, tags, last, *_ = polygon(paths)
    xy = np.rint(np.asarray(pos) / 0.128)
    flags = (np.asarray(tags) == 1).astype(int)
    flags[last] += 2
    assert np.isfinite(xy).all() and np.abs(xy).max() < 4096
    return np.c_[xy, flags].astype("<i2")


def program(v):
    # A cubic returning to the start reuses the same point. Emit the
    # endpoint explicitly only on decoding into the pen program.
    data = np.asarray(v)
    if data.ndim != 2 or data.shape[1] != 3 or not 0 < len(data) <= 4096:
        raise ValueError("invalid point array")
    if data.dtype.kind not in "iu" or np.any((data < -4096) | (data > 4096)):
        raise ValueError("invalid point range")
    t = data[:, 2]
    if t[-1] < 2 or t.max() > 3 or t.min() < 0:
        raise ValueError("invalid contour flags")
    cut = np.flatnonzero(t >= 2) + 1
    result = []
    first = 0
    for end in cut:
        if not t[first] & 1:
            raise ValueError("missing anchor")
        ops = ["moveTo"]
        i = first
        while i + 1 < end:
            if t[i + 1] & 1:
                ops.append("lineTo")
                i += 1
            else:
                if i + 3 > end or t[i + 2] & 1 or (i + 3 < end and not t[i + 3] & 1):
                    raise ValueError("invalid cubic")
                ops.append("curveTo")
                i += 3
        p = data[first:end, :2].astype(float) * 0.128
        if i == end:
            p = np.concatenate([p, p[:1]])
        result.append((tuple(ops + ["closePath"]), p))
        first = end
    return result


def plain_face(root, index, named, extra):
    from compose_proof import CUTS
    from elastic_curves import Contours
    from sources import FACES, fonts

    face = Contours(fonts(root)[FACES["content"][index]])
    try:
        rows = [triplets(face.get(c)) for c in extra]
    finally:
        face.close()
    rows.extend([triplets(item["paths"][0]) for item in named])
    for a in rows:
        if not np.array_equal(triplets(program(a)), a):
            raise ValueError("lossy program conversion")
    sizes = list(map(len, rows))
    data = np.concatenate(rows).tobytes()
    print(CUTS[index], len(rows), len(data), max(sizes))
    return dict(sizes=sizes, points=pack(data))


def make(root, kit):
    from compose_proof import BIZ, CUTS, inputs
    from compose_strokes import examples
    from family_port import Laws
    from fontout import credits
    from print_data import REF, KANA
    from sources import fonts, FACES
    import shutil

    kit.mkdir(exist_ok=True, parents=True)
    src = root / "family"
    links = fonts(root)
    sources = FACES["content"] + BIZ
    srcinfo = {k: hash_of(links[k]) for k in sources}
    for name in ["model.safetensors", "optics.npz"]:
        shutil.copyfile(src / name, kit / name)
        (kit / name).chmod(0o644)
    ref = kit / "licenses"
    notice = credits([links[name] for name in sources], ref)
    # Keep the license text with normalized line endings and no final blanks.
    for path in ref.glob("*-OFL.txt"):
        path.write_text(
            "\n".join(line.rstrip() for line in path.read_text().splitlines()).rstrip() + "\n"
        )
    (ref / "IDS.txt").write_text(
        "Ideographic Description Sequences (Unicode 16.0)\n"
        "Andrew West (BabelStone), 2025-06-27\nhttps://babelstone.co.uk/CJK/IDS.HTML\n"
        "https://babelstone.co.uk/CJK/IDS.TXT\n"
        "Selected formulas from the J-preferred training and query lists.\n"
    )
    headers = json.loads((src / "config.json").read_text())
    cases, items = inputs(root, "test", "named")
    # Kana and a few extra letters are real, explicitly labelled donors
    # for typesetting practice. They are excluded from the query scores.
    extra = (
        REF
        + KANA
        + "ー、。"
        + "".join(
            c
            for c in "永木森美文字組書体紙雪印刷道明夜空花風月水雨和雲間光時音見心景今近東西南北夏秋冬遠年新古町村言"
            if c not in cases["chars"] + REF
        )
    )
    assert len(set(cases["chars"] + extra)) == len(cases["chars"] + extra)
    book = dict(
        ref=REF,
        extra=extra,
        chars=extra + cases["chars"],
        styles={},
        labels=cases["ids"],
        query=cases["chars"],
        chosen=cases["styles"]["mincho"]["chosen"],
    )
    for i, style in enumerate(CUTS):
        book["styles"][style] = plain_face(root, i, items[i], extra)
        assert cases["styles"][style]["chosen"] == book["chosen"]
        book["styles"][style].update(
            traced=cases["styles"][style]["traced"], sha=cases["styles"][style]["named"]
        )
    sheets = {k: pack(examples(links[k]).tobytes()) for k in sources}
    for file, obj in (("books", book), ("sheets", sheets)):
        (kit / (file + ".json")).write_text(brief(obj) + "\n")
    files = {
        name: hash_of(kit / name)
        for name in ["model.safetensors", "optics.npz", "books.json", "sheets.json"]
    }
    info = dict(
        version=1,
        model=headers["model"],
        fit=headers["fit"],
        params=headers["parameters"],
        trained=hash_of(src / "config.json"),
        files=files,
        anchors=FACES["content"],
        typefaces=sources,
        source_sha256=srcinfo,
        licenses={q.name: hash_of(q) for q in sorted(ref.glob("*.txt"))},
        notice=notice,
    )
    (kit / "config.json").write_text(json.dumps(info, ensure_ascii=False, indent=1) + "\n")
    parameters_list = list(parameters(Laws(kit)))
    print("network", len(parameters_list), "blocks", files["model.safetensors"])


def load(kit):
    from base64 import b64decode

    info = json.loads((kit / "config.json").read_text())
    if info["version"] != 1:
        raise ValueError("unknown editor model")
    for name, sha in info["files"].items():
        if hash_of(kit / name) != sha:
            raise ValueError("editor model mismatch: " + name)
    for name, sha in info["licenses"].items():
        if hash_of(kit / "licenses" / name) != sha:
            raise ValueError("missing license " + name)
    book = json.loads((kit / "books.json").read_text())
    sheets = json.loads((kit / "sheets.json").read_text())
    alphas = {
        k: np.frombuffer(zlib.decompress(b64decode(v)), np.uint8).reshape(
            len(book["ref"]), 128, 128
        )
        for k, v in sheets.items()
    }
    return info, book, alphas


def read_book(book, style):
    from base64 import b64decode

    row = book["styles"][style]
    array = np.frombuffer(zlib.decompress(b64decode(row["points"])), "<i2").reshape(-1, 3)
    pieces = np.split(array, np.cumsum(row["sizes"])[:-1])
    return dict(zip(book["chars"], pieces, strict=True))


if __name__ == "__main__":
    from argparse import ArgumentParser
    from family_port import KIT
    from sources import ROOT

    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path, default=KIT)
    a = p.parse_args()
    make(a.root, a.out)
