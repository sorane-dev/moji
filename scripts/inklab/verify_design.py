"""Compare the same cubic programs under NumPy, native Rust, and Wasm."""

from argparse import ArgumentParser
from ctypes import CDLL, POINTER, c_float, c_size_t
from pathlib import Path
import json

import numpy as np

from cut_geometry import prepare
from cut_motion import outline_info
from design_kit import parameters, compile_net
from family_edit import Letter, LEVELS
from family_port import Laws
from print_data import REF
from sources import ROOT, hash_of


class Native:
    def __init__(self, net, path):
        lib = self.lib = CDLL(str(path.resolve()))
        lib.buffer.argtypes = [c_size_t]
        lib.buffer.restype = POINTER(c_float)
        lib.infer.argtypes = [c_size_t, c_size_t]
        lib.infer.restype = POINTER(c_float)
        lib.learn.argtypes = [c_size_t] * 3
        lib.learn.restype = None
        for key, (m, n), row in parameters(net):
            self.send(np.r_[list(key.encode("ascii")), row])
            lib.learn(len(key), m, n)

    def send(self, data):
        np.ctypeslib.as_array(self.lib.buffer(data.size), shape=(data.size,))[:] = data.ravel()

    def run(self, row, stage=0, ref=None):
        n = len(row.x)
        f = row.on.astype(int)
        f[row.ends - 1] += 2
        a = np.c_[row.x, f].ravel()
        self.send(np.r_[a, ref.ravel()] if ref is not None else a)
        ptr = self.lib.infer(n, stage)
        shape = {1: (128, 128), 2: (n, 51), 3: (n, 94)}.get(stage, (2 * n, 30))
        if not ptr:
            raise ValueError("invalid glyph")
        return np.ctypeslib.as_array(ptr, shape=shape).copy()


def verify(root, kit, dst):
    from dataclasses import replace
    from design_kit import load, read_book, program
    from elastic_curves import render
    from metrics import compare

    dst.mkdir(exist_ok=True, parents=True)
    file = dst / "lib.so"
    compile_net(file, False)
    info, book, alphas = load(kit)
    result = dict(model=info["files"]["model.safetensors"], styles={})
    net = Laws(kit)
    core = Native(net, file)
    for k, style in enumerate(("gothic", "mincho")):
        data = read_book(book, style)
        anchor = info["anchors"][k]
        poses = [program(data[c]) for c in REF]
        trial = net.reference(poses, alphas[anchor])
        variants = [
            trial.solve(alphas[name])
            for name in info["typefaces"]
            if name.startswith("BIZUD" + style.title())
        ]
        assert len(variants) == 2
        report = []
        for c, triple in data.items():
            item = prepare(program(triple))
            matrix = net.modes(item)
            row = Letter.create(item, matrix)
            assert np.array_equal(row.x, triple[:, :2])
            ref = core.run(row, ref=item["img"])
            orig = core.run(row)
            ink = core.run(row, 1)
            model = replace(row, response=orig)
            change = [(row.draw(v.coefficients), model.draw(v.coefficients)) for v in variants]
            fields = np.array([render(z * 0.128, *outline_info(item)) for q in change for z in q])
            quality = compare(fields[::2], fields[1::2])
            diff = np.concatenate([(x - y).ravel() for x, y in change])
            report.append(
                [
                    len(row.x),
                    abs(ref - row.response).mean() / LEVELS,
                    abs(orig - row.response).mean() / LEVELS,
                    abs(ink - item["img"]).mean(),
                    abs(diff).mean(),
                    abs(diff).max(),
                    quality["iou"].mean(),
                    quality["pixel_mae"].mean(),
                ]
            )
        labels = [
            "points",
            "mode_ref",
            "mode",
            "raster",
            "coordinate",
            "maximum",
            "iou",
            "area_changed_pp",
        ]
        report = np.array(report)
        np.savez(dst / (style + ".npz"), report=report, labels=labels, chars=list(data))
        result["styles"][style] = dict(
            chars=len(data),
            sha=hash_of(dst / (style + ".npz")),
            points=int(report[:, 0].sum()),
            cuts=len(variants),
            means=dict(zip(labels, report.mean(0).tolist(), strict=True)),
            worst=dict(zip(labels, report.max(0).tolist(), strict=True)),
            low_iou=float(report[:, 6].min()),
            worst_char=list(data)[report[:, 6].argmin()],
        )
        print(style, result["styles"][style], flush=True)
        assert report[:, 6].mean() > 0.985 and report[:, 4].mean() < 0.5
    (dst / "numeric.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=1, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    from family_port import KIT

    p = ArgumentParser(description=__doc__)
    p.add_argument("--kit", type=Path, default=KIT)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    verify(a.root, a.kit, a.out or a.root / "design")
