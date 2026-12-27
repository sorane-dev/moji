"""Check the assembly policy with synthetic masks and simple quadratics."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
import numpy as np
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib.tables._g_l_y_f import Glyph

if __package__:
    from .gothic_fit import Result, compile_face
    from .gothic_geometry import Outline
    from .gothic_letters import Drawing
    from .gothic_quality import render
    from .gothic_regular import attach, validate
    from .gothic_sources import accent
    from .rebuild_gothic import load_fits, save_fits
else:
    from gothic_fit import Result, compile_face
    from gothic_geometry import Outline
    from gothic_letters import Drawing
    from gothic_quality import render
    from gothic_regular import attach, validate
    from gothic_sources import accent
    from rebuild_gothic import load_fits, save_fits


def bar():
    pen = TTGlyphPen(None)
    pen.moveTo((164, 300))
    pen.lineTo((164, 1300))
    pen.lineTo((474, 1300))
    pen.lineTo((474, 300))
    pen.closePath()
    g = pen.glyph()
    g.recalcBounds(None)
    return g


def dots():
    image = np.zeros((256, 256), np.uint8)
    image[65:230, 20:60] = 254
    for x, y in [(206, 7), (184, 25), (139, 142)]:
        cv2.line(image, (x + 6, y + 6), (x + 33, y + 33), 255, 12)
    return image


class RegularTests(unittest.TestCase):
    def test_dakuten_is_the_pair_not_a_similar_stroke(self):
        x = dots()
        body, cp, box = accent("kana_3099", x)
        self.assertEqual(cp, 0x309B)
        self.assertEqual(box, (184, 7, 62, 58))
        self.assertFalse(body[:65].any())
        np.testing.assert_array_equal(body[100:], x[100:])
        x[0:65, :] = 0
        with self.assertRaises(ValueError):
            accent("kana_3099", x)

    def test_handakuten_is_separate_after_compilation(self):
        pen = TTGlyphPen(None)
        for vertices in [
            [(0, 0), (0, 400), (400, 400), (400, 0)],
            [(65, 65), (335, 65), (335, 335), (65, 335)],
        ]:
            pen.moveTo(vertices[0])
            for point in vertices[1:]:
                pen.lineTo(point)
            pen.closePath()
        mark = pen.glyph()
        mark.recalcBounds(None)
        g = bar()
        plain = render(compile_face([g]), 1)
        source = plain.copy()
        source[10:60, 184:234] = 255
        source[18:52, 192:226] = 0
        r = Result(g, plain)
        self.assertTrue(attach(r, source, mark, (184, 10, 50, 50)))
        self.assertEqual(r.glyph.numberOfContours, 3)
        self.assertFalse(validate(source, render(compile_face([r.glyph]), 1)))

    def test_two_counters_cannot_share_one_aperture(self):
        m = np.zeros((256, 256), np.uint8)
        m[18:200, 25:190] = 255
        m[40:100, 50:160] = m[110:180, 50:160] = 0
        after = m.copy()
        after[95:115, 90:120] = 0
        self.assertEqual(validate(m, after), "merged")

    def test_joined_bars_leave_no_crossing(self):
        d = Drawing(None)
        d.bar(200, 100, 350, 1600)
        d.bar(50, 780, 770, 930)
        g = d.finish()
        self.assertEqual(g.numberOfContours, 1)
        self.assertEqual(Outline(g).hits(), 0)

    def test_rejected_glyph_and_cache_provenance_survive_a_round_trip(self):
        g = bar()
        m = render(compile_face([g]), 1)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "fit.npz"
            save_fits(path, "key", [25, 17], [Result(g, m), Result()])
            (_, blob, target, _), (_, bad, _, record) = load_fits(path, "key", [25, 17])
            self.assertEqual(bad, b"")
            self.assertFalse(record["passed"])
            saved = Glyph(blob)
            saved.expand(None)
            np.testing.assert_array_equal(render(compile_face([saved]), 1), target)
            for version, order in [("another", [25, 17]), ("key", [17, 25])]:
                with self.assertRaises(ValueError):
                    load_fits(path, version, order)


if __name__ == "__main__":
    unittest.main()
