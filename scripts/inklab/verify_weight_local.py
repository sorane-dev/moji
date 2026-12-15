"""Exercise the public CLI and user-drawn calibration without training data."""

from pathlib import Path
import json
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, main

from fontTools.ttLib import TTFont
import numpy as np
from PIL import Image

from cut_profiles import KIT
from print_data import Face
from verify_weight import inspect
from weight import generate, parser


def make(dest, *args):
    return generate(parser().parse_args(["--out", str(dest), *map(str, args)]))


class Local(TestCase):
    def setUp(self):
        t = TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.base = Path(t.name)

    def test_calibrate(self):
        out = self.base / "kit"
        make(out, "--profile", "ud-mincho", "--text", "雪雲あい")
        folder = self.base / "printed"
        folder.mkdir()
        donor = out / "result.otf"
        face = Face(donor)
        for c in "雪雲あい":
            raw = face.draw(c)
            ink = Image.fromarray(255 - raw)
            if c == "い":
                ink = Image.new("RGBA", ink.size, "black")
                ink.putalpha(Image.fromarray(raw))
            ink.save(folder / f"U+{ord(c):04X}.png")
        args = [
            "--source",
            KIT / "ud-mincho.otf",
            "--full",
            "--text",
            "杜さ",
            "--kanji",
            "雪雲",
            "--kana",
            "あい",
        ]
        direct = make(self.base / "direct", *args, "--goal", donor)
        image = make(self.base / "image", *args, "--goal", folder)
        self.assertEqual(direct["calibration"]["rules"], image["calibration"]["rules"])
        self.assertEqual(image["seen"], "")
        self.assertEqual(direct["letters"], image["letters"])
        self.assertEqual(inspect(self.base / "image")["letters"], 2)
        self.assertNotIn("torch", sys.modules)
        # A source built only from the two queries has no support glyphs.
        guides = make(
            self.base / "external",
            "--source",
            self.base / "image/base.otf",
            "--guide",
            KIT / "ud-mincho.otf",
            "--goal",
            folder,
            "--text",
            "杜さ",
            "--kanji",
            "雪雲",
            "--kana",
            "あい",
            "--full",
        )
        self.assertEqual(guides["letters"], image["letters"])

    def test_bridge(self):
        from section_edit import FORMAT

        pair = self.base / "trial"
        custom = self.base / "support"
        custom.mkdir()
        make(pair, "--text", "明雪あい", "--profile", "ud-gothic")
        heavy = Face(pair / "result.otf")
        for c in "明雪あい":
            Image.fromarray(255 - heavy.draw(c)).save(custom / f"U+{ord(c):04X}.png")
        inputs = [
            "--source",
            KIT / "ud-gothic.otf",
            "--text",
            "森月の",
            "--kanji",
            "明雪",
            "--kana",
            "あい",
            "--method",
            "bridge",
            "--full",
            "--editor",
        ]
        for label, goal in [("field", custom), ("font", pair / "result.otf")]:
            r = make(self.base / label, *inputs, "--goal", goal)
            self.assertTrue((self.base / label / "editor.html").is_file())
            self.assertEqual(r["seen"], "")
            self.assertEqual(r["axes"], ["wght"])
            self.assertEqual(
                r["letters"]["の"]["positions"]["bridge"], r["letters"]["の"]["positions"]["airref"]
            )
            self.assertEqual(r["bridge"]["fit"]["support"], "明雪")
            self.assertGreaterEqual(len(r["bridge"]["sections"]["森"]["bands"]), 2)
        req = self.base / "edits.json"
        stamp = r["bridge"]["sections"]["森"]["stamp"]

        def adjust(**entry):
            req.write_text(json.dumps(dict(format=FORMAT, edits={"森": entry})))
            return make(
                self.base / "replay", *inputs, "--goal", pair / "result.otf", "--edits", req
            )

        with self.assertRaises(ValueError):
            adjust(stamp="incorrect")
        with self.assertRaises(ValueError):
            adjust(stamp=stamp, bands={"-1": 1.0})
        with self.assertRaises(ValueError):
            adjust(stamp=stamp, contacts={"0": 5})
        with self.assertRaises(ValueError):
            adjust(stamp=stamp, bands={"1": 9.0})
        self.assertFalse((self.base / "replay").exists())
        changed = adjust(stamp=stamp, bands={"1": 2.0}, contacts={"0": 1})
        self.assertNotEqual(r["letters"]["森"], changed["letters"]["森"])
        self.assertEqual(r["letters"]["月"], changed["letters"]["月"])
        self.assertNotIn("torch", sys.modules)

    def test_guards(self):
        target = self.base / "small"
        make(target, "--profile", "fine-gothic", "--text", "雪雪")
        with TTFont(target / "variable.otf") as f:
            self.assertEqual(f["fvar"].axes[0].minValue, 300)
            self.assertEqual(set(f.getBestCmap()), {32, ord("雪")})
        with self.assertRaises(ValueError):
            make(target)
        dest = self.base / "missing"
        with self.assertRaises(ValueError):
            make(dest, "--text", "🐈")
        self.assertFalse(dest.exists())
        with self.assertRaises(ValueError):
            make(dest, "--weight", "0")
        self.assertFalse(dest.exists())
        r = make(dest, "--text", "杜", "--method", "adapt", "--weight", 550)
        self.assertEqual(r["axes"], ["wght"])
        with TTFont(dest / "variable.otf") as f:
            self.assertEqual(len(f["fvar"].axes), 1)
        src = Face(dest / "variable.otf", weight=550).draw("杜")
        ref = Face(dest / "result.otf").draw("杜")
        np.testing.assert_allclose(src, ref, atol=1, rtol=0)


if __name__ == "__main__":
    main()
