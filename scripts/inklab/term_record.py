"""Cross-check displacements, the cap datasets and reprinted local fields."""

import json
from pathlib import Path

import numpy as np

from cap_book import RECIPES as CAP
from cap_prints import SIZE, RX
from cap_task import DEVREF
from joined_record import grouped
from kana_data import PANEL, QUERY
from kana_fit import KANA
from kana_lens import stamps
from panel_context import PLATES
from panel_record import editions
from term_data import TRAIN, VALID
from term_book import RECIPES as MOVE
from sources import hash_of


def record(root, take, ledger):
    term = take("terminal/examples")
    motion = take("terminal/motion")
    tips = take("tips/contacts")
    check = take("tips/evaluation")
    assert motion["features"] == hash_of(root / "terminal/examples.json")
    assert motion["sources"] == term["source"] == hash_of(root / "kana-cubic/splines.json")
    assert term["engine"] == stamps()
    assert term["letters"] == tips["splits"] == dict(train=TRAIN, validation=VALID, query=QUERY)
    assert term["faces"] == tips["panel"] == PANEL["train"]
    assert term["sequence"] == tips["characters"] == KANA and len(TRAIN + VALID + QUERY) == len(
        set(TRAIN + VALID + QUERY)
    ) == len(KANA)
    assert check["data"] == hash_of(root / "tips/contacts.json")
    assert check["scales"] == hash_of(root / "tips/scale.npz")
    assert tips["source"] == hash_of(root / "kana/ink.npy")
    assert tips["extract"] == hash_of(Path(__file__).with_name("cap_survey.py"))
    assert max(check["parity"].values()) < 2e-4
    assert term["archive"] == hash_of(root / "terminal/examples.npz")
    assert tips["table"] == hash_of(root / "tips/contacts.npz")
    assert motion["motion"] == hash_of(root / "terminal/motion.npz")
    with np.load(root / "tips/contacts.npz") as z:
        a, b = z["pairs"].T
        faces, letters = z["labels"].T
        assert (letters[a] == letters[b]).all() and (faces[a] != faces[b]).all()
    reports = {}
    for kind, nets in [("terminal", motion["runs"]), ("tips", check["models"])]:
        block = reports[kind] = {}
        for name in nets:
            prefix = kind + "/" + name + "/"
            cfg = take(prefix + "config")
            best = take(prefix + "best")
            history = [
                json.loads(x) for x in (root / prefix / "log.jsonl").read_text().splitlines()
            ]
            assert (
                best == max(history, key=lambda q: q["score"])
                and history[-1]["step"] == cfg["steps"]
            )
            source = hash_of(root / prefix / "model.safetensors")
            if kind == "terminal":
                assert cfg["source"] == motion["features"]
                assert source == nets[name]["source"] and best["step"] == nets[name]["step"]
            else:
                assert cfg["model"] == hash_of(Path(__file__).with_name("cap_net.py"))
                assert cfg["source"] == check["data"] and source == nets[name]
                assert cfg["validation"] == DEVREF and not set(DEVREF) & set(QUERY + VALID)
            block[name] = dict(config=cfg, best=best)
    out = dict(
        samples=term["sets"], motion=motion, contacts=tips, inference=check, runs=reports, panels={}
    )
    for split in ("val", "test", "final"):
        metadata = ledger["panels"][split]
        study = out["panels"][split] = {}
        for kind, modes in (("terminal", MOVE), ("caps", CAP)):
            tests = [(name, opt[0]) for name, opt in modes.items() if name != opt[0]]
            measured = {}
            books = {}
            local = {}
            placements = {}
            for ref in PLATES:
                book, report = editions(
                    root, take, split, ref, ["base", *modes], kind, metadata["plan"]
                )
                books[ref] = book["edition"]
                assert (
                    book["estimates"]["base"]
                    == metadata["gentle"]["books"][ref]["estimates"]["base"]
                )
                assert all(report[k] == v for k, v in ledger["judges"].items())
                if kind == "caps":
                    u = take("panel-" + split + "/" + ref + "-caps/tips")
                    assert u["faces"] == PANEL[split] and u["size"] == SIZE and u["side"] == RX
                    assert u["edition"] == books[ref]
                    if ref == "kanji":
                        for k, t in modes.items():
                            assert book["estimates"][k] == book["estimates"][t[0]]
                        continue
                    local[ref] = u["summary"]
                    placements[ref] = dict(
                        accepted={k: sum(t["edits"] for t in v) for k, v in u["proposals"].items()},
                        selected={
                            k: sum(t["letters"] for t in v) for k, v in u["proposals"].items()
                        },
                        registered={
                            k: sum(t["paired"] for t in u["inventory"] if t["policy"] == k)
                            for k in ("separate", "openings")
                        },
                        detected={
                            k: sum(t["strokes"] for t in u["inventory"] if t["policy"] == k)
                            for k in ("separate", "openings")
                        },
                    )
                    if ref == "both":
                        tests.extend([("plain", "near"), ("form", "plain"), ("form", "near")])
                measured[ref] = {
                    m: {**report["groups"][m], **report["audit_groups"][m]} for m in modes
                }
            study[kind] = dict(
                books=books, active=list(measured), overall=grouped(measured, modes, tests)
            )
            if kind == "caps":
                study[kind].update(registered=placements, crops=grouped(local, modes, tests))
        # The no-intervention anchors agree at each reference set.
        for ref in PLATES:
            a = take(f"panel-{split}/{ref}-terminal/summary")
            b = take(f"panel-{split}/{ref}-caps/summary")
            c = take(f"panel-{split}/{ref}-joined/summary")
            for policy in ("separate", "openings"):
                assert a["metrics"][policy] == b["metrics"][policy] == c["metrics"][policy]
    if (root / "tips/specimen.json").exists():
        from kana_data import files

        plate = take("tips/specimen")
        facefiles = files(root)
        for k, v in plate["sources"].items():
            assert (
                hash_of((root / "panel-test/both-caps" / k) if k.endswith(".otf") else facefiles[k])
                == v
            )
        assert plate["references"] == PLATES["both"] and plate["letter"] in QUERY
        assert all(v[0] == plate["witness"] for v in plate["focus"]["sources"])
        assert plate["sha"] == hash_of(Path("presets/ink-lab/endings.png"))
        out["specimen"] = plate
    return out
