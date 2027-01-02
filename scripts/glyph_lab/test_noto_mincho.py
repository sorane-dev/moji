"""Small offline checks for the Mincho OFL manifests and the collection builder."""

from __future__ import annotations

import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTCollection, TTFont
from noto_bunsen import donors
from noto_bunsen.mincho import (
    build,
    coverage,
    details,
    donor_report,
    layout,
    qa,
    regional,
    review,
    screen,
    sources,
    stems,
    variants,
)
from noto_bunsen.repertoire import HINTS, fingerprint
from noto_bunsen.static import EM, ORIGIN


def stem():
    pen = TTGlyphPen(None)
    pen.moveTo((120, 10))
    pen.lineTo((120, 200))
    pen.lineTo((164, 200))
    pen.lineTo((164, 10))
    pen.closePath()
    return pen.glyph()


class Manifests(unittest.TestCase):
    def test_stem_edits(self):
        edits = dict(stems.ADJUSTMENTS)
        for key, parts in regional.recipes(sources.rows("parts-006.tsv")):
            if key not in edits:
                continue
            source, *actions = edits.pop(key)
            self.assertEqual("".join(r["donor"] for r in parts), source, key)
            self.assertTrue(actions)
            self.assertTrue(all(callable(a[0]) for a in actions))
        self.assertFalse(edits)
        with self.assertRaisesRegex(ValueError, "Unexpected stem donors"):
            stems.connect([{"donor": "元"}], [], ("別",))

    def test_join_at_terminal(self):
        a = [
            stems.start(5, 40),
            stems.line(33, 40),
            stems.line(33, 47),
            stems.line(5, 47),
            stems.END,
        ]
        b = [
            stems.start(12, 10),
            stems.line(17, 10),
            stems.line(17, 35),
            stems.line(12, 35),
            stems.END,
        ]
        parts = [a, b]
        stems.attach(parts, 0, 1, 1, 2, 3)
        self.assertEqual(parts[1], [])
        self.assertEqual(
            [stems.point(parts[0], i) for i in range(6)],
            [(5, 40), (12, 40), (12, 10), (17, 10), (17, 40), (33, 40)],
        )
        with self.assertRaisesRegex(ValueError, "Stem outside bar"):
            stems.attach([a, b], 0, 1, 1, 3, 2)
        with self.assertRaisesRegex(ValueError, "Broken path"):
            stems.split([b[:-1]])

    def test_three_horizontal_strokes(self):
        row = {
            "slot": "1",
            "version": "2.003",
            "region": "TC",
            "cid": "cid41028",
            "rings": "1,7",
            "axis": "-",
        }
        self.assertFalse(details.frame_adjustment(dict(row, keys="286B5")))
        for key in ("286DA", "22A1A"):
            self.assertEqual(
                details.frame_adjustment(dict(row, keys=key)), "左上の横画を追加"
            )
            self.assertFalse(details.frame_adjustment(dict(row, keys=key, slot="2")))
            with self.assertRaises(ValueError):
                details.frame_adjustment(dict(row, keys=key, rings="7"))

    def test_four_uprights_only_on_the_selected_earlier_form(self):
        row = {
            "keys": "21056",
            "slot": "1",
            "version": "1.001",
            "donor": "曗",
            "region": "JP",
            "cid": "cid21052",
            "rings": "4,5",
            "axis": "-",
        }
        self.assertEqual(details.post_adjustment(row), "上部を四本の縦画に変更")
        self.assertFalse(details.post_adjustment(dict(row, slot="2")))
        self.assertFalse(details.post_adjustment(dict(row, keys="21057")))
        for changed in ({"version": "2.003"}, {"rings": "0,4,5"}, {"region": "SC"}):
            with self.assertRaises(ValueError):
                details.post_adjustment(dict(row, **changed))
        for invalid in ([], [[]] * 6):
            with self.assertRaises(ValueError):
                details.upper_posts(invalid)

    def test_adjusted_stem_connections_require_all_donors(self):
        self.assertEqual(details.connect_stems([{"keys": "263A7"}], ()), ("", ()))
        for key in ("23026", "240B8", "27B6B"):
            with self.assertRaisesRegex(ValueError, "Missing donors"):
                details.connect_stems([{"keys": key}], ())

    def test_repertoire_without_external_fonts(self):
        keys = {}
        methods = {}

        def add(group, kind):
            slot = len(methods)
            methods[slot] = kind
            for k in group:
                self.assertNotIn(k, keys)
                keys[k] = slot

        for c in (sources.HERE / "body.txt").read_text(encoding="utf8").split():
            for char in c:
                add([(ord(char),)], "body")
        for file in ("routes.tsv", "symbols.tsv"):
            for r in sources.rows(file):
                add(sources.group(r["keys"]), r["route"])
                if "dx" in r:
                    self.assertLessEqual(int(r["dx"]) ** 2 + int(r["dy"]) ** 2, 103**2)
        for row in sources.rows("regional.tsv"):
            dest = sources.group(row["keys"])
            add(dest, row["region"])
            self.assertIn(row["version"], (regional.CURRENT, regional.EARLIER))
            if row["version"] == regional.EARLIER:
                self.assertIn(row["region"], regional.REGIONS[:4])
            self.assertLessEqual(int(row["dx"]) ** 2 + int(row["dy"]) ** 2, 103**2)
            if row["region"] in {"name", "detail"}:
                self.assertIn(sources.parse(row["source"]), dest)
            else:
                self.assertRegex(row["cid"], r"^cid[0-9]{5}$")
                self.assertRegex(row["region"], r"^(JP|SC|TC|HK|KR|E01[0-9A-F]{2})$")
        recipes = regional.recipes(sources.rows("parts-006.tsv"))
        for key, pieces in recipes:
            dest = sources.group(key)
            add(dest, "parts")
            for row in pieces:
                self.assertIn(row["version"], (regional.CURRENT, regional.EARLIER))
                self.assertLessEqual(int(row["dx"]) ** 2 + int(row["dy"]) ** 2, 103**2)
                self.assertRegex(
                    row["region"], r"^(JP|SC|TC|HK|KR|E01[0-9A-F]{2}|FE0[0-9A-F])$"
                )
                self.assertRegex(row["cid"], r"^cid[0-9]{5}$")
                if ord(row["donor"]) in {k[0] for k in dest}:
                    if not any(len(k) == 2 for k in dest):
                        self.assertEqual(len({p["donor"] for p in pieces}), 2)
                        self.assertEqual(
                            [row[k] for k in ("axis", "x", "y", "dx", "dy")],
                            ["-", "0", "0", "0", "0"],
                        )
                    self.assertNotEqual(row["rings"], "*")
                sel = row["rings"]
                if sel == "*":
                    self.assertNotEqual(row["axis"], "-")
                else:
                    idx = tuple(map(int, sel.split(",")))
                    self.assertEqual(idx, tuple(sorted(set(idx))))
                    self.assertGreaterEqual(idx[0], 0)
                if row["axis"] != "-":
                    regional.transform(row["axis"], row["knots"])
                    self.assertEqual((row["x"], row["y"]), ("0", "0"))
                else:
                    self.assertEqual(row["knots"], "-")
        for c in sources.ADDITIONS:
            add([(ord(c),)], "custom")
        for assignments in (
            sources.inherited_pairs(),
            sources.read_recipes(sources.HERE / "parts.tsv"),
        ):
            for cp, parts in assignments.items():
                add([(cp,)], "parts")
                self.assertEqual(len(parts), 2)
                for _, indices, _, _ in parts:
                    self.assertTrue(indices)
                    self.assertEqual(indices, tuple(sorted(set(indices))))
        for row in sources.rows("fitted.tsv"):
            add([(ord(row["cp"]),)], "parts")
            self.assertEqual(len({row[k] for k in ("cp", "donor", "whole")}), 3)
            transform = regional.transform(row["axis"], row["knots"])
            x, y = transform(530, 270)
            self.assertTrue(x == 530 if row["axis"] == "y" else y == 270)
        pairs = sources.read_tables()
        for cp in [*pairs.values(), *sources.supplements.HENTAIGANA, *HINTS]:
            add([(cp,)], "other")
        self.assertEqual(len(pairs), 202)
        for a, b in pairs:
            self.assertIn((a,), keys)
            self.assertIn((b,), keys)
        self.assertEqual(Counter(map(len, keys)), {1: 64992, 2: 11482})
        self.assertEqual(len(methods), 60993)
        self.assertEqual(Counter(methods.values())["parts"], 26351)
        # Both forms of 㔴 share 匠 and the connected verticals but must
        # retain the contrast between the two mid-bars after conversion.
        self.assertEqual(keys[0x3534,], keys[0x3534, 0xE0100])
        self.assertNotEqual(keys[0x3534, 0xE0100], keys[0x3534, 0xE0101])
        for selector in (0xE0100, 0xE0101):
            self.assertEqual(methods[keys[0x3534, selector]], "detail")
        self.assertEqual(
            fingerprint(keys),
            build.BASE_HASH,
        )
        self.assertEqual(qa.check_bmp(keys), 25899)
        tokens = (sources.HERE / "order.txt").read_text(encoding="ascii").split()
        vert = {
            keys[sources.parse(t[2:])]: ("vert", t)
            for t in tokens
            if t.startswith("v:")
        }
        order = build.ordered_slots(keys, vert, tokens)
        self.assertEqual(len(vert), 192)
        self.assertEqual(len(order), 61186)
        self.assertEqual(set(order[1:]), set(methods) | set(vert.values()))
        self.assertEqual(order[1], keys[32,])
        self.assertEqual(order[61185], keys[0xF87F,])
        self.assertEqual(
            sum(len(k) == 1 and 0x3400 <= k[0] <= 0x4DBF for k in keys), 5856
        )
        self.assertEqual(
            sum(len(k) == 1 and 0x4E00 <= k[0] <= 0x9FFF for k in keys), 18254
        )
        without_variant = dict(keys)
        del without_variant[0x5207, 0xE0101]
        self.assertEqual(qa.check_bmp(without_variant), 25899)
        del without_variant[0x5207,]
        with self.assertRaisesRegex(ValueError, "BMP"):
            qa.check_bmp(without_variant)
        self.assertTrue(all((k[0],) in keys for k in keys))
        self.assertEqual(keys[0x5207,], keys[0x5207, 0xE0101])
        self.assertEqual(len({keys[0x5207, 0xE0100 + i] for i in range(1, 5)}), 4)
        self.assertEqual(methods[keys[0x4647,]], "parts")
        self.assertEqual(methods[keys[0x5177, 0xE0103]], "parts")
        self.assertEqual(methods[keys[0x5224, 0xE0103]], "parts")
        self.assertEqual(
            Counter(methods[keys[cp,]] for cp in qa.jis()),
            {
                "body": 6713,
                "linked": 2300,
                "jis": 988,
                "detail": 41,
                "E0102": 1,
                "SC": 5,
                "water": 1,
                "registered": 1,
            },
        )
        self.assertEqual(keys[0x9F03,], keys[0x9F03, 0xE0102])
        self.assertEqual(methods[keys[0x9F03,]], "SC")
        self.assertEqual(methods[keys[0x9F03, 0xE0101]], "JP")
        self.assertEqual(keys[0x97F1,], keys[0x97F1, 0xE0101])
        self.assertNotEqual(keys[0x97F1,], keys[0x97F1, 0xE0102])
        for ch in "攜觿龜繩鼂鼈韆熠韱籤":
            self.assertEqual(methods[keys[ord(ch),]], "detail")
        self.assertEqual(keys[0x65B5,], keys[0x65B5, 0xE0102])
        self.assertEqual(methods[keys[0x65B5,]], "detail")
        self.assertEqual(methods[keys[0x65B5, 0xE0101]], "JP")
        self.assertEqual(keys[0x51DE,], keys[0x51DE, 0xE0105])
        self.assertEqual(methods[keys[0x51DE, 0xE0107]], "JP")
        for cp in (0x4E42, 0x5204, 0x590A, 0x5EF4):
            self.assertEqual(keys[cp,], keys[cp, 0xE0102])
            self.assertEqual(methods[keys[cp, 0xE0101]], "JP")
            self.assertEqual(methods[keys[cp,]], "SC")
        self.assertEqual(methods[keys[0x4E42, 0xE0103]], "detail")
        for ch, vs in zip("攝牽註赳", (4, 2, 3, 4), strict=True):
            cp = ord(ch)
            self.assertEqual(methods[keys[(cp, 0xE0100 + vs)]], "name")
            self.assertNotEqual(keys[(cp, 0xE0100 + vs)], keys[(cp,)])
        self.assertEqual(len({keys[0x353A, 0xE0100 + x] for x in range(3)}), 3)
        for x in range(3):
            self.assertEqual(methods[keys[0x353A, 0xE0100 + x]], "detail")
        for key in [
            (0x385B, 0xE0100),
            (0x5373, 0xE0102),
            (0x52E4, 0xE0104),
            (0x52E4, 0xE0105),
        ]:
            self.assertEqual(methods[keys[key]], "detail")
        self.assertNotEqual(keys[0x52E4, 0xE0104], keys[0x52E4, 0xE0105])
        self.assertEqual(keys[0x6730,], keys[0x67A9, 0xE0104])
        self.assertNotEqual(keys[0x20509, 0xE0102], keys[0x20509, 0xE0103])
        old = {}
        for r in sources.rows("jp90.tsv"):
            cp, target = int(r["cp"], 16), sources.parse(r["target"])
            self.assertNotEqual(keys[cp,], keys[target])
            old[cp] = target
        self.assertEqual(len(old), 160)

    def test_registration_is_counted_separately_from_aliases(self):
        primary = [(0x5207,), (0x5207, 0xE0101), (0x20000,), (0x20000, 0xFE00)]
        self.assertEqual(
            coverage.by_input(iter(primary)),
            {
                "bmp_scalar": 1,
                "bmp_variation": 1,
                "supplementary_scalar": 1,
                "supplementary_variation": 1,
            },
        )
        self.assertEqual(
            coverage.by_input([*primary, (0x101003,)])["supplementary_scalar"], 2
        )

    def test_four_part_donors_on_three_regional_faces(self):
        recipe = next(
            pieces
            for key, pieces in regional.recipes(sources.rows("parts-006.tsv"))
            if key == "24269"
        )
        self.assertEqual(
            [(row["donor"], row["region"], row["cid"], row["rings"]) for row in recipe],
            [
                ("㜽", "JP", "cid03361", "0,1,2"),
                ("梦", "TC", "cid21291", "2"),
                ("劋", "TC", "cid11355", "1,2"),
                ("烹", "SC", "cid24978", "1,2,3,4"),
            ],
        )
        method = "parts-quad-006"
        source = " + ".join(
            f"{r['donor']} {r['region']} {r['cid']} [{r['rings']}]" for r in recipe
        )
        self.assertTrue(sources.reassembled(method, source))
        self.assertEqual(
            coverage.regions({"method": method, "source": source}), {"JP", "TC", "SC"}
        )

    def test_regional_cmap_must_agree_with_ledger(self):
        maps = {"JP": {ord("伶"): "cid09945"}, "SC": {ord("伶"): "cid09946"}}
        self.assertEqual(regional.resolve(maps, "伶", "SC", "cid09946"), "cid09946")
        for region in ("JP", "HK"):
            with self.assertRaisesRegex(ValueError, "Wrong"):
                regional.resolve(maps, "伶", region, "cid09946")
        self.assertEqual(regional.REGIONS, ("JP", "KR", "SC", "TC", "HK"))

    def test_recipe_order_and_shared_placement(self):
        def row(n, key="7530", dx="0"):
            return {"keys": key, "slot": str(n), "dx": dx, "dy": "0"}

        valid = [row(n) for n in range(1, 7)]
        self.assertEqual(list(regional.recipes(valid)), [("7530", valid)])
        for broken in (
            [row(1)],
            [row(2), row(1)],
            [row(1), row(2, dx="3")],
            [row(1), row(2), row(2)],
            valid + [row(7)],
            valid + [row(1, "5207"), row(2, "5207")] + valid,
        ):
            with self.assertRaises(ValueError):
                list(regional.recipes(broken))

    def test_donor_contours_allow_one_common_translation_and_cyclic_order(self):
        def rectangle(x, y, rotate=0):
            points = [(x, y), (x, y + 40), (x + 10, y + 40), (x + 10, y)]
            points = points[rotate:] + points[:rotate]
            return [
                ("moveTo", (points[0],)),
                *(("lineTo", (pt,)) for pt in points[1:]),
                ("closePath", ()),
            ]

        a, b = rectangle(10, 8), rectangle(91, 20)
        same = rectangle(10, 8, 2)
        same.insert(-1, ("lineTo", (same[0][1][0],)))
        check = donor_report.comparison
        self.assertEqual(check([b, same], [a, b], True), "identical")
        self.assertEqual(check([same], [a, b], False), "identical")
        self.assertEqual(check([same], [a, b], True), "different")
        self.assertEqual(check([same, a], [a, b], True), "different")
        moved = [rectangle(22, 4, 1), rectangle(103, 16, 3)]
        self.assertEqual(check(moved, [a, b], True), "translated")
        self.assertEqual(check([moved[0], b], [a, b], False), "different")

    def test_donor_comparison_preserves_bezier_handles(self):
        a = [
            ("moveTo", ((0, 0),)),
            ("curveTo", ((0, 12), (10, 12), (10, 0))),
            ("closePath", ()),
        ]
        b = [a[0], ("curveTo", ((0, 13), (10, 12), (10, 0))), a[2]]
        self.assertEqual(donor_report.comparison([a], [b], True), "different")

    def test_administrative_id_uses_ivs_before_default(self):
        plain = {"C": "MJ059399", "E": "U+535A"}
        svs = dict(plain, F="U+535A_FE00;U+535A_FE01")
        a = (0x535A, 0xE010A)
        b = (0x2B9E4, 0xE0100)
        self.assertEqual(coverage.primary(plain, {}), (0x535A,))
        self.assertEqual(coverage.primary(svs, {}), (0x535A, 0xFE00))
        self.assertEqual(coverage.primary(svs, {"MJ059399": a}), a)
        aliases = {"MJ059399": [a, b]}
        for mapping in ({}, {a: 42, b: 42}):
            coverage.check_aliases(mapping, aliases)
        for mapping in ({a: 42}, {b: 42}, {a: 42, b: 43}):
            with self.assertRaisesRegex(ValueError, "MJ059399"):
                coverage.check_aliases(mapping, aliases)

    def test_component_coverage_distinguishes_ivs_and_regions(self):
        self.assertFalse(sources.reassembled("water", "cid23795"))
        self.assertFalse(sources.reassembled("water", "cid23796"))
        self.assertTrue(sources.reassembled("water", "湮 + 垔"))
        self.assertTrue(sources.reassembled("parts-triple-006", ""))
        self.assertEqual(coverage.regions({"method": "region-SC"}), {"SC"})
        self.assertEqual(coverage.regions({"method": "parts-005"}), set())
        row = {
            "method": "parts-triple-006",
            "source": "連 KR cid58799 [0,1,7] + 連 KR cid58799 [2,3,4,5,6] / fit y + 禁 JP cid28819 [4,5] / fit xy",
        }
        self.assertEqual(coverage.regions(row), {"JP", "KR"})
        row["source"] = (
            "榣 TC cid21739 [3] + 謠 SC cid38141 [4] + 一 E0101 cid12345 [1]"
        )
        self.assertEqual(coverage.regions(row), {"JP", "SC", "TC"})

    def test_old_version_and_current_local_form_on_review_plates(self):
        maps = {"JP": {0x67E7: "cid20990"}, "SC": {0x67E7: "cid20991"}}
        row = {"version": "1.001", "region": "SC", "source": "67E7", "cid": "cid21481"}
        overrides = {}
        original = "柧 SC cid21481 [1.001]"
        group = review.comparison(row, maps, overrides)
        self.assertEqual([s for s, _, _ in group], ["柧", "柧 SC cid20991", original])
        self.assertEqual(overrides[original], ("1.001", "cid21481"))
        self.assertEqual(overrides["柧 SC cid20991"], ("2.003", "cid20991"))
        maps["JP"][0x67E7] = "cid20991"
        self.assertEqual(len(review.comparison(row, maps, overrides)), 2)
        jp = review.japanese_donors(
            {"柧": [[original, None, "x"], ["柧 SC cid20991", None, "y"]]},
            overrides,
            {"2.003": maps["JP"], "1.001": {0x67E7: "cid21480"}},
        )
        self.assertEqual(jp, {original: "柧 JP cid21480 [1.001]"})
        self.assertEqual(overrides[jp[original]], ("1.001", "cid21480"))

    def test_inventory_rejects_duplicate_and_missing_ids(self):
        header = "id\tsequence\tgid\tmethod\n"
        one = "MJ006294\tU+4E00\t5\tbody\n"
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "index.tsv"
            for tail, error in [
                (one, "Invalid administrative ID"),
                ("MJ006295\tU+4E00\t5\tbody\n", "Duplicate administrative input"),
                ("MJ006295\tU+4E01\t\tbody\n", "Unexpected glyph ID"),
                ("MJ006295\tU+4E01\t6\tkage\n", "Unknown MJ source"),
            ]:
                path.write_text(header + one + tail, encoding="utf8")
                with self.assertRaisesRegex(ValueError, error):
                    review.read_inventory(path)

    def test_inventory_rejects_malformed_or_repeated_aliases(self):
        header = "id\tsequence\tgid\tmethod\tother_inputs\n"
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "index.tsv"
            for alias, error in [
                ("U+4E00", "Duplicate administrative input"),
                ("U+100100 | U+100100", "Duplicate administrative input"),
                ("U+110000", "Invalid administrative sequence"),
                ("U+D800", "Invalid administrative sequence"),
                ("U+E0100", "Invalid administrative sequence"),
                ("U+4E00 U+4E01", "Invalid administrative sequence"),
                ("U+4E00 U+E0101 U+E0102", "Invalid administrative sequence"),
                ("U+4e01", "Invalid administrative sequence"),
                ("U+4E00 U+FE00 | U+100100", "Missing administrative IDs"),
            ]:
                with self.subTest(alias=alias):
                    path.write_text(
                        header + f"MJ006294\tU+4E00\t5\tbody\t{alias}\n",
                        encoding="utf8",
                    )
                    with self.assertRaisesRegex(ValueError, error):
                        review.read_inventory(path)

    def test_nonadjacent_components_must_not_touch_ink(self):
        def segment(x):
            points = [(x, 0), (x, 100), (x + 100, 100), (x + 100, 0)]
            return [
                ("moveTo", (points[0],)),
                *(("lineTo", (point,)) for point in points[1:]),
                ("closePath", ()),
            ]

        self.assertEqual(
            donors.join([segment(10), segment(200), segment(400)]).numberOfContours, 3
        )
        row = [segment(x) for x in (10, 200, 400, 600)]
        self.assertEqual(donors.join(row).numberOfContours, 4)
        with self.assertRaisesRegex(ValueError, "collision"):
            donors.join([segment(10), segment(200), segment(70)])
        with self.assertRaisesRegex(ValueError, "collision"):
            donors.join([*row[:3], segment(70)])
        row.extend([segment(720), segment(880)])
        self.assertEqual(donors.join(row[:5]).numberOfContours, 5)
        self.assertEqual(donors.join(row).numberOfContours, 6)
        with self.assertRaisesRegex(ValueError, "collision"):
            donors.join([*row[:5], segment(70)])
        with self.assertRaisesRegex(ValueError, "two to six"):
            donors.join([*row, segment(1050)])
        with self.assertRaisesRegex(ValueError, "Empty"):
            donors.join([segment(10), [], segment(400)])

    def test_families_are_distinct_and_avoid_reserved_names(self):
        names = [build.names(i) for i in (0, 1)]
        for k in (1, 4):
            for lang in ("ja", "en"):
                self.assertEqual(len({n[k][lang] for n in names}), 2)
        self.assertEqual(len({n[6] for n in names}), 2)
        for n in names:
            self.assertIn("Open Font License", n[13])
            for rf in ("GJMincho", "GJ明朝", "追加文字行政事務標準明朝", "Noto"):
                self.assertNotIn(rf, str([n[k] for k in (1, 3, 4, 6)]))

    def test_marks_and_kana(self):
        marks = {
            r["cp"]: r["route"]
            for r in sources.rows("symbols.tsv")
            if r["width"] == "zero"
        }
        self.assertEqual(Counter(marks.values()), {"latin": 26, "cjk": 2})
        self.assertEqual(marks["0361"], "latin")
        self.assertEqual(marks["309A"], "cjk")
        self.assertEqual(len(sources.VOICED), 10)
        self.assertFalse(set(sources.VOICED) & sources.read_tables().keys())
        vertical = {
            int(r["cp"], 16): r["vertical"] for r in sources.rows("symbols.tsv")
        }
        for ch in "あイッ。「！？〆":
            self.assertTrue(vertical[ord(ch)].startswith("cid"), ch)

    def test_directional_fit_uses_top_of_em(self):
        fit = "0,120 500,420 1000,675"
        self.assertEqual(variants.spacing("x", fit)(500, 150), (420, 150))
        self.assertEqual(variants.spacing("y", fit)(25, 380), (25, 460))
        self.assertEqual(variants.spacing("y", fit)(185, 880), (185, 760))
        for invalid in ("0,200 1000,200", "0,0 50,80 30,90 1000,100", "100,10 1000,90"):
            with self.assertRaisesRegex(ValueError, "Non-monotone"):
                variants.spacing("x", invalid)

    def test_pair_fits_and_enclosures(self):
        up = "0,30 500,310 1000,590"
        down = "0,600 500,790 1000,980"
        xy = regional.transform("xy", up + "/" + down)
        self.assertEqual(xy(500, 380), (310, 90))
        parts = [{"keys": "20103", "slot": i, "dx": 0, "dy": 0} for i in (1, 2, 3)]
        self.assertEqual(list(regional.recipes(parts)), [("20103", parts)])
        for bad in (
            parts[:1],
            parts[::-1],
            parts[::2],
            parts[:2] + [dict(parts[2], dx=7)],
        ):
            with self.assertRaisesRegex(ValueError, "Invalid components"):
                list(regional.recipes(bad))

    def test_web_collection_roundtrip_and_cache(self):
        def face(cp):
            fb = FontBuilder(1000, isTTF=True)
            fb.setupGlyphOrder([".notdef", "stem"])
            fb.setupCharacterMap({cp: "stem"})
            fb.setupGlyf({".notdef": TTGlyphPen(None).glyph(), "stem": stem()})
            fb.setupHorizontalMetrics({".notdef": (500, 0), "stem": (1000, 120)})
            fb.setupHorizontalHeader(ascent=880, descent=-120)
            fb.setupMaxp()
            return fb.font

        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            src = cache / "two.otc"
            ttc = TTCollection()
            ttc.fonts = [face(0x4E00), face(0x20000)]
            ttc.save(src)
            paths = []
            for i, cp in enumerate((0x4E00, 0x20000)):
                path = review.font_data(src, i, cache)
                paths.append(path)
                with TTFont(path) as f:
                    self.assertEqual(f.flavor, "woff")
                    self.assertEqual(f.getGlyphID(f.getBestCmap()[cp]), 1)
            paths[1].write_bytes(paths[0].read_bytes())
            with self.assertRaisesRegex(ValueError, "WOFF changed cmap"):
                review.font_data(src, 1, cache)

    def test_grid_and_validation_do_not_overlap(self):
        self.assertTrue(set(screen.PHASES) <= set(screen.GRID))
        self.assertEqual(len(set(screen.GRID)), 64)
        self.assertEqual(len(set(screen.OTHER)), 8)
        self.assertEqual(len(set(screen.HOLDOUT)), 16)
        self.assertEqual(
            len({phase for _, phases in screen.SETS for phase in phases}), 88
        )
        self.assertEqual(screen.CUTS, (0, 96, 128, 160))


class Assembly(unittest.TestCase):
    def test_order_rejects_wrong_representatives(self):
        aliases = {(0x20,): "space", (0xA0,): "space"}
        with self.assertRaisesRegex(ValueError, "Duplicate entry"):
            build.ordered_slots(aliases, {}, ["20", "A0"])
        with self.assertRaisesRegex(ValueError, "Missing vertical"):
            build.ordered_slots(aliases, {}, ["v:20"])
        with self.assertRaisesRegex(ValueError, "Unassigned order"):
            build.ordered_slots(aliases, {}, ["3000"])

    def test_offset_preserves_both_origins_and_advance(self):
        p = sources.Plan()
        name = p.put([(65,)], stem(), "manual", "test")
        p.shifts[name] = (-5, 9)
        p.place()
        self.assertEqual(p.horizontal[name], (EM, 115))
        self.assertEqual(p.vertical[name], (EM, ORIGIN - 209))
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            p.reserve([(65,)])
        p.shifts[name] = (-120, 0)
        with self.assertRaisesRegex(ValueError, "Misplaced"):
            p.place()

    def test_unresolved_sources_are_rejected(self):
        for kind, tag in (
            ("kage", "MJ"),
            ("base", "MJ"),
            ("gj-original", "MJ"),
            ("parts", "GJ"),
        ):
            with self.assertRaisesRegex(ValueError, "Unknown"):
                sources.verify_sources([(kind, "x")], tag)
        with self.assertRaisesRegex(ValueError, "Unknown"):
            sources.verify_sources([("detail", "  ")], "MJ")
        sources.verify_sources([("region-JP", "cid12345"), ("vert", "cid54321")], "MJ")

    def test_contextual_spacing_distinguishes_open_and_close(self):
        horizontal = {"open": (-2048, 0, -2048, 0), "close": (0, 0, -2048, 0)}
        vertical = {"open": (0, 2048, 0, -2048), "close": (0, 0, 0, -2048)}
        for settings, direction in [(horizontal, False), (vertical, True)]:
            rules = layout.contextual(settings, direction)
            self.assertEqual(len(rules), 3)
            self.assertFalse(any("[open] [close]" in s for s in rules))
            self.assertTrue(any("[close] [open]" in s for s in rules))
        with self.assertRaisesRegex(ValueError, "half-em"):
            layout.contextual({"bad": (0, 0, -1, 0)}, False)


if __name__ == "__main__":
    unittest.main()
