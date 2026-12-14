"""Interactive voice placement with checked OpenType composition proofs."""

import argparse
import json
from pathlib import Path
import unicodedata as ud

import numpy as np

from cubic import svg
from fontout import credits
from letter import raster
from marks import Voicer
from marks_data import list_faces, stages
from marks_output import words, compile_kana, shape_test, repair
from sources import ROOT, FACES
from viewer import write_page, pack_json, gray64

UNENCODED = "か゚ き゚ く゚ け゚ こ゚ カ゚ キ゚ ク゚ ケ゚ コ゚ セ゚ ツ゚ ト゚ ㇷ゚ あ゙ わ゙"


def face(root, name, i):
    stem = "InkLabKana" + str(i + 1).zfill(2)
    dst = root / "marks-test"
    output = dst / "fonts"
    seen = name in FACES["content"]
    with Voicer(root, name) as artist:
        text = words(stages("test") + UNENCODED)
        wanted = [t for t in text if ord(t[0]) in artist.source.cmap]
        data = repair(artist.voice(wanted))
        inputs = [artist.prepare(t) for t in wanted]
        assert not set(artist.source.cache).intersection(stages("test"))
        notice = credits([artist.file], output)
        blob, mapping = compile_kana(artist, data, "Ink Lab Kana " + str(i + 1), notice)
        gids = shape_test(blob, mapping)
        dest = output / (stem + ".otf")
        dest.write_bytes(blob)
        license_file = output / (name.split("[")[0] + "-OFL.txt")
        assert license_file.is_file()
        proof = raster([t["paths"][0] + t["paths"][1] for t in data])
        anchor = raster([t["base"] + t["mark"] for t in inputs])
        before = raster(
            [
                a + b
                for a, b in [artist.realize(t, v["design"])["paths"] for t, v in zip(inputs, data)]
            ]
        )
        stats = {}
        if not seen:
            with np.load(dst / (name + ".npz")) as f:
                for j, c in enumerate(f["chars"]):
                    t = ud.normalize("NFD", c)
                    assert np.array_equal(f["proof"][j], proof[wanted.index(t)])
                    stats[t] = {
                        k: float(f[k][j])
                        for k in (
                            "anchor_iou",
                            "anchor_touch",
                            "optical_touch",
                            "proof_iou",
                            "proof_gap",
                            "proof_touch",
                        )
                    }
        entries = []
        for j, (q, t) in enumerate(zip(data, inputs, strict=True)):
            pair = q["seq"]
            c = ud.normalize("NFC", pair)
            img = artist.face.draw(c) if len(c) == 1 else None
            record = dict(
                text=c,
                seq=pair,
                source=q["source"],
                gid=gids[pair],
                check=q["proof"],
                images={
                    "anchor": gray64(255 - anchor[j]),
                    "estimate": gray64(255 - before[j]),
                    "ready": gray64(255 - proof[j]),
                },
                paths=[svg(p) for p in q["paths"]],
                measure=stats.get(pair),
            )
            if img is not None:
                record["images"]["goal"] = gray64(255 - img)
            entries.append(record)
        return dict(
            data=pack_json(entries),
            seen=seen,
            font=str(dest.relative_to(root)),
            notice=str(license_file.relative_to(root)),
            n=len(data),
        )


def run(root=ROOT):
    stats = json.loads((root / "marks-test/summary.json").read_text())
    names = list_faces("test") + FACES["content"]
    data = {}
    for i, key in enumerate(names):
        data[key] = face(root, key, i)
        print(key, data[key]["n"])
    info = dict(
        data=data,
        test=stats["results"]["test"],
        final=stats["results"]["final"],
        byname=stats["faces"],
    )
    write_page(root, "marks", info)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    run(**vars(p.parse_args()))
