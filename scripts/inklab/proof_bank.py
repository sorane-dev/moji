"""Capture the unsnapped proof curves of every generated kana slot for repair tests."""

from argparse import ArgumentParser
from base64 import b64encode, b64decode
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from urllib.parse import quote
from urllib.request import urlopen

import numpy as np

from kana_data import PANEL, positions, read, index
from panel_context import PLATES, write, read_json
from sources import GOOGLE, ROOT, hash_of
from print_data import Face
from syllable_proof import PROOF
from verify_field import browser
from verify_syllables import connect

FOLDER = "proof-bank"


HOLDOUT = read_json(Path(__file__).with_name("proof-holdout.json"))


def fresh_files(root):
    fonts = {}
    for sub, items in HOLDOUT.items():
        folder = root / "sources/holdout" / sub
        folder.mkdir(exist_ok=True, parents=True)
        for name, sha in items.items():
            path = folder / name
            if not path.exists():
                with urlopen(GOOGLE + quote(sub + "/" + name), timeout=75) as request:
                    blob = request.read()
                from hashlib import sha256

                assert sha256(blob).hexdigest() == sha, name
                path.write_bytes(blob)
            assert hash_of(path) == sha, name
            if path.suffix == ".ttf":
                fonts[path.stem] = path
    assert len(fonts) == len(HOLDOUT)
    return fonts


def capture(root, source, chrome, extra=False, fresh=False):
    start = monotonic()
    if extra and fresh:
        raise ValueError("Choose one additional panel at a time")
    folder = (root / "proof-fresh" if fresh else root / "proof-extra" if extra else root) / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    files = fresh_files(root) if fresh else {}
    plates = None if fresh else read(root)
    compiled = read_json(root / "syllables/fonts.json")
    assert compiled["page"] == hash_of(source)
    records = {}
    with TemporaryDirectory() as tmp, browser(chrome) as b:
        path = Path(tmp) / "index.html"
        path.write_bytes(source.read_bytes())
        page = b.new_page()
        errors = connect(page, path)
        for part in ("fresh",) if fresh else ("extra",) if extra else ("val", "test", "final"):
            for i, name in enumerate(files if fresh else PANEL[part]):
                if fresh:
                    face = Face(files[name], 128)
                    alpha = np.stack([face.draw(c) for c in PLATES["kana"]])
                    script = PROOF.replace("packed.samples.both", "packed.samples.kana")
                else:
                    alpha = plates[positions(part)[i], index(PLATES["both"])]
                    script = PROOF
                raw = b64encode(alpha.tobytes()).decode()
                result = page.evaluate(script, [raw, {}, None])
                controls = np.frombuffer(b64decode(result["points"]), "<f8").reshape(-1, 6)
                rows = []
                shapes = []
                j = 0
                for k, (c, r, black) in enumerate(result["slots"]):
                    size = sum(r)
                    values = controls[j : j + size]
                    j += size
                    if c in ("　", "\u3099", "\u309a"):
                        continue
                    pos = k - len(result["template"])
                    role = "base" if pos < 0 else result["hidden"][pos][0]
                    rows.append(dict(c=c, gid=k + 2, r=r, b=black, role=role))
                    shapes.append(values)
                assert j == len(controls)
                glyph = np.concatenate(shapes)
                data = folder / (name + ".npy")
                np.save(data, glyph)
                target = folder / (name + ".otf")
                target.write_bytes(b64decode(result["otf"]))
                if not fresh and not extra and (part != "test" or i >= 2):
                    assert hash_of(target) == compiled["report"][name]["sha"], name
                print(
                    name,
                    len(rows),
                    len(glyph),
                    Counter(z["role"] for z in rows),
                    round(monotonic() - start, 1),
                    flush=True,
                )
                records[name] = dict(
                    glyphs=rows, points=hash_of(data), otf=hash_of(target), part=part
                )
        assert not errors, errors
    write(folder / "index.json", dict(source=compiled["page"], faces=records))


class Inventory:
    def __init__(self, root):
        self.folder = root / FOLDER
        docs = read_json(self.folder / "index.json")
        self.sha = hash_of(self.folder / "index.json")
        self.page = docs["source"]
        self.config = docs["faces"]

    def read(self, name):
        row = self.config[name]
        path = self.folder / (name + ".npy")
        font = self.folder / (name + ".otf")
        assert hash_of(path) == row["points"] and hash_of(font) == row["otf"]
        x = np.load(path)
        indices = np.cumsum([sum(r["r"]) for r in row["glyphs"]])
        assert indices[-1] == len(x)
        return list(zip(row["glyphs"], np.split(x, indices[:-1]), strict=True))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--source", type=Path, default=ROOT / "syllables/syllables.html")
    p.add_argument("--chrome", default="/usr/bin/google-chrome")
    p.add_argument(
        "--extra",
        action="store_true",
        help="Keep the stress trial separate from the development panels",
    )
    p.add_argument("--fresh", action="store_true", help="Twelve further cuts, kana-only references")
    capture(**vars(p.parse_args()))
