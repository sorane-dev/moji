"""Recover editable periodic quadratic outlines from generated ink."""

from html import escape
from io import BytesIO
from base64 import b64encode
import numpy as np
from PIL import Image

from curves import curve_groups, loops, svgpath


def image64(ink):
    file = BytesIO()
    Image.fromarray(255 - ink).save(file, format="PNG", compress_level=4)
    return b64encode(file.getvalue()).decode("ascii")


def curves(image, budget=None, scale=1.0):
    h, w = image.shape
    if w < 16 or h < 16:
        raise ValueError("too small")
    groups = curve_groups(loops(image, min_area=0.68), budget, scale)
    # Convert to y-down 1000/em. Use the TTF black-right orientation after
    # flipping y again at export. Connected outer loops and holes are opposite.
    return [v[::-1] * 1000.0 / w for v in groups]


def glyph(groups, asc=880.0):
    if not groups:
        raise ValueError("候補が空白です")
    p = np.vstack(groups)
    p[:, 1] = asc - p[:, 1]
    ends = np.zeros(len(p), bool)
    ends[np.cumsum(list(map(len, groups))) - 1] = True
    return p, np.zeros(len(p), bool), ends


def svg_document(paths, title="", note="", height=1000):
    prefix = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 {int(height)}">'
    meta = f"<title>{escape(title)}</title><desc>{escape(note)}</desc>"
    art = "".join(
        f'<path id="part-{i + 1}" fill="#181b1c" fill-rule="nonzero" d="{escape(d)}"/>'
        for i, d in enumerate(paths)
    )
    return prefix + meta + art + "</svg>\n"


def vectorize(ink, scale=1.0):
    rings = curves(ink, scale=scale)
    return dict(
        d=svgpath(rings),
        height=round(1000 * ink.shape[0] / ink.shape[1]),
        loops=len(rings),
        points=sum(map(len, rings)),
    )
