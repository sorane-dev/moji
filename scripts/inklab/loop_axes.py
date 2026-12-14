"""Turn measured variation into edit axes of a CFF2 variable font.

For a repeatedly observed drawing, rotate the learned coefficient space
onto the local derivatives of width, height or vertical balance, and inked area (in that
order). Preserve the remaining largest independent direction. These are
local directions in training covariance, not absolute size guarantees.
"""

import argparse
from io import BytesIO
import json
from pathlib import Path
from time import monotonic
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from fontTools.designspaceLib import DesignSpaceDocument
from fontTools.ttLib import TTFont
from fontTools import varLib
import numpy as np

from cubic import build_otf, svg
from elastic_curves import Form, render
from loop_lend import Library, compose
from loop_press import Draft, Unsupported
from loop_model import Lexicon
from loop_data import unpack
from score_loops import predictions
from pieces_data import STYLES
from print_data import Face
from role_notice import notices
from sources import ROOT, hash_of

TAGS = ["BRED", "VERT", "INKA", "MOVE"]
TITLES = ["Span across", "Vertical balance", "Black area", "Residual motion"]
FAMILIES = [
    ("木", "木偏", "Tree"),
    ("氵", "さんずい", "Water"),
    ("扌", "手偏", "Hand"),
    ("艹", "草冠", "Grass"),
    ("亻", "人偏", "Person"),
    ("糸", "糸偏", "Silk"),
    ("口", "口偏", "Mouth"),
    ("訁", "言偏", "Words"),
    ("𥫗", "竹冠", "Bamboo"),
    ("忄", "りっしんべん", "Heart"),
]
EXPLANATION = """Ink Lab   /   字形の変化を試すための可変フォント

組み合わせごとに予測した形が各軸の 0。軸の値は −100 から 100 まで。
BRED は主に左右の幅、VERT は幅とは独立した高さまたは重心の上下、
INKA はその二つとは独立した黒の面積、MOVE は残る最大の変化。
係数の方向は各部品の訓練資料から求めた。変化の大きさは書体ごとに異なる。
数値の単位は長さや太さではない。端の値では隣接する線が接することがある。
各フォントの収録字には表記の誤りもあり得る。本文での使用前に必ず校正すること。
元の書体の著作権情報とライセンスは添付の OFL を参照。

Ink Lab experiment. Generated from Noto Sans and Serif CJK JP training outlines.
Licensed under SIL Open Font License 1.1. See both accompanying notices.
"""


def rotation(t):
    if t.rank < 4:
        raise ValueError("insufficient motion")
    f = Form(t.paths(t.center))

    def metrics(x):
        p, _, n, arc = f.geometry(x)
        extent = np.ptp(p, axis=0)
        area = np.sum(p * n * arc[:, None]) * 0.5
        centroid = np.sum(p * p * n * arc[:, None], axis=0) * 0.5 / area
        return np.r_[extent, area, centroid[1]]

    diff = np.stack(
        [(metrics(t.center + 0.25 * v) - metrics(t.center - 0.25 * v)) * 2 for v in t.axes], 1
    )
    across = diff[0] / np.linalg.norm(diff[0])
    vertical = (
        1 if np.linalg.norm(diff[1] - across.dot(diff[1]) * across) * 0.72 / 0.128 >= 4.0 else 3
    )
    diff = diff[[0, vertical, 2]]
    q = []
    for row in diff:
        a = row.copy()
        for u in q:
            a -= np.dot(a, u) * u
        length = np.linalg.norm(a)
        if length < 1.0e-6:
            raise ValueError("inactive motion")
        q.append(a / length)
    u = np.stack(q)
    P = np.eye(t.rank) - u.T @ u
    _, _, V = np.linalg.svd(t.axes.reshape(t.rank, -1).T @ P, full_matrices=False)
    last = V[0]
    last *= 1 if last[abs(last).argmax()] >= 0 else -1
    q = np.vstack([u, last])
    assert np.allclose(q @ q.T, np.eye(4))
    modes = np.einsum("ij,jkl->ikl", q, t.axes) / 0.128
    return q, modes, (diff @ q.T), vertical


def structure(t):
    out = []
    start = 0
    for end in t.ends:
        at = np.flatnonzero(t.anchor[start:end])
        out.append(
            "M"
            + "".join("L" if i == 1 else "C" for i in np.diff(at))
            + ("C" if end - start - at[-1] == 3 else "")
            + "Z"
        )
        start = end
    return out


def flatten(t, paths):
    rows = unpack([(cmd, np.rint(x / 0.128) * 0.128) for cmd, x in paths])
    ends = np.cumsum([len(u) for u, _ in rows])
    assert np.array_equal(t.ends, ends)
    assert np.array_equal(t.anchor, np.concatenate([a for _, a in rows]))
    return np.vstack([u for u, _ in rows]).astype(np.int32)


def variations(t, characters, deltas, family, notice):
    document = DesignSpaceDocument()
    for tag, name in zip(TAGS, TITLES, strict=True):
        document.addAxisDescriptor(tag=tag, name=name, minimum=-100.0, default=0.0, maximum=100.0)
    Z = np.eye(len(TAGS), dtype=np.int32)
    for j, v in enumerate([Z[0] * 0, *Z, *(-Z)]):
        offset = np.einsum("i,ijk->jk", v, deltas) * 0.128
        shapes = {
            ord(ch): t.paths(x * 0.128 + offset) + other for ch, (x, other) in characters.items()
        }
        binary = build_otf(shapes, family, notice)
        master = TTFont(BytesIO(binary), recalcTimestamp=False)
        document.addSourceDescriptor(
            name=f"master{j}",
            font=master,
            location={n: float(k * 100) for n, k in zip(TITLES, v, strict=True)},
        )
    font, _, _ = varLib.build(document, exclude=["MVAR"])
    font.recalcTimestamp = False
    assert "CFF2" in font and "fvar" in font
    data = BytesIO()
    font.save(data)
    return data.getvalue()


def raster(paths):
    from elastic_curves import polygon

    pos, tag, end, *_ = polygon(paths)
    return render(pos, tag, end, 192)


def check(file, t, characters, deltas):
    face = Face(file, n=192)
    seed = np.random.default_rng(53912)
    samples = np.r_[np.zeros((1, 4)), np.eye(4), -np.eye(4), seed.uniform(-1, 1, (4, 4))]
    errors = []
    with TTFont(file) as f:
        assert set(f.getBestCmap()) == {32, *map(ord, characters)}
        assert TAGS == [a.axisTag for a in f["fvar"].axes]
    for v in samples:
        face.face.set_var_design_coords([float(a * 100) for a in v])
        offset = np.einsum("i,ijk->jk", v, deltas)
        for ch, (x, rest) in characters.items():
            print_glyph = face.draw(ch)
            expect = raster(t.paths((x + offset) * 0.128) + rest)
            if print_glyph is None:
                raise ValueError("missing glyph")
            errors.append(np.mean(np.abs(print_glyph.astype(float) - expect)) / 255.0)
    return dict(cases=len(errors), mean=float(np.mean(errors)), maximum=float(np.max(errors)))


def index(root, parts):
    rows = {}
    for name in parts:
        files = [root / ("loop-" + name) / s / "manifest.json" for s in STYLES]
        a, b = [json.loads(p.read_text()) for p in files]
        assert a["chars"] == b["chars"] and a["ids"] == b["ids"]
        for i, (ch, first, second) in enumerate(
            zip(a["chars"], a["notes"], b["notes"], strict=True)
        ):
            if "winners" not in first or "winners" not in second:
                continue
            key = first["keys"][0]
            x, y = [m["winners"][0] for m in (first, second)]
            if key[0] not in "⿰⿱" or min(x["count"], y["count"]) < 18:
                continue
            rows.setdefault((key[2], x["group"], y["group"]), []).append((name, i, ch))
    return rows


def pack(folder, title, file, text):
    target = folder / (file.stem + ".zip")

    def item(z, name, data):
        tag = ZipInfo(name, (2026, 12, 15, 0, 0, 0))
        tag.compress_type = ZIP_DEFLATED
        z.writestr(tag, data)

    with ZipFile(target, "w") as z:
        item(z, file.name, file.read_bytes())
        item(z, "README.txt", EXPLANATION + "\n" + title + "\n" + text + "\n")
        for f in sorted(folder.glob("*-OFL.txt")):
            item(z, f.name, f.read_bytes())
    return target


def cases(root, folder, lib, styles, cut, roles, fields, credit, limit):
    t0 = monotonic()
    k = STYLES.index(cut)
    output = {}
    for label, name, abbrev in styles:
        options = [p for p in roles if p[0] == label]
        key = max(options, key=lambda p: len(roles[p]))
        t = lib.book.get(key[1 + k])
        q, motion, slopes, vertical = rotation(t)
        # A delta is integral in design units and identical for all
        # letters in this font. Stay inside one training s.d. per axis.
        deltas = np.rint(0.72 * motion).astype(np.int32)
        characters = {}
        info = {}
        for group, i, ch in roles[key][: limit or None]:
            c, v = fields[group]
            assert ch == c["chars"][i]
            g = Draft(lib.book, str(c["ids"][i]), v[i])
            assert g.winners[0].group == t.group
            try:
                paths, meta = compose(lib, g.q, v[i], draft=g, method="balance")
            except Unsupported:
                continue
            assert not any(e["slot"] == 0 for e in meta.get("borrow", []))
            base = flatten(t, paths[0])
            rest = [path for part in paths[1:] for path in part]
            characters[ch] = (base, [(cmd, np.rint(x / 0.128) * 0.128) for cmd, x in rest])
            part = g.winners[0]
            measurements = {
                m: flatten(t, part.design(part.points(m))).ravel().tolist()
                for m in ["center", "companion", "guide"]
            }
            info[ch] = dict(
                coords=base.ravel().tolist(),
                context=measurements,
                ids=g.q,
                other=svg(rest),
                test=group,
                partners=[s[2] for s in g.keys[1:]],
            )
        title = f"Ink Lab {abbrev} {cut.title()}"
        file = folder / (title.replace(" ", "") + ".otf")
        file.write_bytes(variations(t, characters, deltas, title, credit))
        proof = check(file, t, characters, deltas)
        package = pack(folder, title, file, "".join(characters))
        print(title, len(characters), proof, round(monotonic() - t0, 1), flush=True)
        if proof["maximum"] > 0.006:
            raise ValueError("unexpected variation print")
        output[label] = dict(
            name=name,
            forms=info,
            group=t.group,
            count=t.count,
            examples=t.examples,
            rot=q.tolist(),
            programs=structure(t),
            ends=t.ends.tolist(),
            vertical=vertical,
            slope=np.round(0.72 * slopes, 4).tolist(),
            points=len(t.center),
            motion=deltas.reshape(4, -1).tolist(),
            path=package.name,
            sha=hash_of(file),
            check=proof,
        )
    return output


def build(root, sub, limit):
    groups = ["test", "val"]
    dest = root / ("axis-sample" if sub or limit else "loop-axes")
    dest.mkdir(exist_ok=True, parents=True)
    notice = notices(root, dest)
    styles = [f for f in FAMILIES if not sub or f[0] in sub]
    pick = index(root, groups)
    for cut in STYLES:
        lib = Library(root, Lexicon(root, cut))
        fields = {group: predictions(root, group, cut)[:2] for group in groups}
        data = cases(root, dest, lib, styles, cut, pick, fields, notice, limit)
        (dest / (cut + ".json")).write_text(
            json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--sub", type=str, default="")
    p.add_argument("--limit", type=int, default=0)
    build(**vars(p.parse_args()))
