"""Build an evaluation-only list of 29,800 Han characters in three fonts.

No training procedure, content selector or demo may consume this index.
Fonts are read locally or extracted by name from pinned archives, without
installing packages or executing maintainer scripts.
"""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from subprocess import Popen, PIPE
import tarfile
from urllib.request import urlopen
from zipfile import ZipFile

from fontTools.ttLib import TTFont
import numpy as np

from identity import Retrieval
from print_data import Face
from sources import ROOT, fonts, hash_of

HAN = "https://www.babelstone.co.uk/Fonts/Download/BabelStoneHan-16.0.3.zip"
MING = (
    "https://archive.ubuntu.com/ubuntu/pool/main/f/fonts-arphic-uming/"
    "fonts-arphic-uming_0.2.20080216.2-11build1_all.deb"
)
CHECKS = {
    "B.zip": "6a928e436ee52d1857c32b5e4d5e71f4f0a9d13ccf660fc4f1ff08df930e12dc",
    "BabelStoneHan.ttf": "d8bb747b3fdccd84a60bd0aa56bb90937270d0bd15f1101cd8f2a5a3709dd0a3",
    "U.deb": "d55ef592146383abcc17a22254b24c173fc548c056893d98cf94ab6b5fbdd5a0",
    "uming.ttc": "fe952e55617275142d9cefd4d79eade4df446517b0478b2567d9bc7df49f70e2",
}


def ensure(path, data):
    if not path.is_file():
        blob = data()
        if sha256(blob).hexdigest() != CHECKS[path.name]:
            raise ValueError(f"unexpected download for {path.name}")
        path.write_bytes(blob)
    if hash_of(path) != CHECKS[path.name]:
        raise ValueError(f"mismatched {path.name}")


def retrieve(url):
    with urlopen(url, timeout=120) as r:
        return r.read()


def get_files(root):
    d = root / "wide-judge"
    d.mkdir(exist_ok=True, parents=True)

    def han():
        ensure(d / "B.zip", lambda: retrieve(HAN))
        with ZipFile(d / "B.zip") as z:
            return z.read("BabelStoneHan.ttf")

    def ming():
        ensure(d / "U.deb", lambda: retrieve(MING))
        name = "./usr/share/fonts/truetype/arphic/uming.ttc"
        value = None
        with Popen(["dpkg-deb", "--fsys-tarfile", str(d / "U.deb")], stdout=PIPE) as p:
            with tarfile.open(fileobj=p.stdout, mode="r|") as arc:
                for member in arc:
                    if member.name == name and member.isfile():
                        value = arc.extractfile(member).read()
            p.stdout.read()
        if p.returncode or not value:
            raise ValueError("missing UMing")
        return value

    ensure(d / "BabelStoneHan.ttf", han)
    ensure(d / "uming.ttc", ming)
    return [(fonts(root)["ipamjm"], 0), (d / "BabelStoneHan.ttf", 0), (d / "uming.ttc", 1)]


class Histogram(Retrieval):
    def __init__(self):
        y, x = np.indices((128, 128), dtype="int32")
        self.cells = (y // 8 * 16 + x // 8) * 8


def make(root):
    folder = root / "wide-judge"
    pool = root / "tree-data/corpus.json"
    data = json.loads(pool.read_text())["splits"]
    chars = "".join(sorted(set(c for rows in data.values() for c, *_ in rows)))
    assert len(chars) == 29800
    eye = Histogram()
    ids = np.full(len(chars), -1, int)
    table = np.zeros((len(chars), 2048), np.float32)
    sources = []
    ident = {}
    duplicate = {}
    for k, (path, index) in enumerate(get_files(root)):
        with TTFont(path, fontNumber=index, lazy=True) as f:
            name = f["name"].getDebugName(1)
            eligible = set(f.getBestCmap())
        use = [i for i, c in enumerate(chars) if ids[i] < 0 and ord(c) in eligible]
        face = Face(path, index=index)
        for i in use:
            raw = face.draw(chars[i])
            if raw is None:
                continue
            digest = sha256(raw.tobytes()).digest()
            if digest in ident:
                duplicate[chars[i]] = ident[digest]
            ident[digest] = chars[i]
            vec = eye.hist(raw)
            table[i] = vec / np.linalg.norm(vec).clip(1.0e-8)
            ids[i] = k
        sources.append(
            dict(
                name=name,
                index=index,
                sha256=hash_of(path),
                used=int((ids == k).sum()),
                covered=sum(ord(c) in eligible for c in chars),
            )
        )
        print(sources[-1], flush=True)
    if (ids < 0).any():
        raise ValueError(
            "missing reference: " + "".join(c for c, k in zip(chars, ids, strict=True) if k < 0)
        )
    assert np.isfinite(table).all()
    np.save(folder / "features.npy", table)
    doc = dict(
        chars=chars,
        source=ids.tolist(),
        duplicates=duplicate,
        fonts=sources,
        table=hash_of(folder / "features.npy"),
        pool=hash_of(pool),
    )
    (folder / "index.json").write_text(json.dumps(doc, ensure_ascii=False) + "\n")
    print(len(chars), len(duplicate), doc["table"], flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    make(**vars(p.parse_args()))
