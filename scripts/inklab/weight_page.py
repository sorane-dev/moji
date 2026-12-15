"""Package previously checked masters and independent printed results for editing."""

from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path
import zlib

import numpy as np
from fontTools.ttLib import TTFont

from cubic import svg
from cut_design import letters
from cut_profiles import KIT
from elastic_curves import Contours
from sources import ROOT, hash_of, fonts
from viewer import WEB, stylesheet

COMMANDS = dict(moveTo="M", lineTo="L", curveTo="C", closePath="Z")


def brief(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False).replace(
        "<", "\\u003c"
    )


def encode(data):
    return b64encode(data).decode("ascii")


def master(row):
    ops = "".join(COMMANDS[op] for part in row["program"] for op in part["ops"])
    indices = np.array([i for part in row["program"] for i in part["indices"]])
    pos = {
        k: np.asarray(row["positions"][k], np.int32)[indices].ravel()
        for k in ("initial", "body", "airref", "meetref")
    }
    a = pos["initial"]
    assert (len(ops) - ops.count("Z") + ops.count("C") * 2) * 2 == len(a)
    return dict(
        ops=ops,
        a=a.tolist(),
        b=(pos["airref"] - a).tolist(),
        c=(pos["meetref"] - pos["airref"]).tolist(),
        g=(pos["body"] - a).tolist(),
    )


def template(file, *, both=True):
    with TTFont(file, lazy=True) as f:
        tables = {k: encode(f.getTableData(k)) for k in f.reader.keys() if k != "CFF2"}
        cff = f.getTableData("CFF2")
        top = f["CFF2"].cff.topDictIndex[0]
        v = top.rawDict["VarStore"]
        w = int.from_bytes(cff[v : v + 2], "big")
        regions = cff[v : v + 2 + w]
        assert top.VarStore.otVarStore.VarRegionList.RegionCount == (2 if both else 1)
        assert top.rawDict["CharStrings"] == v + len(regions)
        assert [k.axisTag for k in f["fvar"].axes] == (["wght", "CNTR"] if both else ["wght"])
        name = f["name"].getDebugName(1).split()[-1]
        assert len(name) == 12 and all(c in "0123456789abcdef" for c in name)
        cmap = f.getBestCmap()
        order = sorted(cmap, key=lambda k: f.getGlyphID(cmap[k]))
        assert f.getGlyphOrder() == [".notdef", *[cmap[k] for k in order]] and order.pop(0) == 32
    return dict(tables=tables, regions=encode(regions), name=name, order="".join(map(chr, order)))


def pack(root, path, record, compare=True):
    for file, value in record["sha"].items():
        assert hash_of(path / file) == value
    source = json.loads((path / "report.json").read_text())
    profile = source["calibration"]
    doc = template(path / "variable.otf")
    assert set(doc["order"]) == set(source["letters"])
    info = doc["data"] = {c: master(row) for c, row in source["letters"].items()}
    if compare:
        # These outlines are one-way proof overlays, never an input to
        # fitting or interpolation. Read them only after verifying all files.
        target = fonts(root)[profile["fonts"][1]]
        assert hash_of(target) == profile["target"]
        book = Contours(target)
        for c, row in info.items():
            row["comparison"] = svg(book.get(c))
        book.close()
    rules = profile["rules"]
    doc.update(
        title=profile["title"],
        profile=source["profile"],
        notice=profile["credits"],
        family=profile["fonts"],
        end=source["weight"],
        seen=source["seen"],
        held="".join(c for c in letters("test") if c in info)
        if source["profile"] in ("ud-mincho", "ud-gothic", "klee")
        else "",
        settings={
            k: dict(letters=v["letters"], width=v["condition"][:6]) for k, v in rules.items()
        },
        credits={key: (path / key).read_text() for key in profile["notices"]},
        names=source["networks"],
        proof=record["sha"]["variable.otf"],
    )
    return doc


def emit(root, folder, out):
    book = folder / "proof.json"
    proof = json.loads(book.read_text())
    assert proof["catalog"] == hash_of(KIT / "catalog.json")
    profiles = {}
    for k, r in proof["profiles"].items():
        block = pack(root, folder / k, r)
        binary = brief(block).encode()
        profiles[k] = dict(
            title=block["title"],
            n=len(block["data"]),
            id=sha256(binary).hexdigest(),
            bytes=encode(zlib.compress(binary, 9)),
        )
        print(k, len(binary), len(profiles[k]["bytes"]), flush=True)
    page = (WEB / "weight.html").read_text()
    writer = (WEB / "native_write.js").read_text()
    excerpt = writer[writer.index("function formZip") : writer.index("function validatePreset(")]
    src = (
        '<script id="weight-data" type="application/json">'
        + brief(profiles)
        + "</script>\n<script>\n"
        + excerpt
        + (WEB / "weight_font.js").read_text()
        + (WEB / "weight.js").read_text()
        + "</script>"
    )
    page = page.replace(
        "<!--STYLE-->",
        "<style>" + stylesheet() + "\n" + (WEB / "weight.css").read_text() + "</style>",
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page.replace("<!--SOURCE-->", src), encoding="utf8")
    print(out, out.stat().st_size, hash_of(out), flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--folder", type=Path, default=ROOT / "kit-proof")
    p.add_argument("--out", type=Path, default=KIT.parent / "weight.html")
    emit(**vars(p.parse_args()))
