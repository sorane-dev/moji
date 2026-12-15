"""Trace reference selection and curve interventions back to printed fonts."""

from pathlib import Path
import json

import numpy as np

from kana_data import HIRA, KATA, QUERY, PANEL, OFFER, SEQUENCE
from kana_rules import groups
from panel_context import DOMAIN, PLATES
from panel_estimate import NETWORKS, METHODS, stats
from sources import hash_of


def differences(x, y):
    keys = x.keys() & y.keys()
    ordered = {k: np.array(v) for k, v in x.items() if k in keys}
    return stats(ordered, y)


def editions(root, take, key, pose, methods, kind, plan):
    part = "panel-" + key + "/" + pose + "-" + kind
    folder = root / part
    info = take(part + "/edition")
    metrics = take(part + "/summary")
    assert metrics["edition"] == hash_of(folder / "edition.json")
    assert info["variant"] == kind and info["split"] == key and info["letters"] == QUERY
    assert info["refs"] == PLATES[pose] and info["inputs"] == plan["files"][pose]
    assert (
        hash_of(folder / "Training-OFL.txt")
        == info["license"]
        == hash_of(root / "kana-atlas/Training-OFL.txt")
    )
    assert tuple(info["inventory"]) == tuple(methods)
    assert metrics["reader"] == hash_of(root / "kana-reader/model.safetensors")
    assert metrics["style"] == hash_of(root / "style-rank/model.safetensors")
    assert metrics["others"] == "".join(c for c in OFFER if c not in "".join(PLATES.values()))
    assert metrics["prints"] == hash_of(folder / "prints.npz")
    assert set(metrics["groups"]) == set(methods) | {"truth"}
    for name, rows in info["inventory"].items():
        assert len(rows) == len(PANEL[key])
        for i, row in enumerate(rows):
            font = folder / row["file"]
            proof = font.with_suffix(".json")
            assert hash_of(proof) == row["manifest"]
            report = json.loads(proof.read_text())
            assert hash_of(font) == report["sha"] == row["sha"]
            assert "".join(item["char"] for item in report["items"]) == QUERY
            assert (
                report["settings"]["kind"] == name
                and report["settings"]["source"] == info["inputs"]
            )
            assert report["settings"]["design"] == PANEL[key][i]
    results = dict(
        edition=metrics["edition"],
        estimates=metrics["metrics"],
        changes=metrics["changes"],
        prints=metrics["prints"],
    )
    if kind == "optics":
        from kana_lens import stamps
        from kana_planfit import OPTIONS

        assert info["config"]["differential"] == stamps()
        assert info["config"]["settings"] == {k: list(OPTIONS[k]) for k in methods if k != "base"}
        results["tuning"] = info["config"]["settings"]
    if kind in ("touch", "joined", "air", "terminal", "caps"):
        from kana_lens import stamps
        from kana_planfit import OPTIONS

        assert info["config"]["differential"] == stamps()
        assert info["config"]["metric"] == hash_of(root / "touch-metric/weights.json")
        assert info["config"]["settings"] == dict(cord=list(OPTIONS["cord"]))
    if kind in ("joined", "air", "terminal", "caps"):
        assert info["config"]["alternates"] == hash_of(root / "kana-cubic/alternates.json")
    if kind == "caps":
        from cap_book import RECIPES

        assert info["config"]["bank"] == hash_of(root / "tips/evaluation.json")
        assert info["config"]["designs"] == {k: list(v) for k, v in RECIPES.items()}
        for net, sha in info["config"]["net"].items():
            if sha:
                assert sha == hash_of(root / "tips" / net / "model.safetensors")
    if kind == "terminal":
        from term_book import RECIPES

        assert info["config"]["motion"] == hash_of(root / "terminal/motion.json")
        assert info["config"]["settings_term"] == {k: list(v) for k, v in RECIPES.items()}
    if kind == "air":
        from air_book import RECIPES
        from kana_space import version

        assert info["config"]["counter"] == hash_of(root / "kana-cubic/counter-model.json")
        assert info["config"]["widen"] == version()
        assert info["config"]["recipes"] == {k: list(v) for k, v in RECIPES.items()}
    if kind in ("cubic", "optics", "touch", "joined", "air", "terminal", "caps"):
        audit = take(part + "/audit")
        assert audit["edition"] == metrics["edition"]
        assert info["config"]["engine"] == hash_of(Path(__file__).with_name("kana_pressure.rs"))
        assert info["config"]["drawing"] == hash_of(root / "kana-cubic/splines.json")
        assert info["config"]["table"] == hash_of(root / "kana-cubic/width.json")
        results["curves"] = audit["metrics"]
        results["steps"] = info["config"]["steps"]
        results["curve_delta"] = {
            name: differences(a, audit["groups"]["base"])
            for name, a in audit["groups"].items()
            if name != "base"
        }
        metrics["audit_groups"] = audit["groups"]
    return results, metrics


def cross_report(plates, methods):
    # Average over reference conditions first. Resample independent groups
    # of typefaces, keeping every reference choice and cut in the same draw.
    ref = next(iter(plates.values()))
    keys = set(ref[methods[0]])
    for k in methods:
        keys.intersection_update(ref[k])
    each = {
        method: {key: np.mean([p[method][key] for p in plates.values()], 0) for key in sorted(keys)}
        for method in methods
    }
    tests = [
        ("cord", "base"),
        ("line", "base"),
        ("cord", "related"),
        ("line", "related"),
        ("line", "cord"),
    ]
    if "old" in methods:
        tests = [(k, "old") for k in methods if k != "old"] + [
            ("hybrid", "morph"),
            ("series", "cut"),
        ]
    return dict(
        means={k: stats(v) for k, v in each.items()},
        contrasts={a + "_minus_" + b: differences(each[a], each[b]) for a, b in tests},
    )


def record(root, take):
    face = take(DOMAIN + "/faces")
    assert hash_of(root / DOMAIN / "faces.npz") == face["sha"]
    assert face["metric"] == hash_of(root / "kana-atlas/style.json") and face["raw_sha"] == hash_of(
        root / "kana/ink.npy"
    )
    assert face["train"] == PANEL["train"] and face["validation"] == PANEL["val"]
    assert face["labels"] == SEQUENCE and face["target"] == QUERY and face["panels"] == PLATES
    assert all(not set(QUERY) & set(c) for c in PLATES.values())
    header = hash_of(root / DOMAIN / "faces.json")
    doc = dict(training=face, net={}, panels={})
    for key in NETWORKS:
        folder = "panel-" + key
        cfg = take(folder + "/config")
        best = take(folder + "/best")
        ckpt = hash_of(root / folder / "model.safetensors")
        scores = [
            json.loads(line) for line in (root / folder / "record.jsonl").read_text().splitlines()
        ]
        assert cfg["source"] == header and cfg["mode"] == key and scores[-1]["step"] == cfg["steps"]
        assert max(scores, key=lambda a: a["score"]) == best
        doc["net"][key] = dict(config=cfg, validation=best, model=ckpt)
    if (root / "kana-proof/inference.json").is_file():
        test = doc["parity"] = take("kana-proof/inference")
        assert test["model"] == {k: v["model"] for k, v in doc["net"].items()}
        assert test["curves"] == hash_of(root / "kana-cubic/splines.json")
        assert test["engine"] == hash_of(Path(__file__).with_name("kana_pressure.rs"))
        assert max(test["maximum"].values()) < 1.0e-4
    if (root / "kana-cubic/width.json").is_file():
        widths = take("kana-cubic/width")
        assert widths["rust"] == hash_of(Path(__file__).with_name("kana_pressure.rs"))
        assert widths["results"] == hash_of(root / "kana-cubic/width.npy")
        assert widths["letters"] == HIRA + KATA and list(widths["files"]) == PANEL["train"]
        curves = take("kana-cubic/splines")
        assert curves["rules"] == hash_of(root / "kana/rules.npz")
        assert curves["sha"] == hash_of(root / "kana-cubic/splines.npz")
        assert curves["registration"] == hash_of(root / "kana-atlas/basis.json")
        rows = sum(curves["forms"].values(), [])
        doc["cubic"] = dict(
            widths=widths,
            drawings=curves["sha"],
            letters=len(curves["forms"]),
            forms=len(rows),
            segments=sum(sum(r["lengths"]) for r in rows),
            corners=sum(len(r["corners"]) for r in rows),
            fallback=[r["tag"] for r in rows if not r["center"]],
        )
    if (root / "panel-final/touch-counter.json").is_file():
        from touch_record import record as touch_record

        doc["local"] = touch_record(root, take)
    for split in ("val", "test", "final", "extra"):
        folder = "panel-" + split
        plan = take(folder + "/plan")
        values = take(folder + "/property")
        assert values["source"] == hash_of(root / folder / "plan.json")
        assert plan["refs"] == PLATES and plan["source"] == header
        assert (
            plan["split"] == split and plan["sequence"] == QUERY and plan["faces"] == PANEL[split]
        )
        assert plan["model"] == {k: v["model"] for k, v in doc["net"].items()}
        assert values["groups"] == len(groups(PANEL[split]))
        for plate in PLATES:
            assert plan["files"][plate] == hash_of(root / folder / (plate + ".npz"))
        result = doc["panels"][split] = dict(plan=plan, attributes=values)
        if split == "extra":
            continue
        layouts = ["gentle"]
        if (root / folder / "four-cubic/audit.json").exists():
            layouts.append("cubic")
        if (root / folder / "four-optics/audit.json").is_file():
            layouts.append("optics")
            from kana_lens import stamps

            lens = take("kana-cubic/lens")
            assert lens["drawings"] == hash_of(root / "kana-cubic/splines.json")
            assert lens["engine"] == stamps() and max(lens["maximum"]) < 3e-5
            doc["differential"] = lens
        if "local" in doc:
            layouts.append("touch")
        for layout in layouts:
            if layout == "gentle":
                methods = METHODS
            elif layout == "touch":
                from touch_book import METHODS as touch_methods

                methods = ["base", *touch_methods]
            elif layout == "optics":
                methods = ["base", "related", "cord", "line", "steady"]
            else:
                from kana_fit import METHODS as modes

                methods = ["base", *modes]
            shelf = result[layout] = dict(books={}, comparisons={})
            panels = {}
            audit = {}
            for ref in PLATES:
                book, meta = editions(root, take, split, ref, methods, layout, plan)
                readers = {name: meta[name] for name in ["style", "reader", "others"]}
                assert readers == doc.setdefault("judges", readers)
                shelf["books"][ref] = book
                panels[ref] = meta["groups"]
                if layout in ("optics", "touch"):
                    audit[ref] = meta["audit_groups"]
                if layout == "touch":
                    assert (
                        book["estimates"]["old"]
                        == result["optics"]["books"][ref]["estimates"]["cord"]
                    )
                if layout != "gentle":
                    assert (
                        book["estimates"]["base"]
                        == result["gentle"]["books"][ref]["estimates"]["base"]
                    )
            for a, b in [("kana", "kanji"), ("both", "kana"), ("kana", "four")]:
                shelf["comparisons"][a + "_minus_" + b] = {
                    m: differences(panels[a][m], panels[b][m]) for m in methods
                }
            if layout in ("optics", "touch"):
                shelf["average"] = cross_report(panels, methods)
                shelf["checks"] = cross_report(audit, methods)
            if layout == "gentle":
                for ref in PLATES:
                    shelf["books"][ref]["by_query"] = differences(
                        panels[ref]["attend"], panels[ref]["shared"]
                    )
    return doc
