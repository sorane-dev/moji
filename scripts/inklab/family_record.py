"""Verify design-transfer artifacts before copying a small numerical record."""

from pathlib import Path

from sources import CHARS, hash_of

KEYS = (
    "iou",
    "gap_error",
    "legible_shape",
    "retrieve",
    "style_first",
    "area_pp",
    "center",
    "lost",
    "added",
    "merged",
    "split",
    "lost_counter",
    "extra_counter",
    "vertical",
    "horizontal",
)


def record(root, take):
    net = hash_of(root / "family/model.safetensors")
    cfg = take("family/config")
    val = take("family-set/selection")
    optics = hash_of(root / "family/optics.npz")
    assert val["model"] == net and val["optics"] == optics
    assert next(iter(val["rank"])) == "tangent" and val["chars"] == CHARS["val"]
    meta = {k: v for k, v in cfg.items() if k not in ("chars", "sha")}
    meta.update(model_sha=net, prior_sha=optics, best=take("family/best"), selection=val["rank"])
    meta.update(
        press=hash_of(root / "press/model.safetensors"),
        classifier=hash_of(root / "style-rank/model.safetensors"),
    )
    parity = root / "family/parity.json"
    if parity.is_file():
        errors = take("family/parity")
        assert errors["model"] == net
        meta["cpu_parity"] = errors["errors"]
    kits = Path("presets/ink-lab")
    runs = {}
    names = [
        "composed-val-both",
        "composed-val-soft",
        "composed-test-both",
        "composed-test-soft",
        "composed-strokes-test",
        "family-test",
        "family-hints-soft",
    ]
    blind = None
    if (root / "family/paired.json").is_file():
        ablate = take("family/paired")
        blind = hash_of(root / "family-blind/model.safetensors")
        assert ablate["models"] == [net, blind]
        assert all(hash_of(root / file) == h for file, h in ablate["files"].items())
        pick = take("family-blind-set/selection")
        assert pick["model"] == blind and pick["optics"] == optics
        config = take("family-blind/config")
        assert config["model"]["blind"] and config["train"] == cfg["train"]
        meta["no_local_coverage"] = dict(
            model=blind,
            parameters=config["parameters"],
            best=take("family-blind/best"),
            selection=pick["rank"],
            paired=ablate["results"],
        )
        names.append("family-blind-named")
    for extra in ["family-named", "composed-test-named"]:
        if (root / extra / "summary.json").is_file():
            names.append(extra)
    for name in names:
        folder = root / name
        gen = take(name + "/generated")
        results = take(name + "/summary")
        assert results["source"] == hash_of(folder / "generated.json")
        assert gen["refs"] == results["refs"]
        if name.startswith("family-"):
            assert gen["model"] == (blind if name == "family-blind-named" else net)
            if "optics" in gen:
                assert gen["optics"] == optics and results["main"] == "tangent"
        elif "kit" in gen:
            assert gen["kit"] == hash_of(kits / "weight/catalog.json")
        else:
            assert gen["model"] == meta["press"]
        stage = "val" if "-val-" in name else "test"
        assert CHARS[stage] == gen["chars"]
        assert not set(gen["chars"]) & set(gen["refs"] + (results["style_gallery"] or ""))
        for style, row in gen["styles"].items():
            for kind, place in [
                ("soft", "motion-val" if stage == "val" else "interactions-test"),
                ("strong", "rays-sweep" if stage == "val" else "rays-test"),
                ("named", "solo-mix"),
            ]:
                if kind not in row:
                    continue
                base = root / place / style
                info = take(f"{place}/{style}/manifest")["fonts"][kind]
                assert row[kind] == info["sha"] == hash_of(base / info["path"])
        small = {}
        for face, g in gen["fonts"].items():
            volumes = folder / face
            if "sha" in g:
                assert g["sha"] == hash_of(volumes / "network.npz")
            for f in g["cff"].values():
                assert f["sha"] == hash_of(volumes / f["file"])
            small[face] = {
                method: {k: stat[k] for k in KEYS if k in stat}
                for method, stat in results["per_face"][face].items()
            }
        main = results["main"]
        keep = ["direct", "all", "curves", "pair", "unrelated", "related", "chosen", "eligible"]
        groups = {}
        for key, group in results["groups"].items():
            if key not in keep:
                continue
            groups[key] = dict(
                chars=group["n"],
                scores={
                    method: {k: v for k, v in stat.items() if k in KEYS or k == "n"}
                    for method, stat in group["scores"].items()
                },
            )
            if key in ("direct", "all", "unrelated", "chosen"):
                groups[key]["paired"] = group["paired"]
        runs[name] = dict(
            generation=results["source"],
            refs=results["refs"],
            gallery=results["style_gallery"],
            main=main,
            per_face=small,
            groups=groups,
        )
    if (root / "design/cli.json").exists():
        import json

        directory = kits / "family"
        info = json.loads((directory / "config.json").read_text())
        assert info["trained"] == hash_of(root / "family/config.json")
        assert info["files"]["model.safetensors"] == net and info["files"]["optics.npz"] == optics
        for files, where in [
            (info["files"], directory),
            (info["licenses"], directory / "licenses"),
        ]:
            for k, digest in files.items():
                assert hash_of(where / k) == digest
        tests = meta["implementation"] = {k: take("design/" + k) for k in ("cli", "web", "numeric")}
        assert tests["numeric"]["model"] == net
        assert tests["web"]["file"] == hash_of(kits / "family.html")
        assert tests["web"]["composer"] == hash_of(kits / "compose.html")
        assert tests["cli"]["kit"] == hash_of(directory / "config.json")
        ref = take("family-named/generated")
        assert set(tests["cli"]["runs"]) == set(ref["fonts"])
        for face, row in tests["cli"]["runs"].items():
            assert row["source"] == ref["fonts"][face]["cff"]["tangent"]["sha"]
            assert row["letters"] == len(ref["chars"])
            style = face.removeprefix("BIZUD").lower()
            assert row["cpu"] == hash_of(root / "design" / ("new-" + style) / "design.otf")
    if (root / "comparison/web.json").exists():
        import json

        atlas = take("comparison/inventory")
        web = take("comparison/web")
        assert hash_of(root / "comparison/photos.json") == atlas["data"]
        assert web["source"] == hash_of(root / "comparison/inventory.json")
        assert web["file"] == hash_of(kits / "comparison.html")
        assert web["tiles"] == atlas["photos"] and web["digest"] == atlas["tiles"]
        assert all(hash_of(root / file) == h for file, h in atlas["files"].items())
        book = json.loads((root / "comparison/photos.json").read_text())
        assert book["chars"] == CHARS["test"] and book["refs"] == runs["family-named"]["refs"]
        from collections import Counter

        cases = Counter()
        for face in book["faces"]:
            text = book["chars"]
            correct = face["rows"]["target"]["label"]
            for i, c in enumerate(text):
                if c != correct[i]:
                    cases["real"] += 1
                for tag, entry in face["rows"].items():
                    guess = entry["label"][i]
                    if guess != c:
                        cases[tag + "_wrong"] += 1
                        if correct[i] != c:
                            cases[tag + "_both_wrong"] += 1
                            if correct[i] == guess:
                                cases[tag + "_same_wrong"] += 1
        meta["inspection"] = dict(web=web, control=cases, plate=hash_of(kits / "comparison.png"))
    return dict(model=meta, runs=runs)
