"""Compose cubic forms after learning separations from cross-substitution.

All anchors are fragments of *training* compounds. The target can be an
invented formula with no Unicode codepoint. When the chosen division severs
a contour we either move to a different witness or explicitly mark the
outline reconstructed from the divided impression.
"""

from functools import lru_cache

import numpy as np

from cubic import map_box, separate, turn_box, Contours, samples
from elastic_axes import contact, coupled, imprint
from fragment_fit import Arrange
from mask_vector import curves
from pieces_data import Pieces, STYLES
from pieces_seam import bounds
from polish import refine, winding
from roles import load
from sources import FACES, ROOT, fonts

AIR = {"narrow": (0.65, 0.66), "air": (1.35, 0.66), "open": (2.15, 0.66), "slide": (1.35, 0.12)}
VARIANTS = ["stock", "average", "context", "matched", "axes", "pressure", *AIR]

BRANCHES = {v: (v, "pressure") for v in ("joint", "routed", "layer")}
BRANCHES.update({v + "_narrow": (v, "narrow") for v in ("routed", "layer")})
ALL_METHODS = VARIANTS + list(BRANCHES)


def branch(engine):
    return BRANCHES.get(engine, ("role", engine))


def elevate(img, scale=1.25):
    # All quadratic controls are off-curve. Each pair of consecutive controls
    # implicitly contributes its exact midpoint. Reverse to match CFF winding.
    paths = []
    for group in curves(img, scale=scale):
        ref = group[::-1].astype(np.float32) * 0.128
        begin = 0.5 * (ref + np.roll(ref, 1, axis=0))
        end = np.roll(begin, -1, axis=0)
        controls = np.stack([(begin + 2 * ref) / 3, (end + 2 * ref) / 3, end], 1)
        paths.append(
            (
                ("moveTo",) + ("curveTo",) * len(begin) + ("closePath",),
                np.vstack([begin[:1], controls.reshape(-1, 2)]),
            )
        )
    if winding(paths) > 0:
        # Noto CJK has negative signed area in these y-down coordinates.
        paths = [(cmd, p[::-1]) for cmd, p in paths]
    return paths


class Workshop:
    def __init__(self, root=ROOT, style="mincho", engine="direct", cross=False):
        self.root = root
        self.style = style
        self.k = STYLES.index(style)
        self.arrange = Arrange(root, cross)
        self.bank = self.arrange.bank
        self.row = self.bank.row_data(self.k)
        self.mask = np.load(self.bank.folder / style / "mask.npy", mmap_mode="r")
        self.source_file = fonts(root)[FACES["content"][self.k]]
        self.cff = Contours(self.source_file)
        self.pieces = Pieces(root)
        self.model = load(root, transform="" if engine == "direct" else engine)
        self.slot = {}

    def close(self):
        self.cff.close()

    def partition(self, i):
        if i in self.slot:
            return self.slot[i]
        letter, q, _ = self.bank.rows[i]
        whole = self.pieces.get(self.k, letter)[..., 0]
        turn = q[0] == "⿱"
        work = whole.T if turn else whole
        bits = np.unpackbits(self.mask[i], axis=-1)
        if bits.ndim == 3:
            pair = bits * work
            if not np.array_equal(pair.max(0), work):
                raise ValueError("墨のない部品があります")
        else:
            a = work * bits
            pair = [a, work - a]
        path = self.cff.read(letter)
        pieces = separate(path, pair, turn)
        records = []
        for side, (contours, error) in enumerate(pieces):
            raster = pair[side].T if turn else pair[side]
            box = turn_box(self.row["box"][i, side], turn)
            if not np.array_equal(box, bounds(raster)):
                raise ValueError("不正な部品分割")
            reliable = False
            difference = 1.0
            if contours and error < 0.115:
                pts = np.concatenate(samples(contours))
                extent = np.r_[pts.min(0), pts.max(0)]
                if np.max(abs(extent - box)) < 3.1:
                    delta = abs(imprint(contours).astype("float32") - raster)
                    difference = float(delta.sum() / max(1.0, float(raster.sum())))
                    reliable = difference < 0.075
            records.append((contours, raster, reliable, difference))
        self.slot[i] = records
        return records

    def source(self, i, side, force=False):
        contours, im, ok, error = self.partition(i)[side]
        if not ok:
            if not force:
                return None
            contours = elevate(im)
        letter, q, _ = self.bank.rows[i]
        box = turn_box(self.row["box"][i, side], q[0] == "⿱")
        return (
            contours,
            box,
            dict(
                letter=letter,
                formula=q,
                quality=float(self.row["quality"][i, side]),
                confidence=float(self.row["confidence"][i]),
                traced=not ok,
                raster_error=error,
                index=int(i),
            ),
        )

    def options(self, q, side, goal, n=1):
        token = self.bank.members(q)[side]
        idx = np.asarray(self.bank.examples[token])
        ids = idx if len(idx) == 1 else self.rank(idx, side, goal)
        choices = []
        for i in ids[: max(14, n * 3)]:
            entry = self.source(int(i), side)
            if entry is not None:
                choices.append(entry)
                if len(choices) >= n:
                    break
        if not choices:
            choices.append(self.source(int(ids[0]), side, True))
        return choices

    def rank(self, idx, side, goal):
        # Score closeness in occupied width and neighboring heights. Favor
        # the central realization and avoid poorly separated fragments.
        b = self.row["box"][idx, side]
        err = np.abs(goal - b)
        width = np.abs((goal[2:] - goal[:2]) - (b[:, 2:] - b[:, :2]))
        cost = err.mean(1) + 0.40 * width.mean(1)
        agreement = self.row["quality"][idx, side]
        price = cost + (1.0 - agreement) * 13.0 + (1.0 - self.row["confidence"][idx]) * 2.4
        price += np.select(
            [self.row["method"][idx] == 2, self.row["method"][idx] == 3], [1.45, 0.33]
        )
        return idx[np.argsort(price, kind="stable")]

    def best(self, q, side, goal, pred, n):
        dest = turn_box(goal, q[0] == "⿱")
        alternatives = []
        for j, (paths, from_box, tag) in enumerate(self.options(q, side, goal, n)):
            part = map_box(paths, dest, from_box)
            agreement = 0.0
            if n > 1:
                # Expected overlap of this part with the *generated* form.
                # Do not penalize the ink in the other part.
                ink = imprint(part).astype("float32") / 255.0
                d = ink.sum()
                a = (ink * pred).sum()
                agreement = float(a / max(1.0, float(d)) - 0.003 * j + 0.04 * tag["quality"])
            alternatives.append(
                (
                    agreement,
                    part,
                    tag | dict(rank=j, original_box=from_box.tolist(), to_box=dest.tolist()),
                )
            )
        return max(alternatives, key=lambda v: v[0])[1:]

    def generate(self, formulas, methods=VARIANTS):
        for q in formulas:
            self.model.bank.ids(q)
        avg, pos, sd = self.arrange.plan(formulas, self.style)
        pred, _, counts = self.model.generate(formulas, self.style)
        answers = []
        for i, q in enumerate(formulas):
            surface = contact(pred[i])
            mask = pred[i].astype("float32") / 255.0
            versions = {}
            for name in ["average", "context", "matched"]:
                pair = None
                if name == "average":
                    if name not in methods:
                        continue
                    desired = avg[i]
                elif name == "context":
                    if name not in methods and "stock" not in methods:
                        continue
                    desired = pos[i]
                else:
                    if not set(methods) & {"matched", "axes", "pressure", *AIR}:
                        continue
                    desired = pos[i]
                sides = [
                    self.best(q, j, b, mask, 5 if name == "matched" else 1)
                    for j, b in enumerate(desired)
                ]
                pair, info = zip(*sides, strict=True)
                if name in methods:
                    versions[name] = (list(pair), list(info))
                if name == "context" and "stock" in methods:
                    versions["stock"] = (
                        [self.source(record["index"], k, True)[0] for k, record in enumerate(info)],
                        list(info),
                    )
                if name == "matched":
                    if "axes" in methods or "pressure" in methods or set(methods) & AIR.keys():
                        new = [coupled(paths, surface)[0] for paths in pair]
                        if "axes" in methods:
                            versions["axes"] = (new, list(info))
                        if "pressure" in methods or set(methods) & AIR.keys():
                            from part_clearance import clear

                            smooth = [refine(x, surface, 2.8) for x in new]
                            if "pressure" in methods:
                                versions["pressure"] = (smooth, list(info))
                            for variant in AIR.keys() & set(methods):
                                fitted, space = clear(smooth, q[0] == "⿱", *AIR[variant])
                                versions[variant] = (
                                    fitted,
                                    [r | dict(clearance_shift=space) for r in info],
                                )
            answers.append(
                dict(
                    formula=q,
                    field=pred[i],
                    count=counts[i].tolist(),
                    deviation=sd[i].tolist(),
                    versions=versions,
                )
            )
        return answers


@lru_cache(maxsize=2)
def ready(root, style, digest, cross=False):
    return Workshop(root, style, cross=cross)
