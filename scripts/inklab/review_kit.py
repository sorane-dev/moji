"""Export the alternate original contours, without reference test outlines or scores.

The user's copy of family.json stores the selected coordinates. They remain
readable with the original design model, independent of this extra palette.
"""

from argparse import ArgumentParser
from contextlib import closing
import json
from pathlib import Path

import numpy as np

from cubic import Contours
from design_kit import triplets, read_book, pack, program, brief
from family_port import KIT
from pieces_data import STYLES
from sources import hash_of, ROOT


def read(file):
    return json.loads(file.read_text())


def candidate(root, book, style, letters):
    main = read(root / "solo-mix" / style / "manifest.json")
    assert main["chosen"] == book["chosen"] and main["chars"] == book["query"]
    assert main["method"] == "vote"
    owned = read_book(book, style)
    sources = []
    outlines = []
    hashes = []
    for sub, kind, ref in [
        ("interactions-test", "soft", "forward"),
        ("solo-test", "vote", "restored"),
    ]:
        folder = root / sub / style
        path = folder / "manifest.json"
        assert hash_of(path) == main[ref]
        source = read(path)
        info = source["fonts"][kind]
        target = folder / info["path"]
        assert hash_of(target) == info["sha"]
        hashes.append(info["sha"])
        sources.append(source)
        with closing(Contours(target)) as face:
            outlines.append([triplets(face.read(c)) for c in letters])
    rows, donors, traced = [], [], []
    orig = []
    for j, c in enumerate(letters):
        i = main["chars"].index(c)
        assert sources[1]["indices"][j] == i and sources[1]["chars"][j] == c
        k = int(main["chosen"][i])
        orig.append(k)
        if not np.array_equal(owned[c], outlines[k][j]):
            raise ValueError(f"unmatched original contour {c}")
        alt = outlines[k ^ 1][j]
        assert np.array_equal(triplets(program(alt)), alt)
        rows.append(alt)
        note = sources[1]["notes"][j]
        examples = note["candidates"][note["vote"]]["examples"]
        assert not set(examples) & set(main["chars"])
        donors.append(examples)
        if sources[0]["notes"][i]["traced"]:
            traced.append(c)
    return dict(
        points=pack(np.concatenate(rows).tobytes()),
        sizes=list(map(len, rows)),
        examples=donors,
        traced="".join(traced),
        base=orig,
        sources=hashes,
    )


def prepare(root, kit, out):
    book = read(kit / "books.json")
    folder = root / "witness-mix"
    choices = read(folder / "decision.json")
    pick = choices["chosen"]
    assert choices["output"] == hash_of(folder / "decision.npz")
    packer = root / "witness-input"
    info = read(packer / "test.json")
    letters = info["letters"]
    assert info["sha"] == choices["test"]
    c = read(packer / "test-net.json")
    assert c["source"] == info["sha"]
    assert hash_of(packer / "test-net.npz") == c["sha"] == choices["comparison"]
    # Estimate the likely locations from proposal evidence. No test
    # targets or test recognition outputs are used to select highlights.
    heat = folder / "heat"
    spots = read(heat / "spots.json")
    assert spots["letters"] == letters
    assert spots["inputs"]["shapes"]["source"] == info["sha"]
    assert spots["inputs"]["alerts"]["source"] == c["sha"]
    assert spots["sha"] == hash_of(heat / "spots.npz")
    with np.load(heat / "spots.npz") as f:
        maps = f[spots["key"]]
    assert maps.shape == (2, len(letters), 2, 16, 16, 2)
    with np.load(folder / "decision.npz") as f:
        rank = f[pick + "_each"]
        assert "".join(book["query"][i] for i in f["index"]) == letters
    data = dict(
        version=1,
        chars=letters,
        stamp=hash_of(kit / "config.json"),
        study=hash_of(folder / "decision.json"),
        method=pick,
        spots=hash_of(heat / "spots.json"),
        styles={},
    )
    for i, style in enumerate(STYLES):
        entry = data["styles"][style] = candidate(root, book, style, letters)
        quality = rank[i, np.arange(len(letters)), entry["base"]]
        entry.update(
            order="".join(letters[j] for j in np.argsort(quality, kind="stable")),
            heat=pack(maps[i].tobytes()),
        )
        print(
            style,
            "first 20",
            entry["order"][:20],
            "alternate points",
            sum(entry["sizes"]),
            flush=True,
        )
    out.write_text(brief(data) + "\n")
    print(out, hash_of(out), out.stat().st_size)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--kit", type=Path, default=KIT)
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    prepare(a.root, a.kit, a.out or a.kit / "review.json")
