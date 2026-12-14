"""Measure *positioning* separately from the design of the outlines.

HarfBuzz supplies one glyph and the origin shift in each writing direction.
No punctuation, combining clusters or Latin kerning enter the experiment.
Vertical glyph substitution is left on for both observations. BIZ UD/P
distinguishes two versions of the same face rather than a GPOS toggle.
"""

import argparse
import json
from pathlib import Path
from urllib.request import urlopen
import unicodedata as ud

import numpy as np
import uharfbuzz as hb
from fontTools.pens.recordingPen import RecordingPen

from kana_data import HIRA, KATA, PANEL, QUERY, files
from print_data import KANA, Face
from sources import ROOT, HERE, GOOGLE, hash_of


# Keep weight cuts of one family together, and group the industrial
# display designs from Fontworks for the purpose of resampling.
def group(name):
    for tag in ("Noto", "Shippori", "BIZUD", "Klee", "IBM"):
        if name.startswith(tag):
            return tag
    return "Decorative"


TRAIN = [n for n in PANEL["train"] if n.startswith(("Noto", "ShipporiMincho-"))] + [
    n
    for n in PANEL["extra"]
    if n.startswith(("Reggae", "RocknRoll", "Rampart", "Stick", "Train", "MochiyPopOne"))
]
TEST = [n for n in PANEL["test"] if group(n) in ("BIZUD", "Klee", "IBM")]
assert set(map(group, TRAIN)).isdisjoint(set(map(group, TEST)))
ALL = TRAIN + TEST
PROBES = "ウへせル"
ALPHABET = HIRA + KATA
assert len(ALPHABET) == 92 and not set(QUERY) & set(PROBES)


def fetch(root, download):
    known = json.loads((HERE / "proportional.json").read_text())
    result = {}
    for key, sha in known.items():
        path = root / "sources/proportional" / key
        if download and not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            with urlopen(GOOGLE + key, timeout=90) as req:
                data = req.read(40_000_000)
            import hashlib

            if hashlib.sha256(data).hexdigest() != sha:
                raise ValueError("手本の版が異なります　" + key)
            path.write_bytes(data)
        if hash_of(path) != sha:
            raise ValueError("手本のハッシュが不一致です　" + key)
        if key.endswith(".ttf"):
            result[path.stem.replace("BIZUDP", "BIZUD")] = path
    return result


def shapes(file, index=0):
    font = hb.Font(hb.Face(hb.Blob.from_file_path(str(file)), index))
    upem = font.face.upem
    font.scale = (upem, upem)
    return font


def layout(font, text, vertical, prop=False, pair=False, extra=None):
    b = hb.Buffer()
    b.add_str(text)
    b.direction = "ttb" if vertical else "ltr"
    b.language = "ja"
    b.script = "kana"
    features = {
        "kern": pair and not vertical,
        "vkrn": pair and vertical,
        "palt": prop and not vertical,
        "vpal": prop and vertical,
        "calt": False,
        "liga": False,
    }
    hb.shape(font, b, features | (extra or {}))
    if len(b.glyph_infos) != len(text):
        raise ValueError("一字一グリフの対応が必要です")
    glyphs = np.array([g.codepoint for g in b.glyph_infos])
    metric = np.array(
        [[p.x_advance, p.x_offset, -p.y_advance, -p.y_offset] for p in b.glyph_positions], float
    )
    along = metric[:, 2:] if vertical else metric[:, :2]
    return glyphs, along * (1000.0 / font.face.upem)


def bounds(font, glyphs, vertical):
    ext = [font.get_glyph_extents(int(g)) for g in glyphs]
    if vertical:
        out = [(-r.y_bearing, -r.height) for r in ext]
    else:
        out = [(r.x_bearing, r.width) for r in ext]
    return np.array(out, float) * (1000.0 / font.face.upem)


def trace(font, gid):
    pen = RecordingPen()
    font.draw_glyph_with_pen(int(gid), pen)
    points = np.asarray([q for op, v in pen.value for q in v if q is not None], float)
    if not len(points):
        return ()
    return tuple(k for k, _ in pen.value), ((points - points[0]) * (1000.0 / font.face.upem)).round(
        6
    ).tobytes()


def adjustments(regular, text, vertical, sibling=None, verify=False):
    ids, a = layout(regular, text, vertical)
    prop = sibling or regular
    gid, b = layout(prop, text, vertical, prop=sibling is None)
    basic = bounds(regular, ids, vertical)
    fitted = bounds(prop, gid, vertical)
    # Estimate the origin change by aligning the two bounding centers if
    # the outlines are not identical. Never count that as a GPOS delta.
    origin = b[:, 1] - a[:, 1] + (fitted - basic) @ np.array([1.0, 0.5])
    adjust = np.stack([origin, b[:, 0] - a[:, 0] - origin], 1)
    valid = (ids != 0) & (gid != 0) & (np.abs(a[:, 0] - 1000) < 3.0)
    exact = ids == gid
    if sibling is not None:
        exact = (
            np.array([trace(regular, g) == trace(prop, h) for g, h in zip(ids, gid, strict=True)])
            if verify
            else np.zeros(len(ids), bool)
        )
    else:
        valid &= exact
    return ids, adjust, valid, exact, fitted[:, 1] - basic[:, 1]


def kern(font, text, vertical):
    # Evaluate first-position advances (not the widths of the pair) so
    # concatenating pairs cannot fold in the gap to the next pair.
    seq = "".join(a + b for a in text for b in text)
    ids, q = layout(font, seq, vertical, True)
    ids2, w = layout(font, seq, vertical, True, True)
    if not np.array_equal(ids, ids2):
        raise ValueError("substitution in pair test")
    return (w - q)[::2].reshape(len(text), len(text), 2)


def extract(root, output, download=False):
    paths = files(root, download)
    other = fetch(root, download)
    output.mkdir(exist_ok=True, parents=True)
    filesums = {}
    manifest = {}
    for name in ALL:
        file = paths[name]
        face = Face(file)
        font = shapes(file)
        sibling = shapes(other[name]) if name in other else None
        filesums[name] = [hash_of(file)] + ([hash_of(other[name])] if sibling else [])
        rows = []
        for vertical in (False, True):
            gid, adjust, have, identical, drift = adjustments(font, KANA, vertical, sibling, True)
            drawn = []
            for j, g in enumerate(gid):
                x = face.draw_gid(int(g))
                if x is None:
                    have[j] = False
                    x = np.zeros((128, 128), np.uint8)
                drawn.append(x)
            cnt = np.sum(np.max(abs(adjust), 1) > 0.8)
            if cnt < 15:
                have[:] = False
            pairs = kern(font, ALPHABET, vertical)
            choice = np.array([KANA.index(c) for c in ALPHABET])
            print(
                name,
                "V" if vertical else "H",
                int(have.sum()),
                cnt,
                int(identical[choice].sum()),
                round(float(np.abs(drift).max()), 2),
                int((np.abs(pairs[:, :, 0]) > 0.3).sum()),
                flush=True,
            )
            rows.append(
                dict(
                    glyph=gid,
                    ink=np.stack(drawn),
                    adjust=adjust,
                    have=have,
                    exact=identical,
                    drift=drift,
                    pair=pairs,
                )
            )
        path = output / (name + ".npz")
        np.savez_compressed(path, **{k: np.stack([v[k] for v in rows]) for k in rows[0]})
        manifest[name] = hash_of(path)
    cfg = dict(
        files=manifest,
        sources=filesums,
        alphabet=KANA,
        pairs=ALPHABET,
        probes=PROBES,
        test=TEST,
        train=TRAIN,
        query=QUERY,
    )
    (output / "config.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=1) + "\n")


def read(root, name):
    return np.load(root / "bearings-data" / (name + ".npz"))


def reserved(c):
    return ud.normalize("NFD", c)[0] in QUERY


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--fetch", action="store_true")
    a = p.parse_args()
    extract(a.root, a.root / "bearings-data", a.fetch)
