"""Extended IPAex reference catalog. Only used after producing proof fonts."""

from pathlib import Path
from argparse import ArgumentParser
import json
import numpy as np

from print_data import Face, ORDER
from section_holdout import EXTRA
from sources import ROOT, fonts, hash_of
from wide_data import Histogram

STYLES = ("ipaexg", "ipaexm")
CATALOG = ORDER + EXTRA


def write(root):
    folder = root / "sections-reader"
    folder.mkdir(exist_ok=True)
    catalog = {}
    hand = Histogram()
    for key in STYLES:
        src = fonts(root)[key]
        a = Face(src)
        dst = folder / (key + ".npy")
        z = hand.describe([a.draw(c) for c in CATALOG])
        assert z.shape == (len(CATALOG), 2048) and np.isfinite(z).all()
        np.save(dst, z)
        catalog[key] = dict(file=hash_of(dst), font=hash_of(src))
        print(key, len(z), len({v.tobytes() for v in z}), flush=True)
    (folder / "index.json").write_text(
        json.dumps(dict(order=CATALOG, files=catalog), ensure_ascii=False) + "\n"
    )


class Reader(Histogram):
    def __init__(self, root):
        super().__init__()
        folder = root / "sections-reader"
        info = json.loads((folder / "index.json").read_text())
        assert info["order"] == CATALOG
        self.labels = {c: i for i, c in enumerate(CATALOG)}
        self.bank = []
        for key in STYLES:
            f = folder / (key + ".npy")
            assert hash_of(f) == info["files"][key]["file"]
            self.bank.append(np.load(f, mmap_mode="r"))

    def check(self, chars, images):
        codes = np.array([self.labels[c] for c in chars])
        x = self.describe(images)
        all_rows = []
        for j in range(0, len(chars), 256):
            sub = x[j : j + 256]
            scores = np.maximum(*(sub @ table.T for table in self.bank))
            ix = codes[j : j + len(sub)]
            pred = scores.argmax(1)
            best = scores[np.arange(len(sub)), ix]
            rank = 1 + (scores > best[:, None]).sum(1)
            all_rows.append(np.stack([pred, pred == ix, rank], 1))
        return np.vstack(all_rows).T


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    write(p.parse_args().root)
