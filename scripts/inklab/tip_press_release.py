"""Check the distributed model, isolation of masters and real exported CFF.

The screen, pen and audit can be built in different stages. Check the
public browser bundle against the committed stroke and cap hashes. Also
compare ALL points in the independently decoded downloadable proof.
"""

from argparse import ArgumentParser
from base64 import b64decode
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from hashlib import sha256
from io import BytesIO
import json
from math import floor
from pathlib import Path
import subprocess
from zipfile import ZipFile
import zlib

from fontTools.pens.recordingPen import RecordingPen
from fontTools.ttLib import TTFont

from sources import HERE, ROOT, hash_of
from tip_press_audit import frame_rows, paths, place, rows
from tip_site import bundle
from tip_verify import inspect_font
from tip_web import OUT


def verify_font(kit, folder, data):
    with ZipFile(kit) as z:
        doc = json.loads(z.read("nibs.json"))
        font = z.read(next(n for n in z.namelist() if n.endswith(".otf")))
        assert z.testzip() is None and not doc["edit"]
    hand = doc["style"]
    spec = data["pressure"]
    assert doc["model"] == data["practice"]["sha"]
    active = doc["schema"] == "moji-nibs-edit-5"
    assert doc["press"] == {
        "model": spec["sha"],
        "worker": spec["parser"],
        "frame": spec["frame"],
        "rows": [[c, 100, "edge"] if active else [c, 100] for c in doc["line"]],
        **({"edge": data["edge"]["sha"]} if active else {}),
    }
    inspect_font(font, doc["line"])
    placements, _ = frame_rows(folder, hand)
    counts = {}
    with TTFont(BytesIO(font)) as face:
        for c, raw, marks, _ in rows(folder, hand):
            if c not in doc["line"]:
                continue
            parts = place(paths(raw, marks), placements[c][1])
            pen = RecordingPen()
            face.getGlyphSet()[face.getBestCmap()[ord(c)]].draw(pen)
            rings = []
            for op, pts in pen.value:
                if op == "moveTo":
                    rings.append([pts[0][0], 880 - pts[0][1]])
                elif op == "closePath":
                    if rings[-1][:2] != rings[-1][-2:]:
                        rings[-1].extend([1, *rings[-1][:2]])
                else:
                    assert op in {"lineTo", "curveTo"}
                    rings[-1].append(len(pts))
                    for x, y in pts:
                        rings[-1].extend([x, 880 - y])
            for i, ((_, expected), observed) in enumerate(zip(parts, rings, strict=True)):
                if [floor(v + 0.5) for v in expected] != observed:
                    raise AssertionError(f"CFF mismatch {c} contour {i}")
            counts[c] = len(rings)
    assert set(counts) == set(doc["line"])
    return dict(kit=hash_of(kit), font=sha256(font).hexdigest(), counts=counts)


def run_face(o, folder, scratch, doc, name):
    previous = doc["faces"][name]["traces"]
    for suffix in (".json", ".jsonl"):
        target = scratch / (name + suffix)
        source = folder / (name + suffix)
        if not target.exists():
            target.symlink_to(source.resolve(strict=True))
        assert target.samefile(source)
    for task in ("finish", "layout"):
        edge = o.edge and task == "finish"
        entry = "tip_edge_proof.mjs" if edge else "tip_press_" + task + ".mjs"
        args = ["-", "", "fit"] if edge else []
        subprocess.run(
            [o.node, str(HERE / entry), str(scratch), name, str(o.page), *args],
            check=True,
        )
    brush = json.loads((scratch / (name + ".ink.json")).read_text())
    assert brush["sha"] == previous["brush"]["sha"] and brush["page"] == hash_of(o.page)
    assert hash_of(scratch / (name + ".ink.jsonl")) == brush["sha"]
    frames, snapshot = frame_rows(scratch, name)
    reference, old = frame_rows(folder, name)
    assert frames == reference and snapshot["page"] == brush["page"]
    assert old == previous["frame"]
    assert hash_of(folder / (name + ".frame.json")) == previous["layout"]
    return name, dict(sha=brush["sha"], positions=len(frames), n=brush["total"])


def run(o):
    folder = o.root / "nibs/press" / o.dest
    report = json.loads(o.report.read_text())
    assert hash_of(o.report) == hash_of(folder / "report.json")
    data = bundle(o.page)[1]
    press = data["pressure"]
    for key, stamp in [("data", "sha"), ("script", "parser")]:
        blob = zlib.decompress(b64decode(press[key]))
        assert sha256(blob).hexdigest() == press[stamp]
        if key == "data":
            raw = json.loads(blob)
            assert "masters" not in raw and raw["model"] == report["weights"]
            assert "glyphs" not in raw
    for v in report["faces"].values():
        trace = v["traces"]["draft"]
        assert trace["input"] == press["sha"] and trace["script"] == press["parser"]
    if o.edge:
        weight = data["edge"]
        blob = zlib.decompress(b64decode(weight["data"]))
        assert sha256(blob).hexdigest() == weight["sha"]
        net = json.loads(blob)
        assert set(net) == {
            "model",
            "weights",
            "basis",
            "press",
            "revision",
            "sha",
            "step",
            "slopes",
            "script",
            "turns",
            "sheet",
        }
        assert net["sheet"] == data["practice"]["sha"] and net["press"] == press["sha"]
        assert net["basis"] == data["basis"]
        assert net["sha"] == hash_of(o.glance)
        assert net["script"]["sha"] == hash_of(o.joints)
        for v in report["faces"].values():
            assert v["traces"]["brush"]["edge"] == weight["sha"]
    assert press["frame"] == hash_of(HERE / "web/tip_press_frame.js")
    assert report["weights"] == hash_of(o.weights)
    proof = verify_font(o.kit, folder, data)
    print("CFF", len(proof["counts"]), sum(proof["counts"].values()), flush=True)
    if o.kit_only:
        return
    scratch = folder / "release"
    scratch.mkdir(exist_ok=True)
    with ThreadPoolExecutor(max_workers=o.jobs) as tasks:
        results = dict(tasks.map(partial(run_face, o, folder, scratch, report), report["faces"]))
    out = dict(page=hash_of(o.page), report=hash_of(o.report), kit=proof, faces=results)
    print(out["page"], sum(x["n"] for x in results.values()))
    o.out.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--page", type=Path, default=OUT)
    p.add_argument("--kit", type=Path, default=OUT.with_name("nibs-pressure.zip"))
    p.add_argument("--report", type=Path, default=OUT.with_name("nibs-pressure.json"))
    p.add_argument("--out", type=Path, default=OUT.with_name("nibs-pressure-replay.json"))
    p.add_argument("--weights", type=Path, default=OUT.with_name("nibs-pressure.safetensors"))
    p.add_argument("--node", default="node")
    p.add_argument("--dest", default="column")
    p.add_argument("--edge", action="store_true")
    p.add_argument("--glance", type=Path, default=OUT.with_name("nibs-glance.safetensors"))
    p.add_argument("--joints", type=Path, default=OUT.with_name("nibs-ribbon.safetensors"))
    p.add_argument("--kit-only", action="store_true")
    p.add_argument("--jobs", type=int, default=3)
    run(p.parse_args())
