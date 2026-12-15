"""Build offline specimens. No CDNs, tracking, or font downloads."""

import argparse
from base64 import b64decode, b64encode
from io import BytesIO
import json
from pathlib import Path
import re
import zlib

import numpy as np
from PIL import Image
from sources import ROOT

WEB = Path(__file__).parent / "web"


def read(file):
    return Path(file).read_text(encoding="utf8")


def ideographic_controls():
    """Deterministic inline IDC symbols even on systems without CJK fonts."""
    from fontout import proof_font

    border = [(68, 68, 932, 116), (68, 884, 932, 932), (68, 116, 116, 884), (884, 116, 932, 884)]
    shapes = {}
    bars = {"⿰": [*border, (470, 116, 530, 884)], "⿱": [*border, (116, 470, 884, 530)]}
    bars["⿲"] = [*border, (333, 116, 383, 884), (617, 116, 667, 884)]
    bars["⿳"] = [*border, (116, 333, 884, 383), (116, 617, 884, 667)]
    bars["⿻"] = [
        (a, b, c, d)
        for u in (68, 328)
        for a, b, c, d in [
            (u, u, u + 604, u + 60),
            (u, u + 544, u + 604, u + 604),
            (u, u + 60, u + 60, u + 544),
            (u + 544, u + 60, u + 604, u + 544),
        ]
    ]
    # Indicate the enclosing component by a heavier line. Never depend on
    # the system font providing an ideographic description character.
    for ch, walls in zip(
        "⿴⿵⿶⿷⿸⿹⿺⿼⿽", ("tblr", "tlr", "blr", "tbl", "tl", "tr", "bl", "tbr", "br")
    ):
        rect = []
        if "t" in walls:
            rect.append((68, 68, 932, 202))
        if "b" in walls:
            rect.append((68, 798, 932, 932))
        a = 202 if "t" in walls else 68
        b = 798 if "b" in walls else 932
        if "l" in walls:
            rect.append((68, a, 202, b))
        if "r" in walls:
            rect.append((798, a, 932, b))
        x = 312 if "l" in walls else 127
        y = 312 if "t" in walls else 127
        u = 688 if "r" in walls else 873
        v = 688 if "b" in walls else 873
        bars[ch] = rect + [
            (x, y, u, y + 48),
            (x, v - 48, u, v),
            (x, y + 48, x + 48, v - 48),
            (u - 48, y + 48, u, v - 48),
        ]
    for ch, boxes in bars.items():
        rects = []
        for x, y, u, v in boxes:
            rects.extend([(x, 880 - y), (u, 880 - y), (u, 880 - v), (x, 880 - v)])
        masks = np.arange(len(rects)) % 4
        shapes[ord(ch)] = np.array(rects), np.ones(len(rects), bool), masks == 3
    body = b64encode(proof_font(shapes, "Ink Lab IDS")).decode("ascii")
    return (
        "@font-face{font-family:InkLabIDC;src:url(data:font/ttf;base64,"
        + body
        + ") format('truetype');unicode-range:U+2FF0-2FFD}"
    )


def stylesheet():
    return ideographic_controls() + read(WEB / "common.css")


def plate(root, name, encoded):
    from hashlib import sha256

    data = b64decode(encoded, validate=True)
    code = sha256(data).hexdigest()[:32]
    relative = Path("plates") / name / (code + ".png")
    target = root / relative
    if not target.exists():
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_bytes(data)
    return relative.as_posix()


def local_images(root, name, obj):
    """Load individual specimens on demand, including under file://.
    The JSON keeps only the relative path to the immutable contact sheet.
    """
    import os

    if os.environ.get("INKLAB_ALL_INLINE") == "1":
        return obj

    def rewrite(v):
        if isinstance(v, str) and len(v) > 500 and v.startswith("iVBORw0KGgo"):
            return plate(root, name, v)
        if isinstance(v, dict):
            return {k: rewrite(value) for k, value in v.items()}
        if isinstance(v, (tuple, list)):
            return [rewrite(value) for value in v]
        return v

    return rewrite(obj)


def write_page(root, name, data, filename=None, template=None):
    page = read(WEB / ((template or name) + ".html"))
    if name in ("columns", "roles", "kana", "cast", "tree", "jibo"):
        data = local_images(root, name, data)
    data = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    page = page.replace("<!--STYLE-->", "<style>" + stylesheet() + "</style>")
    page = page.replace("<!--LIB-->", "<script>" + read(WEB / "common.js") + "</script>")
    for script in ["proof", "law", "compare", "review", "native_write", "native"]:
        tag = "<!--" + script.upper() + "-->"
        if tag in page:
            page = page.replace(tag, "<script>" + read(WEB / (script + ".js")) + "</script>")
    page = page.replace("/*DATA*/", data)
    path = root / ((filename or name) + ".html")
    tmp = path.with_suffix(".partial")
    tmp.write_text(page, encoding="utf8")
    tmp.replace(path)
    print(path, f"{path.stat().st_size / 1.0e6:.2f} MB")


def pack_json(obj):
    raw = json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode()
    return b64encode(zlib.compress(raw, 6)).decode("ascii")


def gray64(ink):
    buf = BytesIO()
    Image.fromarray(ink.astype("uint8")).save(buf, format="PNG", compress_level=5)
    return b64encode(buf.getvalue()).decode("ascii")


def packed_path(s):
    # one closed contour per subarray, integer tenths of the 200-unit square
    return [
        [round(float(x) * 10) for a, b in re.findall(r"Q([-\d.]+),([-\d.]+)", line) for x in (a, b)]
        for line in s.split("M")[1:]
    ]


def bench(root):
    from reference import raster

    d = root / "fit"
    info = json.loads(read(root / "outline/mj.json"))
    obj = json.loads(read(d / "bench.json"))
    items = obj["rows"]
    for row in items:
        number = row["cp"][2:]
        for key, val in info[str(int(number, 16))].items():
            if key != "split":
                row[key if key != "source" else "origin"] = val
        prev = json.loads(read(d / "previews" / (number + ".json")))
        row["images"] = {}
        for name in ["reference", "source", "tiered", "variable"]:
            pic = np.asarray(
                Image.open(BytesIO(b64decode(prev[name].split(",")[1]))).getchannel("A")
            )
            if name == "reference":
                goal = pic >= 128
            else:
                m = pic >= 128
                assert abs(row[name] - (m & goal).sum() / (m | goal).sum()) < 1e-7
            row["images"][name] = gray64(pic)
        row["curves"] = {}
    for kind in ["same", "slots", "pen", "double", "quad"]:
        paths = json.loads(read(d / (kind + ".json")))
        for row, path, ink in zip(items, paths, raster(root, 256, paths), strict=True):
            row["images"][kind] = gray64(ink)
            controls = packed_path(path)
            assert sum(map(len, controls)) == 2 * row[kind + "_xy"]
            row["curves"][kind] = controls
    write_page(root, "bench", obj)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("page", choices=["bench"])
    p.add_argument("--root", type=Path, default=ROOT)
    args = p.parse_args()
    bench(args.root)
