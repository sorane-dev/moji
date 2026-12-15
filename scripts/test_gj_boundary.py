import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from gj_boundary import (
    DAY,
    FRAME,
    MOUTH,
    WHITE,
    assess,
    box,
    decide,
    inspect_hidden,
    leading,
    through,
)


def view(neighbors=(), areas=(100,), strokes=4, inner=0, outer=0):
    return {
        "neighbors": neighbors,
        "areas": areas,
        "strokes": strokes,
        "lead_inner": inner,
        "lead_outer": outer,
    }


def both(v):
    return {"mincho": v, "gothic": v}


class BoundaryTests(unittest.TestCase):
    def test_require_one_closed_counter_in_both_styles(self):
        self.assertEqual(box(both(view())), MOUTH)
        for areas in ((), (100, 50)):
            self.assertEqual(box({**both(view()), "gothic": view(areas=areas)}), "open")
        self.assertEqual(box(both(view(strokes=5))), "open")

    def test_ink_per_stroke_and_style(self):
        inside = view([[50, 0, 0], [80, 0, 0]])
        self.assertEqual(box(both(inside)), FRAME)
        self.assertEqual(box({**both(inside), "mincho": view()}), "mixed")
        self.assertEqual(box(both(view([[10, 1, 0]]))), "touching")
        self.assertEqual(box(both(view([[40, 0, 0], [20, 1, 5]]))), "crossing")

    def test_extra_stroke_can_be_shared(self):
        white = view(strokes=6, inner=15)
        self.assertEqual(leading(both(white)), "attached")
        self.assertEqual(
            leading({**both(white), "gothic": dict(white, lead_outer=1)}), "shared"
        )
        self.assertEqual(leading(both(dict(white, lead_inner=0))), "detached")

    def test_hidden_name_does_not_guide_selection(self):
        hits = [{"name": n, "rms": 0} for n in [FRAME, MOUTH]]
        control = {
            "expected": FRAME,
            "position": 0,
            "count": 4,
            "flat": hits,
            "jitter": [],
            "flat_root": "redacted",
            "flat_nested": [],
        }
        with TemporaryDirectory() as tmp, patch("gj_boundary.reuse.run") as run:
            run.side_effect = [[{"id": "g", "controls": [control]}], [both(view())]]
            rows, _ = assess(SimpleNamespace(out=Path(tmp)), [{}])
        self.assertEqual(rows[0]["flat_pick"], MOUTH)
        self.assertEqual(rows[0]["flat_context"], "wrong")
        self.assertEqual(rows[0]["jitter_context"], "miss")
        self.assertEqual(
            run.call_args[0][2],
            [{"id": "g", "gid": 0, "kage": "redacted", "region": [0, 4]}],
        )

    def test_nested_competitor_includes_preceding_stroke(self):
        control = {
            "position": 1,
            "count": 5,
            "flat": [{"name": DAY, "rms": 0}],
            "jitter": [],
            "flat_root": "hidden",
            "flat_nested": [{"name": WHITE}],
        }
        with patch("gj_boundary.reuse.run", return_value=[{}]) as run:
            inspect_hidden(None, [{"id": "g", "controls": [control]}])
        self.assertEqual(run.call_args[0][2][0]["region"], [0, 6])


class ProposalTests(unittest.TestCase):
    def setUp(self):
        self.mouth = {"name": MOUTH, "first": 1, "count": 4, "rms": 1}
        self.frame = {**self.mouth, "name": FRAME}
        self.geometry = [self.mouth, self.frame]
        self.empty = both(view())
        self.full = both(view([[10, 0, 0]]))

    def choice(self, trial, before=None, after=None):
        return {
            "trial": trial,
            "before": before or self.empty,
            "after": after or self.empty,
            "issues": [],
        }

    def test_require_matching_quality_passing_choice(self):
        m, f = self.choice(self.mouth), self.choice(self.frame)
        self.assertEqual(
            decide("overlap", [f, m], self.geometry), ("candidate", MOUTH, [m])
        )
        self.assertEqual(decide("ambiguous", [f], self.geometry)[1], "no_fit")
        m["issues"].append("small")
        with self.assertRaises(ValueError):
            decide("overlap", [f, m], self.geometry)

    def test_cannot_waive_other_competition_or_changed_interior(self):
        m = self.choice(self.mouth)
        self.assertEqual(
            decide("ambiguous", [m], [*self.geometry, {**self.frame, "name": "u1234"}])[
                0
            ],
            "ambiguous",
        )
        self.assertEqual(
            decide(
                "overlap", [m, self.choice({**self.frame, "first": 0})], self.geometry
            )[0],
            "overlap",
        )
        m["after"] = self.full
        self.assertEqual(decide("ambiguous", [m], self.geometry)[1], "changed")
        f = self.choice(self.frame, self.full, self.full)
        self.assertEqual(
            decide("ambiguous", [f], self.geometry), ("candidate", FRAME, [f])
        )

    def test_different_strokes_do_not_count_as_one_through_stroke(self):
        a = {**view([[100, 50, 30]]), "indices": [5]}
        b = {**a, "indices": [8]}
        self.assertFalse(through({"mincho": a, "gothic": b}))
        self.assertFalse(through(both({**a, "neighbors": [[1, 50, 40]]})))
        c = self.choice(self.mouth, both(a), both(a))
        self.assertEqual(decide("candidate", [c], [])[0], "boundary")

    def test_nested_contacts_never_approve_a_longer_span(self):
        shared = both(view(strokes=6, inner=20, outer=3))
        day = self.choice({**self.mouth, "name": DAY, "count": 5})
        white = self.choice(
            {**self.mouth, "name": WHITE, "count": 6, "first": 0}, shared, shared
        )
        self.assertEqual(decide("overlap", [day, white], [])[:2], ("overlap", "shared"))
