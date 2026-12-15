"""Verify the discrete prediction, printed curves and re-measured counters."""

import numpy as np
from air_book import RECIPES
from joined_book import METHODS
from kana_data import PANEL, QUERY, files
from kana_links import Links, FEATURES
from kana_space import version
from panel_context import PLATES
from panel_estimate import stats
from panel_record import editions, differences
from sources import hash_of
from touch_counter import SIX, SIZE


def grouped(table, methods, tests):
    shared = set.intersection(*(set(next(iter(table.values()))[m]) for m in methods))
    groups = {
        m: {k: np.mean([p[m][k] for p in table.values()], axis=0) for k in sorted(shared)}
        for m in methods
    }
    return dict(
        summary={m: stats(t) for m, t in groups.items()},
        contrasts={a + "_minus_" + b: differences(groups[a], groups[b]) for a, b in tests},
    )


def record(root, take, ledger):
    m = take("kana-cubic/alternates")
    f = take("kana-cubic/counter-model")
    inputs = files(root)
    checks = take("kana-cubic/space-check")
    assert tuple(m["features"]) == FEATURES
    assert m["train"] == f["train"] == PANEL["train"]
    assert m["rings"] == f["rings"] == hash_of(root / "kana-atlas/rings.npz")
    assert m["curves"] == checks["drawing"] == hash_of(root / "kana-cubic/splines.json")
    assert m["metric"] == hash_of(root / "touch-metric/weights.json")
    assert m["style"] == hash_of(root / "kana-atlas/style.json")
    assert f["rules"] == hash_of(root / "kana/rules.npz")
    assert checks["engine"] == version() and checks["error"] < 3e-6 and checks["trials"] > 0
    graph = Links(m["trees"])
    for name, tree in graph.trees.items():
        prior = tree.predict({})
        assert all(np.allclose(t, 1.0) for t in prior.values())
        assert len(m["trees"][name]["edges"]) < len(prior)
    out = dict(
        links={k: v for k, v in m.items() if k not in ("refs", "trees")},
        tree={k: [e["a"] + e["b"] for e in t["edges"]] for k, t in m["trees"].items()},
        letters=f["letters"],
        white=checks,
        conditions=RECIPES,
        splits={},
    )
    for split in ("val", "test", "extra", "final"):
        label = "panel-" + split
        ans = take(label + "/alternates")
        assert ans["query"] == QUERY and ans["refs"] == PLATES
        assert ans["weights"] == hash_of(root / "kana-cubic/alternates.json")
        assert ans["labels"] == PANEL[split] and ans["sources"] == {
            k: hash_of(inputs[k]) for k in ans["labels"]
        }
        assert all(len(v) == len(ans["labels"]) for v in ans["evidence"].values())
        assert list(ans["summary"]) == list(m["models"])
        for plate in PLATES:
            for row in ans["evidence"][plate]:
                for t in row.values():
                    assert np.max(abs(np.sum(t, 1) - 1.0)) < 1e-6
        obj = out["splits"][split] = dict(decisions=ans["summary"], over_morph=ans["delta"])
        if split == "extra":
            continue
        model = take(label + "/counter-model")
        assert model["selected"] == SIX and model["model"] == hash_of(
            root / "kana-cubic/counter-model.json"
        )
        if (root / label / "join-check.json").exists():
            from kana_joinery import SETTINGS

            check = take(label + "/join-check")
            assert check["engine"] == version() and check["mode"] == "rooms"
            assert check["cases"] == len(PLATES) * len(QUERY) * len(ans["labels"])
            for ref in PLATES:
                folder = label + "/" + ref + "-grid"
                grid = take(folder + "/report")
                assert grid["settings"] == {k: list(v) for k, v in SETTINGS.items()}
                assert grid["refs"] == PLATES[ref] and grid["labels"] == ans["labels"]
                assert grid["angles"] == hash_of(root / folder / "angles.npz")
                assert check["reports"][ref + "-grid"] == hash_of(root / folder / "report.json")
                assert grid["study"]["widen"] == grid["engine"] == check["engine"]
                assert (
                    grid["study"]["counter"] == model["model"]
                    and grid["study"]["alternates"] == ans["weights"]
                )
                for rows in grid["files"].values():
                    assert len(rows) == len(ans["labels"])
                    assert all(hash_of(root / folder / y["file"]) == y["sha"] for y in rows)
            assert check["metrics"]["exact"]["delta"] < 1e-8
            obj["precision"] = check
        obj["forecast"] = model["rates"]
        obj["over_predict"] = model["changes"]
        for key, methods, tests in [
            (
                "joined",
                list(METHODS),
                [
                    ("add", "morph"),
                    ("separate", "morph"),
                    ("separate", "prior"),
                    ("openings", "morph"),
                ],
            ),
            (
                "air",
                list(RECIPES),
                [
                    ("inertia", "separate"),
                    ("rooms", "separate"),
                    ("partial", "separate"),
                    ("soft", "openings"),
                    ("rooms", "inertia"),
                    ("lakes", "morph"),
                ],
            ),
        ]:
            white = take(label + "/" + key + "-counter")
            assert white["faces"] == ans["labels"] and white["sources"] == ans["sources"]
            assert white["selected"] == SIX and white["scale"] == SIZE and white["layout"] == key
            measurements = {}
            area = {}
            issue = {}
            panels = ledger["panels"][split]
            for ref in PLATES:
                page, sheet = editions(
                    root, take, split, ref, ["base", *methods], key, panels["plan"]
                )
                for field in ("style", "reader", "others"):
                    assert sheet[field] == ledger["judges"][field]
                assert white["plates"][ref]["source"] == page["edition"]
                assert (
                    page["estimates"]["morph"]
                    == panels["touch"]["books"][ref]["estimates"]["morph"]
                )
                issue[ref] = page["edition"]
                area[ref] = white["plates"][ref]["measure"]
                measurements[ref] = {
                    k: {**sheet["groups"][k], **sheet["audit_groups"][k]} for k in methods
                }
            obj[key] = dict(
                editions=issue,
                glyphs=grouped(measurements, methods, tests),
                reprints=grouped(area, methods, tests),
            )
        for method in ("separate", "openings", "morph"):
            for aspect in ("glyphs", "reprints"):
                assert (
                    obj["joined"][aspect]["summary"][method]
                    == obj["air"][aspect]["summary"][method]
                )
    return out
