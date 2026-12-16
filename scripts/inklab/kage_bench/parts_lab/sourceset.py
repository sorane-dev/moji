"""Cache independent teacher/validation prints and separate GJ research queries.

Never export the image cache. The only labeled font views used during
training come from OFL fonts, with character-level validation exclusions.
"""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import cv2
import numpy as np
from print_data import Face
from sources import CHARS, ROOT, fonts, hash_of

from ..weight.teacher import FACE
from . import HOME

SIZE = 128


def independent():
    sources = {
        "noto": (FACE, 400),
        "sans": (ROOT / "sources/extra/notosansjp/NotoSansJP[wght].ttf", 400),
        "biz": (fonts()["BIZUDMincho-Regular"], None),
        "shippori": (fonts()["ShipporiMincho-Regular"], None),
    }
    letters = "".join(CHARS.values())
    assert len(letters) == len(set(letters))
    out = HOME / "teachers"
    out.mkdir(exist_ok=True)
    for key, (file, w) in sources.items():
        face = Face(file, 2 * SIZE, weight=w)
        found = {}
        for c in letters:
            mask = face.draw(c)
            if mask is not None:
                found[c] = cv2.resize(mask, (SIZE, SIZE), interpolation=cv2.INTER_AREA)
        print(key, len(found), flush=True)
        np.savez(
            out / (key + ".npz"),
            c=np.array(list(found)),
            ink=np.stack(list(found.values())),
            hash=hash_of(file),
        )


def queries(catalog, source):
    records = json.loads(catalog.read_bytes())["items"]
    with TemporaryDirectory() as tmp, ZipFile(source) as z:
        (name,) = [k for k in z.namelist() if Path(k).name == "acgjm.ttf"]
        path = Path(tmp) / "source.ttf"
        path.write_bytes(z.read(name))
        face = Face(path, SIZE * 4)
        masks = []
        names = []
        for row in records:
            cp = chr(int(row["provisional_codepoint_hex"].removeprefix("U+"), 16))
            mask = face.draw(cp)
            assert mask is not None
            masks.append(
                cv2.resize(mask, (SIZE * 2, SIZE * 2), interpolation=cv2.INTER_AREA)
            )
            names.append(row["figure_name"])
    assert len(set(names)) == len(names) > 0
    np.savez(
        HOME / "queries.npz",
        c=np.array(names),
        ink=np.stack(masks),
        catalog=hash_of(catalog),
        reference=hash_of(source),
    )
    print("queries", len(names), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path)
    parser.add_argument("reference", type=Path)
    args = parser.parse_args()
    queries(args.catalog, args.reference)
    independent()
