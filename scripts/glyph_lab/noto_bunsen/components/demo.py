"""Generate a portable workbench from verified reports, with no runtime server.

The only IPAmj data shown are a raster impression and a measured reading.
Reference contours and placements are never written into an OFL library.
"""

from __future__ import annotations

import base64
import json
import os
import shutil
from collections import Counter
from itertools import islice
from pathlib import Path
from urllib.parse import quote

import cv2
import freetype as ft
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont
from noto_parts import check, sha

from .. import figure_checks as fc
from .. import geometry, plates
from ..mincho.inspection.catalog import askey, emit
from ..mincho.quickproof.run import impression
from ..mincho.quickproof.sheet import overlay
from . import assembler, font, library, recognizer, records
from . import deconstructor as dc
from .model import Structure

HERE = Path(__file__).parent


def png(image):
    good, data = cv2.imencode(".png", image, [cv2.IMWRITE_PNG_COMPRESSION, 4])
    check(good, "No image")
    return "data:image/png;base64," + base64.b64encode(data).decode("ascii")


def path(glyph):
    pen = SVGPathPen(None)
    glyph.draw(pen, None)
    return pen.getCommands()


def pieces(bank, label):
    return [
        {
            "role": p.role,
            "slots": list(p.slots),
            "part": p.key,
            "d": path(dc.glyph(p.placed(bank.vectors))),
        }
        for p in bank.layouts[label].pieces
    ]


def observation(image):
    obs = recognizer.read(image)
    if obs is None:
        return None
    return {
        "label": obs.shape.describe(),
        "tree": obs.shape.tree(),
        "bar": obs.bar,
        "stem": obs.stem,
        "joint": obs.junction,
        "rise": obs.rise,
    }


def alternatives(body, donors, label, target):
    options = assembler.replacements(body.layouts[label], body, donors, target)
    seen = set()
    for glyph, info in options:
        key = donors.layouts[info["donor"]].pieces[0].key
        if key in seen:
            continue
        seen.add(key)
        yield {
            "d": path(glyph),
            "source": donors.entries[info["donor"]]["cid"],
            "pieces": pieces(donors, info["donor"]),
            "detail": info,
        }


def workspace(args, body, donors, results, meta):
    specimen = fc.Sample(args.reference, 0, 400)
    check(specimen.digest == plates.IPA, "Expected the IPAmj reference")
    proof = ft.Face(str(args.proof / font.PROOF))
    before = geometry.tiny_face([body.glyph(label) for label in results])
    actual = ft.Face(str(args.actual)) if args.actual else None
    compared = font.compare(args.actual, body, results) if args.actual else {}
    diffs = set(compared.get("different", []))
    records_by_id = []
    with TTFont(args.proof / font.PROOF, lazy=True) as f:
        check(f.getGlyphOrder() == [".notdef", *results], "Inconsistent proof order")
        for gid, (label, result) in enumerate(results.items(), 1):
            entry = body.entries[label]
            ipa_gid = specimen.names.get(label)
            check(ipa_gid is not None, "No registered reference " + label)
            source = impression(before, gid)
            reference = impression(specimen.face, ipa_gid)
            trial = impression(proof, gid)
            original = observation(source)
            wanted = observation(reference)
            built = observation(trial)
            check(
                original and original["tree"] == entry["tree"] and built,
                "Changed readings for " + label,
            )
            drawing = f["glyf"][label]
            check(
                result.glyph.compile(None) == drawing.compile(None),
                "Changed proof " + label,
            )
            action = result.action
            row = {
                "id": label,
                "sequence": entry["sequence"],
                "gid": entry["gid"],
                "ipa": ipa_gid,
                "input": chr(askey(entry["sequence"])[0]),
                "original": original,
                "wanted": wanted,
                "target": result.requested.tree(),
                "built": built,
                "action": action,
                "detail": result.detail,
                "pieces": pieces(body, label),
                "hold": entry["hold"],
                "reference": png(255 - impression(specimen.face, ipa_gid, 320)),
            }
            if action in {"exchange", "upright"}:
                row["after"] = path(drawing)
                row["delta"] = png(overlay(source, trial))
            if action == "exchange":
                row["options"] = list(
                    islice(alternatives(body, donors, label, result.requested), 5)
                )
                check(
                    row["options"] and row["options"][0]["d"] == row["after"],
                    "Inconsistent donor order",
                )
            if label in diffs:
                image = impression(actual, entry["gid"])
                row["actual"] = png(255 - impression(actual, entry["gid"], 320))
                row["final"] = observation(image)
                row["extra"] = png(overlay(trial, image))
            records_by_id.append(row)
    meta.update(
        reference=specimen.digest,
        figures=len(results),
        actual=compared,
        actions=dict(Counter(r.action for r in results.values())),
    )
    return records_by_id


def replay(args, body, donors):
    """Recompute the instructions in the saved proof and verify prior observations."""
    meta = records.report(args.proof, "assemble")
    check(
        meta["base"] == sha(args.base / "summary.json")
        and meta["donors"] == sha(args.donors / "summary.json"),
        "Use the libraries from the assembly",
    )
    results = {}
    with (args.proof / "steps.jsonl").open(encoding="utf8") as stream:
        for row in map(json.loads, stream):
            label = row["id"]
            target = Structure.parse(row["target"])
            check(label not in results, "Repeated assembly " + label)
            if (
                row["action"] == "hold"
                and row["detail"].get("reason") == "No target reading"
            ):
                r = assembler.Result(
                    body.glyph(label), body.layouts[label].shape, "hold", row["detail"]
                )
            else:
                r = assembler.compose(label, body, donors, target)
            check(
                r.action == row["action"]
                and json.loads(json.dumps(r.detail)) == row["detail"],
                "Assembly cannot be reproduced " + label,
            )
            results[label] = r
    check(len(results) == meta["figures"], "Incomplete proof")
    return results


def publish(args):
    body = library.Bank.load(args.base)
    donors = library.Bank.load(args.donors)
    results = replay(args, body, donors)
    with records.destination(args.dest, "demo") as (out, meta):
        data = workspace(args, body, donors, results, meta)
        meta.update(
            proof=sha(args.proof / "summary.json"),
            source=body.meta["font"],
            donors=donors.meta["font"],
            split=donors.meta["roles"].get("left", 0),
        )
        links = {
            "proof": quote(os.path.relpath(args.proof.resolve(), args.dest.resolve()))
        }
        if args.site:
            info = json.loads(
                (args.site / "data" / "summary.json").read_text(encoding="utf8")
            )
            site = args.site / "index.html"
            check(
                site.is_file() and info["proof"] == meta["actual"]["sha256"],
                "Mismatched inspection site",
            )
            links["site"] = quote(os.path.relpath(site.resolve(), args.dest.resolve()))
        tip = donors.meta["upright"]["outline"]
        payload = {
            "meta": meta,
            "links": links,
            "tip": path(dc.glyph([tip])),
            "rows": data,
        }
        emit(out / "data.js", "ComponentStudy", payload)
        for name in ("index.html", "viewer.js", "viewer.css"):
            shutil.copyfile(HERE / name, out / name)
        for name in ("OFL.txt", "NOTICE.txt"):
            shutil.copyfile(args.proof / name, out / name)
        shutil.copytree(args.proof / "LICENSES", out / "LICENSES")
    print("Component viewer", len(results), args.dest / "index.html")
