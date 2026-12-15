"""Collect compact, rerunnable numerical results, excluding all raw specimens."""

import argparse
import json
from pathlib import Path

from sources import ROOT, hash_of


def select(d, keys):
    return {k: d[k] for k in keys if k in d}


def collect(root):
    refs = {}

    def take(name):
        path = root / (name + ".json")
        refs[name] = hash_of(path)
        return json.loads(path.read_text())

    fit = take("fit/bench")["stats"]
    cast = take("cast-test-test/summary")
    tree = take("tree-test/summary")
    atlas = take("atlas-test/summary")
    scribe = take("scribe-test/summary")
    modes = take("modes-test/summary")
    holdout = take("holdout-test/summary")
    for k in ("split", "seed", "source_key", "classes", "per_class", "steps"):
        assert scribe[k] == modes[k]
    columns = take("column-test/summary")
    result = dict(
        schema=2,
        reconstruction=fit,
        tree=dict(
            total=tree["total"],
            groups=tree["groups"],
            backoff={k: v["backoff"] for k, v in tree["combined"].items()},
            contrasts=tree["contrasts"],
        ),
        kana=atlas,
        scribe=scribe,
        planned=modes,
        few=holdout,
    )
    results = {}
    for family, record in cast["groups"].items():
        useful = [
            "pressure_minus_legacy",
            "pressure_minus_stock",
            "pressure_minus_bare",
            "pressure_minus_intact",
            "transfer_minus_stock",
            "open_minus_stock",
        ]
        results[family] = select(
            record, ("n", "denominator", "unit", "units", "names", "families", "scores")
        ) | dict(differences=select(record["differences"], useful))
    results["faces"] = {
        k: select(v, ["n", "requested", "references", "max_per_letter", "traced", "aliases"])
        for k, v in cast["names"].items()
    }
    result["cast"] = results
    result["column"] = {}
    for length, group in columns["metrics"].items():
        methods = {}
        for k, r in select(
            group["methods"], ("real", "solo", "planned", "strong", "lucid", "calm")
        ).items():
            keys = ("full", "tiles", "bridge", "joint", "haze", "specks", "halftone")
            methods[k] = select(r, keys)
        contrast = select(group["differences"], ["lucid_minus_strong", "calm_minus_lucid"])
        result["column"][length] = select(group, ["n", "pages"]) | dict(
            methods=methods,
            paired={
                k: select(v, ["full", "tiles", "bridge", "joint"]) for k, v in contrast.items()
            },
        )
    book = take("spelling/test-counts")
    result["spelling"] = {}
    for method, v in book.items():
        result["spelling"][method] = select(v, ["n", "pages", "books", "paired"]) | dict(
            scores={
                k: select(b, ["bits", "top1", "macro", "book_mean", "books"])
                for k, b in select(
                    v["scores"],
                    ["spelling", "neighbor", "shuffle", "book", "book_neighbor", "book_shuffle"],
                ).items()
            }
        )
    result["jibo_data"] = take("jibo/control")
    result["jibo_counts"] = take("jibo/groups")["splits"]
    annotated = take("jibo/catalog")
    assert not annotated["provisional"]
    result["jibo_join"] = select(annotated, ["doi", "credit", "joins", "versions"])
    result["jibo_clusters"] = {
        name: select(row, ["overall", "multiple", "balanced"])
        for name, row in take("jibo/clusters")["test"].items()
    }
    labels = take("jibo-test/summary")
    result["jibo"] = select(
        labels, ["sounds", "eligible", "each", "comparisons", "readers", "source"]
    ) | dict(
        metrics={
            k: select(v, ["primary", "rare", "common", "current", "variant", "all"])
            | dict(pairs=select(v["pairs"], ["overall", "repeated_base"]))
            for k, v in labels["metrics"].items()
        }
    )
    context = take("spelling/ensemble-test")
    result["context"] = select(context, ["config", "curve"])
    for split in ("unseen", "supported"):
        state = context[split]
        result["context"][split] = select(state, ["n", "books", "pages", "paired"]) | dict(
            scores={
                k: select(s, ["top1", "bits", "macro", "brier", "books", "book_mean"])
                for k, s in state["scores"].items()
            }
        )
    repeated = take("spelling/alternation-data")
    chain = take("spelling/chain")
    result["repeated_kana"] = dict(
        chain=chain, source=select(repeated, ["seed", "trials"]), cases={}
    )
    for split in ["train", "val", "test"]:
        sums = repeated["splits"][split]
        view = result["repeated_kana"]["cases"][split] = dict(
            input=sums["input"],
            observed={
                k: select(v, ["n", "pages", "same", "independent", "volume", "pairings"])
                for k, v in sums["range"].items()
            },
        )
        if split == "train":
            continue
        stats = take("spelling/chain-" + split)
        assert (
            stats["chain"] == refs["spelling/chain"]
            and stats["source"] == sums["input"]
            and stats["forecast"] == sums["prior"]
        )
        for cond, methods in stats["cases"].items():
            view[cond] = {}
            for k, r in methods.items():
                view[cond][k] = select(
                    r, ["total", "intervals", "chain_count", "whole", "joint_saved"]
                ) | dict(gaps=select(r["by_gap"], ["1", "2", "3"]))
    result["weights"] = {}
    for name in [
        "tree",
        "body-model",
        "role-flow",
        "role-flow-witness",
        "role-direct",
        "role-direct-witness",
        "cast",
        "modes",
        "scribe",
        "column-ink",
        "jibo-reader",
        "jibo-model",
        "spelling-model",
        "spelling-mixed",
        "spelling-global",
        "spelling-second",
        "folio-flow",
        "folio-eye",
    ]:
        p = root / name / "model.safetensors"
        c = take(name + "/config")
        result["weights"][name] = select(c, ["selected", "steps", "seed", "parameters"]) | dict(
            sha256=hash_of(p)
        )
    comparison = take("loop-comparison-test")
    motions = {}
    for style in ("gothic", "mincho"):
        data = take("loop-axes/" + style)
        motions[style] = {
            label: select(d, ["group", "count", "name", "points", "sha", "check"])
            | dict(characters=len(d["forms"]))
            for label, d in data.items()
        }
    result["component_outlines"] = dict(
        covered=comparison,
        diagnostic={k: d["summary"] for k, d in take("loop-data/study").items()},
        fitted={
            s: select(take(f"loop-model/{s}/config"), ["parameters", "guide", "support"])
            for s in motions
        },
        pipeline={s: take(f"loop-test/{s}/report")["table"] for s in motions},
        at_size={
            s: select(take(f"lens-test/{s}/summary"), ["table", "n", "sizes"]) for s in motions
        },
        axes=motions,
    )
    result["native"] = take("native-comparison-test")
    if (root / "reserve/recheck-summary.json").is_file():
        second = take("reserve/recheck-summary")
        replicate = take("reserve/native-comparison-test")
        assert second["sources"] == replicate["source"]
        result["reserve"] = dict(
            audit=second, metrics=replicate, network=take("reserve/tree/config")
        )
    result["body_diagnostic"] = take("body-pilot/config")["trace"][-1]
    result["complexity"] = {s: take("loop-totals/" + s) for s in motions}
    result["forms"] = take("form-viewer/check")
    flow = take("roles-test/summary")
    result["two_parts"] = dict(
        scores=select(
            flow["both"]["strict"],
            ["linear", "direct", "witness", "flow", "reroll", "flow_witness", "layer", "routed"],
        ),
        paired={
            k: select(v, ["right", "gap_error", "iou"])
            for k, v in flow["contrasts"].items()
            if k
            in [
                "flow_minus_direct_strict",
                "flow_witness_minus_flow_strict",
                "flow_witness_minus_witness_strict",
            ]
        },
    )
    result["folio"] = {}
    for split in ("val", "test"):
        prefix = f"folio-{split}/"
        main = take(prefix + "summary")
        scale = take(prefix + "scale")
        normalized = take(prefix + "shape")
        assert scale["proofs"] == normalized["proofs"] == hash_of(root / prefix / "ready.json")
        assert main["evaluator"] == scale["eye"] == normalized["eye"]
        record = result["folio"][split] = dict(
            protocol=main["meta"],
            evaluator=main["evaluator"],
            reader=main["reader"],
            proofs=scale["proofs"],
            trials=scale["trials"],
            seed=scale["seed"],
            methods={},
        )
        for name, items in main["methods"].items():
            output = record["methods"][name] = {}
            for lang, x in items.items():
                row = output[lang] = select(x, ["n", "distinct", "diversity"]) | dict(
                    stats=select(
                        x["stats"], ["correct", "density", "duplicate", "top5", "similarity"]
                    ),
                    tests={},
                )
                for condition in ["gray", "binary", "mass", "fixed_width"]:
                    if condition in scale["methods"]:
                        levels = scale["methods"][condition][name][lang]
                        style = x["style"]["eye" if condition == "gray" else "binary"]
                    else:
                        trial = normalized["methods"][condition][name][lang]
                        levels = trial["sizes"]
                        style = trial["whole"]
                    row["tests"][condition] = select(
                        style,
                        ["pairs", "contrast", "amplitude", "centered", "uncentered", "permutation"],
                    ) | dict(
                        by_size={key: val["mean"] for key, val in levels.items()},
                        leave_one_out_4=levels["4"]["leaving_one_out"],
                    )
    if (root / "linked-test/pipeline.json").is_file() and (
        root / "linked-test/summary.json"
    ).is_file():
        result["linked"] = linked_results(take, root)
        for key in ("column-reader", "column-plan", "linked-reader", "linked-plan", "linked-ink"):
            fields = take(key + "/config")
            best = take(key + "/best")
            result["weights"][key] = select(
                fields, ["seed", "steps", "params", "parameters", "omit", "lr", "batch"]
            ) | dict(
                selected={x: v for x, v in best.items() if x not in ("sec", "peak_mib", "peak")},
                sha256=hash_of(root / key / "model.safetensors"),
            )
    if (root / "compose/numeric.json").is_file() and (root / "compose/actions.json").is_file():
        row = result["composer"] = {}
        row["numeric"] = take("compose/numeric")
        row["edits"] = take("compose/actions")
        assert row["numeric"]["file"] == row["edits"]["file"]
        row["layers"] = {}
        for style in ("mincho", "gothic"):
            v = take("optical-val/" + style + "/spatial")
            assert v["records"] == hash_of(root / "optical-val" / style / "spatial.npz")
            row["layers"][style] = v
        trained = hash_of(root / "rays-model/model.safetensors")
        for trial in row["numeric"]["results"]:
            assert trial["stamp"]["network"] == trained
            for style in ("mincho", "gothic"):
                assert trial["stamp"][style] == hash_of(root / "rays" / style / "shape.bin")
        if (root / "study-pairs.json").exists():
            study = row["study"] = take("study-pairs")
            assert study["primary"]["networks"]["rays-model"]["stamp"] == trained
        else:
            study = row["study"] = take("choice-pairs")
        for trial in row["numeric"]["results"]:
            assert trial["method"] == study["selection"]["vector"]
        if (root / "wide-judge/summary.json").is_file():
            wide = row["wide"] = take("wide-judge/summary")
            assert wide["policy"] == [study["selection"][k] for k in ("spacing", "vector")]
            assert wide["index"] == hash_of(root / "wide-judge/index.json")
            for k in ("primary", "reserve"):
                trial = wide[k]
                assert trial["corpus"] == study[k]["corpus"]
                assert trial["files"] == {p: study[k]["files"][p] for p in trial["files"]}
                assert trial["scans"] == hash_of(root / "wide-judge" / (k + ".npz"))
                for section in ("image", "vector"):
                    assert trial[section]["cases"] == study[k][section]["cases"]
                    for name, values in trial[section]["rows"].items():
                        assert values["reader"] == values["n"] == trial[section]["cases"]
                        if name != "real":
                            assert (
                                values["gap_error"] == study[k][section]["rows"][name]["gap_error"]
                            )
    if (root / "cut-test/results.json").is_file():
        row = result["weight"] = dict()
        record = row["test"] = take("cut-test/results")
        row["validation"] = take("cut-model/validation")
        assert not row["validation"]["limit"]
        weights = row["networks"] = {}
        for k, sha in zip(
            ("cut-model", "cut-plain", "gap-model", "gap-blind"), record["models"], strict=True
        ):
            assert hash_of(root / k / "model.safetensors") == sha
            weights[k] = dict(sha=sha, config=take(k + "/config"), best=take(k + "/best"))
            if k.startswith("gap"):
                for part in ["val", "test"]:
                    z = take(k + "/" + part)
                    assert z["model"] == sha
                    weights[k][part] = z
        assert row["validation"]["model"] == weights["cut-model"]["sha"]
        row["corpus"] = {
            k: select(v, ["src", "dst", "groups"]) for k, v in take("cut-audit").items()
        }
        assert record["kanji"]["n"] == 1899 and record["kana"]["n"] == 120
        if (root / "kit-proof/ui.json").is_file():
            kit = Path("presets/ink-lab/weight")
            browser = row["browser"] = take("kit-proof/ui")
            proof = row["interpolation"] = take("kit-proof/proof")
            parity = row["portable"] = take("cut-port")
            assert browser["source"] == hash_of(root / "kit-proof/proof.json")
            assert browser["file"] == hash_of(kit.with_suffix(".html"))
            assert parity["catalog"] == proof["catalog"] == hash_of(kit / "catalog.json")
            assert not parity["limit"]
            for file, name in [("pressure", "cut-model"), ("opening", "gap-model")]:
                assert hash_of(kit / (file + ".safetensors")) == weights[name]["sha"]
            assert set(proof["profiles"]) == set(browser["checks"])
            for k, v in proof["profiles"].items():
                for file, sha in v["sha"].items():
                    assert hash_of(root / "kit-proof" / k / file) == sha
    if (root / "section-proof/summary.json").is_file():
        s = result["stroke_sections"] = {}
        summary = s["frozen"] = take("section-proof/summary")
        valid = take("stroke-model/validation")
        assert summary["validation"] == refs["stroke-model/validation"]
        assert not valid["limit"] and valid["selected"] == summary["selected"]
        assert summary["networks"] == valid["networks"]
        s["validation"] = select(valid, ["metrics", "choices", "scores", "selected"])
        s["networks"] = {}
        for name, digest in valid["networks"].items():
            assert hash_of(root / name / "model.safetensors") == digest
            if name.startswith(("stroke", "shore")):
                s["networks"][name] = dict(best=take(name + "/best"), config=take(name + "/config"))
        for size in [128, 256]:
            group = "straight-" + str(size)
            contrasts = take(group + "/contrast")
            learned = take(group + "/learned-test")
            for name, digest in learned["networks"].items():
                assert digest == valid["networks"][name]
            s[group] = dict(contrast=contrasts["cases"]["test"], learned=learned)
        assert summary["test"]["total"] == 1899 and summary["ud"]["total"] == 7390
        for split, rows in summary["sources"].items():
            for name, entry in rows.items():
                assert (
                    hash_of(root / "section-proof" / split / name / "report.json") == entry["hash"]
                )
        if (root / "section-kit/ui.json").is_file():
            kit = Path("presets/ink-lab/weight/sections")
            port = s["local"] = take("section-port")
            ui = s["offline"] = take("section-kit/ui")
            assert ui["file"] == hash_of(kit.parent.parent / "intervals.html")
            assert not port["limit"] and port["catalog"] == hash_of(kit / "profiles.json")
            for key, name in [
                ("width", "stroke-model"),
                ("pair", "shore-model"),
                ("pair-plain", "shore-blind"),
                ("frame", "cut-plain"),
            ]:
                assert hash_of(kit / (key + ".safetensors")) == valid["networks"][name]
            for key, item in ui["results"].items():
                assert item["source"] == hash_of(root / "section-kit" / key / "variable.otf")
    if (root / "solo-mix/summary.json").is_file():
        from solo_record import record as restored

        result["restoration"] = dict(primary=restored(root, take))
        if (root / "reserve/solo-mix/summary.json").is_file():
            result["restoration"]["reserve"] = restored(root, take, "reserve/")
    if (root / "witness-mix/summary.json").is_file():
        from witness_record import record as inspected

        result["review"] = inspected(root, take)
    if (root / "family-hints-soft/summary.json").is_file():
        from family_record import record

        result["cross_design"] = record(root, take)
    if (root / "panel-test/four-gentle/summary.json").is_file():
        from panel_record import record as panels

        result["kana_context"] = panels(root, take)
        if (root / "panel-final/air-counter.json").is_file():
            from joined_record import record as join_record

            result["kana_choices"] = join_record(root, take, result["kana_context"])
        if (root / "panel-final/both-caps/tips.json").is_file():
            from term_record import record as terms

            result["kana_endings"] = terms(root, take, result["kana_context"])
        if (root / "syllables/fonts.json").is_file():
            from syllable_record import record as portable_kana

            result["kana_editor"] = portable_kana(root, take)
            if (root / "proof-bank/ui.json").is_file():
                from proof_record import record as print_checks

                result["kana_print"] = print_checks(root, take)
                if (root / "ribbons/ribbons.json").is_file():
                    from ribbon_record import record as read_strokes

                    result["kana_mark"] = read_strokes(root, take)
                    if (root / "portable-marks/delivery.json").is_file():
                        from ribbon_delivery import check as mark_editor

                        result["kana_mark_editor"] = mark_editor(root, take)
                        if (root / "portable-marks/adaptation.json").is_file():
                            from ribbon_adaptation import record as cross_check

                            result["kana_reference_check"] = cross_check(root, take)
    result["inputs_sha256"] = refs
    return result


def linked_results(take, root):
    from linked_draft import DEFAULT

    chosen = take("linked-compare/selected")
    assert (
        chosen["source"] == hash_of(root / "linked-compare/summary.json")
        and chosen["method"] == DEFAULT
    )
    primary = take("linked-test/summary")
    pipeline = take("linked-test/pipeline")
    assert primary["judges"] == pipeline["judges"]
    for k, v in primary["judges"].items():
        assert hash_of(root / k / "model.safetensors") == v
    doc = dict(selection=chosen, slices={}, judges=primary["judges"])
    bank = take("linked-bank/config")
    doc["training"] = bank["splits"]["train"]
    for n in ["4", "8"]:
        explicit = primary["records"][n]
        automatic = pipeline["records"][n]
        assert explicit["data"] == automatic["data"] == take("linked-data/test-" + n)
        assert explicit["data"]["bank"] == bank["bank"]
        block = doc["slices"][n] = select(explicit, ["n", "data", "pages", "sources"])
        block.update(results={}, differences={}, artifacts={})
        for source in [explicit, automatic]:
            for method, v in source["results"].items():
                if method in block["results"]:
                    assert block["results"][method] == v
                block["results"][method] = v
            block["differences"].update(source["differences"])
            for method, v in source["files"].items():
                assert hash_of(root / f"linked-test/{n}-{method}.npz") == v["hash"]
                block["artifacts"][method] = v
        assert "predicted-" + DEFAULT + "-frequent" in block["differences"]
    if (root / "portable/shaping.json").is_file():
        deployed = doc["browser"] = dict(output=take("portable/shaping"))
        for key in ("verification", "standard"):
            run = take("portable/" + key)
            assert run["model"] == hash_of(root / "linked-ink/model.safetensors")
            deployed[key] = run
        if (root / "portable/columns/scores.json").is_file():
            runs = deployed["benchmark"] = take("portable/columns/scores")
            assert runs["judges"] == primary["judges"]
            for digits, panel in runs["cohorts"].items():
                assert panel["query"] == doc["slices"][digits]["data"]["query"]
                assert panel["rows"] == doc["slices"][digits]["n"]
                assert (
                    panel["runs"]["web12"]["cfg"]["archive"]
                    == deployed["output"]["checks"][0]["hash"]
                )
    return doc


def export(root, out):
    doc = collect(root)
    out.parent.mkdir(exist_ok=True, parents=True)
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=1, allow_nan=False) + "\n")
    print(out, out.stat().st_size, hash_of(out))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path, default=Path("presets/ink-lab/results.json"))
    export(**vars(p.parse_args()))
