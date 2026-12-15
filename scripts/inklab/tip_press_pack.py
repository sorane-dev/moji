"""Pack an optional proofing tool, without ready-made per-character decisions."""

from argparse import ArgumentParser
from base64 import b64encode, b64decode
from hashlib import sha256
import json
from pathlib import Path
import zlib

from safetensors.numpy import load_file

from sources import ROOT, HERE, hash_of
from tip_bundles import DUMP, bundle, table
from tip_press_data import probe
from tip_web import brief, forms


def stock(root, dump):
    catalog = root / "nibs"
    paths = [catalog, catalog / "wide/nibs"]
    entries = table(dump)
    samples = {}
    for section in paths:
        assert hash_of(dump) == json.loads((section / "kage.json").read_text())[dump.name]
        with (section / "kage.jsonl").open() as f:
            for c, _ in map(json.loads, f):
                s = bundle(entries, c)
                if len(s.encode()) > 131072:
                    raise ValueError("bundle exceeds the local import limit")
                samples[c] = s
    assert len(samples) == 10049
    data = brief(samples).encode()
    packet = catalog / "press/bundles.json"
    packet.write_bytes(data)
    print(len(samples), len(data), len(zlib.compress(data, 8)), hash_of(packet))


def worker():
    folder = HERE / "web"
    src = lambda name: (folder / f"tip_{name}.js").read_text()
    return "\n".join(
        [
            src("shape").split("function putBack(")[0],
            src("input"),
            src("press_graph"),
            src("contacts").split("function contactPair(")[0],
            src("press_space"),
            src("press_worker"),
        ]
    ).encode()


def pack(root):
    folder = root / "nibs/press"
    arrays = load_file(folder / "attention/model.safetensors")
    net = {
        k: [list(v.shape), b64encode(v.astype("<f4").tobytes()).decode("ascii")]
        for k, v in arrays.items()
    }
    cards = forms(root)
    cards.extend(json.loads((root / "nibs/exchange/swap.json").read_text())["hands"])
    traits = {}
    for hand in cards:
        name = hand["id"]
        traits[name] = probe(root, name, hand["sans"]).round(8).tolist()
    module = folder / "port/tip_port.wasm"
    pack = dict(
        version=1,
        card=traits,
        net=net,
        program=hash_of(module),
        wasm=b64encode(module.read_bytes()).decode("ascii"),
        samples=json.loads((folder / "bundles.json").read_text()),
        model=hash_of(folder / "attention/model.safetensors"),
        parent=hash_of(root / "nibs/practice/sheet.json"),
    )
    target = folder / "input.json"
    target.write_text(brief(pack))
    print(
        len(traits), len(pack["samples"]), len(zlib.compress(target.read_bytes())), hash_of(target)
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--dump", type=Path, default=DUMP)
    p.add_argument("--bundle", action="store_true")
    p.add_argument(
        "--from-page",
        type=Path,
        help="Recover the exact signed-off worker and packet from the local edition",
    )
    a = p.parse_args()
    folder = a.root / "nibs/press"
    folder.mkdir(parents=True, exist_ok=True)
    if a.from_page:
        from tip_site import bundle as edition

        source = edition(a.from_page)[1]["pressure"]
        for key, stamp, file in [("data", "sha", "input.json"), ("script", "parser", "worker.js")]:
            content = zlib.decompress(b64decode(source[key]))
            assert sha256(content).hexdigest() == source[stamp]
            (folder / file).write_bytes(content)
            print(file, len(content), source[stamp])
    elif a.bundle:
        stock(a.root, a.dump)
    else:
        pack(a.root)
        (folder / "worker.js").write_bytes(worker())
