"""With the small CPU installation, reconstruct the 4 sealed cross-design fonts."""

from argparse import ArgumentParser
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image
from fontTools.ttLib import TTFont
from fontTools.pens.recordingPen import RecordingPen

from family import run, parser
from family_job import STYLES
from family_port import KIT
from sources import ROOT, hash_of, CHARS, fonts
from print_data import Face, REF


def exact(before, after, text):
    with TTFont(before) as a, TTFont(after, checkChecksums=2) as b:
        u, v = a.getGlyphSet(), b.getGlyphSet()
        ca, cb = a.getBestCmap(), b.getBestCmap()
        assert set(map(ord, text)) <= ca.keys() and set(map(ord, text)) <= cb.keys()
        for c in text:
            p, q = RecordingPen(), RecordingPen()
            u[ca[ord(c)]].draw(p)
            v[cb[ord(c)]].draw(q)
            assert p.value == q.value, (c, before, after)
            for tag in ["hmtx", "vmtx"]:
                assert a[tag][ca[ord(c)]] == b[tag][cb[ord(c)]]
    for size in (21, 48, 128, 216):
        x, y = Face(before, n=size), Face(after, n=size)
        assert all(np.array_equal(x.draw(c), y.draw(c)) for c in text), (before, after, size)


def verify(root, out, kit, reuse):
    out.mkdir(exist_ok=True, parents=True)
    p = parser()

    def test(dest, *args):
        return run(p.parse_args(["--kit", str(kit), "--out", str(dest), *map(str, args)]))

    assert "torch" not in sys.modules
    result = {}
    record = json.loads((root / "family-named/generated.json").read_text())
    for style in STYLES:
        for key in ("regular", "bold"):
            name = "BIZUD" + style.title() + "-" + key.title()
            req = record["fonts"][name]["cff"]["tangent"]
            before = root / "family-named" / name / req["file"]
            assert hash_of(before) == req["sha"]
            folder = out / ("new-" + style + "-" + key)
            if not (reuse and folder.is_dir()):
                test(folder, "--style", style, "--profile", key, "--query", "--save-sheet")
            doc = json.loads((folder / "report.json").read_text())
            after = folder / "design.otf"
            assert doc["file"] == hash_of(after) and doc["text"] == CHARS["test"]
            assert (
                doc["method"] == "tangent" and doc["models"]["model.safetensors"] == record["model"]
            )
            exact(before, after, doc["text"])
            result[name] = dict(source=req["sha"], cpu=doc["file"], letters=len(doc["text"]))
            print(name, result[name], flush=True)
    with TemporaryDirectory(dir=out) as scratch:
        tmp = Path(scratch)
        text = "杜桜手石申我"
        sheet = out / "new-mincho-bold/sheet.png"
        test(tmp / "image", "--goal", sheet, "--text", text)
        exact(out / "new-mincho-bold/design.otf", tmp / "image/design.otf", text)
        dest = tmp / "empty.png"
        mask = np.asarray(Image.open(sheet)).copy().reshape(4, 128, 4, 128)
        mask[1:] = 255
        Image.fromarray(mask.reshape(512, 512)).save(dest)
        job = test(tmp / "part", "--goal", dest, "--text", "杜")
        assert job["reference"] == REF[:4]
        test(tmp / "subset", "--profile", "bold", "--refs", REF[:4], "--text", "杜")
        exact(tmp / "part/design.otf", tmp / "subset/design.otf", "杜")
        cfg = test(tmp / "kuchi", "--style", "mincho", "--width", 77, 62, "--text", text)
        assert cfg["reference"] == "" and len(cfg["hints"]) == 2
        # Real quadratic outlines, explicit source guide, target with
        # different masters. Ensure the custom file keeps its metadata.
        src = fonts(root)["BIZUDMincho-Regular"]
        goal = fonts(root)["BIZUDMincho-Bold"]
        job = test(tmp / "own", "--source", src, "--guide", src, "--goal", goal, "--text", text)
        assert job["reference"] == REF and job["source"]["source"]["sha256"] == hash_of(src)
        with TTFont(tmp / "own/design.otf") as f:
            assert "BIZ" in f["name"].getDebugName(0)
        for j, args in enumerate(
            [["--text", " "], ["--refs", "猫"], ["--width", 0, 208], ["--text", "正", "--query"]]
        ):
            rejected = tmp / f"reject-{j}"
            try:
                test(rejected, *args)
            except ValueError:
                pass
            else:
                raise AssertionError("invalid input accepted")
            assert not rejected.exists()
        try:
            test(tmp / "own")
        except ValueError:
            pass
        else:
            raise AssertionError("existing folder overwritten")
    assert "torch" not in sys.modules
    summary = dict(kit=hash_of(kit / "config.json"), sizes=[21, 48, 128, 216], runs=result)
    (out / "cli.json").write_text(json.dumps(summary, indent=1) + "\n")


if __name__ == "__main__":
    q = ArgumentParser(description=__doc__)
    q.add_argument("--root", type=Path, default=ROOT)
    q.add_argument("--out", type=Path)
    q.add_argument("--kit", type=Path, default=KIT)
    q.add_argument("--reuse", action="store_true")
    a = q.parse_args()
    verify(a.root, a.out or a.root / "design", a.kit, a.reuse)
