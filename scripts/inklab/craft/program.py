"""Assemble one offline program for local font analysis and pen inference."""

from pathlib import Path

from sources import ROOT
from tip_press_pack import worker as pressure_program

HERE = Path(__file__).parent
MODULES = [
    "model",
    "interval",
    "entry_read",
    "entry_curve",
    "entry",
    "spaces",
    "probe",
    "width",
    "balance",
    "corner_read",
    "corner_shape",
    "corner_curve",
    "corner",
    "box_read",
    "box_axes",
    "box_shape",
    "box",
    "dot_read",
    "dot_axes",
    "dot_shape",
    "dot",
    "vertical",
    "serif_read",
    "serif_shape",
    "serif_axes",
    "serif_profile",
    "serif",
    "rise_read",
    "rise_axes",
    "rise_shape",
    "rise",
    "sweep_axes",
    "sweep_shape",
    "sweep_profile",
    "sweep",
    "study",
    "draft",
    "worker",
]


def worker():
    # Reuse the exact input path, face reader and contact checks of the
    # earlier pens. Axes and clamp are already defined by tip_press_graph.
    pressure = pressure_program().decode().split("function formDraft(")[0]
    face = (HERE.parent / "web/tip_hands.js").read_text()
    face = face[face.index("function openFace(") : face.index("function scanFace(")]
    return "\n".join(
        [pressure, face, *[(HERE / f"{name}.js").read_text() for name in MODULES]]
    ).encode()


def write(root=ROOT):
    d = root / "nibs/craft"
    d.mkdir(exist_ok=True)
    (d / "craft.js").write_bytes(worker())


if __name__ == "__main__":
    write()
