"""Write local review sheets from measured font renderings, including regressions."""

import json
from pathlib import Path

import numpy as np
from metrics import save_json
from PIL import Image
from prepare import digest

PAGE = 12
SCALES = (24, 48, 128, 256)


def highlight(x, y):
    """Positive/negative ink in distinct colors; attenuate unchanged contours."""
    if x.shape != y.shape or x.ndim != 3 or x.dtype != np.uint8 or y.dtype != np.uint8:
        raise ValueError("need aligned before/after tiles")
    delta = y.astype(np.int16) - x
    base = 255 - np.minimum(x, y).astype(np.float32) * 0.21
    opacity = np.minimum(1.0, np.abs(delta).astype(np.float32) * 0.009)[:, :, :, None]
    accent = np.where((delta > 0)[:, :, :, None], [0, 112, 108], [195, 62, 24])
    return np.rint(base[:, :, :, None] * (1 - opacity) + opacity * accent).astype(
        np.uint8
    )


def panel(a):
    return np.repeat((255 - a)[:, :, :, None], 3, axis=3)


def atlas(dest, key, offset, size, before, after, guide, answer=None):
    if offset % PAGE or size not in SCALES or not key.isalnum() or not len(before):
        raise ValueError("invalid atlas address")
    frames = [before, after, guide]
    if answer is not None:
        frames.append(answer)
    shape = (len(before), size, size)
    if any(t.shape != shape or t.dtype != np.uint8 for t in frames):
        raise ValueError("misaligned atlas")
    for j in range(0, len(before), PAGE):
        sl = slice(j, j + PAGE)
        layers = [panel(a[sl]) for a in frames]
        layers.insert(2, highlight(before[sl], after[sl]))
        strip = np.concatenate(layers, axis=2).reshape(-1, len(layers) * size, 3)
        p = dest / f"{key}-{size}-{(offset + j) // PAGE}.png"
        Image.fromarray(strip).save(p, compress_level=2)


def write(dest, doc, order):
    if not doc["groups"] or not any(g["rows"] for g in doc["groups"].values()):
        raise ValueError("no visible cases")
    for name, group in doc["groups"].items():
        if not name.isalnum():
            raise ValueError("invalid group")
        for i in range(0, len(group["rows"]), PAGE):
            for s in SCALES:
                if not (dest / f"{name}-{s}-{i // PAGE}.png").exists():
                    raise FileNotFoundError((name, s, i))
    text = json.dumps(
        dict(doc, page=PAGE, sizes=SCALES),
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    ).replace("<", "\\u003c")
    page = Path(__file__).with_suffix(".html").read_text()
    p = dest / "index.tmp"
    p.write_text(page.replace("/*DATA*/{}", text))
    p.replace(dest / "index.html")
    save_json(
        dest / "manifest.json",
        {
            "model": doc["model"],
            "audit": order,
            "files": {
                p.name: digest(p)
                for p in sorted(dest.iterdir())
                if p.suffix in (".html", ".png")
            },
        },
    )
    print(dest / "index.html", flush=True)
