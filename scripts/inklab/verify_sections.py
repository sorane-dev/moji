"""Check standalone inference against the training implementation and edits."""

from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import json
import numpy as np
import torch
from cut_design import family
from cut_export import Design
from cut_geometry import prepare
from cut_infer import load_panel
from cut_profiles import KIT, load_kit, load_rules
from elastic_curves import Contours
from section_edit import Session
from section_profiles import load
from select_sections import Workshop, reduced
from sources import ROOT, hash_of
from verify_cut_port import TEST


def compare(job):
    o, name, group = job
    torch.set_num_threads(1)
    p = reduced(load_panel(o.root, group, o.limit))
    src, key = family(group)
    w = Workshop(o.root)
    engine, doc = load_kit()
    heads, pack = load(KIT)
    ref = pack["profiles"][name]
    rule = load_rules(doc["profiles"][name])["kanji"]
    face = Contours(w.files[src])
    error = 0.0
    peak = 0.0
    count = 0
    wrong = 0
    nn = len(p.chars)
    joins = np.zeros((2, 4), int)
    basic = np.zeros_like(joins)
    diff = np.zeros((2, 2), int)
    bars = 0
    touched = 0
    links = 0
    residual = []

    def render(raw):
        return art.pixels(np.rint((it["x"].astype(float) + raw) / 0.128).astype(np.int32))

    for j, row in enumerate(w.complete(p, key, ["bridge"])):
        c = p.chars[j]
        paths = face.get(c)
        it = prepare(paths)
        art = Design(paths, {}, it)
        x = it["x"].astype(float)
        assert np.array_equal(x, p.items[j]["x"])
        ss = Session.setup(it, c, rule, heads, ref, engine.gaps, w.ids)
        z = ss.outcome()
        r = row["bridge"]
        error += abs(z - r).sum()
        count += z.size
        peak = max(peak, abs(z - r).max())
        wrong += np.sum(np.rint((x + z) / 0.128) != np.rint((x + r) / 0.128))
        # Pick one pair per character with a recorded correspondence,
        # closest to the decision boundary. Ask for the opposite relation.
        image = render(z)
        active = ss.audit(image)
        links += len(active)
        if active:
            values = np.array([q["prob"] for q in ss.info["contacts"]])
            keep = np.flatnonzero(np.array(active) >= 0)
            if len(keep):
                i = keep[np.argmin(abs(values[keep] - 0.5))]
                old = active[i]

                def response(penalty, tests):
                    delta = ss.outcome(
                        dict(stamp=ss.info["stamp"], contacts={str(i): 1 - old * 2}),
                        tangent=penalty,
                    )
                    after = ss.audit(render(delta))
                    ok = int(after[i] == 1 - old)
                    tests[old] += [
                        1,
                        ok,
                        int(after[i] < 0),
                        int(
                            any(
                                t != u
                                for k, (t, u) in enumerate(zip(active, after, strict=True))
                                if k != i
                            )
                        ),
                    ]
                    return ok

                a = response(0.0, basic)
                b = response(18.0, joins)
                diff[a, b] += 1
        if ss.info["bands"]:
            # Test the largest array of neighbouring width observations.
            k = max(range(len(ss.info["bands"])), key=lambda i: ss.info["bands"][i]["n"])
            delta = ss.outcome(dict(stamp=ss.info["stamp"], bands={str(k): 1.0}))
            bars += 1
            motion = float(
                (ss.changes[k] @ (delta - z).ravel())[0] / (0.12 * ss.info["bands"][k]["n"])
            )
            residual.append(motion)
            touched += motion > 0
        if (j + 1) % 200 == 0:
            print(name, j + 1, int(wrong), round(peak, 7), flush=True)
    face.close()
    if error / count > 1.0e-4:
        raise ValueError((name, error / count))
    return name, dict(
        n=nn,
        peak=float(peak),
        count=count,
        wrong=int(wrong),
        mae=float(error / count),
        links=links,
        joins=joins.tolist(),
        normal_only=basic.tolist(),
        change=diff.tolist(),
        bars=bars,
        increased=int(touched),
        growth=np.quantile(residual, [0.1, 0.5, 0.9]).tolist() if bars else [],
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--workers", type=int, default=3)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    if a.limit and not a.out:
        p.error("use --out for a reduced check")
    with ProcessPoolExecutor(max_workers=a.workers) as pool:
        rows = dict(pool.map(compare, [(a, k, g) for k, g in TEST.items()]))
    results = dict(families=rows, limit=a.limit, catalog=hash_of(KIT / "sections/profiles.json"))
    (a.out or a.root / "section-port.json").write_text(
        json.dumps(results, indent=1, allow_nan=False) + "\n"
    )
