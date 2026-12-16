"""Check the offline studio, metrics and patch links with no font dependencies."""

import json
import re
import unittest
from base64 import b64decode
from collections import Counter
from gzip import decompress
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

from ..draft import PIN, amend

ROOT = Path("presets/ink-lab")


def digest(path):
    return sha256((ROOT / path).read_bytes()).hexdigest()


def get(name):
    return json.loads((ROOT / name).read_bytes())


class Bundle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trials = get("finish-learning.json")
        cls.checks = get("finish-checks.json")
        cls.routing = get("finish-routing.json")
        cls.html = (ROOT / "finish.html").read_text()
        cls.data = json.loads(
            re.search(
                r'<script id="assets" type="application/json">([^<]+)</script>',
                cls.html,
            )[1]
        )

    def test_provenance(self):
        for key, file in (
            ("archive", "kage-finish.zip"),
            ("page", "finish.html"),
            ("learning", "finish-learning.json"),
            ("routing", "finish-routing.json"),
        ):
            self.assertEqual(self.checks[key], digest(file))
        for subject in (self.trials, self.routing):
            self.assertEqual(subject["archive"], self.checks["archive"])
        self.assertEqual(self.routing["pin"], PIN)
        self.assertEqual(self.checks["engine"], PIN)
        self.assertEqual(self.trials["engine"], PIN)
        self.assertEqual(self.data["pin"], PIN)
        self.assertEqual(self.routing["reviewSha"], digest("kage-review.json"))
        self.assertEqual(self.routing["originalRouting"], digest("kage-routing.json"))
        self.assertNotIn("/home/", self.html)
        self.assertNotIn("fetch(", self.html)
        self.assertNotIn("<script src", self.html)
        for part, key in [("module", "hash"), ("source", "bank")]:
            values = decompress(b64decode(self.data[part], validate=True))
            self.assertEqual(sha256(values).hexdigest(), self.checks["web"][key])
        with (
            ZipFile(ROOT / "kage-build.zip") as base,
            ZipFile(ROOT / "kage-finish.zip") as kit,
        ):
            self.assertEqual(
                set(kit.namelist()), set(base.namelist()) | {"finish.patch"}
            )
            for name in ("cargo-1.98.patch", "build-font.patch"):
                self.assertEqual(base.read(name), kit.read(name))
            for label in ("book", "wide"):
                stage = f"finish-weights/{label}"
                self.assertIn(
                    (ROOT / (stage + ".json")).read_bytes(), kit.read("finish.patch")
                )
                log = get(stage + "-log.json")
                self.assertEqual(log, self.trials["training"][label])
                self.assertEqual(log["sha"], digest(stage + ".json"))

    def test_routes(self):
        bank = json.loads(decompress(b64decode(self.data["source"], validate=True)))
        self.assertEqual(len(bank["catalog"]), 2706)
        self.assertEqual(len(bank["kanji"]), 10049)
        prior = {q["gj"]: q for q in get("kage-review.json")["items"]}
        self.assertEqual(len(prior), 67)
        self.assertEqual(len(self.routing["grids"]), 7)
        self.assertEqual(self.routing["status"], "unapproved")
        for record in self.routing["drafts"]:
            key = record["gj"]
            display = self.data["edits"][key]
            self.assertEqual(record["action"], display["action"])
            self.assertEqual(record["review"], display["strict"])
            self.assertEqual(len(record["sites"]), 7)
            if record["action"] == "reproducible":
                self.assertEqual(record["sites"], [[2, 2, 0]] * 7)
                self.assertFalse(record["warnings"])
            source = bank["frozen"][bank["catalog"][key]][0]
            self.assertEqual(amend(source, prior[key]["edit"]), amend(source, display))
        self.assertEqual(
            [k for k, e in self.data["edits"].items() if e["strict"]], ["GJ006562"]
        )
        for modes in self.routing["changed"].values():
            self.assertEqual(modes, {"cff": 67, "ttf": 67})

    def test_counts(self):
        sets = self.trials["splits"]
        self.assertEqual(sets["test"]["size"], 633)
        self.assertEqual(sets["extra"]["missing"], ["葼"])
        for doc in self.trials["observations"].values():
            for model in doc["scores"].values():
                roles = model["roles"]
                self.assertEqual(
                    model["pairing"]["matched"]["count"],
                    sum(v["sites"] for v in roles.values()),
                )
                for mode in ("context", "stock", "fixed"):
                    self.assertAlmostEqual(
                        model["macro"]["distance"][mode],
                        sum(r["mean"]["distance"][mode] for r in roles.values()) / 4,
                    )
                for item in roles.values():
                    for baseline, pair in item["paired"].items():
                        self.assertEqual(
                            item["sites"],
                            pair["better"] + pair["equal"] + pair["worse"],
                        )
                        self.assertAlmostEqual(
                            pair["delta"],
                            item["mean"]["distance"]["context"]
                            - item["mean"]["distance"][baseline],
                        )
                    self.assertEqual(item["sites"], sum(item["decisions"].values()))
                    self.assertEqual(item["sites"], sum(item["fixed"].values()))
        book = self.trials["observations"]["test"]["scores"]["book"]
        pool = self.data["pool"]
        self.assertEqual(book["pairing"]["matched"]["count"], 2383)
        self.assertEqual(len(pool), 4)
        counts = Counter()
        for t, (role, line) in enumerate(
            zip(book["roles"].values(), self.data["stats"]["rows"], strict=True)
        ):
            self.assertEqual(len({(ch, i) for ch, i in pool[t]}), len(pool[t]))
            self.assertLessEqual(len(pool[t]), role["decisions"]["Changed"])
            self.assertEqual(line[1], role["sites"])
            for j, k in enumerate(("stock", "fixed", "context")):
                self.assertEqual(line[j + 2], f"{role['mean']['distance'][k]:.2f}")
            for j, k in enumerate(("better", "equal", "worse")):
                self.assertEqual(line[j + 5], role["paired"]["stock"][k])
                counts[k] += line[j + 5]
        self.assertEqual(dict(counts), {"better": 1785, "equal": 457, "worse": 141})

    def test_export(self):
        for fmt in ("ttf", "cff"):
            self.assertEqual(
                sum(
                    self.checks["order"][k + "/" + fmt]["inOrder"] for k in ("GJ", "MJ")
                ),
                70203,
            )
            for label in ("book", "wide", "book-light", "book-medium"):
                item = self.checks["fonts"][label]["checks"]["quality"][fmt]
                self.assertEqual(item["flags"]["added"], 0)
                self.assertEqual(item["count"], 2706)
                self.assertEqual(item["variants"], 8261)
                self.assertEqual(item["ivs"]["added"], len(item["newPairs"]))
                self.assertEqual(item["ivs"]["fixed"], len(item["resolvedPairs"]))
        for key in ("MJ", "GJ"):
            self.assertTrue(
                self.checks["fonts"]["default"]["checks"]["entries"][key]["exact"]
            )
        for row in self.checks["web"]["held"]["rows"].values():
            self.assertEqual(row["decision"] + row["structure"] + row["retries"], 0)
            self.assertLess(row["max"], 0.010001)


if __name__ == "__main__":
    unittest.main()
