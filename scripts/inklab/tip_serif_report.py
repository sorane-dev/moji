"""Publish aggregates, never the source curves, for the first serif study."""

from argparse import ArgumentParser
from pathlib import Path
import json
from sources import ROOT, hash_of


def read(path):
    return json.loads(path.read_text())


def run(root, out):
    base = root / "nibs"
    dev = base / "serif-dev"
    held = base / "serif-held"
    a, b = (read(s / "results.json") for s in (dev, held))
    assert a["weights"] == b["weights"] and a["measures"] == b["measures"]
    names = ["serif", "serif-one", *sorted({key.split(":")[0] for key in a["weights"]})]
    fits = {name: read(base / name / "config.json") for name in names}
    for name in names:
        weight = hash_of(base / name / "model.safetensors")
        assert weight == a["weights"].get(name, a["dev"]["kage"]["source"].get(name))
    r = dict(
        models=fits,
        methods=a["weights"],
        measures=a["measures"],
        additional=read(held / "ipa.json"),
        arcs={},
        selection={},
    )
    for scope in ["dev", "valid", "held"]:
        folder = held if scope == "held" else dev
        r["arcs"][scope] = (b if scope == "held" else a)[scope]
        if scope == "dev":
            continue
        sel = read(folder / f"{scope}-contrast.json")
        assert sel["data"] == hash_of(folder / f"{scope}-kage.npz")
        n = sel["all"]["single"][sel["model"]]["n"]
        assert n == r["arcs"][scope]["kage"]["scores"][sel["model"]]["n"]
        if scope == "held":
            assert n == 4616
        r["selection"][scope] = sel
    out.write_text(json.dumps(r, separators=(",", ":"), allow_nan=False) + "\n")
    print(out, out.stat().st_size)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path, default=Path("presets/ink-lab/nibs-serifs.json"))
    run(**vars(p.parse_args()))
