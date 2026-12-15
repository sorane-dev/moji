"""Check the shipping classifier against independent PyTorch scoring.

Read only aggregated counts into the release. CFFs, input curves,
positions and training files are not needed by readers of the report.
"""

from argparse import ArgumentParser
from pathlib import Path
import json
from hashlib import sha256
import numpy as np
import torch

from sources import ROOT, hash_of
from tip_detect import NAMES, records, prep, restore, predict, select
from tip_discover import package
from tip_web import OUT


def report(o):
    root = o.root / "nibs" / "print-check"
    page = o.page.read_text()
    src = page.split("<script>")[1].split("const $=id=>document.getElementById(id);")[0]
    pack = json.loads(
        page.split('<script id="tip-data" type="application/json">')[1].split("</script>")[0]
    )
    result = json.loads((root / "check.json").read_text())
    doc = json.loads(o.discovery.read_text())
    net, cfg = restore(o.root, "full")
    model = package(net, cfg)
    assert model == pack["finder"]
    tags, x = prep(records(o.root, "eval"), "full")
    reference = predict(net, torch.from_numpy(x))
    output = np.zeros_like(reference)
    alive = np.zeros(len(tags), bool)
    for record in result["records"]:
        name = record["name"]
        assert sha256(src.encode()).hexdigest() == record["header"]
        assert record["reader"] == pack["reader"]["parser"]
        assert record["model"] == model["sha"]
        ids = tags[:, 2] == NAMES.index(name)
        assert not alive[ids].any()
        alive[ids] = True
        output[ids] = np.fromfile(root / (name + ".scores"), dtype="<f4")
    assert np.all(alive)
    cuts = np.array(cfg["thresholds"])[tags[:, 4]]
    different = (reference >= cuts) != (output >= cuts)
    d = np.abs(output - reference)
    result.update(
        page=hash_of(o.page),
        discovery=hash_of(o.discovery),
        spotWeights=model["source"],
        curveWeights=pack["weights"],
        means=pack["basis"],
        coverageFields=["sourceGlyphs", "proposed", "selected", "selectedAligned", "generated"],
        comparisons=dict(
            reference=doc["scores"]["full"]["overall"],
            shipped=select(tags, output, cfg["thresholds"])["overall"],
            changes=int(different.sum()),
            maximum=float(d.max()),
            mean=float(d.mean()),
        ),
        zero="Aggregate counts absent from counts are zero. Individual records include explicit *_risk entries.",
        summary=dict(
            sourceRings=sum(r["contours"] for r in result["records"]),
            sourceCFFs=len(list(root.glob("*-original.otf"))),
            outputCFFs=len(list(root.glob("*-locked.otf"))),
            **{
                key: sum(r["counts"][key] for r in result["records"])
                for key in [
                    "float_auto_risk",
                    "float_locked_risk",
                    "otf_auto_risk",
                    "otf_locked_risk",
                ]
            },
        ),
    )
    print(result["comparisons"])
    print(result["summary"])
    assert doc["scores"]["full"]["overall"]["n"] == len(tags)
    assert np.isfinite(d).all() and not different.any() and d.max() < 0.0001
    o.out.write_text(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=1) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--page", type=Path, default=OUT)
    p.add_argument("--discovery", type=Path, default=OUT.with_name("nibs-discovery.json"))
    p.add_argument("--out", type=Path, default=OUT.with_name("nibs-prints.json"))
    report(p.parse_args())
