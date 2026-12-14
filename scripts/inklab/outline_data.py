"""Read TrueType points from compatible masters and freeze the base outline.

Each example is a complete outline, with pen-down paths and quadratic controls.
Features are functions only of the static 400 cut. The prediction API accepts
plain contours and does not accept a variable-font object.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
from io import BytesIO
import json
from pathlib import Path
import xml.etree.ElementTree as ET
from zipfile import ZipFile

import numpy as np
from fontTools.ttLib import TTFont
from fontTools.pens.recordingPen import DecomposingRecordingPointPen

from print_data import KTRAIN, KVAL, KTEST, ascent
from sources import ROOT, CHARS, fonts

FAMILIES = ["NotoSansJP", "NotoSerifJP", "MPLUS1", "NotoSerifHentaigana", "Murecho"]
HENTA = 3
WEIGHTS = [400, 200, 700, 900]


def mj_rows(root):
    with ZipFile(root / "sources/MJIH00201-xlsx.zip") as archive:
        doc = ZipFile(BytesIO(archive.read("MJIH00201.xlsx")))
    with doc:
        # Do not include phonetic guides in a cell's text.
        values = [
            "".join(t.text or "" for t in s.findall("{*}t") + s.findall("{*}r/{*}t"))
            for s in ET.fromstring(doc.read("xl/sharedStrings.xml"))
        ]
        rows = list(ET.fromstring(doc.read("xl/worksheets/sheet1.xml")).iterfind(".//{*}row"))
        coded = {}
        for row in rows[1:]:
            fields = {
                c.get("r")[0]: values[int(c.findtext("{*}v"))]
                if c.get("t") == "s"
                else c.findtext("{*}v")
                for c in row
                if c.findtext("{*}v")
            }
            if "E" not in fields:
                continue
            cp = int(fields["E"][2:], 16)
            assert cp not in coded and chr(cp) == fields["B"]
            coded[cp] = dict(
                mj=fields["A"],
                base=fields["F"],
                source=fields["G"],
                readings="".join(fields.get(k, "") for k in ["H", "I", "J"]),
            )
    assert sorted(coded) == list(range(0x1B001, 0x1B11F))
    roots = sorted({v["source"] for v in coded.values()})
    assert len(roots) == 224
    order = np.random.default_rng(91043).permutation(roots).tolist()
    for u, record in coded.items():
        i = order.index(record["source"])
        record["split"] = "test" if i < 48 else "val" if i < 72 else "train"
    return coded


def get_points(gset, gname, units):
    pen = DecomposingRecordingPointPen(gset)
    gset[gname].drawPoints(pen)
    pos = []
    on = []
    ends = []
    for op, args, _ in pen.value:
        if op == "addPoint":
            p, segment = args[:2]
            if segment not in ("line", "qcurve", None):
                raise ValueError("TrueType quadratic contours required")
            pos.append(p)
            on.append(segment is not None)
            ends.append(False)
        elif op == "endPath":
            ends[-1] = True
        elif op != "beginPath":
            raise ValueError(op)
    return (
        np.asarray(pos, "float64").reshape(-1, 2) * (1000.0 / units),
        np.array(on, bool),
        np.array(ends, bool),
    )


def weight_set(font, weight):
    return font.getGlyphSet(location={"wght": weight}, preferCFF=False)


def draw_source(file, ch, index=0, weight=400):
    with TTFont(file, fontNumber=index) as font:
        if "glyf" not in font:
            raise ValueError("TrueType 輪郭のファイルを指定してください")
        glyph = font.getBestCmap().get(ord(ch))
        if not glyph:
            raise ValueError("字形がありません")
        gs = weight_set(font, weight) if "fvar" in font else font.getGlyphSet()
        p, on, ends = get_points(gs, glyph, font["head"].unitsPerEm)
        if len(p) < 3:
            raise ValueError("輪郭が空です")
        return p, on, ends, ascent(font)


def links(ends):
    j = np.arange(len(ends))
    stop = j[ends]
    assert stop[-1] == len(ends) - 1
    first = np.r_[0, stop[:-1] + 1]
    prev = j - 1
    prev[first] = stop
    nxt = j + 1
    nxt[stop] = first
    return prev, nxt


def unit(u):
    return u / np.maximum(1.0e-6, np.linalg.norm(u, axis=-1, keepdims=True))


def dot(x, y):
    return (x * y).sum(-1)


def spin(n):
    return np.stack([-n[:, 1], n[:, 0]], 1)


def near_edges(q, tan, norm, prev, nxt):
    """Empty spaces and opposing boundaries, using only vector geometry."""
    end = q[nxt]
    # Distance from each anchor to every chord; skip its own adjacent edges.
    v = end - q
    vv = np.maximum((v * v).sum(1), 1.0e-7)
    rx = q[None, :, 0] - q[:, None, 0]
    ry = q[None, :, 1] - q[:, None, 1]
    f = (-(rx * v[:, 0] + ry * v[:, 1]) / vv).clip(0, 1)
    x = rx + f * v[:, 0]
    y = ry + f * v[:, 1]
    i = np.arange(len(q))
    invalid = np.zeros_like(x, dtype=bool)
    for idx in [prev[prev], prev, i, nxt]:
        invalid[i, idx] = True
    along = x * tan[:, 0, None] + y * tan[:, 1, None]
    across = x * norm[:, 0, None] + y * norm[:, 1, None]
    d2 = x * x + y * y
    out = []
    for mask in (
        invalid,
        invalid | (across < 0.1) | (np.abs(along) > np.abs(across)),
        invalid | (across > -0.1) | (np.abs(along) > np.abs(across)),
    ):
        sq = np.where(mask, np.inf, d2)
        k = sq.argmin(1)
        val = sq[i, k]
        ok = val < 400**2
        scale = np.maximum(1.0, np.sqrt(val))
        orth = unit(v[k])
        out.extend(
            [
                np.where(ok, x[i, k] / scale, 0),
                np.where(ok, y[i, k] / scale, 0),
                np.where(ok, np.log1p(scale) / 6, 1.1),
                np.where(ok, dot(tan, orth), 0),
                np.where(ok, dot(norm, orth), 0),
            ]
        )
    return out


def point_features(p, on, ends):
    p = np.asarray(p, "float32")
    prev, nxt = links(ends)
    i = np.arange(len(p))

    # For a handle, observe the halfway point on its quadratic segment.
    def foot(idx):
        return np.where(on[idx, None], p[idx], 0.5 * (p + p[idx]))

    q = np.where(on[:, None], p, 0.25 * foot(prev) + 0.5 * p + 0.25 * foot(nxt))
    w = unit(p - p[prev])
    v = unit(p[nxt] - p)
    a = dot(w, v)
    tangent = unit(w + v)
    normal = spin(tangent)
    miter = spin(w + v) / np.maximum(0.34, 1 + a[:, None])
    miter = np.where(on[:, None], miter, normal)
    cnt = np.diff(np.r_[-1, i[ends]])
    first = np.r_[0, i[ends][:-1] + 1]
    low = np.repeat(np.minimum.reduceat(p, first, axis=0), cnt, axis=0)
    high = np.repeat(np.maximum.reduceat(p, first, axis=0), cnt, axis=0)
    area = p[:, 0] * p[nxt, 1] - p[:, 1] * p[nxt, 0]
    signed = np.repeat(np.add.reduceat(area, first), cnt)
    span = high - low
    lo = p.min(0)
    hi = p.max(0)
    roughness = np.linalg.norm(p - p[nxt], axis=-1).sum()
    attrs = [
        on.astype("float32"),
        *p.T / 1000,
        *w.T,
        *v.T,
        *normal.T,
        *miter.T,
        a,
        dot(spin(w), v),
        *np.arcsinh((p - q) / 12).T,
        *np.arcsinh((p - low) / 25).T,
        *np.arcsinh((high - p) / 25).T,
        *span.T / 1000,
        *np.arcsinh((p - lo) / 25).T,
        *np.arcsinh((hi - p) / 25).T,
        np.sign(signed),
        np.log1p(abs(signed)),
        np.log1p(np.repeat(cnt, cnt)),
        np.full(len(p), np.log1p(len(p))),
        np.full(len(p), np.log1p(len(cnt))),
        np.full(len(p), np.log1p(roughness)),
    ]
    for f in [prev, nxt]:
        idx = i
        for _ in range(4):
            idx = f[idx]
            d = p[idx] - p
            attrs.extend(
                [
                    on[idx].astype("float32"),
                    *unit(d).T,
                    *np.arcsinh(d / 32).T,
                    np.log1p(np.linalg.norm(d, axis=-1)),
                    dot(normal, unit(d)),
                ]
            )
    attrs.extend(near_edges(q, tangent, normal, prev, nxt))
    features = np.stack(attrs, 1).astype("float32")
    base = np.stack([np.ones(len(p)), *miter.T, *((p - [500, 380]) / 500).T, *normal.T], 1).astype(
        "float32"
    )
    return features, base, prev, nxt


def collect(args):
    root, i, force = args
    name = FAMILIES[i]
    out = root / "outline"
    folder = out / name
    folder.mkdir(exist_ok=True, parents=True)
    marker = folder / "counts.json"
    if marker.exists() and not force:
        return
    if i == HENTA:
        rows = mj_rows(root)
        splits = {
            split: "".join(chr(u) for u, f in rows.items() if f["split"] == split)
            for split in ("train", "val", "test")
        }
        (out / "mj.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1))
    else:
        splits = dict(
            train=CHARS["train"] + KTRAIN,
            val=CHARS["val"] + KVAL,
            test=CHARS["test"] + KTEST,
            show=CHARS["show"],
        )
    font = TTFont(fonts(root)[name + "[wght]"])
    assert font["head"].unitsPerEm == 1000
    cmap = font.getBestCmap()
    tables = [weight_set(font, k) for k in WEIGHTS]
    used = set()
    report = {}
    for split, chars in splits.items():
        pos, feat, baseline, on, end, cp, gid = [], [], [], [], [], [], []
        skipped = []
        for ch in chars:
            gl = cmap.get(ord(ch))
            if gl is None:
                continue
            if gl in used:
                skipped.append(ch)
                continue
            parts = [get_points(g, gl, 1000) for g in tables]
            pp = np.stack([a for a, b, c in parts], 1)
            on0, end0 = parts[0][1:]
            if len(pp) < 4 or any(
                not np.array_equal(oo, on0) or not np.array_equal(ee, end0) for _, oo, ee in parts
            ):
                skipped.append(ch)
                continue
            values, base, _, _ = point_features(pp[:, 0], on0, end0)
            if not np.isfinite(values).all():
                raise ValueError((name, ch))
            used.add(gl)
            pos.append(pp.astype("float32"))
            feat.append(values.astype("float16"))
            baseline.append(base)
            on.append(on0)
            end.append(end0)
            cp.append(ord(ch))
            gid.append(font.getGlyphID(gl))
        offset = np.cumsum([0] + [len(x) for x in pos])
        np.savez(
            folder / (split + ".npz"),
            p=np.concatenate(pos),
            f=np.concatenate(feat),
            b=np.concatenate(baseline),
            on=np.concatenate(on),
            ends=np.concatenate(end),
            codes=cp,
            offset=offset,
            gid=gid,
            baseline=ascent(font),
        )
        report[split] = dict(
            letters=len(cp), offered=len(chars), points=int(offset[-1]), skip=skipped
        )
        print(name, split, report[split], flush=True)
    marker.write_text(json.dumps(report, ensure_ascii=False, indent=1))


def build(root=ROOT, workers=4, force=False):
    with ProcessPoolExecutor(max_workers=workers) as ex:
        list(ex.map(collect, [(root, i, force) for i in range(len(FAMILIES))]))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", default=ROOT, type=Path)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--force", action="store_true")
    build(**vars(p.parse_args()))
