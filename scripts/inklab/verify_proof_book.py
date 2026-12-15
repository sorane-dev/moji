"""Cross-check native, browser and re-read Type 2 contours, including substitutions."""

from argparse import ArgumentParser
from base64 import b64encode, b64decode
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

import numpy as np

from kana_data import read, index, PANEL, positions
from panel_context import PLATES, write, read_json
from proof_bank import Inventory, FOLDER
from proof_bench import uncut
from print_data import Face
from metrics import topology
from sources import ROOT, hash_of
from syllable_proof import PROOF, check, example
from verify_field import browser
from verify_syllables import connect

SCRIPT = PROOF.replace("[raw,settings,part]", "[raw,settings,part,plan]").replace(
    " const result=await edition.font();",
    """
 const table=await edition.complete();
 const {instance}=await WebAssembly.instantiate(await unpack64(pressKit.code),{});
 const tools=pressTools(instance.exports);
 const rows=table.rows.map(row=>row.b&&!["\u3099","\u309a"].includes(row.c)?tools.refine(row,plan).out:row);
 const result={...table,rows,...proofFont(packed.font,rows,table.imports,packed.authors)};
""",
)


def examine(q, root, mode, split, tmp):
    plate = read(root)
    bank = Inventory(root)
    prior = read_json(bank.folder / (split + ".json"))
    report = {}
    for j, i in enumerate(positions(split)):
        name = PANEL[split][j]
        t = monotonic()
        raw = b64encode(plate[i, index(PLATES["both"])].tobytes()).decode()
        doc = example(j) if split == "test" and j < 2 else None
        answer = q.evaluate(SCRIPT, [raw, {}, doc, mode])
        path = tmp / "result.otf"
        out = check(b64decode(answer["otf"]), answer, path)
        x = np.frombuffer(b64decode(answer["points"]), "<f8").reshape(-1, 6)
        take = []
        start = 0
        for c, r, _ in answer["slots"][: len(answer["slots"]) - answer["imports"]]:
            size = sum(r)
            if c not in ["　", "\u3099", "\u309a"]:
                take.append(x[start : start + size])
            start += size
        curves = bank.folder / mode / (name + ".npy")
        prior_row = prior["results"][mode][name]
        assert hash_of(curves) == prior_row["curves"]
        worst = float(abs(np.concatenate(take) - np.load(curves)).max())
        print(mode, name, round(monotonic() - t, 2), worst, len(out["raster"]), flush=True)
        assert worst < 1e-7, worst
        unbounded = []
        glyphs = bank.config[name]["glyphs"]
        for s in (128, 96, 64):
            face = Face(path, s)
            fails = []
            for entry in glyphs:
                gid = entry["gid"]
                face.draw_gid(gid)
                ink, holes = topology(uncut(face) >= 128)
                if (ink, holes) != (entry["b"], len(entry["r"]) - entry["b"]):
                    fails.append(gid)
            unbounded.append(fails)
        assert [len(f) for f in unbounded] == prior_row["unclipped"][:3]
        report[name] = dict(
            native=worst,
            otf=out["error"],
            slots=len(glyphs),
            substitutions=out["substitutions"],
            glyphs=out["glyphs"],
            errors=unbounded,
            sha=out["sha"],
        )
    return report


def audit(root, page, chrome, splits, mode):
    reports = {}
    with TemporaryDirectory() as temp, browser(chrome) as b:
        q = b.new_page()
        q.context.set_offline(True)
        errors = connect(q, page)
        for label in splits:
            reports.update(examine(q, root, mode, label, Path(temp)))
        assert not errors, errors
    write(
        root / FOLDER / ("browser-" + mode + ".json"),
        dict(page=hash_of(page), mode=mode, results=reports),
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--page", type=Path, default=ROOT / FOLDER / "syllables.html")
    p.add_argument("--chrome", default="/usr/bin/google-chrome")
    p.add_argument("--splits", nargs="+", default=["val", "test", "final"])
    p.add_argument("--mode", default="fine", choices=["display", "book", "fine"])
    audit(**vars(p.parse_args()))
