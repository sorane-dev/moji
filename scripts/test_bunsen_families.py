"""Font identity, distribution, and article checks without upstream font files."""

import json
import re
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZipFile

LAB = Path(__file__).resolve().parent / "glyph_lab"
sys.path.insert(0, str(LAB))
import bunsen_families as family
from bunsen_jis2013_pup import VERSION as CURRENT_VERSION
from check_family_pages import arguments
from family_package import articles, hint_guide, intro, replacement, zip_bundle


def model_face():
    axis = SimpleNamespace(axisTag="wght", minValue=300, defaultValue=400, maxValue=700)
    instances = [
        SimpleNamespace(
            coordinates={"wght": w}, postscriptNameID=270 + i, subfamilyNameID=256 + i
        )
        for i, w in enumerate(family.WEIGHTS)
    ]
    return {
        "name": SimpleNamespace(getDebugName=lambda n: family.STYLES[n - 256]),
        "fvar": SimpleNamespace(axes=[axis], instances=instances),
    }


class FamilyTests(unittest.TestCase):
    def test_network_checks_never_accept_local_font_inputs(self):
        url = "https://moji.sorane.dev"
        self.assertEqual(arguments(["--site", url + "/"]).site, url)
        for flag in ("--specimen", "--work", "--sources", "--articles"):
            with (
                self.subTest(flag=flag),
                patch("sys.stderr"),
                self.assertRaises(SystemExit) as error,
            ):
                arguments(["--site", url, flag, "local"])
            self.assertEqual(error.exception.code, 2)

    def test_unique_names_across_the_ten_faces(self):
        names, ps = set(), set()
        for e in family.EDITIONS:
            for g in e.groups:
                fields = family.identities(model_face(), e, g)
                for lang in (0x409, 0x411):
                    name = fields[1, lang]
                    self.assertEqual(name, e.family(g, lang == 0x411))
                    self.assertNotIn(name, names)
                    names.add(name)
                self.assertEqual(fields[6, 0x409], fields[271, 0x409])
                for instance in range(270, 275):
                    name = fields[instance, 0x409]
                    self.assertRegex(name, r"^[A-Za-z0-9]+-[A-Za-z]+$")
                    self.assertLessEqual(len(name), 63)
                    self.assertNotIn(name, ps)
                    ps.add(name)
        self.assertEqual(len(names), 20)
        self.assertEqual(len(ps), 50)
        self.assertTrue({"文選明朝", "文選KAGE明朝", "文選KAGEゴシック"} <= names)
        self.assertNotIn("文選明朝 GJ", names)
        self.assertIn("文選明朝 GJ面", names)

    def test_reject_unexpected_sources_and_coordinates(self):
        edition = family.EDITIONS[0]
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / edition.source
            path.write_bytes(b"not the release file")
            with self.assertRaisesRegex(ValueError, "wrong source"):
                family.build(path, Path(tmp) / "out", edition)
            self.assertFalse((Path(tmp) / "out").exists())
        bad = model_face()
        bad["fvar"].instances[0].coordinates["wght"] = 299
        with self.assertRaisesRegex(ValueError, "unexpected instance"):
            family.identities(bad, edition, "MJ")
        with self.assertRaises(ValueError):
            edition.family("EX")

    def test_reports_and_replacement_commands_are_consistent(self):
        sample = LAB / "samples" / f"families-v{family.VERSION}.json"
        data = json.loads(sample.read_text(encoding="utf8"))
        editions = family.EDITIONS
        total = 0
        for e, r in zip(editions, data["collections"], strict=True):
            self.assertEqual(r["name"], e.filename)
            self.assertLessEqual(r["bytes"], 128_000_000)
            self.assertEqual(
                [f["japanese"] for f in r["faces"]],
                [e.family(g, True) for g in e.groups],
            )
            for f in r["faces"]:
                total += f["shapingChecks"]
                self.assertTrue(f["fontconfig"] and f["ots"])
                self.assertEqual(f["selectionChecks"], 10)
            self.assertIn(e.source, intro(e).decode())
            if e.style == "Duo":
                text = replacement(e).decode()
                self.assertIn(
                    f"compact_collection.py {e.filename} --split components", text
                )
                self.assertIn("Original/ipamjm00601.zip", text)
        self.assertEqual(total, 5_302_920)

    def test_specimen_includes_its_hinting_guide_and_measurements(self):
        sample = LAB / "samples" / f"families-v{family.VERSION}.json"
        reports = json.loads(sample.read_text(encoding="utf8"))["collections"]
        by_name = {r["name"]: r for r in reports}
        files = hint_guide(by_name)
        self.assertIn("HINTING.md", (LAB / "arc_proof.html").read_text(encoding="utf8"))
        links = re.findall(r"\]\(([^)]+)\)", files["HINTING.md"].decode())
        local = {link for link in links if not link.startswith(("https://", "#"))}
        self.assertEqual(local, {f"samples/screen-variants-v{family.VERSION}.json"})
        self.assertTrue(local <= files.keys())
        by_name["BunsenMinchoScreen-VF.otc"]["sha256"] = "stale"
        with self.assertRaisesRegex(ValueError, "stale screen variant"):
            hint_guide(by_name)

    def test_native_rebuild_rejects_unverified_archives(self):
        from native_families import prepare

        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path / (family.EDITIONS[0].previous + ".zip")).write_bytes(b"wrong")
            with self.assertRaisesRegex(ValueError, "wrong input archive"):
                prepare(path, path / "probes", False)
            self.assertFalse(any((path / "probes").iterdir()))

    def test_native_evidence_matches_the_distributed_fonts(self):
        samples = LAB / "samples"
        def report(name):
            path = samples / f"{name}-v{family.VERSION}.json"
            return json.loads(path.read_text(encoding="utf8"))

        native = report("native")
        hashes = {c["name"]: c["sha256"] for c in report("families")["collections"]}
        self.assertEqual(native["sha256"], hashes)
        self.assertEqual(native["weights"], [300, 400, 473, 500, 600, 700])
        families = {e.family(group) for e in family.EDITIONS for group in e.groups}
        kinds = set()
        for run in native["runs"]:
            self.assertEqual((run["selections"], run["failures"]), (1536, 0))
            keys = (["coreTextCoverage480", "quartzInk12pt576dpi"]
                    if run["os"].startswith("macOS") else ["direct2dArea480"])
            for key in keys:
                kinds.add(key)
                self.assertEqual(len(run[key]), 20)
                self.assertTrue(families <= run[key].keys())
                for row in run[key].values():
                    self.assertEqual(len(row), 6)
                    self.assertTrue(all(v > u for u, v in zip([0] + row, row)))
        self.assertEqual(len(kinds), 3)

    def test_printing_identifies_each_collection_and_face(self):
        from arc_print import validate

        sample = LAB / "samples" / f"pdf-v{family.VERSION}.json"
        report = json.loads(sample.read_text(encoding="utf8"))
        validate(report, renamed=True)
        with self.assertRaisesRegex(ValueError, "wrong print setup"):
            validate(report)
        report["cases"]["CompactMJ"]["family"] = "Bunsen Gothic"
        with self.assertRaisesRegex(ValueError, "wrong family name"):
            validate(report, renamed=True)
        report["sha256"]["Compact"] = "incorrect"
        with self.assertRaisesRegex(ValueError, "wrong print setup"):
            validate(report, renamed=True)

    def test_portable_articles_and_frozen_archive(self):
        files = articles()
        self.assertTrue(
            {
                "mark.svg",
                "index.html",
                "weights/index.html",
                "compact/index.html",
                "hints/index.html",
            }
            <= files.keys()
        )
        self.assertFalse(
            any(name.endswith((".otc", ".ttf", ".otf", ".woff2")) for name in files)
        )
        self.assertNotIn(b'href="../index.html"', files["index.html"])
        html = files["index.html"].decode()
        prefix = f"https://github.com/sorane-dev/moji/releases/download/bunsen-v{CURRENT_VERSION}/"
        for stem in [e.stem for e in family.EDITIONS]:
            self.assertIn(prefix + f"{stem}-v{CURRENT_VERSION}.zip", html)
        self.assertIn(prefix + "SHA256SUMS.txt", html)
        articles_prefix = f"https://github.com/sorane-dev/moji/releases/download/bunsen-v{family.VERSION}/"
        self.assertIn(articles_prefix + f"Bunsen-Articles-v{family.VERSION}.zip", html)
        with TemporaryDirectory() as tmp:
            hashes = []
            for sub in ("first", "second"):
                folder = Path(tmp) / sub
                folder.mkdir()
                archive = folder / "test.zip"
                zip_bundle(archive, {"test.txt": b"sample"})
                with ZipFile(archive) as z:
                    self.assertIn(b"  test.txt\n", z.read("test/SHA256SUMS.txt"))
                hashes.append(family.digest(archive))
            self.assertEqual(hashes[0], hashes[1])


if __name__ == "__main__":
    unittest.main()
