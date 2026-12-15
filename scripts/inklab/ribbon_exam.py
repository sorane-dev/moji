"""Score transferred properties only after editing and reprinting the cubics."""

from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
from time import monotonic

import numpy as np

from kana_data import QUERY, SEQUENCE, positions, names, read
from kana_joinery import valid
from metrics import compare, optical, topology
from panel_context import PLATES, write
from proof_press import Corrector
from ribbon_archive import measure
from ribbon_cap import squares
from ribbon_cast import Plan, draft, Writer
from ribbon_turn import partners, proposal
from ribbon_families import align
from ribbon_eye import FOLDER, Guide, network
from ribbon_forecast import Forecast
from ribbon_traits import interpret
from ribbon_types import basic, drawings, raster
from ribbon_report import residual, LABELS
from sources import ROOT, hash_of

STEPS = {
    "press": None,
    "snap": Plan(angle=0, curve=0, position=0, length=0, weight=0, pressure=0),
    "gesture": Plan(position=0, length=0, weight=0, pressure=0),
    "layout": Plan(angle=0, curve=0, weight=0, pressure=0, snap=0),
    "ink": Plan(angle=0, curve=0, position=0, length=0, snap=0),
    "all": Plan(0.80, 0.74, 0.68, 0.56, 0.67, 0.48, 1.0, 1.0, 1.0),
    "soft": Plan(),
    "hand": Plan(snap=0),
    "direct": Plan(0.96, 0.92, 0.89, 0.87, 0.8, 0.56, 1.0, 0.85, 0.94),
    "assured": Plan(0.80, 0.74, 0.68, 0.56, 0.67, 0.48, 1.0, 1.0, 1.0),
    "gentle": Plan(0.41, 0.39, 0.32, 0.19, 0.35, 0.33, 1.0, 1.0, 1.0),
    "stretch": Plan(1.0, 1.0, 1.3, 1.4, 1.0, 0.75, 1.0, 0.8, 1.0),
}


def legal(guard, row, x):
    rings = row["r"]
    rule = dict(lengths=rings, signature=[row["b"], len(rings) - row["b"]])
    return not guard.crossings(row, x) and valid(x.reshape(-1, 3, 2), rule, 16)


def safety(guard, row, x, candidate):
    for k in range(4):
        power = 0.55**k
        p = candidate if not k else x + power * (candidate - x)
        if legal(guard, row, p):
            return p, power
    return x, 0.0


class Exam:
    def __init__(self, root, name="shared"):
        self.f = Forecast(root, name)
        self.m = self.f.m
        self.root = root
        self.truth = read(root)
        self.seen, self.raw = basic(root, self.m.model)
        self.pen = Writer(root)
        self.guard = Corrector(root)
        self.guide = Guide(root)
        self.peers = {c: partners(self.f, c, PLATES["both"]) for c in QUERY}

    def requests(self, i, letters):
        f = self.f
        m = self.m
        refs = m.refs(i, PLATES["both"])
        letters_in = PLATES["both"]
        plate = self.truth[i, [SEQUENCE.index(c) for c in letters_in]]
        square = squares(m.table, letters_in, refs, m.values[i, refs], plate)
        result = {}
        source = dict(zip(letters_in, plate, strict=True))
        obs = {j: m.raw[i, j] for j in refs}
        for c in letters:
            marks = np.flatnonzero(m.group(c) & self.seen[i])
            req = draft(f, refs, m.values[i, refs], marks, self.raw[i, marks], square)
            tip = proposal(f, letters_in, source, obs, req, self.peers.get(c))
            result[c] = req, tip
        return result

    def generate(self, i, letters, steps):
        reqs = self.requests(i, letters)
        drawings0 = drawings(self.root, i)
        outs = []
        power = []
        for c in letters:
            row, x = drawings0[c]
            batch = []
            sizes = []
            req, tip = reqs[c]
            for plan in steps:
                change = False
                if not plan:
                    y = x
                    level = 1.0
                else:
                    a = self.pen(row, x, req, plan)
                    y, level = safety(self.guard, row, x, a)
                    if plan is STEPS["all"] and tip is not None:
                        z = self.pen.release(row, y, tip)
                        if z is not None and legal(self.guard, row, z):
                            y = z
                            change = True
                signature = (row["b"], len(row["r"]) - row["b"])
                batch.append(raster(row, y))
                sizes.append(
                    [
                        level,
                        float(topology(batch[-1] >= 128) != signature),
                        float(change),
                        float(not legal(self.guard, row, y)),
                    ]
                )
            power.append(sizes)
            outs.append(batch)
        return np.array(outs).swapaxes(0, 1), np.array(power).swapaxes(0, 1)

    def compare(self, i, letters, steps):
        predicted, detail = self.generate(i, letters, list(steps.values()))
        true = self.truth[i, [SEQUENCE.index(c) for c in letters]]
        values = {}
        for name, x, info in zip(steps, predicted, detail, strict=True):
            scores = dict(
                **compare(x, true),
                **optical(x, true),
                cuts=info[:, 0] < 1,
                lost=info[:, 1],
                skip=info[:, 0] == 0.0,
                releases=info[:, 2] > 0,
                warnings=info[:, 3] > 0,
            )
            values[name] = {k: t.tolist() for k, t in scores.items()}
        return values, predicted

    def remeasure(self, images, faces, letters):
        import cv2
        import torch

        cv2.setNumThreads(1)
        torch.set_num_threads(4)
        net = network(self.root, self.m.model)
        keys = []
        rows = []
        for j, k, s in measure(self.guide, net, images.reshape(-1, 128, 128)):
            i, c = divmod(j, len(letters))
            keys.append([faces[i], SEQUENCE.index(letters[c]), k])
            rows.append(s.features())
        assignment = align(self.m.table, np.array(keys), np.array(rows), faces)
        seen = assignment >= 0
        return seen, interpret(np.array(rows)[assignment])


def run(root, name, short, label):
    start = monotonic()
    exam = Exam(root, name)
    f = exam.f
    m = exam.m
    steps = {k: STEPS[k] for k in short.split(",")}
    faces = np.concatenate([positions(s) for s in ("val", "test", "final", "extra")])
    report = {}
    shapes = []
    prints = {}
    for i in faces:
        cells, img = exam.compare(i, QUERY, steps)
        report[names()[i]] = cells
        shapes.append(img)
        prints[names()[i]] = {
            k: sha256(x.tobytes()).hexdigest() for k, x in zip(steps, img, strict=True)
        }
    print("press", round(monotonic() - start, 1), flush=True)
    data = {}
    for split in ("val", "test", "final", "extra"):
        data[split] = {}
        for key in steps:
            scales = [report[names()[i]][key] for i in positions(split)]
            avg = {k: float(np.mean([x[k] for x in scales])) for k in scales[0]}
            data[split][key] = avg
            u = ["iou", "area_pp", "center", "counter_pp", "combined", "cuts", "lost"]
            print(split, key, " ".join(f"{avg[k]:.5f}" for k in u), flush=True)
    folder = root / FOLDER
    properties = {}
    use = exam.seen[faces] & m.seen[faces] & m.group(QUERY)
    for j, key in enumerate(steps):
        if not steps[key]:
            mask, z = exam.seen[faces], interpret(exam.raw[faces])
        elif key == "all":
            mask, z = exam.remeasure(np.stack(shapes)[:, j], faces, QUERY)
        else:
            continue
        prop = residual(z, m.values[faces], f.sd)
        properties[key] = [mask, prop]
        use &= mask
        print(
            key,
            "readback",
            int((mask & m.group(QUERY)).sum()),
            round(monotonic() - start, 1),
            flush=True,
        )
    pairs = {}
    for i, k in enumerate(faces):
        selected = use[i]
        summary = {}
        for name0, (_, errors) in properties.items():
            summary[name0] = errors[i, selected].mean(0).tolist()
        pairs[names()[k]] = dict(
            n=int(selected.sum()), available=int((m.group(QUERY) & m.seen[k]).sum()), mean=summary
        )
    path = folder / (label + ".json")
    write(
        path,
        dict(
            letters=QUERY,
            plate=PLATES["both"],
            scores=report,
            prints=prints,
            summary=data,
            metrics=LABELS,
            pairs=pairs,
            settings={k: v.settings().tolist() if v else [] for k, v in steps.items()},
            base=hash_of(folder / (m.model + "-base.npz")),
            learned=hash_of(folder / (name + "-map.npy")),
        ),
    )


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--name", default="shared")
    parser.add_argument("--short", default="press,gesture,layout,ink,assured,all")
    parser.add_argument("--label", default="exam")
    run(**vars(parser.parse_args()))
