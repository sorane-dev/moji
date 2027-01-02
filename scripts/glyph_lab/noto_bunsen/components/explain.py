"""A local proof sheet for an experiment with all subject glyphs withheld."""

from __future__ import annotations

import json
import os
import shutil
from collections import Counter
from contextlib import ExitStack
from pathlib import Path
from urllib.parse import quote

import cv2
import freetype as ft
import numpy as np
from fontTools.ttLib import TTFont
from noto_parts import check, sha

from .. import figure_checks as fc
from .. import geometry, plates
from ..mincho.inspection.catalog import askey, emit
from ..mincho.quickproof.run import impression
from . import (
    boundaries,
    compose,
    font,
    library,
    material,
    orientation,
    profiles,
    recognizer,
    records,
)
from . import deconstructor as dc

HERE = Path(__file__).parent
# Blue and green are measured on the same baseline as the source.
LEFT = (14, 106, 86)
RIGHT = (9, 91, 168)
FAINT = (196, 201, 200)


def tint(a, b, colors):
    planes = np.stack((a, b), axis=-1).astype(np.int32)
    red = planes @ (255 - np.array(colors, dtype=np.int32))
    return (255 - np.minimum((red + 127) // 255, 255)).astype(np.uint8)[:, :, ::-1]


def image(path, data):
    check(
        cv2.imwrite(str(path), data, [cv2.IMWRITE_PNG_COMPRESSION, 4]),
        "Failed proof image",
    )
    return path.name


def detail_tiles(raw, angular=False):
    """Show the actual 48 px samples and normalized 8x8x8 contrast bins.

    The 3x3 array at each cell is a compass of positive contrast
    (direction of increasing ink, with y pointing down).
    """
    equal = profiles.balance(raw)
    hist = (
        orientation.histogram(equal) if angular else profiles.contrast(equal)[:, :512]
    ).reshape(-1, 8, 8, 8)
    dial = np.zeros((len(raw), 8, 3, 8, 3), dtype=np.float32)
    for plane, (dx, dy) in enumerate(
        ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1), (1, -1), (-1, 1))
    ):
        dial[:, :, 1 + dy, :, 1 + dx] = hist[:, plane]
    scale = 255 / max(float(dial.max()), 1)
    chart = np.rint(dial.reshape(len(raw), 24, 24) * scale).astype(np.uint8)
    return equal, chart.repeat(2, axis=1).repeat(2, axis=2)


def neighbors(out, k, face, reading, right, angular=False):
    """Reproduce both reported distances using the two exact template slots."""
    hits = [
        profiles.Match(reading[c], int(reading[g]), int(reading[d]))
        for c, g, d in (
            ("right", "template_gid", "distance"),
            ("second", "second_gid", "second_distance"),
        )
    ]
    check(
        hits[0].char != hits[1].char
        and profiles.ratio(hits[0].score, hits[1].score) == int(reading["ratio"]),
        "Inconsistent template choices",
    )
    parts = [profiles.crop(right)]
    for hit in hits:
        proof = impression(face, hit.gid)
        path = out / f"ref-{hit.gid}.png"
        if not path.exists():
            image(path, 255 - proof)
        parts.append(profiles.crop(proof))
    raw = np.stack(parts)
    engine = orientation if angular else profiles
    index = engine.Index([(h.char, h.gid) for h in hits], engine.encode(raw[1:]))
    check(next(index.search(raw[:1])) == tuple(hits), "Template score changed for " + k)
    equal, dial = detail_tiles(raw, angular)
    cells = np.stack([raw, equal, dial], axis=2)
    cells = np.pad(cells, ((0, 0), (3, 3), (0, 0), (3, 3)))
    image(out / (k + "-features.png"), 255 - cells.reshape(162, 162))
    return [{"gid": h.gid, "char": h.char, "score": h.score} for h in hits]


def compose_records(folder, bank, goals):
    report = records.report(folder, "compose")
    check(report["bank"] == sha(bank / "summary.json"), "Wrong harvest")
    rows = {}
    with (folder / "choices.jsonl").open(encoding="utf8") as f:
        for r in map(json.loads, f):
            k = r["id"]
            check(
                k in goals and k not in rows and goals[k].tree() == r["tree"],
                "Wrong target",
            )
            rows[k] = r
    check(rows.keys() == goals.keys(), "Changed selection")
    chosen = [k for k, r in rows.items() if not r["hold"]]
    check(len(chosen) == report["proposed"], "Incomplete choices")
    if chosen:
        with TTFont(folder / font.PROOF, lazy=True) as f:
            check(f.getGlyphOrder() == [".notdef", *chosen], "Changed proof order")
            for gid, k in enumerate(chosen, 1):
                check(rows[k]["proof_gid"] == gid, "Wrong proof slot " + k)
    return rows


def partitions(sample, directory, goals):
    report = records.report(directory, "identify")
    check(
        report["font"] == sample.digest == plates.IPA and not report["library"],
        "Supply the IPAmj readings",
    )
    rows = {r["figure"]: r for r in plates.tsv(directory / "matches.tsv")}
    data = {}
    for k, r in rows.items():
        check(sample.names.get(k) == int(r["gid"]), "Use the exact IPAmj figure")
        im = impression(sample.face, int(r["gid"]))
        obs = recognizer.read(im)
        check(
            obs and (obs.shape.left, obs.shape.head) == (r["part"], r["head"]),
            "Changed reference reading",
        )
        data[k] = (im, obs)
    results = {}
    for k, part in boundaries.infer(data, goals.keys()):
        r = rows[k]
        if (
            part.anchor == r["anchor"]
            and part.contact == int(r["contact"])
            and part.deviation == int(r["deviation"])
        ):
            check(k not in results, "Ambiguous partition")
            results[k] = part.right
    check(results.keys() == goals.keys(), "Some targets lack a reproducible partition")
    return rows, results, report.get("matcher", "profile")


def paint(parts, src, d, path):
    if path.exists():
        return
    glyph = library.outline(src, d.gid, "noto")
    face = geometry.tiny_face([glyph, dc.glyph(parts[d])])
    all_ink = impression(face, 1, 240)
    keep = impression(face, 2, 240)
    other = cv2.subtract(all_ink, keep)
    image(path, tint(keep, other, (LEFT if d.side == "left" else RIGHT, FAINT)))


def evaluate(form, face, gid):
    if not gid:
        return "hold"
    if not form or not form.probe:
        return "unlisted"
    return fc.measure(form, impression(face, gid))[1]


def right_checks(form):
    """Do not credit a left/cap check as testing the whole right child."""
    if not form:
        return []
    return [
        s
        for s in fc.probes(form.probe)
        if not s.startswith(("left-", "cap-32-", "cap-40-"))
    ]


def origin(d):
    return {
        "src": d.source,
        "slots": d.slots,
        "file": f"{d.side}-{d.gid}-{d.digest}.png",
    }


def choices(record, out, pieces, src, drawings):
    left, right = [material.Donor.parse(record[k]) for k in ("left", "right")]
    result = {}
    combined = []
    for d, shift in ((left, -record["shift"]), (right, record["shift"])):
        source = origin(d)
        paint(pieces, src, d, out / source["file"])
        result[d.side] = source
        combined.append(compose.position(d, pieces[d], shift, src.getGlyphSet()))
    built = drawings["glyf"][record["id"]]
    check(
        built.compile(None) == dc.glyph(combined[0] + combined[1]).compile(None),
        "Study differs from its two donors",
    )
    face = geometry.tiny_face([dc.glyph(part) for part in combined])
    image(
        out / (record["id"] + "-ink.png"),
        tint(impression(face, 1, 240), impression(face, 2, 240), (LEFT, RIGHT)),
    )
    return result | {
        "gap": record["gap"],
        "shift": record["shift"],
        "ratio": right.ratio,
        "distance": right.distance,
    }


def locate(info, entry, k):
    check(
        k in info and info[k]["sequence"] == entry["sequence"],
        "Wrong comparison figure",
    )
    return info[k]


def generate(args, out, meta, handles):
    goals, entries, pieces = material.load(args)
    bank = records.report(args.bank, "harvest")
    rows = compose_records(args.proof, args.bank, goals)
    first = compose_records(args.first, args.bank, goals) if args.first else {}
    original = fc.Sample(args.reference, 0, 400)
    readings, cuts, matcher = partitions(original, args.readings, goals)
    check(matcher in ("profile", "angular"), "Unknown distance measure")
    forms = fc.forms()
    actual = fc.Sample(args.actual, 0, 400)
    check(
        library.source_kind(args.actual, actual.digest) == "bunsen",
        "Need the completed OTC",
    )
    src = handles.enter_context(TTFont(args.font, fontNumber=0, lazy=True))
    real = handles.enter_context(TTFont(args.actual, fontNumber=0, lazy=True))

    def face(folder):
        file = folder / font.PROOF
        return ft.Face(str(file)) if file.exists() else None

    proof = face(args.proof)
    drawings = (
        handles.enter_context(TTFont(args.proof / font.PROOF, lazy=True))
        if proof
        else None
    )
    prior = face(args.first) if args.first else None
    tab = []
    results = []
    methods = Counter()
    counts = Counter()
    for k, goal in goals.items():
        row = rows[k]
        entry = entries[k]
        seq = entry["sequence"]
        gid = entry["gid"]
        probe = forms.get(k)
        check(
            actual.lookup.get(askey(seq)) == gid
            and (not probe or probe.codes == askey(seq)),
            "Misaligned study route",
        )
        reading = locate(readings, entry, k)
        accepted = reading["status"] == "suggest" and (
            reading["part"],
            reading["head"],
            reading["right"],
            reading["top"],
        ) == (goal.left.left, goal.left.head, goal.right, goal.top or "")
        ref = int(reading["gid"])
        image(out / (k + "-ipa.png"), 255 - impression(original.face, ref, 240))
        image(
            out / (k + "-split.png"),
            tint(impression(original.face, ref) - cuts[k], cuts[k], (LEFT, RIGHT)),
        )
        image(out / (k + "-actual.png"), 255 - impression(actual.face, gid, 240))
        pg = row["proof_gid"]
        fg = first[k]["proof_gid"] if first else None
        status = evaluate(probe, proof, pg)
        previous = evaluate(probe, prior, fg) if first else ""
        state = row["hold"] or "assembled"
        if fg and (not pg or first[k] != row):
            before = impression(prior, fg, 240)
            if not pg or not np.array_equal(before, impression(proof, pg, 240)):
                state = "retry" if pg else state
                image(out / (k + "-first.png"), 255 - before)
        if not pg:
            result = None
            exact = False
        else:
            result = choices(row, out, pieces, src, drawings)
            image(out / (k + "-proof.png"), 255 - impression(proof, pg, 240))
            exact = real["glyf"][real.getGlyphName(gid)].compile(None) == drawings[
                "glyf"
            ][k].compile(None) and np.array_equal(
                impression(proof, pg), impression(actual.face, gid)
            )
            methods[result["right"]["src"][1]] += 1
        item = {
            "id": k,
            "sequence": seq,
            "char": chr(askey(seq)[0]),
            "gid": gid,
            "ipa": ref,
            "proof": pg,
            "left": goal.left.describe(),
            "right": goal.right,
            "top": goal.top,
            "auto": accepted,
            "distance": int(reading["distance"]),
            "ratio": int(reading["ratio"]),
            "neighbors": neighbors(
                out, k, original.face, reading, cuts[k], matcher == "angular"
            ),
            "best": reading["right"],
            "second": reading["second"],
            "anchor": reading["anchor"],
            "contact": int(reading["contact"]),
            "state": state,
            "status": status,
            "previous": previous,
            "initial": (out / (k + "-first.png")).exists(),
            "criteria": probe.expected if probe else "",
            "checks": len(right_checks(probe)),
            "probes": len(fc.probes(probe.probe)) if probe else 0,
            "exact": exact,
            "plan": result,
        }
        results.append(item)
        counts[state] += 1
        tab.append(
            [
                k,
                seq,
                ref,
                gid,
                pg,
                item["left"],
                goal.right,
                goal.top,
                reading["anchor"],
                reading["contact"],
                reading["right"],
                reading["second"],
                reading["ratio"],
                int(accepted),
                state,
                previous,
                status,
                item["probes"],
                item["checks"],
                int(exact),
                item["criteria"],
                reading["template_gid"],
                reading["second_gid"],
                reading["distance"],
                reading["second_distance"],
            ]
        )
    records.table(
        out / "audit.tsv",
        (
            "figure",
            "sequence",
            "ipa_gid",
            "ofl_gid",
            "proof_gid",
            "left",
            "right",
            "form",
            "anchor",
            "contact",
            "first",
            "second",
            "ratio",
            "automatic",
            "state",
            "initial_checks",
            "checks",
            "probe_count",
            "right_probes",
            "exact",
            "criteria",
            "template_gid",
            "second_gid",
            "distance",
            "second_distance",
        ),
        tab,
    )
    meta.update(
        matcher=matcher,
        total=len(goals),
        proposed=sum(bool(r["proof"]) for r in results),
        exact=sum(r["exact"] for r in results),
        automatic=sum(r["auto"] for r in results),
        states=dict(counts),
        regions=dict(methods),
        checks=dict(Counter(r["status"] for r in results)),
        right=sum(bool(r["checks"] and r["proof"]) for r in results),
        excluded=len(bank["excluded"]),
        inspected=bank["examined"],
        components=bank["donors"],
        registry=sha(args.registry),
        bank=sha(args.bank / "summary.json"),
        source=sha(args.font),
        reference=original.digest,
        actual=actual.digest,
        checklist=sha(fc.TABLE),
        readings=sha(args.readings / "summary.json"),
        proof=sha(args.proof / "summary.json"),
        first=sha(args.first / "summary.json") if args.first else None,
    )
    return results


def publish(args):
    def relative(folder):
        return quote(os.path.relpath(folder.resolve(), args.dest.resolve()))

    links = {"proof": relative(args.proof), "bank": relative(args.bank)}
    with (
        records.destination(args.dest, "explain") as (out, meta),
        ExitStack() as handles,
    ):
        data = generate(args, out, meta, handles)
        if args.site:
            summary = json.loads(
                (args.site / "data/summary.json").read_text(encoding="utf8")
            )
            check(
                (args.site / "index.html").is_file()
                and summary["proof"] == meta["actual"],
                "Site does not match the specimen",
            )
            links["site"] = relative(args.site / "index.html")
        emit(
            out / "data.js",
            "CompositionStudy",
            {"rows": data, "meta": meta, "links": links},
        )
        for source, target in (
            ("explain.html", "index.html"),
            ("explain.js", "explain.js"),
            ("viewer.css", "viewer.css"),
        ):
            shutil.copyfile(HERE / source, out / target)
        for name in ("OFL.txt", "NOTICE.txt"):
            shutil.copyfile(args.bank / name, out / name)
    print(
        "Explained",
        len(data),
        "figures",
        dict(meta["states"]),
        args.dest / "index.html",
    )
