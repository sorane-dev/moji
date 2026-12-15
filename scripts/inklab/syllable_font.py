"""Invariant OpenType substitutions and point flags for mixed proof exports."""

from base64 import b64encode
from io import BytesIO
import unicodedata as ud

from fontTools.ttLib import TTFont
import numpy as np

from cubic import build_otf
from design_kit import load, read_book, accepted, pack
from family_port import KIT
from marks_data import SIGNS


def extras():
    # Unencoded sequences, including the small Ainu final P. Unicode NFC
    # has one code point for the 56 standard voiced forms, none for these.
    return [c + SIGNS[1] for c in "かきくけこカキクケコセツトㇷ"] + [
        c + SIGNS[0] for c in "わゐゑを"
    ]


def family_data(kit):
    # Positions in family.json are edited on the original contour order.
    # Only the on/off/break bits are needed to recover its cubic paths.
    info, book, _ = load(kit)
    masks = {}
    for style in book["styles"]:
        data = read_book(book, style)
        flags = [a[:, 2].astype("u1") for a in data.values()]
        masks[style] = dict(n=list(map(len, flags)), flags=pack(np.concatenate(flags).tobytes()))
    return dict(
        compatible=accepted(kit),
        chars=book["chars"],
        masks=masks,
        notices={file: (kit / "licenses" / file).read_text() for file in info["licenses"]},
    )


def outline_slots(data, kit=KIT):
    letters = "".join(
        sorted(
            data["kana"]
            + data["extra"]
            + data["voiced"]
            + "".join(data["small"])
            + SIGNS
            + "゛゜　"
        )
    )
    assert len(letters) == len(set(letters))
    hidden = []

    def new(rule):
        hidden.append(rule)
        return 0x110000 + len(hidden) - 1

    vertical = {ord(c): new(["vert", c]) for c in [*data["small"], *data["vertical"]]}
    sequences = {ud.normalize("NFD", c): ord(c) for c in data["voiced"] + "ゞヾ"}
    for seq in extras():
        sequences[seq] = new(["seq", seq])
        if seq[0] in data["small"]:
            vertical[sequences[seq]] = new(["seqVert", seq])
    variants = {}
    for c in data["kana"]:
        n = len(data["forms"][c])
        if n > 1:
            variants[c] = [new(["alt", c, i + 1]) for i in range(n - 1)]
    shapes = {ord(c): [] for c in letters}
    shapes.update({0x110000 + i: [] for i in range(len(hidden))})
    seed = build_otf(
        shapes,
        sequences=sequences,
        zero_width=list(map(ord, SIGNS)),
        variants=variants,
        vertical=vertical,
    )
    with TTFont(BytesIO(seed)) as f:
        tags = ["head", "hhea", "maxp", "OS/2", "post", "vhea", "VORG", "GSUB"]
        template = {k: b64encode(f.getTableData(k)).decode("ascii") for k in tags}
        assert len(f.getGlyphOrder()) == len(letters) + len(hidden) + 2
    return dict(cmap=letters, hidden=hidden, template=template, family=family_data(kit))
