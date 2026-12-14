"""Pack a self-contained inspector for the learned CFF2 design space."""

import argparse
from base64 import b64encode
from html import escape
import json
from pathlib import Path

from sources import ROOT, HERE, hash_of
from viewer import stylesheet
from loop_axes import TAGS, EXPLANATION
from pieces_data import STYLES


def build(root, out):
    folder = root / "loop-axes"
    faces = {}
    codes = set()
    for style in STYLES:
        data = json.loads((folder / (style + ".json")).read_text())
        for item in data.values():
            codes.update(item["forms"])
            zipfile = folder / item["path"]
            assert hash_of(zipfile.with_suffix(".otf")) == item["sha"]
            item["zip"] = b64encode(zipfile.read_bytes()).decode("ascii")
            item.pop("rot")
        faces[style] = data
    assert all(
        set(faces["mincho"][k]["forms"]) == set(faces["gothic"][k]["forms"])
        for k in faces["mincho"]
    )
    packed = json.dumps(
        dict(faces=faces, tags=TAGS, number=len(codes)),
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    ).replace("<", "\\u003c")
    web = HERE / "web"
    license_text = (
        EXPLANATION
        + "\n"
        + "\n".join(path.read_text() for path in sorted(folder.glob("*-OFL.txt")))
    )
    html = (web / "motions.html").read_text()
    for token, s in [
        ("/*CSS*/", stylesheet()),
        ("<!--NOTICE-->", escape(license_text)),
        ("/*APP*/", (web / "motions.js").read_text()),
        ("/*DATA*/", packed),
    ]:
        assert html.count(token) == 1
        html = html.replace(token, s)
    out.parent.mkdir(exist_ok=True, parents=True)
    out.write_text("\n".join(t.rstrip() for t in html.splitlines()) + "\n")
    print(out, out.stat().st_size, len(codes), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    build(a.root, a.out or Path("presets/ink-lab/motions.html"))
