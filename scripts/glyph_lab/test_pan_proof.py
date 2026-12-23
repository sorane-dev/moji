"""Regression checks for the closed-source list and the comparison specimens."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
from pan_alias import direct, pair, route
from pan_compare import copy_checked
from pan_confidence import (
    admissible,
    choose,
    evaluate,
    field_features,
    partition,
    translated,
)
from pan_expansion import rank, siblings, statistics
from pan_family import INPUTS, family, home, normalized
from pan_flow_check import check_shapes
from pan_full import guarded
from pan_learned import annotated
from pan_open_check import soft
from pan_plan import GROUPS, SIZES, digest, store
from pan_replay import lineage
from pan_text import checked_file


class SourceTests(unittest.TestCase):
    def test_closed_family(self):
        root = Path("/missing")
        self.assertEqual(len(INPUTS), 6)
        self.assertEqual(len({family(s, g) for s, g in INPUTS}), 6)
        self.assertEqual(len({x[0] for x in INPUTS.values()}), 6)
        for (s, g), (_, sizes) in INPUTS.items():
            self.assertEqual(sum(sizes.values()), SIZES[GROUPS.index(g)])
            self.assertEqual(home(root, s, g), root / "kage" if (s, g) == ("Mincho", "MJ") else root)
        self.assertEqual(INPUTS["Mincho", "MJ"][1], dict(K=65466, D=1, N=1, B=3))

    def test_preserve_tables(self):
        raw = bytes(range(16))
        self.assertEqual(normalized("head", raw), raw[:8] + bytes(4) + raw[12:])
        for tag in ("hhea", "hmtx", "CFF2", "cmap", "GSUB"):
            self.assertEqual(normalized(tag, raw), raw)

    def test_approval_by_glyph_id(self):
        raw = b"gid\tkey\tname\tsource\tindex\n0\t-\t-\t.notdef\t0\n1\t-\t-\tspace\t-\n2\t-\t-\tBunsen-0.9.0-MJ\t2\n3\t-\t-\tBunsen-0.9.0-MJ\t3\n"
        result = annotated(raw, {"3": 0.66}, {"2": "structure"}).decode().splitlines()
        self.assertTrue(result[-1].endswith("0.66\taccepted"))
        self.assertTrue(result[-2].endswith("0\tstructure"))
        self.assertTrue(result[2].endswith("0\tprotected"))
        for changes, reasons in [
            ({"1": 1.0}, {}),
            ({"3": 0.5}, {}),
            ({"3": 0.18}, {"3": "duplicate"}),
            ({}, {"4": "none"}),
            ({"0": 1.0}, {}),
        ]:
            with self.assertRaises(ValueError):
                annotated(raw, changes, reasons)
        with self.assertRaisesRegex(ValueError, "mapping"):
            annotated(raw.replace(b"3\t-", b"5\t-"), {}, {})

    def test_refuse_unrelated_or_corrupt_tiles(self):
        with TemporaryDirectory() as d:
            p = Path(d) / "a"
            q = Path(d) / "b"
            p.write_bytes(b"frozen")
            q.write_bytes(b"different")
            with self.assertRaisesRegex(ValueError, "changed"):
                copy_checked(p, q, "no")
            with self.assertRaisesRegex(ValueError, "different"):
                copy_checked(p, q, digest(p))
            q.unlink()
            copy_checked(p, q, digest(p))
            self.assertEqual(digest(q), digest(p))

    def test_only_reviewed_specimens(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "flow/pan/Mincho/fonts/BunsenMinchoStudy-MJ-VF.otf"
            path.parent.mkdir(parents=True)
            path.write_bytes(b"example")
            info = dict(sha=digest(path), sources={"F": 45539})
            cfg = dict(faces={"Flow": {"MJ": info}})
            self.assertEqual(checked_file(root, "Flow", "MJ", cfg), (path, 0))
            info["sources"]["F"] -= 1
            with self.assertRaisesRegex(ValueError, "overlay"):
                checked_file(root, "Flow", "MJ", cfg)
            path.write_bytes(b"other")
            with self.assertRaisesRegex(ValueError, "incorrect trial"):
                checked_file(root, "Flow", "MJ", cfg)

    def test_trace_every_initializer(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            model = root / "epoch-001.bpk"
            model.write_bytes(b"sample")
            mask = root / "mask"
            log = root / "training.json"
            rec = dict(input=str(mask), target=str(mask), epoch=1)
            store(log, [rec])
            with self.assertRaisesRegex(ValueError, "unverified"):
                lineage(model, {})
            keys = {mask: "mask-data"}
            self.assertEqual(lineage(model, keys)[0]["images"]["target"], "mask-data")
            store(log, [dict(rec, initial=str(model))])
            with self.assertRaisesRegex(ValueError, "recursive"):
                lineage(model, keys)
            store(log, [dict(rec, epoch=2)])
            with self.assertRaisesRegex(ValueError, "changed"):
                lineage(model, keys)


class ShapeTests(unittest.TestCase):
    def test_fallback_is_per_glyph(self):
        def camera(f, ids, s):
            if 3 in ids:
                raise ValueError("unexpected overflow at 3")
            return ids

        with patch("pan_full.ink", camera), patch("pan_full.protect", lambda a, b, c: (b, [1.0] * len(b))):
            out = guarded(None, [1, 2, 3, 4], ["A", "B", "C", "D"], list("abcd"))
        self.assertEqual(out, [("a", 1.0), ("b", 1.0), ("C", -1.0), ("d", 1.0)])
        with patch("pan_full.ink", side_effect=ValueError("invalid font")):
            with self.assertRaisesRegex(ValueError, "invalid font"):
                guarded(None, [1], ["A"], ["a"])

    def test_compiled_major_counter_is_preserved(self):
        def camera(name, ids, s):
            x = np.zeros((len(ids), s, s), np.uint8)
            x[:, 3:-3, 3:-3] = 255
            if name == "counter":
                x[:, 8:-8, 8:-8] = 0
            return x

        with patch("pan_flow_check.ink", camera):
            with self.assertRaises(ValueError):
                check_shapes("counter", "solid", {23})

    def test_registered_route_and_ink(self):
        key = dict(mj="MJ059401", key=[0x2B9E4, 0xE0102])
        self.assertEqual(route(key), "jmj-059401")
        self.assertEqual(direct(key), "u2b9e4-ue0102")
        self.assertEqual(route(dict(key, mj=None)), direct(key))
        a = np.array([[0, 5, 255]], np.uint8)
        diff = pair(a, a + np.array([[0, 3, 0]], np.uint8))
        self.assertEqual((diff["pixels"], diff["binary"]), (1, 0))
        self.assertFalse(diff["identical"])

    def test_competitors_share_a_base(self):
        rows = [
            dict(gid=i, codes=v) for i, v in enumerate([[], [[1], [2, 3]], [[1, 5]], [[2], [2, 7]], [[4]]])
        ]
        self.assertEqual(siblings(rows), {0: [], 1: [2, 3], 2: [1], 3: [1], 4: []})
        ref = np.full((2, 2), 255, np.uint8)
        t = (ref, 0, 0)
        other = (ref, 1, 0)
        trial = rank(t, other, {4: t, 6: other})
        self.assertEqual(trial["sibling"], 4)
        self.assertLess(trial["margin"], 0)
        self.assertEqual(trial["iou"], soft(t, other))
        values = statistics([dict(expected=trial), dict(expected=rank(t, t, {}))])["expected"]
        self.assertEqual((values["competing"], values["closer_1pp"]), (1, 1))


class ConfidenceTests(unittest.TestCase):
    def test_risk_reduces_strength_and_checks_eligibility(self):
        pred = np.zeros((3, 3, 3))
        pred[:, 1, :] = [0.01, 0.0001, 0]
        pred[:, 2, :] = [0.03, 0.015, 0]
        half = np.array([True, False, False])
        active = np.array([True, True, False])
        np.testing.assert_array_equal(choose(pred, half, active, 0, 0), [2, 2, 0])
        np.testing.assert_array_equal(choose(pred, half, active, 2, 0), [1, 0, 0])
        data = dict(y=np.zeros((3, 3, 2)), active=active, half=half)
        for wrong in [[1, 1, 0], [1, 2, 2], [7, 0, 0]]:
            with self.assertRaises(ValueError):
                evaluate(data, np.array(wrong))
        self.assertEqual(evaluate(data, np.array([2, 2, 0]))["fractions"], [1, 0, 2])

    def test_utility_alone_cannot_override_guard(self):
        base = dict(avg=[0.5, 0.6], bad=[5, 5], down=[8, 8], regret=0.002)
        better = dict(base, regret=0.001)
        self.assertTrue(admissible(better, base))
        self.assertFalse(admissible(base, base))
        self.assertFalse(admissible(dict(better, bad=[6, 4]), base))
        self.assertFalse(admissible(dict(better, avg=[0.499, 0.62]), base))

    def test_holdout(self):
        known = {}
        selected = {}

        def row(i, g):
            return dict(cp=i, radical=g, gid=i, noto=i)

        for i, k in enumerate(["train", "validation", "test"], 1):
            selected[k] = [row(10 * i + n, i) for n in range(3)]
            known[k] = selected[k][:1]
        with patch("pan_confidence.SIZES", {k: 1 for k in known}):
            groups = partition(selected, known)
            self.assertNotIn(known["train"][0], groups["train"])
            self.assertNotIn(known["test"][0], groups["test"])
            self.assertEqual(known["validation"], groups["validation"])
            selected["test"][1]["radical"] = 1
            with self.assertRaisesRegex(ValueError, "overlapping radical"):
                partition(selected, known)

    def test_jitter_without_wrap_or_target(self):
        image = np.eye(4, dtype=np.uint8)
        for dx, dy in [(1, 0), (-1, 0), (0, 1), (0, -1)]:
            result = translated(image, dx, dy)
            self.assertEqual(result.sum(), 3)
            self.assertEqual(result[2 + dy, 2 + dx], 1)
        field = np.zeros((3, 32, 32), np.float32)
        features = field_features(
            field, np.zeros((4, 3, 32, 32), np.float32), np.full((128, 128), 255, np.uint8)
        )
        self.assertTrue(np.all(np.isfinite(features)))
        self.assertEqual(features[-2], 0)


class EvidenceTests(unittest.TestCase):
    def test_compare_all_registered_ivs_even_with_shared_gids(self):
        from pan_ivs_routes import both_paths

        lines = [
            "535A E010A; Moji_Joho; MJ059399",
            "2B9E4 E0100; Moji_Joho; MJ059399",
            "535A E010A; Hanyo-Denshi; IB0620",
        ]
        mapping = {(0x535A, 0xE010A): 1, (0x2B9E4, 0xE0100): 1}
        self.assertEqual(
            both_paths(lines, mapping),
            [(1, "jmj-059399", "u535a-ue010a"), (1, "jmj-059399", "u2b9e4-ue0100")],
        )
        with self.assertRaisesRegex(ValueError, "unmapped registrations"):
            both_paths(lines, {(0x535A, 0xE010A): 1})
        with self.assertRaisesRegex(ValueError, "ambiguous IVS"):
            both_paths(lines + lines[:1], mapping)
        with self.assertRaisesRegex(ValueError, "incorrect registration"):
            both_paths(["535A E010A; Moji_Joho; XY059399"], mapping)
        with self.assertRaisesRegex(ValueError, "unexpected selector"):
            both_paths(["535A E0201; Moji_Joho; MJ059399"], {(0x535A, 0xE0201): 1})

    def test_distinguish_shared_aliases_from_equivalent_definition_text(self):
        from pan_ivs_routes import classify
        from pan_registry import LINK

        table = {"a": LINK + "x", "b": LINK + "x", "x": "1:2:3", "y": "1:2:3", "z": "9:4:3"}
        self.assertEqual(classify(table, "a", "b"), (["a", "x"], ["b", "x"], "same_root"))
        self.assertEqual(classify(table, "a", "y")[-1], "same_body")
        self.assertEqual(classify(table, "y", "z")[-1], "different")
        with self.assertRaisesRegex(ValueError, "missing referenced"):
            classify(table, "none", "b")

    def test_paired_scores_include_degradations_and_ties(self):
        from pan_review import compare

        values = {
            "flow": np.array([0.82, 0.21, 0.3000001, 0.9]),
            "kage": np.array([0.8, 0.3, 0.3, 0.8]),
            "libre": np.array([0.9, 0.3, 0.3, 0.9]),
        }
        out = compare(values)
        self.assertEqual(out["n"], 4)
        row = out["changes"]["flow_vs_kage"]
        self.assertEqual((row["higher"], row["same"], row["lower"]), (2, 1, 1))
        self.assertEqual((row["higher_by_over_5pp"], row["lower_by_over_5pp"]), (1, 1))
        values["flow"][0] = np.nan
        with self.assertRaises(ValueError):
            compare(values)

    def test_variant_registration_and_non_mj_fallback(self):
        from pan_proof_ivs import describe

        case = dict(gid=59353, key=[0x2B9E4, 0xE0102], mj="MJ059401", labels=[("Moji_Joho", "MJ059401")])
        row = describe(case, "jmj-059401")
        self.assertEqual([ord(c) for c in row["text"]], case["key"])
        self.assertEqual(row["key"], "U+2B9E4 U+E0102")
        self.assertTrue(row["official"])
        with self.assertRaisesRegex(ValueError, "mismatch"):
            describe(case, "jmj-059402")
        case.update(mj="", labels=[("Adobe-Japan1", "CID+1")])
        other = describe(case, "u2b9e4-ue0102")
        self.assertFalse(other["official"])
        self.assertEqual(other["title"], "Adobe-Japan1 CID+1")

    def test_evidence_copy_excludes_reference_fonts_and_tampering(self):
        from pan_recipe import archive_file

        with TemporaryDirectory() as folder:
            root = Path(folder)
            archive = root / "backup"
            out = {}
            item = root / "model.bpk"
            item.write_bytes(b"trained")
            token = digest(item)
            archive_file(archive, root, item, token, out)
            self.assertEqual(out, {"model.bpk": token})
            (archive / item.name).write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "different copy"):
                archive_file(archive, root, item, token, out)
            item.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "changed input"):
                archive_file(archive, root, item, token, out)
            with self.assertRaises(ValueError):
                archive_file(archive, root, root / "source.ttf", token, out)
            with self.assertRaises(ValueError):
                archive_file(archive, root, root / ".." / "bad.bpk", token, out)
            with self.assertRaises(ValueError):
                archive_file(archive, root, root.parent / "bad.bpk", token, out)

    def test_cff_edits_check_shared_data_and_subroutines(self):
        from types import SimpleNamespace as Obj

        from pan_delta import dictionary

        private = Obj(rawDict={"BlueValues": [1, 2]})
        fd = Obj(Private=private, rawDict={"Private": 10, "FontMatrix": [1]})
        top = Obj(
            FDArray=[fd],
            rawDict={"CharStrings": 44, "charset": 55, "FontBBox": [0, 1, 2, 3]},
            CharStrings={},
        )
        cff = Obj(topDictIndex=[top], GlobalSubrs=[])
        font = {"CFF ": Obj(cff=cff)}
        shared, _ = dictionary(font, "CFF ")
        self.assertEqual(
            shared,
            dict(private=private.rawDict, font_dictionary={"FontMatrix": [1]}, FontBBox=[0, 1, 2, 3]),
        )
        cff.GlobalSubrs = [b"x"]
        with self.assertRaisesRegex(ValueError, "shared subroutines"):
            dictionary(font, "CFF ")
        cff.GlobalSubrs = []
        private.Subrs = []
        with self.assertRaisesRegex(ValueError, "local subroutines"):
            dictionary(font, "CFF ")


if __name__ == "__main__":
    unittest.main()
