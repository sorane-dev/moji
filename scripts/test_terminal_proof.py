"""Check the planned print workflow without running a long font build."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import terminal_proof as proof


def actions(root, panels):
    lines = []

    def record(*args):
        lines.append(list(map(str, args)))

    def script(name, *args):
        record(name, *args)
        if name == "hold_family":
            path = args[3]
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_text('{"names": []}')

    options = SimpleNamespace(out=root, ipamj="mj", acgjm="gj", cli="cli", panel=panels)
    with patch.object(proof, "run", record), patch.object(proof, "script", script):
        proof.family(options, [])
    return lines


class Printing(unittest.TestCase):
    def test_default_does_not_request_optional_ink(self):
        with TemporaryDirectory() as tmp:
            steps = actions(Path(tmp), [])
        self.assertFalse(
            any(
                x[0] in ["select_finish", "press_proof", "check_mj_prints"]
                for x in steps
            )
        )
        for row in steps:
            if "--finish" in row:
                self.assertIn(row[row.index("--finish") + 1], ("book", "wide"))

    def test_complete_readback_and_rebuild(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            steps = actions(root, ["common", "press", "subset"])
        # The press panel has to process subset first, even if the caller
        # listed the stages in a different order. No extra approval pass.
        self.assertEqual(
            [x[2] for x in steps if x[0] == "select_finish" and "--verify" not in x],
            ["common", "subset"],
        )
        self.assertEqual(
            [x for x in steps if x[0] == "press_proof"],
            [["press_proof", tmp], ["press_proof", tmp, "--verify"]],
        )
        self.assertEqual(steps[-1], ["press_proof", tmp, "--verify"])
        seen = set()
        reads = set()
        for x in steps:

            def get(opt, row=x):
                return row[row.index(opt) + 1]

            if x[:2] == ["cli", "build-font"]:
                manifest = get("--manifest")
                self.assertNotIn(manifest, seen)
                policy = Path(manifest).parent.name
                ext = get("--format")
                if ext == "otf":
                    self.assertEqual(get("--cff-hinting"), "none")
                if policy != "next":
                    path = Path(get("--finish-plan"))
                    self.assertEqual(path.parent.name, policy)
                    self.assertEqual(
                        path.stem + "-" + ext + ".json", Path(manifest).name
                    )
                if policy in ("press", "subset", "common"):
                    self.assertEqual(get("--finish"), "book-combined")
                seen.add(manifest)
            elif x[0] == "check_mj_prints":
                self.assertIn(get("--policy"), ("press", "subset"))
                reads.add((get("--policy"), get("--cut"), int(get("--size"))))
            elif x[0] == "check_finish_prints" and "--all-gj" in x:
                self.assertEqual(
                    "--verify" in x, Path(x[7]).parent.parent.name == "press"
                )
        self.assertEqual(
            reads,
            {
                (p, w, z)
                for p in ["subset", "press"]
                for w in ["light", "current", "medium"]
                for z in (256, 384, 512)
            },
        )
        self.assertEqual(sum(x[0] == "check_mj_prints" for x in steps), 18)
        self.assertEqual(sum("--all-gj" in x for x in steps), 6)
        for slug in ("-light", "", "-medium"):
            for fmt in ("ttf", "otf"):
                for p in ("next", "combined", "joint", "common", "subset", "press"):
                    self.assertIn(
                        str(
                            root
                            / "fonts"
                            / p
                            / ("book-combined" + slug + "-" + fmt + ".json")
                        ),
                        seen,
                    )
            for k in ("book-combined", "book-frame"):
                want = (["--weight", slug[1:]] if slug else []) + ["--finish", k]
                self.assertEqual(proof.design(k + slug), want)


if __name__ == "__main__":
    unittest.main()
