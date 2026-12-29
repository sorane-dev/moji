"""Audit the installed Regular proof against the published preview and its sources."""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import bunsen_candidates as build
import cv2
import freetype as ft
import numpy as np
from bunsen_gothic import proof_metrics as pm
from bunsen_gothic import proof_positions
from bunsen_gothic import static_proof as proof
from bunsen_gothic.gothic_quality import components, render
from bunsen_gothic.gothic_style import complexity
from bunsen_gothic.gothic_variants import gap, problem
from duo_otc import digest, require
from fontTools.ttLib import TTFont
from mincho_quality import PHASES, reference
from pan_plan import FILES

DATA = Path(__file__).resolve().parents[2] / "docs/bunsen-1.0"
GJ_OLD = "BunsenGothic-0.9.0-GJ"
GJ_NEW = "acgjm-20260818-style-transfer"
# Preserve all 528 original observations, including controls that needed a
# correction. Exclude promoted controls from the untouched count.
REVIEWED_CONTROLS = {
    **{(1, k): 8 for k in (4680, 4853, 4936, 8437)},
    **{(1, k): 9 for k in (1300, 1511, 1969, 3189, 3425, 6150, 8281, 9206, 9238)},
}


def rows(name):
    with (DATA / f"gothic-{name}.tsv").open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream, delimiter="\t"))


def table(folder, name, fields, contents):
    with (folder / f"{name}.tsv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(fields)
        writer.writerows(contents)


def original(archive, name, expected=None):
    with ZipFile(BytesIO(archive)) as z:
        (path,) = [p for p in z.namelist() if Path(p).name == name]
        data = z.read(path)
    if expected:
        require(sha256(data).hexdigest() == expected, f"Wrong {name}")
    return ft.Face.from_bytes(data)


def jis_and_anchors(before, after, raw, ipaex, out):
    jis = pm.jis(before, after, ipaex)
    table(out, "jis", ("char", "gid", "before", "after"), jis)
    require(len(jis) == 6355, "Incomplete JIS set")
    require(sum(r[2] for r in jis) == 6246, "Unexpected JIS baseline")
    require(sum(r[3] for r in jis) >= 6337, "JIS regression against IPAex")
    require(all(not was or now for _, _, was, now in jis), "Lost IPAex match")
    anchors = defaultdict(list)
    for r in rows("anchors"):
        c = r["char"]
        gid = int(r["gid"])
        require(before.get_char_index(ord(c)) == gid, f"Wrong default for {c}")
        anchors[c, gid].append(tuple(float(r[key]) for key in ("x1", "y1", "x2", "y2")))
    require(
        len(anchors) == 33 and sum(map(len, anchors.values())) == 112,
        "Unexpected anchor set",
    )
    for (c, gid), points in anchors.items():
        require(
            pm.connections(before, gid, points) == (len(points) * 10, 0),
            f"Unexpected input contact for {c}",
        )
        for f, k in ((after, gid), (raw, gid), (ipaex, ipaex.get_char_index(ord(c)))):
            require(
                pm.connections(f, k, points) == (0, 0),
                f"Contact or missing anchor for {c}",
            )
    return {
        "before": sum(r[2] for r in jis),
        "after": sum(r[3] for r in jis),
        "different": "".join(c for c, _, _, same in jis if not same),
        "anchors": 112,
    }


def variants(before, after, raw, pairs, edits, out, prefix=""):
    affected = [(i, j) for i, j in pairs if i in edits or j in edits]
    for i, j in affected:
        distances = [gap(render(f, i), render(f, j)) for f in (raw, before, after)]
        require(not problem(*distances), f"Collapsed variant pair {i}, {j}")
    scores, worse = pm.variants(pairs, before, after, edits, PHASES)
    table(
        out,
        prefix + "variants",
        ("group", "px", "cut", "tested", "before", "after", "new"),
        (
            (*key, d["tested"], d["before"], d["after"], d["new"])
            for key, d in sorted(scores.items())
        ),
    )
    table(out, prefix + "new-ties", ("gid1", "gid2", "px", "dx", "dy", "cut"), worse)
    require(not worse, "New grayscale or binary variant tie")
    return {
        "pairs": len(pairs),
        "affected": len(affected),
        "new_by_threshold": dict(Counter(cut for *_, cut in worse)),
    }


def gj_variants(before, after, raw, edits, sources, out):
    """GJ has no MJ IVS groups. Include similar forms and check all edited GIDs for ties."""
    ids = {k for k, row in sources.items() if row["gj_name"].startswith("GJ")}
    require(len(ids) == 9420 and edits.keys() <= ids, "Unexpected GJ selection")
    related = set()
    for f in (raw, before, after):
        related.update(pm.similar_pairs(f, ids, edits))
    ties = pm.tied_pairs(after, ids, edits, PHASES)
    # Earlier proofs already exposed these close forms. Keep checking them
    # even if a correction moves the pair below the similarity threshold.
    retained = set()
    for row in rows("pairs"):
        i, j = int(row["gid1"]), int(row["gid2"])
        require(
            i < j
            and {i, j} <= ids
            and (i in edits or j in edits)
            and row["id1"] == sources[i]["gj_name"]
            and row["id2"] == sources[j]["gj_name"]
            and (i, j) not in retained,
            f"Bad GJ pair {i}, {j}",
        )
        retained.add((i, j))
    require(len(retained) == 1735, "Incomplete GJ pair set")
    pairs = sorted(related | ties | retained)
    table(
        out,
        "gj-pairs",
        ("gid1", "gid2", "similar", "tied", "retained"),
        (
            (i, j, int((i, j) in related), int((i, j) in ties), int((i, j) in retained))
            for i, j in pairs
        ),
    )
    result = variants(before, after, raw, pairs, edits, out, "gj-")
    result.update(similar=len(related), tied=len(ties), retained=len(retained))
    return result, pairs


def conditions(before, after, raw, edits, out):
    """Compare all reviewed slots with IPAmj / acgjm. The priority sets overlap both rounds 2 and 3."""
    counters = {(r["face"], int(r["gid"])): r for r in rows("counters")}
    sources = {("GJ", int(r["gid"])): r for r in rows("gj-source")}
    priority = counters.keys() | sources.keys()
    require(
        (len(counters), len(sources), len(priority)) == (92, 27, 117),
        "Unexpected review sets",
    )
    stats = []
    screens = []
    totals = defaultdict(lambda: np.zeros((2, len(pm.TEXT) + 2), dtype=int))
    for idx, tag in enumerate(proof.FACES):
        for gid, edit in edits[idx].items():
            key = tag, gid
            for selection in (counters, sources):
                if key in selection:
                    require(selection[key]["id"] == edit.name, "Mismatched review ID")
            mask = render(raw[idx], gid)
            white = reference(raw[idx], gid)
            black = components(mask, False)
            trials = [{}, {}]
            values = [
                pm.retained(render(f, gid), white, black, f, gid, PHASES, details=t)
                for f, t in zip((before[idx], after[idx]), trials, strict=True)
            ]
            if white.count:
                for size in pm.TEXT:
                    for (dx, dy), a, b in zip(
                        PHASES, trials[0][size], trials[1][size], strict=True
                    ):
                        screens.append(
                            (tag, gid, edit.stage, size, dx, dy, white.count, *a, *b)
                        )
            totals[f"round{edit.stage}"] += values
            if key in priority:
                totals["priority"] += values
            if key in priority or edit.stage in (3, 5, 6, 7, 8, 9, 10):
                require(values[1][:2] == [0, 0], f"Unresolved black area at {key}")
            if edit.stage >= 9:
                require(
                    values[1][2] <= values[0][2] and not any(values[1][3:7]),
                    f"Counter regression in GJ stroke pass at {key}",
                )
            stats.append(
                [
                    tag,
                    gid,
                    edit.name,
                    edit.stage,
                    int(key in priority),
                    *values[0],
                    *values[1],
                ]
            )
    require(sum(r[4] for r in stats) == len(priority), "Missing priority glyphs")
    fields = ["lost", "joined_pairs", *(f"white_{s}" for s in pm.TEXT)]
    table(
        out,
        "regions",
        [
            "face",
            "gid",
            "id",
            "round",
            "priority",
            *(f"{p}_{k}" for p in ("before", "after") for k in fields),
        ],
        stats,
    )
    table(
        out,
        "screen",
        [
            "face",
            "gid",
            "round",
            "px",
            "dx",
            "dy",
            "counters",
            *(
                f"{version}_{label}"
                for version in ("before", "after")
                for label in ("filled", "unmatched", "merged")
            ),
        ],
        screens,
    )
    details = []
    for _, gid in sorted(sources):
        for version, f in (("before", before[1]), ("after", after[1])):
            for row in pm.source_check(raw[1], gid, f, gid):
                details.append([gid, version, *row])
                if version == "after":
                    require(
                        not (row[2] and (row[3] or row[4])),
                        f"Residual joint warning GJ {gid}",
                    )
    table(
        out,
        "source",
        [
            "gid",
            "version",
            "px",
            "position",
            "black_lost",
            "white_lost",
            "white_merged",
            "iou",
        ],
        details,
    )
    return {
        name: [dict(zip(fields, map(int, vals), strict=True)) for vals in counts]
        for name, counts in totals.items()
    }


def mixed(before, after, out):
    samples = []
    summary = {}
    cases = rows("mixed")
    require(len(cases) == 16, "Unexpected mixed set")
    for version, faces in (("before", before), ("after", after)):
        widths = []
        inks = []
        for r in cases:
            mj, gj = int(r["mj_gid"]), int(r["gj_gid"])
            a, b = [pm.style(f, k) for f, k in zip(faces, (mj, gj), strict=True)]
            samples.append([mj, gj, version, *a, *b])
            widths.append(abs(a[0] - b[0]))
            inks.append(abs(a[1] - b[1]))
        summary[version] = {
            "same_width": widths.count(0),
            "max_width": max(widths),
            "max_ink": round(max(inks), 4),
        }
    table(
        out,
        "mixed",
        [
            "mj",
            "gj",
            "version",
            *(f"{p}_{k}" for p in ("mj", "gj") for k in ("width", "ink", "tight")),
        ],
        samples,
    )
    require(
        summary["after"]["max_width"] <= 0.25 and summary["after"]["max_ink"] < 1.21,
        "Mixed-face width or ink regression",
    )
    return summary


def control(before, after, raw, edits, sources, out):
    sets = defaultdict(list)
    selection = rows("control")
    reviewed = Counter()
    seen = set()
    checks = []
    for r in selection:
        group = r["cohort"]
        i = int(group.startswith("gj"))
        gid = int(r["gid"])
        key = i, gid
        edit = edits[i].get(gid)
        require(key not in seen, "Duplicate control")
        require(
            (edit.stage if edit else None) == REVIEWED_CONTROLS.get(key),
            f"Unexpected control review {key}",
        )
        if edit:
            reviewed[group] += 1
        seen.add(key)
        src = sources[i][gid]
        tier = {
            "gj-old": GJ_OLD,
            "gj-transfer": GJ_NEW,
            "ipaex": "tier1_ipaex",
            "mj": "tier2_ipamj_gothic",
        }[group]
        require(
            src["sequences" if i else "codes"] == r["sequence"]
            and src["source" if i else "tier_v022"] == tier,
            "Wrong control source",
        )
        ref = render(raw[i], gid)
        a = render(before[i], gid)
        b = render(after[i], gid)
        require(
            np.array_equal(a, b) == (edit is None)
            and int(r["perimeter"]) == complexity(ref),
            f"Unexpected control {key}",
        )
        black, joined, *white = pm.retained(
            a, reference(raw[i], gid), components(ref, False), before[i], gid, PHASES
        )
        width, ink, tight = pm.style(before[i], gid)
        sets[group].append((black, joined, width, ink, tight))
        checks.append(
            [
                group,
                r["third"],
                gid,
                edit.stage if edit else "",
                black,
                joined,
                width,
                ink,
                tight,
                *white,
            ]
        )
    require(
        REVIEWED_CONTROLS.keys() <= seen
        and {k: len(v) for k, v in sets.items()}
        == {"ipaex": 78, "mj": 150, "gj-old": 150, "gj-transfer": 150},
        "Wrong control set",
    )
    table(
        out,
        "control",
        [
            "cohort",
            "third",
            "gid",
            "edited_in_round",
            "lost",
            "joined_pairs",
            "width",
            "ink",
            "tight",
            *(f"white_{s}" for s in pm.TEXT),
        ],
        checks,
    )
    results = {}
    for key, values in sets.items():
        a, b, c, d, e = np.array(values).T
        results[key] = {
            "checked": len(a),
            "unchanged": len(a) - reviewed[key],
            "lost": int(np.count_nonzero(a)),
            "joined": int(np.count_nonzero(b)),
            "width": round(float(np.median(c)), 5),
            "ink": round(float(np.median(d)), 5),
            "tight": round(float(np.median(e)), 5),
        }
    return results


def text_grid(before, after, raw, edits, out):
    """Record the sensitivity of the counter test to position and threshold."""
    phases = tuple((x, y) for x in range(-27, 33, 8) for y in range(-29, 33, 8))
    require(len(phases) == 64 and not set(phases).intersection(PHASES), "Bad grid")
    cuts = (96, 128, 160)
    sizes = (13, 15, 16, 17, 19, 21, 24, 32)
    stats = []
    totals = defaultdict(lambda: np.zeros(7, dtype=np.int64))
    for idx, tag in enumerate(proof.FACES):
        for gid, edit in edits[idx].items():
            ref = reference(raw[idx], gid)
            if not ref.count:
                continue
            for size in sizes:
                tests = len(phases) * ref.count
                counts = np.zeros((len(cuts), 2, 3), dtype=np.int64)
                for i, face in enumerate((before[idx], after[idx])):
                    for phase in phases:
                        mask = pm.shifted(face, gid, size, phase)
                        baseline = round(face.size.ascender / 64) + size // 4
                        for j, cut in enumerate(cuts):
                            counts[j, i] += pm.screen_flags(
                                ref, mask, baseline, size, phase, cut=cut
                            )
                for cut, values in zip(cuts, counts, strict=True):
                    row = (tests, *values.ravel())
                    stats.append((tag, gid, edit.stage, size, cut, *row))
                    totals[size, cut] += row
    labels = (
        "trials",
        *(
            f"{p}_{k}"
            for p in ("before", "after")
            for k in ("filled", "unmatched", "merged")
        ),
    )
    table(out, "text-grid", ["face", "gid", "round", "px", "cut", *labels], stats)
    return {
        "positions": len(phases),
        "sizes": {
            size: {
                cut: dict(zip(labels, map(int, totals[size, cut]), strict=True))
                for cut in cuts
            }
            for size in sizes
        },
    }


def check_strokes(after, raw, edits, out):
    """Check short strokes and joins which survive the component and area tests."""
    samples = {}
    for r in rows("strokes"):
        gid = int(r["gid"])
        segment = (r["axis"], int(r["position"]), int(r["start"]), int(r["stop"]))
        key = (gid, *segment)
        require(
            gid in edits
            and edits[gid].name == r["id"]
            and key not in samples
            and r["observation"].strip(),
            f"Invalid stroke sample {key}",
        )
        samples[key] = int(r["runs"])
    require(len(samples) == 21, "Missing stroke probe")
    results = []
    for (gid, *segment), expected in samples.items():
        for size in (256, 384, 512):
            masks = [
                render(f, gid, size, baseline=round(size * 0.88)) for f in (raw, after)
            ]
            for cut in (96, 128, 160):
                counts = [pm.stroke_runs(m >= cut, *segment) for m in masks]
                require(
                    counts == [expected, expected],
                    f"GJ {gid} at {segment}, {size}px cut={cut}: {counts} expected {expected}",
                )
                results.append((gid, *segment, size, cut, *counts))
    table(
        out,
        "stroke-probes",
        ["gid", "axis", "position", "start", "stop", "px", "cut", "source", "proof"],
        results,
    )
    return {"segments": len(samples), "conditions": len(results)}


def check_openings(results):
    """Keep explanations in step with the actual six-condition observations."""
    observations = rows("openings")
    left = {k: name for k, name, *data in results if data[-1] == 6}
    controls = {int(r["gid"]) for r in rows("control") if r["cohort"].startswith("gj")}
    for row in observations:
        k = int(row["gid"])
        status = "control" if k in controls else "open"
        require(
            left.pop(k, None) == row["id"]
            and row["status"] == status
            and row["observation"].strip(),
            f"Stale GJ opening note at {k}",
        )
    require(not left, f"Undocumented GJ openings: {sorted(left)}")


def gj_joins(before, after, raw, edits, sources, out):
    """Recheck the entire old GJ cohort as it stood after the first eight passes."""
    data = []
    for k, r in sources.items():
        edit = edits.get(k)
        late = bool(edit and edit.stage >= 9)
        if late:
            require(r["source"] == GJ_OLD, f"Unexpected stroke source GJ {k}")
        if r["source"] != GJ_OLD or (edit and not late):
            continue
        ref = render(raw, k)
        a = pm.confirmed_joins(ref, render(before, k))
        b = pm.confirmed_joins(ref, render(after, k)) if late else a
        require(not late or b == 0, f"Unresolved GJ contact at {k}")
        data.append([k, r["gj_name"], edit.stage if edit else "", a, b])
    table(out, "gj-joins", ["gid", "id", "round", "before", "after"], data)
    old, new = np.array([row[-2:] for row in data]).T
    require(
        (len(data), np.count_nonzero(old), old.sum()) == (5147, 4288, 14718),
        "GJ contact baseline changed",
    )
    return {
        "evaluated": len(data),
        "redrawn": sum(bool(r[2]) for r in data),
        "before_glyphs": int(np.count_nonzero(old)),
        "after_glyphs": int(np.count_nonzero(new)),
        "before_pairs": int(old.sum()),
        "after_pairs": int(new.sum()),
    }


def gj_survey(before, after, raw, edits, sources, out):
    """Every encoded GJ ideograph. Re-test the warnings with six conditions."""
    fields = ("black", "white", "both", "black_all6", "white_all6")
    totals = [Counter(), Counter()]
    results = []
    strokes = []
    for k, r in sources.items():
        if not r["gj_name"].startswith("GJ"):
            continue
        cp = int(r["sequences"].split()[0].removeprefix("U+"), 16)
        require(
            raw.get_char_index(cp) == after.get_char_index(cp) == k,
            f"GJ source mismatch at {k}",
        )
        ref = render(raw, k)
        scores = []
        distances = []
        for f in (before, after) if k in edits else (before,):
            mask = render(f, k)
            if r["source"] == GJ_NEW:
                distances.append(pm.stroke_distance(ref, mask))
            b, w, m = pm.losses(ref, mask)
            n, t, _ = pm.gj_status(raw, f, k) if b or w or m else (0, 0, 0)
            scores.append([b, w, m, n, t])
        if distances:
            strokes.append([k, r["gj_name"], *distances[0], *distances[-1]])
        if len(scores) == 1:
            scores.append(scores[0])
        for counter, (b, w, m, n, t) in zip(totals, scores, strict=True):
            counter.update(
                black=int(bool(b)),
                white=int(bool(w or m)),
                both=int(bool(b and (w or m))),
                black_all6=int(n == 6),
                white_all6=int(t == 6),
            )
        results.append([k, r["gj_name"], r["source"], *scores[0], *scores[1]])
    require(len(results) == 9420 and totals[0]["both"] == 27, "Unexpected GJ inventory")
    require(totals[1]["both"] == 0, "Co-occurring black and white warnings in proof")
    require(totals[1]["black_all6"] == 0, "Persistent GJ ink loss")
    table(
        out,
        "gj-strokes",
        [
            "gid",
            "id",
            "before_max",
            "before_over10_pct",
            "after_max",
            "after_over10_pct",
        ],
        strokes,
    )
    high = [sum(r[col] >= 18 for r in strokes) for col in (2, 4)]
    require(len(strokes) == 3578 and high[0] == 74, "Unexpected transfer baseline")
    require(not high[1], "Inspect GJ stroke outliers in gj-strokes.tsv")
    check_openings(results)
    table(
        out,
        "gj",
        [
            "gid",
            "id",
            "source",
            *(
                f"{p}_{k}"
                for p in ("before", "after")
                for k in (
                    "lost",
                    "white_lost",
                    "merged",
                    "black_conditions",
                    "white_conditions",
                )
            ),
        ],
        results,
    )
    return [
        {**{k: c[k] for k in fields}, "transfer_over_limit": n}
        for c, n in zip(totals, high, strict=True)
    ]


def run(published, font, acgjm, out, positions=None, *, grid=False):
    require(digest(acgjm) == FILES["gj"][1], "Unexpected acgjm.ttf")
    cv2.setNumThreads(1)
    with TemporaryDirectory() as temp:
        old, files = build.unpack(published, Path(temp), "Gothic")
        edits = [proof.ledger(tag, files[f"{tag}/sources.tsv"]) for tag in proof.FACES]
        sources = [
            {
                int(r["gid"]): r
                for r in csv.DictReader(
                    files[f"{tag}/sources.tsv"].decode().splitlines(), delimiter="\t"
                )
            }
            for tag in proof.FACES
        ]
        build.validate(old, font, "Gothic", edits, files)
        for i, targets in enumerate(edits):
            with TTFont(font, fontNumber=i, lazy=True) as current:
                for k in targets:
                    try:
                        pm.verify_geometry(current["glyf"][current.getGlyphName(k)])
                    except ValueError as exc:
                        raise ValueError(f"{proof.FACES[i]} GID {k}: {exc}") from exc
                if not i:
                    pairs = pm.variant_pairs(current)
                    require(len(pairs) == 8267, "Incomplete MJ variant set")
        before = [ft.Face(str(old), i) for i in (0, 1)]
        after = [ft.Face(str(font), i) for i in (0, 1)]
        raw = [
            original(
                files["MJ/Original/ipamjm00601.zip"], "ipamjm.ttf", FILES["mj"][1]
            ),
            ft.Face(str(acgjm)),
        ]
        ipaex = original(files["MJ/Original/IPAexfont00401.zip"], "ipaexg.ttf")
        summary = {
            "sha256": digest(font),
            "freetype": ft.version(),
            "positions": PHASES,
        }
        out.mkdir(parents=True)
        summary["jis"] = jis_and_anchors(before[0], after[0], raw[0], ipaex, out)
        summary["variants"] = variants(
            before[0], after[0], raw[0], pairs, edits[0], out
        )
        summary["rounds"] = conditions(before, after, raw, edits, out)
        summary["mixed"] = mixed(before, after, out)
        summary["controls"] = control(before, after, raw, edits, sources, out)
        summary["stroke_probes"] = check_strokes(after[1], raw[1], edits[1], out)
        summary["gj"] = gj_survey(
            before[1], after[1], raw[1], edits[1], sources[1], out
        )
        summary["gj_joins"] = gj_joins(
            before[1], after[1], raw[1], edits[1], sources[1], out
        )
        summary["gj_pairs"], gj_pairs = gj_variants(
            before[1], after[1], raw[1], edits[1], sources[1], out
        )
        if grid:
            summary["text_grid"] = text_grid(before, after, raw, edits, out)
        if positions:
            summary["origin_sweep"] = proof_positions.run(
                old, font, (pairs, gj_pairs), edits, out, positions
            )
        (out / "summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(out / "summary.json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "published", type=Path, help="Directory with the Gothic preview.1 ZIP"
    )
    parser.add_argument("font", type=Path, help="Extracted Regular OTC")
    parser.add_argument(
        "acgjm", type=Path, help="acgjm.ttf from the 2026-08-18 archive"
    )
    parser.add_argument("out", type=Path, help="New directory for inspection tables")
    parser.add_argument(
        "--positions",
        choices=("sample", "full"),
        help="Also test 256 or 4,096 origins per size with system FreeType (C++20, OpenMP)",
    )
    parser.add_argument(
        "--text-grid",
        action="store_true",
        help="Also measure counter loss at 64 additional origins and three thresholds",
    )
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Use a new output directory")
    run(
        args.published,
        args.font,
        args.acgjm,
        args.out,
        args.positions,
        grid=args.text_grid,
    )


if __name__ == "__main__":
    main()
