"""Offline consistency checks on the public packet, using only Python 3.11+."""

from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile
from base64 import b64decode
import re
import unittest
import zlib

from .draft import PIN


class Kit(unittest.TestCase):
    root = Path("presets/ink-lab")

    def get(self, name):
        data = json.loads((self.root / ("kage-" + name + ".json")).read_bytes())
        self.assertEqual(data.get("pin", data.get("engine")), PIN)
        return data

    def test_files(self):
        for relative, entry in self.get("files")["files"].items():
            path = self.root / relative
            self.assertIn(self.root.resolve(), path.resolve().parents)
            raw = path.read_bytes()
            self.assertEqual(sha256(raw).hexdigest(), entry["sha256"])
            self.assertEqual(len(raw), entry["size"])
            self.assertNotIn(b"/home/", raw)

    def test_port(self):
        data = self.get("weights")
        model = (self.root / "kage-weights/model.json").read_bytes()
        self.assertEqual(data["engine"]["sha"], sha256(model).hexdigest())
        with ZipFile(self.root / "kage-build.zip") as kit:
            self.assertEqual(
                set(kit.namelist()), {"build-font.patch", "README.txt", "cargo-1.98.patch"}
            )
            diff = kit.read("build-font.patch")
            self.assertIn(b"+" + model, diff)
            self.assertEqual(data["release"]["patch"], sha256(diff).hexdigest())
            self.assertNotIn(b"Cargo.toml", diff)
            self.assertNotIn(b"Cargo.lock", kit.read("cargo-1.98.patch"))
        for volume, expected in (("MJ", 60783), ("GJ", 9420)):
            for tag in ("ttf", "cff"):
                q = data["order"]["balanced"]["groups"][volume][tag]
                self.assertEqual(q["inOrder"], expected)
                self.assertEqual(q["reversedAt192"] + q["tiesAt192"] + q["missing"], 0)
        results = data["release"]["results"]
        self.assertEqual(sum(len(r["files"]) for r in results.values()), 18)
        for phase in ("default", "regular", "gothic"):
            for row in results[phase]["files"].values():
                self.assertEqual(row["sha"], row["control"])

    def test_reader(self):
        html = (self.root / "kage.html").read_text()
        parts = dict(
            re.findall(
                r'<script id="([a-z]+)-data" type="application/octet-stream">([^<]+)</script>', html
            )
        )

        def unpack(key):
            return json.loads(zlib.decompress(b64decode(parts[key], validate=True)))

        rows = unpack("review")
        base = self.get("review")
        gate = self.get("routing")["decision"]
        self.assertEqual(rows["engine"], PIN)
        self.assertEqual(rows["model"], gate["profile"])
        self.assertEqual(rows["catalog"], base["catalog"])
        self.assertEqual(rows["groups"], gate["groups"])
        for item, draft, entry in zip(rows["items"], gate["drafts"], base["items"], strict=True):
            self.assertEqual(len(item.pop("paths")), 8)
            self.assertEqual(item.pop("gate"), draft)
            self.assertEqual(item, entry)
        self.assertEqual(len(unpack("letters")), 48)
        self.assertEqual(len(unpack("ivs")), 30)
        self.assertEqual(len(unpack("hints")["text"]), 16)

    def test_consistency(self):
        data = self.get("weights")
        decisions = self.get("routing")["decision"]
        self.assertEqual(
            decisions["groups"], dict(already=32, variable=27, regression=1, reproducible=7)
        )
        self.assertEqual([r["gj"] for r in decisions["drafts"] if r["strict"]], ["GJ006562"])
        self.assertEqual(len(self.get("parents")["parents"]), 957)
        exceptions = self.get("exceptions")
        for label in ("light", "medium"):
            for mode in ("ttf", "cff"):
                r = data["files"]["balanced"][label]["post"][mode]
                base = self.get("checks")["cohort"]["profiles"][label]
                ids = exceptions["variants"][mode]["counts"]
                self.assertEqual(base["fonts"][mode]["after"], r["any"]["before"])
                self.assertEqual(ids[label + "-balanced"]["n"], r["pairs"]["after"])
                self.assertEqual(ids[label + "-uniform"]["n"], r["pairs"]["before"])
                self.assertFalse(ids[label + "-balanced"]["routing"]["failures"])
                for key in ("pairs", "any"):
                    v = r[key]
                    self.assertEqual(v["before"] - v["fixed"] + v["added"], v["after"])


if __name__ == "__main__":
    unittest.main()
