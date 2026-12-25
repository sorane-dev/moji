"""Small release tests with synthetic contours, no production font data."""

import os
import shutil
import struct
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
from arc_adjust import apply_motion, neighbors, serialize
from arc_alias import share
from arc_batch import COUNT, HEADER, compute
from arc_build import COUNTS, LIMIT, check_reference
from arc_counter_report import SIZES as SPATIAL_SIZES
from arc_counter_report import summarize
from arc_examples import candidates
from arc_preflight import failures, probe_font
from arc_recipe import compile_tools
from arc_review import MARGIN, VISIBLE, raster_row
from arc_screen_report import MODES, RECORD, SIZES, stats
from arc_search import BUDGET, inputs, publish_fonts
from arc_select import Candidate, Pool, optimize
from compact_choose import FRAME, WEIGHTS


def candidate(size, overlap, status=None, gids=None):
    n = len(size)
    return Candidate(
        Path("test"),
        np.arange(n) if gids is None else np.array(gids),
        np.array(status if status is not None else [0] * n),
        np.zeros(n),
        np.repeat(np.array(overlap)[:, None], 5, axis=1),
        np.array(size),
        np.arange(n + 1),
        4096,
    )


class Decoder(unittest.TestCase):
    def verify(self, mutation=None):
        from arc_decode import AXIS, SAMPLES, stats

        peak = 4731 * 4
        w = np.array(SAMPLES)
        raw = np.array([-AXIS, 0, peak, AXIS])
        design = np.concatenate([raw, w * AXIS])
        normalized = np.concatenate([raw, np.interp(w, [300, 400, 500, 700], raw).round()])
        knot = np.isin(normalized, [-AXIS, 0, AXIS])
        fixed = np.where(knot, 27, np.where(normalized == peak, 7, 0))
        x = np.column_stack(
            [
                np.arange(len(design)) < 4,
                design,
                normalized,
                normalized * 0 + 27,
                fixed,
                normalized * 0,
                np.where(knot, 0, 0.75),
                normalized * 0 + 3,
            ]
        )
        if mutation:
            row, column, value = mutation
            x[row, column] = value
        return stats(x, peak, 27, 7, 20)

    def test_all_public_and_direct_knots(self):
        report = self.verify()
        self.assertEqual(report["direct_knot_points"], 3 * 27 + 7)
        self.assertEqual(report["samples"], 411 * 27)
        self.assertEqual(report["max_point_error_funits"], 0.75 / 64)

    def test_altered_knots_extreme_error_or_axis(self):
        for mutation in ((2, 5, 1), (50, 6, 2.1), (6, 2, 12345), (3, 4, 24), (0, 3, 82), (4, 7, 20)):
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                self.verify(mutation)


class VariantContrasts(unittest.TestCase):
    def test_pairs_by_gid(self):
        from arc_variants import pairs_for

        rows = {
            (0x5400,): 10,
            (0x5400, 0xE0101): 10,
            (0x5400, 0xE0102): 20,
            (0x5401, 0xE0104): 20,
            (0x5401,): 10,
            (0x5401, 0xE0106): 4,
            (0x5402,): 6,
        }
        result = pairs_for(rows)
        self.assertEqual(list(result), [(4, 10), (4, 20), (10, 20)])
        self.assertEqual(result[10, 20], ((0x5400,), (0x5400, 0xE0102)))

    def test_binary_and_gray_are_distinct(self):
        from arc_variants import DTYPE, compare

        r = np.array([(400, 3, 128), (300, 2, 127), (0, 0, 0), (500, 2, 255)], dtype=DTYPE)
        x = np.array([(0, 0, 0), (0, 0, 0), (32, 0, 32), (49, 0, 31)], dtype=DTYPE)
        v = compare(r, x)
        self.assertEqual(
            [
                v[k]
                for k in [
                    "reference_strong",
                    "strong_equal",
                    "strong_binary_equal",
                    "became_equal",
                    "became_different",
                    "strong_below_32",
                ]
            ],
            [2, 1, 2, 2, 1, 2],
        )

    def test_all_weight_intervals_exclude_ineligible_and_binary_only_matches(self):
        from arc_variant_weights import summarize
        from arc_variants import DTYPE

        items = {(1, 2): ((65,), (65, 1)), (3, 4): ((66,), (66, 2)), (5, 6): ((67,), (67, 3))}
        rows = np.zeros((5, 3), DTYPE)
        rows[2, 0] = (10, 0, 10)
        rows[1:, 1] = (20, 1, 20)
        report = summarize(items, np.array([True, True, False]), rows, range(398, 403))
        self.assertEqual(report["affected_weights"], 4)
        self.assertEqual(report["max_pairs"], 2)
        self.assertEqual(report["binary_at_400"], 1)
        self.assertEqual(
            [pair["weights"] for pair in report["collisions"]], [[[398, 399], [401, 402]], [[398, 398]]]
        )

    def test_screen_grid_rejects_the_unhinted_edition(self):
        from types import SimpleNamespace

        from arc_variant_weights import check_screen

        axis = SimpleNamespace(axisTag="wght", minValue=300, defaultValue=400, maxValue=700)
        face = {"fvar": SimpleNamespace(axes=[axis]), "glyf": object()}
        with self.assertRaisesRegex(ValueError, "native TrueType hints"):
            check_screen(face)
        face.update(dict.fromkeys(("fpgm", "prep", "cvt ")))
        check_screen(face)
        axis.maxValue = 600
        with self.assertRaisesRegex(ValueError, "weight axis"):
            check_screen(face)

    def test_screen_regression_tracks_the_pair_and_weight(self):
        from copy import deepcopy

        from arc_variant_weights import check, locations
        from pan_plan import read

        baseline = read(Path(__file__).parent / "samples/screen-variants-v0.13.0.json")
        self.assertEqual(baseline["eligible"], 8262)
        self.assertEqual(len(set(locations(baseline))), 200)
        candidate = deepcopy(baseline)
        collisions = candidate["sizes"]["12"]["native"]["collisions"]
        self.assertEqual(len(collisions), 6)
        collisions.pop()
        check(candidate, baseline)
        collisions[0]["weights"] = [[700, 700]]
        with self.assertRaisesRegex(ValueError, "new exact collisions"):
            check(candidate, baseline)
        with self.assertRaisesRegex(ValueError, "population_sha256"):
            check({**baseline, "population_sha256": "other"}, baseline)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            check({**baseline, "sizes": {}}, baseline)


class PriorityGroup(unittest.TestCase):
    def test_axis_uses_original_ids(self):
        from arc_gj import AXIS, describe, masks

        roster = {101: ("GJ000557", 1), 90: ("GJ001808", 0)}
        parts = masks(roster)
        self.assertEqual(parts["early"].tolist(), [90, 101])
        self.assertEqual(parts["fit_gap"].tolist(), [101])
        a = np.full((len(AXIS), 110), 65534, dtype=int)
        a[126, 90] = 32767
        self.assertEqual(describe(a, parts["fit_gap"])["mean"], 1.0)
        trial = describe(a, parts["early"])
        self.assertEqual((trial["minimum"], trial["worst_wght"], trial["worst_gid"]), (0.5, 426, 90))


class Selection(unittest.TestCase):
    def test_location_can_change_at_equal_count(self):
        a = np.zeros((2, len(SPATIAL_SIZES), len(MODES), 5), np.int32)
        a[0, ...] = [2, 2, 1, 1, 1]
        a[1, ...] = [1, 0, 0, 0, 0]
        row = summarize(a)[24]["none"]
        self.assertEqual(row["equal_counts_but_moved"], 1)
        self.assertEqual(row["missing"], 2)
        self.assertEqual(row["extra"], 1)
        self.assertEqual(row["large_recall"], 1.0)

    def test_resumable_search(self):
        n = 7
        calls = []
        with TemporaryDirectory() as work, patch("arc_batch.COUNTS", (n,)):
            d = Path(work)
            out = d / "raw"

            def generate(tool, font, index, target, upm, peak, mask):
                ids = np.flatnonzero(np.fromfile(mask, "u1"))
                calls.append(ids.tolist())
                with (target / "source.bgv").open("wb") as f:
                    f.write(HEADER.pack(b"BGV1", upm, len(ids)))
                    for i in ids:
                        f.write(COUNT.pack(1) + bytes([i]) * 17)
                (target / "mid.keep").write_bytes(bytes(i % 2 for i in ids))
                (target / "fit.tsv").write_text("gid\tvalue\n" + "".join(f"{i}\t{i * i}\n" for i in ids))

            raw = [None, 0, out, 4096, 4731, 1]

            def process():
                compute(generate, Path("arc_make"), raw, out, {}, 3)

            process()
            self.assertEqual(calls, [[0, 1, 2], [3, 4, 5], [6]])
            (out / "batches/3-6/mid.keep").write_bytes(b"bad data")
            process()
            self.assertEqual(calls[-1], [3, 4, 5])
            self.assertEqual(len(calls), 4)
            self.assertEqual((out / "mid.keep").read_bytes(), bytes(i % 2 for i in range(n)))
            self.assertEqual(
                (out / "source.bgv").read_bytes(),
                HEADER.pack(b"BGV1", 4096, n) + b"".join(COUNT.pack(1) + bytes([i]) * 17 for i in range(n)),
            )

            def refine(tool, font, index, src, dest):
                for f in ("mid.keep", "source.bgv", "fit.tsv"):
                    shutil.copyfile(src / f, dest / f)
                shutil.copyfile(src / "fit.tsv", dest / "counters.tsv")

            computed = d / "computed"
            compute(refine, Path("arc_polish"), [None, 0, out, computed], computed, {}, 4)
            for f in ("mid.keep", "source.bgv", "fit.tsv"):
                self.assertEqual((out / f).read_bytes(), (computed / f).read_bytes())

    def test_weight_study_tracks_misses_and_extra_counters(self):
        from arc_weight_study import SAMPLES, tally

        data = {}
        for row in SAMPLES:
            data[400, "none", 24, *row] = (2, 5, 4, 3, 100, 1)
            data[450, "none", 24, *row] = (2, 5, 7, 4, 120, 2)
        values = tally([data, data], SAMPLES, 450, "none", 24)
        self.assertEqual(values["samples"], 4 * len(SAMPLES))
        self.assertEqual(values["extra"], 6 * len(SAMPLES))
        self.assertEqual(values["missing"], 2 * len(SAMPLES))
        self.assertEqual(values["recall"], 0.8)
        self.assertAlmostEqual(values["f1"], 2 / 3)
        self.assertAlmostEqual(values["ink_relative_to_regular"], 1.2)

    def test_publish_only_final_candidate(self):
        with TemporaryDirectory() as name:
            d = Path(name)
            fonts = d / "fonts"
            for n in ("initial", "accepted", "repeat", "other"):
                trial = d / n
                trial.mkdir()
                (trial / "font.otc").write_bytes(b"OK" if n in ("accepted", "repeat") else b"bad")
                (trial / "member.ttf").write_bytes(b"same")
            publish_fonts(d / "accepted", fonts)
            publish_fonts(d / "repeat", fonts)
            (d / "other" / "extra.ttf").write_bytes(b"different")
            with self.assertRaisesRegex(ValueError, "refusing to replace"):
                publish_fonts(d / "other", fonts)
            self.assertFalse((fonts / "extra.ttf").exists())
            self.assertEqual((fonts / "font.otc").read_bytes(), b"OK")
            self.assertEqual((d / "initial" / "font.otc").read_bytes(), b"bad")

    def test_rank_only_direct_sequences(self):
        rows = candidates({4: (58,), 1: (65, 0xE0100), 2: (100,)}, np.array([1, 109, 99, 1, 99]))
        self.assertEqual(rows, [[2, [100], 99], [4, [58], 99], [1, [65, 0xE0100], 109]])

    def test_identical_outline_requires_identical_motion_and_metrics(self):
        g = struct.pack(">hhhhh", 1, 0, 0, 32, 32) + bytes([0, 1, 0, 0, 49, 51, 32, 0])
        # Synthetic records for byte equality. Only GIDs 1 and 4 are reusable.
        n = 5
        start = 26 + 4 * (n + 1)
        header = struct.pack(">HHHHIHHI", 1, 0, 1, 3, start - 6, n, 1, start)
        table = {
            "glyf": g * n,
            "loca": (np.arange(n + 1) * len(g)).astype(">u4").tobytes(),
            "gvar": header + np.arange(n + 1, dtype=">u4").tobytes() + b"PEAKS!aaXaa",
        }
        out, report = share(table, [0, 0, 0, 1, 0])
        self.assertEqual(report["pairs"], [(4, 1)])
        self.assertEqual(report["saved"], 3)
        self.assertTrue(out["gvar"].endswith(b"PEAKS!aaXa"))
        self.assertEqual(out["glyf"][-6:], struct.pack(">HHbb", 2, 1, 0, 0))

    def test_coverage(self):
        self.assertEqual(sum(COUNTS), 125895)
        self.assertEqual(sum(VISIBLE), 125888)
        self.assertEqual(LIMIT, 128_000_000)
        for style, ceiling in BUDGET.items():
            self.assertLessEqual(ceiling, LIMIT)
            self.assertEqual(len(set(inputs(style))), len(inputs(style)))

    def test_rates_compare_each_weight_and_skip_vetoed_choices(self):
        from arc_rates import examine, lower_bound

        first = candidate([22, 48, 192, 88], [65000] * 4)
        other = candidate([20, 28, 90, 81], [65000, 65300, 64672, 65001], [0, 0, 0, -1])
        other.score[1, 3] = 64935
        other.score[2, 2] = 65155
        sets = {"MJ": Pool([first, other], np.arange(4))}
        chosen = {"MJ": np.zeros(4, dtype=int)}
        trial = {"MJ": np.array([1, 1, 1, 0])}
        self.assertEqual(
            examine(sets, chosen, trial), dict(swaps=3, lower=2, lower_001=1, lower_005=1, higher_001=2)
        )
        self.assertEqual(lower_bound(sets, chosen), dict(glyphs=2, bytes=22))
        self.assertEqual(lower_bound(sets, {"MJ": sets["MJ"].select(0.5)}), dict(glyphs=0, bytes=0))

    def test_pango_pools_pixels_and_validates_batches(self):
        from arc_app_text import combine

        a = dict(compared=2, differs=1, pixels=1, peak=8, sum_abs=8, ink_compact=21, ink_screen=25)
        b = dict(compared=1, differs=1, pixels=3, peak=6, sum_abs=12, ink_compact=83, ink_screen=91)
        both = combine([a, b])
        self.assertEqual(both["compared"], 3)
        self.assertEqual(both["differs"], 2)
        self.assertEqual(both["peak"], 8)
        self.assertEqual(both["pixels"], 4)
        self.assertAlmostEqual(both["iou"], 200 / 240)
        with self.assertRaises(ValueError):
            combine([dict(a, differs=3)])
        with self.assertRaises(ValueError):
            combine([dict(a, sum_abs=50)])

    def test_fidelity_extremes_use_columns_then_original_gid(self):
        from arc_fidelity import minimum

        with TemporaryDirectory() as tmp:
            f = Path(tmp) / "scores.tsv"
            f.write_text(
                "gid\tpx24-w300\tpx128-w300\tpx128-w400\n0\t0\t0\t0\n1\t1\t5\t2\n2\t1\t2\t3\n3\t1\t2\t4\n"
            )
            # Same minimum in two columns. Use the lower weight first,
            # then the lower GID. GID zero is not in the eligible roster.
            self.assertEqual(minimum(f, [3, 1, 2], [300, 400], False), (2, 300, 2))
            f.write_text("gid\t300\t400\n2\t3\t2\n3\t4\t5\n")
            self.assertEqual(minimum(f, [2, 3], [300, 400], True), (2, 400, 2))
            with self.assertRaisesRegex(ValueError, "unknown glyph"):
                minimum(f, [1, 2], [300, 400], True)
            f.write_text("gid\t300\t400\n2\t3\t2\n4\t4\t5\n")
            with self.assertRaisesRegex(ValueError, "GID order"):
                minimum(f, [2, 3], [300, 400], True)

    def test_glyph_level_choice(self):
        one = candidate([12, 90], [65001, 65220])
        two = candidate([16, 50], [65101, 65219])
        p = Pool([one, two], np.arange(2))
        take, total, _ = optimize({"MJ": p}, 80)
        self.assertEqual(take["MJ"].tolist(), [1, 1])
        self.assertEqual(total, 66)
        self.assertEqual(optimize({"MJ": p}, 65)[1], 62)
        with self.assertRaises(ValueError):
            optimize({"MJ": p}, 61)

    def test_sparse_bank_never_reinstates_invalid_rows(self):
        one = candidate([7, 5], [65534, 65534], [0, -1])
        p = Pool([one, candidate([17], [65211], gids=[1])], np.arange(2))
        self.assertEqual(p.select(10).tolist(), [0, 1])
        with self.assertRaises(ValueError):
            optimize({"EX": Pool([one], np.arange(2))}, 100)
        with self.assertRaises(ValueError):
            Pool([candidate([7], [65000], gids=[3])], np.arange(2))

    def test_partial_layout_is_not_a_source(self):
        with TemporaryDirectory() as folder:
            p = Path(folder)
            (p / "MJ.layout").write_bytes(b"unexpected")
            with self.assertRaises(ValueError):
                check_reference(p, "Mincho")

    def test_raster_has_no_new_blanks(self):
        z = np.zeros(2, FRAME)
        z["ink"] = 100
        z["iou"][:, 0] = [32767, 65534]
        z["holes"][0] = [1, 2, 2]
        z["same"][1] = 1
        result = raster_row(z, [3, 9])
        self.assertEqual(result["fewer_counters"], 1)
        self.assertEqual(result["worst_gid"], 3)
        self.assertEqual(result["mean"], 0.75)
        z["blank"][0] = 1
        with self.assertRaises(ValueError):
            raster_row(z, [3, 9])

    def test_screen_reference_per_weight(self):
        v = np.zeros((len(WEIGHTS), 1 + len(SIZES) * len(MODES), 3), RECORD)
        v["spaces"] = 1
        v["ink"] = 1024
        v[0, 0, :2]["spaces"] = 2
        v[3, 1, 0]["ink"] = 800
        x = stats(v)["sizes"][12]["none"]
        self.assertEqual(x["by_weight"][300]["fewer"], 2)
        self.assertEqual(x["by_weight"][400]["fewer"], 0)
        self.assertEqual(x["ink_drop_over_2pct"], 1)


POINT = struct.Struct("<8hB")


def path(points, shift=0, mid=0):
    return [
        (x, y, 0, 0, mid, 0, shift, 0, (128 if i == len(points) - 1 else 0) + (kind[0] if kind else 1))
        for i, (x, y, *kind) in enumerate(points)
    ]


def square(x, y=0, shift=0, mid=0):
    return path([(x, y), (x, y + 10), (x + 10, y + 10), (x + 10, y)], shift, mid)


def unpack(data):
    n = struct.unpack_from("<I", data, 12)[0]
    assert len(data) == 16 + POINT.size * n
    rings = []
    ring = []
    for v in POINT.iter_unpack(data[16:]):
        ring.append((*v[:-1], v[-1] & 1))
        if v[-1] & 128:
            rings.append(min(ring[i:] + ring[:i] for i in range(len(ring))))
            ring = []
    assert not ring
    return sorted(rings)


class ContinuousGeometry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.environ.get("BUNSEN_ARC_TOOLS"):
            cls.bin = Path(os.environ["BUNSEN_ARC_TOOLS"]).resolve()
            return
        if (
            not shutil.which(os.environ.get("CXX", "g++"))
            or not shutil.which("pkg-config")
            or subprocess.call(["pkg-config", "--exists", "freetype2"])
        ):
            raise unittest.SkipTest("C++/FreeType development files unavailable")
        work = TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        cls.bin = Path(work.name)
        compile_tools(
            cls.bin,
            [
                "arc_sweep",
                "arc_guard",
                "arc_order",
                "arc_counters_test",
                "arc_variants",
                "arc_splice_test",
                "compact_sfnt",
                "compact_audit",
            ],
        )

    def test_variant_renderer_identifies_its_own_freetype(self):
        from arc_variants import freetype_version

        self.assertRegex(freetype_version(self.bin), r"^\d+\.\d+\.\d+$")

    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.d = Path(work.name)

    def command(self, name, *args):
        subprocess.run(
            [self.bin / name, *map(str, args)],
            cwd=self.d,
            env=dict(os.environ, OMP_NUM_THREADS="2"),
            check=True,
            stdout=subprocess.PIPE,
        )

    def write(self, outline, keep=False):
        (self.d / "data").write_bytes(
            struct.pack("<4sIII", b"BGV1", 4096, 1, len(outline))
            + b"".join(POINT.pack(*v) for v in outline)
        )
        (self.d / "mid").write_bytes(bytes([int(keep)]))

    def result(self, margin=0, name="data"):
        self.command("arc_sweep", name, "mid", "scan.tsv", margin)
        return int((self.d / "scan.tsv").read_text().splitlines()[1].split()[1])

    def test_decoder_rejects_stalls_for_original_gids(self):
        path = self.d / "audit.tsv"
        data = np.zeros((5, 15))
        data[:, 0] = np.arange(len(data))
        data[:, 1] = 4
        data[:, 10:] = np.arange(10, 15)
        data[:2, 10:] = 10
        data[2, 8] = 1
        data[3, 4] = 1
        np.savetxt(path, data, header="header")
        rows = np.arange(len(data))
        np.testing.assert_equal(failures(path, [7, 0, 1, 8, 9], rows), [True, False, True, True, False])
        with self.assertRaisesRegex(ValueError, "incomplete"):
            failures(path, rows, rows[::-1])

    def test_provisional_font_and_motion_repair(self):
        a = np.array(square(20, 30))
        b = a.copy()
        b[2:, 2] = -2
        b[2:, 6] = 4
        a, b = serialize(a), serialize(b)
        master = self.d / "source.bgv"
        master.write_bytes(HEADER.pack(b"BGV1", 4096, 3) + a + a + b)
        log = {"gid": 1}
        self.assertEqual(apply_motion(self.d, {1: (a, b, log)}), [log])
        self.assertEqual(master.read_bytes(), HEADER.pack(b"BGV1", 4096, 3) + a + b + b)
        with self.assertRaisesRegex(ValueError, "different motion"):
            apply_motion(self.d, {1: (a, b, log)})
        (self.d / "mid.keep").write_bytes(bytes([0, 0, 0]))
        self.command("compact_sfnt", master, ".", 7156, 0, "mid.keep")
        probe_font(self.d, "Gothic", 3)
        self.command("compact_audit", "trial.ttf", 0, 1, 1, "g.tsv")
        self.assertFalse(failures(self.d / "g.tsv", [0, 23, 44], np.arange(3)).any())

    def test_motion_retry_preserves_regular_and_axis_limits(self):
        p = np.array(square(10, 10))
        base = p.copy()
        base[1, 3] = 1
        for q in neighbors(base, p, False):
            np.testing.assert_equal(q[:, [0, 1, 4, 5, 8]], p[:, [0, 1, 4, 5, 8]])
            self.assertLessEqual(np.max(np.abs(q - base)), 1)

    def test_cyclic_subpaths(self):
        self.command("arc_splice_test")

    def test_spatial_matching(self):
        self.command("arc_counters_test")

    def test_crossing_between_weights(self):
        # Disjoint at both endpoints and at t=0.5. With a 20-unit
        # separation of centres the collision is easy to miss by sampling.
        self.write(square(32) + square(0, shift=200))
        self.assertEqual(self.result(), 4)
        self.write(square(32) + square(0, shift=12))
        self.assertEqual(self.result(MARGIN), 0)

    def test_medium_is_opt_in(self):
        p = square(100) + square(0, mid=140)
        self.write(p, False)
        self.assertEqual(self.result(), 0)
        self.write(p, True)
        self.assertEqual(self.result(), 4)

    def test_narrow_gap_repair(self):
        self.write(
            path([(0, 0), (1, 2000), (120, 2000), (120, 0)])
            + path([(-80, 1), (-80, 100), (0, 100), (0, 1)])
        )
        self.assertEqual(self.result(), 0)
        self.assertEqual(self.result(MARGIN), 4)
        self.command("arc_guard", "data", "mid", 4731, MARGIN, "protected", "log")
        self.assertEqual(self.result(MARGIN, "protected"), 0)
        self.assertTrue(0 < int((self.d / "log").read_text().splitlines()[1].split()[3]) <= 3)

    def test_backtracking_quadratic(self):
        self.write(path([(0, 0), (80, 0, 0), (40, 0), (40, 30), (0, 30)]))
        self.assertEqual(self.result(), 2)

    def test_widening_reversal(self):
        self.write([(x, y, 0, 0, 0, 0, -x // 2, 0, f) for x, y, _, _, _, _, _, _, f in square(0)])
        self.assertEqual(self.result(), 5)

    def test_lossless_rotation(self):
        p = square(830, shift=2, mid=1) + square(30, shift=1) + square(90, shift=3) + square(925, shift=6)
        self.write(p, True)
        self.command("arc_order", "data", "mid", 4731, 3, "simple", "simple-log")
        self.command("arc_order", "data", "mid", 4731, 15, "greedy", "greedy-log")
        self.command("arc_order", "data", "mid", 4731, 31, "packed", "log")
        self.assertEqual(unpack((self.d / "packed").read_bytes()), unpack((self.d / "data").read_bytes()))
        before, after = map(int, (self.d / "log").read_text().splitlines()[1].split()[1:3])
        self.assertLessEqual(after, before)
        for strategy in ("simple", "greedy"):
            self.assertLessEqual(
                after, int((self.d / (strategy + "-log")).read_text().splitlines()[1].split()[2])
            )
        self.assertEqual(self.result(MARGIN, "packed"), 0)


class PrintOutput(unittest.TestCase):
    def test_selector_and_base_are_distinct_even_at_one_gid(self):
        from arc_print import extracted

        tagged = "博\U000e0102"
        mapping = {(0x535A,): 1, (0x535A, 0xE0102): 1, (0x535A, 0xE0105): 2}
        ok = extracted("\n" + tagged + " ", [tagged], mapping)
        self.assertTrue(ok["exact"])
        self.assertEqual(ok["selectors"], 1)
        alias = extracted("博", [tagged], mapping)
        self.assertFalse(alias["exact"])
        self.assertEqual(alias["gid_changes"], 0)
        self.assertEqual(alias["changes"], [dict(before=[0x535A, 0xE0102], after=[0x535A], n=1)])
        self.assertEqual(extracted("博\U000e0105", [tagged], mapping)["gid_changes"], 1)
        self.assertIsNone(extracted("", [tagged], mapping)["gid_changes"])
        self.assertFalse(extracted("\U000e0102博", [tagged], mapping)["aligned"])

    def test_print_sample_is_repeatable_and_uses_distinct_gids(self):
        from arc_print import COUNT, select

        mapping = {(0x100000 + i,): i + 2 for i in range(100)}
        mapping[(0x20,)] = 1
        mapping[(0x100100,)] = 5
        row = select(mapping, "GJ")
        self.assertEqual(len(set(row["gids"])), COUNT)
        self.assertEqual((row["gids"][0], row["gids"][-1]), (2, 101))
        self.assertEqual(row, select(dict(reversed(list(mapping.items()))), "GJ"))
        with self.assertRaises(ValueError):
            select({(0x100000,): 2}, "GJ")


if __name__ == "__main__":
    unittest.main()
