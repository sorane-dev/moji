"""Check the proposed restoration and all validation choices before reporting."""

from pieces_data import STYLES
from sources import hash_of


def record(root, take, prefix=""):
    folder = root / prefix

    def get(file):
        return take(prefix + file)

    def sha(file):
        return hash_of(folder / file)

    catalog = take("wide-judge/index")
    doc = get("solo-mix/summary")
    assert hash_of(root / "wide-judge/index.json") == doc["catalog"]
    assert len(catalog["chars"]) == doc["candidates"]
    decision = get("solo-mix/selection")
    plan = get("solo-mix/route")
    name = decision["chosen"]
    assert name == max(decision["validation"], key=lambda k: decision["validation"][k]["score"])
    assert sha("solo-mix/route.json") == doc["route"] == decision["validation"][name]["route"]
    assert (
        plan["best"] == doc["selection"] and plan["model"] == decision["validation"][name]["model"]
    )
    cases = {}
    for style in STYLES:
        for part in ("train", "val", "test", "rays"):
            key = f"solo-data/{style}/{part}"
            note = cases[style, part] = get(key)
            assert note["sha"] == sha(key + ".npz")
        assert cases[style, "rays"]["source"] == cases[style, "train"]["sha"]
    settings = {}
    for tag, trial in decision["validation"].items():
        path = f"solo-compare/{tag}"
        rec = get(path + "/route")
        cfg = get(tag + "/config")
        assert trial["model"] == sha(tag + "/model.safetensors") == rec["model"]
        assert trial["route"] == sha(path + "/route.json") and rec["best"] == trial["setting"]
        assert rec["trials"][rec["best"]]["score"] == trial["score"]
        assert rec["validation"] == plan["validation"]
        for s, digest in zip(STYLES, rec["records"], strict=True):
            assert digest == sha(path + "/val/" + s + "/manifest.json")
        assert all(cases[r["style"], r["split"]] == r for r in cfg["sources"])
        settings[tag] = dict(
            best=get(tag + "/best"),
            trials=rec["trials"],
            training={k: v for k, v in cfg.items() if k != "sources"},
        )
    styles = {}
    for style, row in doc["style"].items():
        path = f"solo-mix/{style}"
        alt = get("solo-test/" + style + "/manifest")
        note = get(path + "/manifest")
        assert alt["source"] == cases[style, "test"] and alt["model"] == plan["model"]
        assert note["route"] == doc["route"]
        assert note["restored"] == sha("solo-test/" + style + "/manifest.json")
        assert note["forward"] == sha("interactions-test/" + style + "/manifest.json")
        assert not (set(note["chars"]) & set(plan["validation"]))
        assert note["inverse"] == alt["indices"]
        assert row["selected"] == sum(note["chosen"])
        font = note["fonts"]["named"]
        assert sha(path + "/" + font["path"]) == font["sha"] == row["font"]
        assert sha(path + "/audit.npz") == row["audit"]
        chosen = []
        for i, mode in enumerate(note["chosen"]):
            if mode:
                c = note["chars"][i]
                assert i in alt["indices"] and c not in note["notes"][i]["ports"][0]["examples"]
                chosen.append(c)
        styles[style] = dict(
            chosen="".join(chosen),
            provenance=sha(path + "/manifest.json"),
            data={p: cases[style, p] for p in ["train", "val", "test"]},
        )
    if (folder / "solo-drift.json").exists():
        audit = get("solo-drift")
        for k, rec in audit.items():
            assert rec["model"] == decision["validation"][k]["model"]
            for s, res in rec["validation"].items():
                assert res["data"] == cases[s, "val"]["sha"]
            settings[k]["stability"] = rec
    extra = {}
    for tag in ("solo-short", "solo-wide", "solo-no-pressure"):
        if not (folder / tag / "drift.json").exists():
            continue
        cfg = get(tag + "/config")
        best = get(tag + "/best")
        audit = get(tag + "/drift")[tag]
        assert audit["model"] == sha(tag + "/model.safetensors")
        assert all(cases[r["style"], r["split"]] == r for r in cfg["sources"])
        assert audit["best"] == best["step"] and audit["last"] == cfg["steps"]
        for key in ["seed", "lr", "limit", "steps", "weights", "batch", "hidden", "check"]:
            assert cfg[key] == settings["solo"]["training"][key]
        assert "rays" in cfg if tag != "solo-short" else "rays" not in cfg
        assert cfg["model"]["limit"] == (16 if tag == "solo-wide" else 10)
        assert cfg["projection"] == (0 if tag == "solo-no-pressure" else 0.19)
        for s, res in audit["validation"].items():
            assert res["data"] == cases[s, "val"]["sha"]
        extra[tag] = dict(
            best=best,
            stability=audit,
            training={k: v for k, v in cfg.items() if k != "sources"},
        )
    result = dict(selection=decision, settings=settings, letters=styles, results=doc)
    if extra:
        result["supplemental"] = extra
    return result
