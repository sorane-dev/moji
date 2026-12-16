"""Independent FreeType readback of the full GJ AI cohort.

Cache the reference labels while testing alternative weights. Reproduce
signals.locate() exactly, including its tie-breaking and 3 thresholds.
"""

import json
from argparse import ArgumentParser
from tempfile import TemporaryDirectory
from multiprocessing import Pool

import cv2
import numpy as np
import freetype as ft
from ..signals import ROOT, TAGS, LEVELS, Regions, absent, locate, lines
from ..hires import read_ref, placed, FORMATS
from ..readback import pair
from sources import hash_of
from .build import HOME

GRIDS = ((256, 0.0), (384, 0.25), (512, 0.5))
OUTPUT = HOME / "challenge"


def layers(image, ink):
    n, labels, stats, _ = cv2.connectedComponentsWithStatsWithAlgorithm(
        image.astype(np.uint8), 8 if ink else 4, cv2.CV_32S, cv2.CCL_WU
    )
    area = stats[:, cv2.CC_STAT_AREA].copy()
    area[0] = 0
    if not ink:
        area[labels[0]] = area[labels[-1]] = area[labels[:, 0]] = area[labels[:, -1]] = 0
    factor = image.size // (128**2)
    area[area < (12 if ink else 4) * factor] = 0
    keep = np.flatnonzero(area)
    top = stats[keep, cv2.CC_STAT_TOP]
    first = np.full(n, image.size, np.int32)
    first[keep] = top * image.shape[1] + (labels[top] == keep[:, None]).argmax(1)
    valid = area > 0
    labels[~valid[labels]] = 0
    return Regions(labels.ravel(), area, first, factor)


class Target:
    def __init__(self, img):
        self.img = img
        self.cache = {}

    def part(self, level, ink):
        if (level, ink) not in self.cache:
            self.cache[level, ink] = layers(self.img >= level if ink else self.img < level, ink)
        return self.cache[level, ink]

    def flags(self, out, t):
        ink = self.part(t, True)
        where = np.bincount(ink.ids[out.ravel() >= t], minlength=len(ink.size))
        lost = np.flatnonzero((ink.size > 0) & (where == 0))
        a = self.part(t, False)
        b = layers(out < t, False)
        return [(ink, lost), (a, absent(a, b)), (b, absent(b, a))]

    def find(self, img):
        first = self.flags(img, LEVELS[0])
        for level in LEVELS[1:]:
            if not any(len(g) for _, g in first):
                break
            for j, ((a, la), (b, lb)) in enumerate(zip(first, self.flags(img, level), strict=True)):
                keep = np.isin(b.ids[a.first[la]], lb) | np.isin(la, a.ids[b.first[lb]])
                first[j] = a, la[keep]
        cells = []
        for kind, (region, labels) in enumerate(first):
            for q in labels:
                y, x = divmod(np.flatnonzero(region.ids == q), img.shape[0])
                cells.append(
                    dict(
                        kind=TAGS[kind],
                        area=len(x),
                        rect=list(map(int, [x.min(), y.min(), x.max() + 1, y.max() + 1])),
                    )
                )
        return cells


def scan(args):
    ref, grid, files, part, rows = args
    cv2.setNumThreads(1)
    ready = placed(ref, *grid)
    fonts = {key: placed(name, *grid) for key, name in files.items()}
    proofs = 0
    result = []
    for i, (gj, ch) in enumerate(rows):
        frame = Target(ready.draw(ch))
        record = {}
        for key, f in fonts.items():
            img = f.draw(ch)
            assert img is not None and img.max() > 0
            found = frame.find(img)
            if i < 2 or (found and proofs < 60):
                assert found == locate(frame.img, img), (gj, key, found)
                proofs += 1
            if found:
                record[key] = found
        result.append([gj, record])
        if (i + 1) % 200 == 0:
            print(grid, part, i + 1, flush=True)
    return result


def run(o):
    OUTPUT.mkdir(exist_ok=True)
    data = [(z["gj"], chr(z["cp"])) for z in lines(ROOT / "audit.jsonl")]
    assert len(data) == 2706
    files = {}
    for name in o.names:
        for label in ["regular"] if name == "stock" else ["light", "medium"]:
            for mode in FORMATS:
                stock = pair(label, "GJ", mode)
                path = (
                    stock
                    if name in ("stock", "uniform")
                    else HOME / "fonts" / name / label / stock.name
                )
                assert path.is_file(), path
                files["/".join([name, label, mode])] = path
    digest = {k: hash_of(p) for k, p in files.items()}
    base = OUTPUT / o.tag
    with TemporaryDirectory() as tmp, Pool(o.jobs) as pool:
        ref = read_ref(tmp)
        for grid in GRIDS:
            dest = base.with_suffix("." + str(grid[0]) + ".json")
            work = [(ref, grid, files, j, data[j :: o.jobs]) for j in range(o.jobs)]
            results = pool.map(scan, work)
            found = {key: cases for shard in results for key, cases in shard}
            assert len(found) == len(data)
            print(
                grid,
                {k: sum(bool(doc.get(k)) for doc in found.values()) for k in files},
                flush=True,
            )
            doc = {
                "freetype": ft.version(),
                "grid": grid,
                "sha": digest,
                "checks": {k: found[k] for k, _ in data},
            }
            dest.write_text(json.dumps(doc, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--jobs", type=int, default=3)
    p.add_argument("tag")
    p.add_argument("names", nargs="+")
    run(p.parse_args())
