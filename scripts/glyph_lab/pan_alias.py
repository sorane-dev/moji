"""Diagnose shared-base pairs that were identical in the public KAGE artwork.

Render both registered GlyphWiki routes directly. A different name or KAGE
string (e.g. trailing zero parameters) need not imply a different drawing.
This is an observation on the supplied release and dump, never an edit.
"""

import argparse
import subprocess
from collections import Counter
from pathlib import Path

import numpy as np
from pan_direct import DUMP_SHA, ENGINE, HISTORY_SHA, IVD_SHA, PARAMS, PROFILE
from pan_plan import digest, read, store
from pan_registry import follow, links
from PIL import Image


def direct(k):
    return "-".join(f"u{n:04x}" for n in k["key"])


def route(k):
    return "jmj-" + k["mj"][2:] if k["mj"] else direct(k)


def load_pixels(folder, label, dump, pins):
    path = folder / (label + ".png")
    report = path.with_suffix(".json")
    proof = path.with_suffix(".sha.json")
    if not proof.exists():
        subprocess.run(
            [
                ENGINE,
                "render",
                "--dump",
                dump,
                "--glyph",
                label,
                "--params",
                PARAMS,
                "--parts-config",
                PROFILE,
                "--parts-profile",
                "bunsen-aesthetic",
                "--size",
                "2000",
                "--out",
                path,
                "--report-json",
                report,
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        store(proof, dict(pins=pins, tile=digest(path), status=digest(report)))
    meta = read(report)
    gate = read(proof)
    if (
        gate != dict(pins=pins, tile=digest(path), status=digest(report))
        or meta["glyph"] != label
        or meta["missing_refs"]
        or meta["cycle_refs"]
        or meta["weight_class"] != 400
        or meta["style"] != "mincho"
        or meta["profile"] != "bunsen-aesthetic"
    ):
        raise ValueError("invalid or stale render " + label)
    with Image.open(path) as img:
        if img.size != (2000, 2000):
            raise ValueError("wrong scale")
        tile = 255 - np.asarray(img.convert("L"))
        if not tile.any():
            raise ValueError("blank render " + label)
        return tile


def pair(a, b):
    return dict(
        identical=bool(np.array_equal(a, b)),
        pixels=int((a != b).sum()),
        binary=int(((a >= 128) != (b >= 128)).sum()),
        iou=float(np.minimum(a, b).sum() / np.maximum(a, b).sum()),
    )


def investigate(root, dump, *, named=False, first_pass=False):
    path = root / "kage/pan/Mincho/fonts/BunsenMinchoStudy-MJ.otf"
    evidence = read(path.with_suffix(".ivd.json"))
    history = dump.parent / "dump_all_versions.txt"
    if (
        evidence["font"] != digest(path)
        or evidence["dump"] != DUMP_SHA
        or digest(dump) != DUMP_SHA
        or evidence["ivd"] != IVD_SHA
        or digest(history) != HISTORY_SHA
    ):
        raise ValueError("not an audited KAGE face")
    pins = {k.name: digest(k) for k in (PARAMS, PROFILE, ENGINE)} | dict(dump=DUMP_SHA, history=HISTORY_SHA)
    folder = root / "pan/evidence/aliases"
    folder.mkdir(exist_ok=True, parents=True)
    pairs = evidence["pairs"]
    lookup = {}
    if named:
        # The independent fit audit supplies names only. An unregistered
        # scalar can have its own jmj- identifier, different from the
        # generic uXXXX alias. Never feed this comparison to the builder.
        source = root / "pan/plan-MJ.json"
        if digest(source) != "621e216c5b311836f3ef7931191a19bcd9c4633ceca959c4d71dc733e1f5b18d":
            raise ValueError("wrong study order")
        table = read(source)["rows"]
        for record in pairs:
            for member in (record["a"], record["b"]):
                row = table[member["gid"]]
                if member["key"] not in row["codes"]:
                    raise ValueError("key is not part of this glyph")
                if row["id"].startswith("mj"):
                    value = "jmj-" + row["id"][2:]
                    if member["mj"] and value != route(member):
                        raise ValueError("MJ registration disagrees with the study")
                    lookup[member["gid"]] = value
    if first_pass:
        if not named:
            raise ValueError("only needed for additional MJ names")
        extra = sorted(set(lookup.values()) - {route(z[k]) for z in pairs for k in ("a", "b")})
        for i, label in enumerate(extra):
            load_pixels(folder, label, dump, pins)
            print(i + 1, label, len(extra), flush=True)
        return
    keys = {func(z[k]) for z in pairs for k in ("a", "b") for func in (direct, route)} | set(
        lookup.values()
    )
    aliases = links(dump, keys)
    result = []
    counts = Counter()
    for i, record in enumerate(pairs):
        labels = [record[k] for k in ("a", "b")]
        paths = [lookup.get(x["gid"], route(x)) for x in labels]
        extra = [direct(x) for x in labels]
        if any(k not in aliases for k in paths):
            raise ValueError(f"missing route {paths}")
        images = {
            k: load_pixels(folder, k, dump, pins) for k in dict.fromkeys(paths + extra) if k in aliases
        }
        forms = pair(*(images[k] for k in paths))
        checks = {
            x: pair(images[x], images[y])
            for x, y in zip(paths, extra, strict=True)
            if x != y and y in images
        }
        data = dict(
            ids=[x["gid"] for x in labels],
            routes=paths,
            keys=extra,
            kind=record["alias"],
            same_target=follow(aliases, paths[0])[0][-1] == follow(aliases, paths[1])[0][-1],
            forms=forms,
            against_sequence=checks,
        )
        counts["pairs"] += 1
        counts["same_ink"] += forms["identical"]
        counts["same_binary"] += forms["binary"] == 0
        counts["same_route"] += data["same_target"]
        counts["sequence_checks"] += len(checks)
        counts["sequence_disagreement"] += sum(not v["identical"] for v in checks.values())
        result.append(data)
        print(i + 1, paths, forms["iou"], dict(counts), flush=True)
    store(
        folder / ("named.json" if named else "report.json"),
        dict(font=evidence["font"], pins=pins, counts=counts, pairs=result),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("dump", type=Path)
    p.add_argument("--named", action="store_true")
    p.add_argument("--first-pass", action="store_true")
    investigate(**vars(p.parse_args()))
