"""Exercise the public CLI and user-drawn calibration without training data."""

from pathlib import Path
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
