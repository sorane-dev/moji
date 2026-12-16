"""A shared, deliberately narrow BookBar trial across cuts and output formats.

This is an inspection candidate, not a font release. Read engine stamps,
local counter geometry and pair evidence. Never choose two different
policies for two cuts of the same root. Preserve all old alerts in the
report, including the count convention that conflicts with a real join.
"""

import argparse
import json
from collections import Counter, defaultdict

from finish_plan import flags, identity, pairs
from sources import hash_of

from . import BASE, FACES, HOME, pack, read, require, stream
from .survey import VOLUMES

FORMS = ("ttf", "otf")
PASSAGE = 1000 / 128
SUB = HOME / "plans"


def merge_only(value, room):
    """The only exception to the white count rule. The chosen bar
    separates two retained regions, and the union contains every old white
    pixel, including all pixels in every other enclosed region."""
    info = value["change"]
    if (
        value["state"] != "join"
        or len(info["joined"]) != 1
        or len(value["before"]) != len(value["after"]) + 1
    ):
        return False
    if any(info[k] for k in ("new", "lost", "split")):
        return False
    keep = info["joined"][0]
    spots = []
    seen = set()
    for i, j, n in info["pairs"]:
        x, y, u, v, total = value["before"][i - 1]
        if total != n or i in seen:
            return False
        seen.add(i)
        if j == keep:
            spots.append(((x + u) * 500 / 24, (y + v) * 500 / 24))
    if len(seen) != len(value["before"]) or len(spots) != 2:
        return False
    left, top, right, bottom = room["white"]
    if not all(left <= x <= right and top <= y <= bottom for x, y in spots):
        return False
    a, b = sorted(y for x, y in spots)
    return a < room["ink_bottom"] - room["cues"][4] and b > room["ink_bottom"]


def check_paper(record, room, reason):
    safe = False
    for form, raw in record.items():
        d = raw["joint"]
        t = d["24"]
        can = merge_only(t, room)
        if form == "engine":
            safe = can
        if t["state"] != "stable" and not can:
            reason.add("local24")
        if any(
            status not in ("stable", "join") for status in d["smallLevels"].values()
        ):
            reason.add("threshold24")
    return safe


def guard(engine, marks):
    # A surrogate at 128 ppem identifies letters worth trying. Use the
    # read-back outline for final width tests. All comparisons are in 1000/em.
    for room in engine.values():
        if len(room) != 1:
            marks.add("multiple")
        for item in room.values():
            trial = item["proposals"][1]["report"]
            if trial["decision"] != "Changed":
                marks.add("kept")
            if trial["before"]["diameter"] >= PASSAGE:
                marks.add("alreadyOpen")
            if trial["after"]["diameter"] < PASSAGE:
                marks.add("stillNarrow")


def check_proof(case, marks):
    improved = set()
    for outcome in case["measure"].values():
        a, b = outcome["original"], outcome["joint"]
        if a["diameter"] >= PASSAGE:
            marks.add("alreadyOpen")
        if b["limit"] != "neck" or b["diameter"] < PASSAGE:
            marks.add("stillNarrow")
    for k, v in case["audit"].items():
        c = v["joint"]
        if c["added"]:
            marks.add("newProofAlert")
        if any(r["kind"] == "new_counters" for r in c["resolved"]):
            improved.add(k)
    return improved


def pair_alerts(face, notes):
    for fmt in FORMS:
        data = read(HOME / f"proofs/pairs-{face}-{fmt}.json")
        for r in data["pairs"]:
            if not r["codes"]:
                continue
            x, y = r["diff"]["original"]
            q, w = r["diff"]["joint"]
            if (x > 0 and q == 0) or q < 128 <= x or w < 32 <= y:
                for gid in r["gids"]:
                    name = data["ids"].get(str(gid))
                    if name in notes:
                        notes[name].add("smallPair")


def engine_check(face, notes, windows):
    folder = BASE / "audit/next"
    base = "current" if face == "Regular" else face.lower()
    label = "book-bar" + ("" if face == "Regular" else "-" + base)
    paths = folder / base, folder / label
    a, b = [read(p / "quality_drawing.json") for p in paths]
    for attr in (
        "glyph_count",
        "part_profile",
        "mincho_params",
        "gothic_params",
        "references",
    ):
        require(a[attr] == b[attr], f"changed {attr}")
    for x, f in ((a, "Original"), (b, "BookBar")):
        require(
            x["optical"] == {"weight": face, "finish": f, "response": "Balanced"}
            and x["finish_plan"] is None
            and x["compiled"] is None,
            "unexpected drawing",
        )
    rows = tuple(
        {r["name"]: r for r in stream(p / "quality_glyphs.jsonl") if r["name"] in notes}
        for p in paths
    )
    stamps, ending = [read(p / "quality_stamps.json") for p in paths]
    require(stamps.keys() == ending.keys(), "different stamp manifests")
    changed = {n for n, v in ending.items() if v and v["changed"]}
    require(changed <= notes.keys(), "unexpected root")
    for n in ending:
        require(ending[n]["input"] == stamps[n]["input"], f"changed input {n}")
    for n in notes:
        x, y = [g[n] for g in rows]
        require(identity(x) == identity(y), "changed reference")
        status = flags(x, y, False)
        windows[n]["warnings"] = sorted(status)
        if "white24" in status and windows[n]["merger"]:
            status.remove("white24")
        notes[n].update(status)
        if n not in changed:
            notes[n].add("kept")
    r, s = [pairs(p) for p in paths]
    require(r.keys() == s.keys(), "different IVS")
    for key, old in r.items():
        new = s[key]
        for k in ("mincho_confused", "mincho_collapsed"):
            if new[k] == "true" and old[k] == "false":
                for n in (key[3], key[6]):
                    if n in notes:
                        notes[n].add(k)
    return {
        "format": 1,
        "optical": b["optical"],
        "allow": {n: ending[n]["proposal"] for n in sorted(changed)},
    }


def propose(folder):
    inventory = read(HOME / "inventory.json")
    cases = {
        n: z
        for d in inventory["volumes"].values()
        for n, z in d["cases"].items()
        if "cuts" in z
    }
    notes = {n: set() for n in cases}
    records = {}
    gains = defaultdict(list)
    plans = {}
    for n, c in cases.items():
        guard(c["cuts"], notes[n])
    for face in FACES:
        paper = read(HOME / f"paper/{face}.json")
        details = {
            fmt: {
                n: r
                for v in VOLUMES
                for n, r in read(HOME / f"proofs/{face}-{fmt}-{v}.json")[
                    "details"
                ].items()
            }
            for fmt in FORMS
        }
        observations = {}
        for n, z in cases.items():
            room = next(iter(z["cuts"][face].values()))["room"]
            can = check_paper(paper[n], room, notes[n])
            improved = set.intersection(
                *(check_proof(details[fmt][n], notes[n]) for fmt in FORMS)
            )
            if improved:
                gains[n].append(face)
            observations[n] = {"merger": can, "both": sorted(map(int, improved))}
        pair_alerts(face, notes)
        plans[face] = engine_check(face, notes, observations)
        records[face] = observations
    for n, reasons in notes.items():
        if n not in gains:
            reasons.add("noSharedRepair")
    chosen = sorted(n for n in notes if not notes[n])
    print("selected", chosen)
    print("held", Counter(s for r in notes.values() for s in r))
    folder.mkdir(exist_ok=True, parents=True)
    hashes = {}
    for face, s in plans.items():
        s["allow"] = {n: s["allow"][n] for n in chosen}
        target = folder / f"{face}.json"
        target.write_text(
            json.dumps(s, indent=1, sort_keys=True, ensure_ascii=False) + "\n"
        )
        hashes[face] = hash_of(target)
    report = {
        "units": 1000,
        "passage": PASSAGE,
        "chosen": chosen,
        "decision": {k: sorted(v) for k, v in notes.items()},
        "data": records,
        "plans": hashes,
        "model": inventory["model"],
    }
    (folder / "reasons.json").write_text(pack(report) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.parse_args()
    propose(SUB)
