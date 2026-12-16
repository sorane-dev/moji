"""Standard-library tests for the read-only review path."""

import copy
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from .draft import CATALOG, PIN, PLAN, ROUTING, amend, digest, preview, routed


class Preview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = PLAN.read_bytes()
        cls.plan = json.loads(cls.raw)
        cls.routing = json.loads(ROUTING.read_bytes())
        cls.catalog = subprocess.check_output(["git", "show", f"{PIN}:{CATALOG.as_posix()}"])
        cls.example = routed(cls.raw, cls.routing, cls.catalog, "GJ006562")

    def test_route(self):
        accepted = []
        for item in self.plan["items"]:
            key = item["gj"]
            preview(self.plan, self.catalog, key)
            try:
                routed(self.raw, self.routing, self.catalog, key)
            except ValueError:
                continue
            accepted.append(key)
        self.assertEqual(accepted, ["GJ006562"])
        a = self.example
        self.assertEqual(a["status"], "unapproved")
        changes = [
            (i, x, y)
            for i, (x, y) in enumerate(
                zip(a["before"].split("$"), a["after"].split("$"), strict=True)
            )
            if x != y
        ]
        self.assertEqual(
            changes, [(13, "1:12:13:49.5:112:49.5:150", "1:12:13:49.5:112:49.5:148.5")]
        )

    def test_versions(self):
        for args in [
            (self.raw + b" ", self.routing, self.catalog, "GJ006562"),
            (self.raw, self.routing, self.catalog + b" ", "GJ006562"),
            (self.raw, self.routing, self.catalog, "GJ008902"),
            (self.raw, self.routing, self.catalog, "GJ002903"),
            (self.raw, self.routing, self.catalog, "unknown"),
        ]:
            with self.assertRaises(ValueError):
                routed(*args)
        for extra in (
            dict(strict=False),
            dict(warnings=[[0, "light", "ttf", 1]]),
            dict(sites=[[2, 2, 0]] * 6),
        ):
            gate = copy.deepcopy(self.routing)
            gate["decision"]["drafts"][0].update(extra)
            with self.assertRaises(ValueError):
                routed(self.raw, gate, self.catalog, "GJ006562")

    def test_reject_extra_changes(self):
        raw = self.example["before"]
        for to in (
            "2:12:13:49.5:112:49.5:148.5",
            "1:12:0:49.5:112:49.5:148.5",
            "1:12:13:49.5:108:49.5:148.5",
            "1:12:13:49.5:112:49.5:135",
            "1:12:13:49.5:112:50:150",
            "1:12:13:49.5:112:49.5:nan",
        ):
            e = dict(self.example["change"], to=to)
            x, y = map(float, to.split(":")[-2:])
            e.update(shift=[x - 49.5, y - 150], resultSha256=digest(raw.replace(e["from"], to)))
            with self.assertRaises(ValueError):
                amend(raw, e)
        e = dict(self.example["change"])
        with self.assertRaises(ValueError):
            amend(raw + "$", e)
        with self.assertRaises(ValueError):
            amend(raw, dict(e, resultSha256=digest("x")))

    def test_only_new_files(self):
        with TemporaryDirectory() as temp:
            target = Path(temp) / "preview.json"
            cmd = [
                sys.executable,
                "-m",
                "kage_bench.draft",
                "--pinned",
                "--out",
                str(target),
                "--gj",
            ]
            self.assertNotEqual(
                subprocess.run(cmd + ["GJ002903"], capture_output=True).returncode, 0
            )
            self.assertFalse(target.exists())
            subprocess.run(cmd + ["GJ006562"], check=True)
            self.assertEqual(json.loads(target.read_text()), self.example)
            target.write_bytes(b"keep this")
            self.assertNotEqual(
                subprocess.run(cmd + ["GJ006562"], capture_output=True).returncode, 0
            )
            self.assertEqual(target.read_bytes(), b"keep this")


if __name__ == "__main__":
    unittest.main()
