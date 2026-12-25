"""Joint audit of terminal, stem, bridge, one-stroke and extent hypotheses.

Retain the rejected variants too. Evaluation appears after the pre-screened
experiments have been frozen, so this is a stress test, not a fresh holdout.
"""

import argparse
import tempfile
from collections import Counter
from pathlib import Path
from time import monotonic

import numpy as np
from browser_audit import draw
from canvas_fit import SIZES as WEB
from canvas_fit import chrome, images
from canvas_study import UNSEEN
from catalogue_quality import FACES, baseline, config, differences, execute
from comparison import read
from continuum_data import EXTERNAL
from fidelity import Master
from grid_data import UNTOUCHED
from identity import rivals
from metrics import iou, save_json
from outline import compile_otf
from prepare import digest
from quality import SIZES, metrics
from scale_data import INTERMEDIATE, teach
from style_review import STYLES
from terminal_data import source

LOCATIONS = {
    "terminal": "terminals/combined",
    "join": "joins/mean-variants",
    "stem": "stems/angles-union",
    "append": "pen/proof",
    "extent": "extent/paired-variants",
}
SCALES = (*SIZES, *INTERMEDIATE, *UNTOUCHED, *EXTERNAL)
VIEW = (*WEB, *UNSEEN)


def style_id(style):
    return "gothic" if style[1] else str(style[0])


def fields(root, groups):
    return {k: digest(root / LOCATIONS[k] / "proposals.json") for k in groups}


def entries(root, groups):
    marked = []
    for kind in groups:
        doc = read(root / LOCATIONS[kind] / "proposals.json")
        for row in doc["items"]:
            if row.get("approved", False):
                raise ValueError("expected tentative proposal")
            strong = (
                row["group"] == "agree"
                if kind == "terminal"
                else row["strong"] and row["group"] in ("stable", "changes")
            )
            info = {
                k: row[k]
                for k in (
                    "id",
                    "original",
                    "candidate",
                    "prior",
                    "new",
                    "group",
                    "master",
                    "cursive",
                    "stable",
                    "faces",
                    "transfer",
                    "score",
                )
            }
            info.update(
                kind=kind, qualified=strong and not row["cursive"], approved=False
            )
            if kind == "terminal":
                info["prior"] = [info["prior"]]
            marked.append(info)
    return marked


def checks(rows):
    active = [r for r in rows if r["qualified"]]
    for kind in sorted({r["kind"] for r in rows}):
        part = [r for r in active if r["kind"] == kind]
        print(
            kind,
            len(part),
            {
                s: sum(v["gates"][s] for v in part)
                for s in (
                    "legacy",
                    "mincho",
                    "gothic",
                    "all",
                    "identity",
                    "transfer",
                    "invariant",
                    "retained",
                )
            },
            flush=True,
        )


def assess_family(items, labels, deps):
    current = {r["id"]: r for r in labels["rows"]}
    lines = [(r["id"], r["candidate"]) for r in items]
    report = execute(lines, deps)
    for item, edited in zip(items, report["rows"], strict=True):
        original = current[item["id"]]
        if original["program"] != item["original"]:
            raise ValueError("catalogue mismatch")
        item["variation"] = differences(original, edited)


def compare_region(reference, trial, proposed, before_out, after_out):
    state = {
        "different": [],
        "lost": [],
        "overflow": [],
        "penalty": [],
        "new_gap": [],
        "fall": [],
        "deltas": {},
    }
    for s in trial:
        change = metrics(trial[s], proposed[s])
        if change["lost"]:
            state["lost"].append(s)
        if change["changed"]:
            state["different"].append(s)
        if before_out[s] or after_out[s]:
            state["overflow"].append(s)
        if reference is not None:
            a = metrics(reference[s], trial[s])
            b = metrics(reference[s], proposed[s])
            delta = b["iou"] - a["iou"]
            state["deltas"][str(s)] = delta
            if delta < -1.0e-10:
                state["fall"].append(s)
            if b["lost"] > a["lost"]:
                state["new_gap"].append(s)
            if b["changed"] > a["changed"]:
                state["penalty"].append(s)
    return state


def inspect_views(items, tag, ref, masks, over, *, structure=None):
    for j, r in enumerate(items):

        def select(source, k):
            return {s: t[k] for s, t in source.items()}

        def overflow(k):
            return {s: k + 1 in t for s, t in over.items()}

        r.setdefault("independent", {})[tag] = compare_region(
            select(ref, j) if ref is not None else None,
            select(masks, 2 * j),
            select(masks, 2 * j + 1),
            overflow(2 * j),
            overflow(2 * j + 1),
        )
        if structure is not None:
            from regional_topology import support

            data = r["independent"][tag]
            data.update(unsupported=[], restored=[])
            for size in data["different"]:
                ok, better = support(
                    structure[size][j], masks[size][2 * j], masks[size][2 * j + 1]
                )
                if not ok:
                    data["unsupported"].append(size)
                if better:
                    data["restored"].append(size)


def identity_check(items, teacher, masks):
    ids = [r["master"] for r in items]
    for s in SIZES:
        reference = teach(teacher, s)
        candidates = masks[s]
        result = list(rivals(reference, candidates, np.repeat(ids, 2)))
        for j, item in enumerate(items):
            margins = []
            for k in (2 * j, 2 * j + 1):
                other, quality, _ = result[k]
                score = iou(reference[ids[j]], candidates[k])
                margins.append({"rival": teacher.ids[other], "margin": score - quality})
            item.setdefault("identity", {})[str(s)] = margins


def inspect(root, items, folder, *, regional=False):
    rows, definitions, deps, font = source(root, "gj")
    if any(
        r["original"] != definitions[r["master"]] or r["id"] != rows[r["master"]]["id"]
        for r in items
    ):
        raise ValueError("invalid local master id")
    lines = [t for item in items for t in (item["original"], item["candidate"])]
    source_rows = [rows[i["master"]] for i in items]
    teacher = Master(font, source_rows)
    ref = {s: teach(teacher, s) for s in SCALES}
    unique = list(dict.fromkeys(i["master"] for i in items))
    web, clip = images(Master(font, [rows[i] for i in unique]), "gj", VIEW)
    if any(clip.values()):
        raise ValueError("clipped master")
    web = {s: v[[unique.index(i["master"]) for i in items]] for s, v in web.items()}
    for style in STYLES:
        key = style_id(style)
        payload = {
            "glyphs": lines,
            "dependencies": deps,
            "weight": style[0],
            "gothic": style[1],
        }
        path = folder / f"{key}-paired.otf"
        masks, _, over = compile_otf(payload, SCALES, font_output=path)
        inspect_views(
            items,
            key,
            ref if key == "400" else None,
            masks,
            over,
            structure=ref if regional else None,
        )
        ink, outside = draw(path.read_bytes(), len(lines), VIEW, chrome())
        inspect_views(
            items,
            "chrome_" + key,
            web if key == "400" else None,
            ink,
            outside,
            structure=web if regional else None,
        )
        if key == "400":
            identity_check(items, Master(font, rows), masks)
        print(key, len(items), flush=True)


def decide(r):
    variation = r["variation"]
    flags = {k: variation[k]["safe"] for k in FACES}
    legacy = variation["legacy"]
    flags["legacy"] &= (
        legacy["iou"] > 0 and legacy["before"] == legacy["after"] == "HighConfidence"
    )
    flags["mincho"] &= variation["mincho"]["iou"] >= 0
    flags["all"] = all(flags[k] for k in FACES)
    flags["identity"] = set(r["identity"]) == set(map(str, SIZES)) and all(
        pair[1]["margin"] > 0 for pair in r["identity"].values()
    )
    tests = r["independent"]
    styles = set(map(style_id, STYLES))
    if (
        set(tests) != styles | {"chrome_" + k for k in styles}
        or set(r["transfer"]) != styles
        or set(r["faces"]) != styles
        or set(tests["400"]["deltas"]) != set(map(str, SCALES))
        or set(tests["chrome_400"]["deltas"]) != set(map(str, VIEW))
    ):
        raise ValueError("incomplete proposal review")
    flags["invariant"] = (
        r["stable"]
        and all(not s["changed"] for s in r["transfer"].values())
        and all(not row["different"] for row in tests.values())
    )
    flags["transfer"] = (
        all(not a["lost"] and not a["clipped"] for a in r["transfer"].values())
        and min(r["transfer"]["400"]["deltas"]) >= 0
        and all(
            not any(a[k] for k in ("lost", "overflow", "penalty", "new_gap", "fall"))
            for a in tests.values()
        )
    )
    flags["retained"] = r["qualified"] and all(flags.values())
    return flags


def settings(root, groups):
    return {
        "controls": config(),
        "sources": fields(root, groups),
        "transfer": list(SCALES),
        "version": 2,
        "browser": list(VIEW),
        "primary": list(SIZES),
    }


def run(root, dest, groups):
    start = monotonic()
    path = root / "catalogue" / dest
    path.mkdir(exist_ok=False)
    labels = baseline(root)
    options = entries(root, groups)
    if not options:
        raise ValueError("empty proposal set")
    print("programs", len(options), Counter(r["kind"] for r in options), flush=True)
    assess_family(options, labels, None)
    if len(options) <= 192:
        inspect(root, options, path, regional=dest == "complete")
    else:
        # Each OTF contains two versions per row. Bound the Chrome canvas
        # height and keep the negative identity controls at all 2,709 glyphs.
        for j in range(0, len(options), 192):
            with tempfile.TemporaryDirectory(dir=path) as bundle:
                inspect(
                    root,
                    options[j : j + 192],
                    Path(bundle),
                    regional=dest == "complete",
                )
            print("rendered", min(j + 192, len(options)), len(options), flush=True)
    for r in options:
        r["gates"] = decide(r)
    save_json(
        path / "controls.json", {"inputs": settings(root, groups), "cases": options}
    )
    checks(options)
    print(
        "retained",
        [r["id"] for r in options if r["gates"]["retained"]],
        round(monotonic() - start, 2),
        flush=True,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("dest", choices=("first", "lines", "all", "recheck", "complete"))
    p.add_argument("groups", nargs="+", choices=LOCATIONS)
    a = p.parse_args()
    run(a.root, a.dest, a.groups)
