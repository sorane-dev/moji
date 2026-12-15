"""Seal the observed prints for a side-by-side and masked human inspection.

All scores use the original FreeType rendering. The inspection atlas uses 8
coverage levels, with the threshold for every single comparison pixel intact.
Only a section of the atlas needs decoding to inspect a particular drawing.
"""

from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from time import monotonic
import json

import numpy as np
from PIL import Image

from compose_proof import read
from cut_geometry import prepare
from design_kit import brief
from loop_model import Lexicon
from print_data import Face, REF, indices
from sources import CHARS, FACES, ROOT, fonts, hash_of
from viewer import stylesheet, WEB

PAGE = Path("presets/ink-lab/comparison.html")
CASES = CHARS["test"]
FACES_IN_ORDER = [f"BIZUD{cut}-{w}" for cut in ("Mincho", "Gothic") for w in ("Regular", "Bold")]
SLICES = [
    ("kage", "family-named", "kage"),
    ("before", "family-test", "tangent"),
    ("draw", "family-named", "tangent"),
    ("target", "family-named", "target"),
    ("simple", "family-named", "linear"),
    ("press", "composed-test-named", "press"),
]
EVENTS = ["merged", "split", "lost", "added", "lost_counter", "extra_counter"]


class Tiles:
    def __init__(self):
        self.images = []
        self.blocks = []
        self.length = 0
        self.proofs = []
        self.digest = sha256()

    def put(self, pixels):
        idx = self.length
        self.length += 1
        assert pixels.shape == (128, 128) and pixels.dtype == np.uint8
        v = np.rint(7 / 255 * pixels).astype("u1")
        tile = np.rint((255 / 7) * v).astype("u1")
        assert np.array_equal(pixels >= 128, tile >= 128)
        self.digest.update(tile.tobytes())
        self.images.append(tile)
        if len(self.images) == 64:
            self.flush()
        return idx

    def flush(self):
        if not self.images:
            return
        stack = np.zeros((64, 128, 128), "u1")
        stack[: len(self.images)] = self.images
        a = stack.reshape(8, 8, 128, 128).transpose(0, 2, 1, 3).reshape(1024, 1024)
        stream = BytesIO()
        Image.fromarray(a).save(stream, format="WEBP", lossless=True, method=4)
        assert np.array_equal(a, np.asarray(Image.open(stream).convert("L")))
        self.blocks.append(b64encode(stream.getvalue()).decode("ascii"))
        self.proofs.append(sha256(a.tobytes()).hexdigest())
        self.images = []


def printbook(root, dest):
    from score_composed import Audit
    from style_rank import GALLERY, features
    import torch

    start = monotonic()
    dest.mkdir(exist_ok=True, parents=True)
    torch.set_num_threads(2)
    paths = fonts(root)
    audit = Audit(root, "test")
    gen = read(root / "family-named/generated.json")
    assert gen["chars"] == CASES and gen["refs"] == REF and not set(CASES) & set(REF)
    assert len(CASES) == 633
    report = {}

    def digest(p):
        sha = hash_of(p)
        report[str(p.relative_to(root))] = sha
        return sha

    summaries = {}
    for _, loc, _ in SLICES:
        if loc not in summaries:
            src = root / loc
            digest(src / "summary.json")
            note = read(src / "summary.json")
            assert note["source"] == digest(src / "generated.json") and note["refs"] == REF
            assert read(src / "generated.json")["chars"] == CASES
            summaries[loc] = note

    art = Tiles()
    donors = {}
    for style, anchor in zip(["gothic", "mincho"], FACES["content"], strict=True):
        path = root / "solo-mix" / style
        note = read(path / "manifest.json")
        digest(path / "manifest.json")
        f = note["fonts"]["named"]
        assert gen["styles"][style]["named"] == digest(path / f["path"]) == f["sha"]
        assert note["chars"] == CASES
        stock = Lexicon(root, style)
        original = Face(paths[anchor])
        restored = Face(path / f["path"])
        rows = []
        for i, (use, c) in enumerate(zip(note["chosen"], CASES, strict=True)):
            ports = note["notes"][i]["ports"]
            if use:
                p = ports[0]
                sample = stock.get(p["group"])
                assert sample.examples == p["examples"] and c not in sample.examples
                first = sample.examples[0]
                source = original.draw(first)
                if source is None:
                    raise ValueError("missing witness " + first)
                item = prepare(sample.paths(sample.center))
                rows.append(
                    dict(
                        cases=p["examples"],
                        op=p["op"],
                        slot=p["slot"],
                        count=p["count"],
                        tiles=[art.put(x) for x in [source, item["img"], restored.draw(c)]],
                    )
                )
            else:
                pathinfo = [
                    [v.get("key", ""), v.get("examples", ""), v.get("count", 0)] for v in ports
                ]
                rows.append(dict(parts=pathinfo, traced=note["notes"][i].get("traced", False)))
        donors[style] = rows
    docs = []
    total = {}
    for face in FACES_IN_ORDER:
        style = "mincho" if "Mincho" in face else "gothic"
        raw = Face(paths[face])
        shots = [art.put(raw.draw(c)) for c in REF]
        answer = {"name": face, "style": style, "probes": shots, "rows": {}}
        docs.append(answer)
        saved = {}
        for tag, loc, variant in SLICES:
            file = root / loc / face / ("score-" + variant + ".npz")
            digest(file)
            with np.load(file) as z:
                assert np.array_equal(indices(CASES), z["index"])
                ink = z["ink"]
                if variant == "target":
                    assert np.array_equal(ink, np.stack([raw.draw(c) for c in CASES]))
                stats = summaries[loc]["per_face"][face][variant]
                for metric in ["iou", "area_pp", "gap_error", "retrieve", "style_first"]:
                    assert abs(stats[metric] - float(z[metric].mean())) < 1e-6
                best = audit.reader.ranks(ink, CASES)
                label = "".join(audit.reader.char(i) for i in best["label"])
                assert np.array_equal(z["retrieve"], best["label"] == indices(CASES))
                nearest = (features(audit.net, ink) @ audit.prototypes.T).argmax(1)
                assert np.array_equal(z["style_first"], nearest == GALLERY.index(face))
                events = sum((1 << k) * z[name].astype(int) for k, name in enumerate(EVENTS))
                assert np.array_equal(events > 0, z["gap_error"])
                if tag == "before":
                    saved["before"] = ink
                ids = []
                for i, im in enumerate(ink):
                    if tag == "draw" and np.array_equal(im, saved["before"][i]):
                        n = answer["rows"]["before"]["tiles"][i]
                    else:
                        n = art.put(im)
                    ids.append(n)
                answer["rows"][tag] = dict(
                    tiles=ids,
                    nearest=nearest.tolist(),
                    label=label,
                    rank=best["rank"].tolist(),
                    iou=z["iou"].round(6).tolist(),
                    black=np.round(100 * ink.mean((1, 2)) / 255, 3).tolist(),
                    flags=events.tolist(),
                )
                if tag == "draw":
                    same = (ink == saved["before"]).all((1, 2))
                    assert all(same[i] or "tiles" in d for i, d in enumerate(donors[style]))
                total[tag] = {
                    k: summaries[loc]["groups"]["all"]["scores"][variant][k]
                    for k in ["iou", "area_pp", "gap_error", "retrieve", "style_first"]
                }
                print(face, tag, art.length, round(monotonic() - start, 1), flush=True)
    art.flush()
    meta = dict(
        photos=art.length,
        files=report,
        tiles=art.digest.hexdigest(),
        blocks=art.proofs,
        total=total,
    )
    out = dest / "photos.json"
    data = dict(
        version=1,
        photos=art.length,
        digest=art.digest.hexdigest(),
        chars=CASES,
        ids=gen["ids"],
        refs=REF,
        faces=docs,
        gallery=GALLERY,
        donors=donors,
        blocks=art.blocks,
        total=total,
    )
    out.write_text(brief(data))
    meta["data"] = hash_of(out)
    (dest / "inventory.json").write_text(json.dumps(meta, indent=1, allow_nan=False) + "\n")
    print(out, out.stat().st_size, meta["data"])


def build(folder, dest):
    meta = read(folder / "inventory.json")
    assert meta["data"] == hash_of(folder / "photos.json")
    licenses = sorted((PAGE.parent / "family/licenses").glob("*.txt"))
    licenses.append(PAGE.parent.parent / "type-lab/GLYPHWIKI.txt")
    credits = "\n\n".join(
        q.name + "\n" + q.read_text(encoding="utf-8-sig").strip() for q in licenses
    )
    page = (WEB / "comparison.html").read_text()
    page = page.replace(
        "<!--STYLE-->", "<style>" + stylesheet() + (WEB / "comparison.css").read_text() + "</style>"
    )
    page = page.replace(
        "<!--LOGIC-->",
        "<script>"
        + (WEB / "compare_trial.js").read_text()
        + (WEB / "comparison.js").read_text()
        + "</script>",
    )
    page = page.replace(
        "<!--DATA-->",
        "<script>const CREDITS="
        + brief(credits)
        + ",DATA="
        + (folder / "photos.json").read_text()
        + ";</script>",
    )
    dest.parent.mkdir(exist_ok=True, parents=True)
    dest.write_text(page)
    print(dest, dest.stat().st_size, hash_of(dest))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path, default=PAGE)
    p.add_argument("--prepare", action="store_true", help="refresh the print inventory")
    p.add_argument("--only", action="store_true", help="skip assembling the HTML")
    a = p.parse_args()
    directory = a.root / "comparison"
    if a.prepare:
        printbook(a.root, directory)
    if not a.only:
        build(directory, a.out)
