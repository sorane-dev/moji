"""Measure the distributed WASM generator on the held-out columns in Chrome.

The intervention here is solely changing storage precision or the number of
integration steps. A string is assembled once and read by the same literal
Unicode path as the UI, including positions having no fine annotation.
"""

from argparse import ArgumentParser
from base64 import b64decode
from hashlib import sha256
import json
from pathlib import Path
from time import monotonic

import numpy as np
from jibo_data import read
from linked_data import load
from linked_draft import DEFAULT
from portable_field import package
from score_linked import Observe, contrasts, details, read_trial, show, summarise
from sources import HERE, ROOT, hash_of
from verify_field import browser, launch

TRIALS = {"fp12": (False, 12), "web12": (True, 12), "web20": (True, 20)}
PROBE = """spec=>{
  const t=performance.now(), r=field.draw(spec), ms=performance.now()-t;
  if(!r.ink.every(Number.isFinite)) throw Error("non-finite ink");
  const bytes=new Uint8ClampedArray(r.ink.length);
  for(let i=0;i<r.ink.length;i++)bytes[i]=255*r.ink[i];
  let s='';
  for(let j=0;j<bytes.length;j+=8192)s+=String.fromCharCode(...bytes.subarray(j,j+8192));
  return {ink:btoa(s),tags:r.tags,pitch:r.pitch,ids:r.ids,readings:r.readings,ms};
}"""


def strings(rows, meta):
    assert meta["default"] == DEFAULT
    supported = [""] + [f["char"] if f["slots"] else "" for f in meta["forms"]]
    chars = " " + meta["chars"]
    for y, v in zip(rows["y"], rows["v"], strict=True):
        t = "".join(supported[b] or chars[a] for a, b in zip(y, v, strict=True))
        assert len(t) == len(y)
        yield t


def key_for(text, db, method, n, cut):
    return dict(
        query=db["query"],
        method=method,
        source=hash_of(HERE / "web/field.js"),
        table=sha256("".join(text).encode()).hexdigest(),
        n=n,
        limit=cut,
    )


def run(a, trial):
    tick = monotonic()
    out = a.out / trial
    out.mkdir(exist_ok=True, parents=True)
    (a.root / "portable").mkdir(exist_ok=True)
    compressed, steps = TRIALS[trial]
    doc = package(a.root, out, False, compressed)
    with browser(a.chrome) as b:
        page, fast = launch(b, a.root, doc)
        for n in a.lengths:
            d, db = load(a.root, "test", n)
            words = list(strings(d, doc["data"]))[: a.cut or None]
            cfg = key_for(words, db, DEFAULT, n, a.cut) | dict(
                archive=doc["meta"]["sha"],
                sources=doc["meta"]["sources"],
                mode=trial,
                steps=steps,
                chrome=b.version,
                relaxed=fast,
                probe=sha256(PROBE.encode()).hexdigest(),
            )
            for start in range(0, len(words), 24):
                end = min(start + 24, len(words))
                dest = out / f"{n}-{start:04d}.npz"
                record = dest.with_suffix(".json")
                if (
                    a.reuse
                    and dest.exists()
                    and record.exists()
                    and read(record) == dict(cfg=cfg, sha=hash_of(dest))
                ):
                    continue
                results = []
                for i in range(start, end):
                    spec = dict(
                        text=words[i],
                        method=DEFAULT,
                        seed=int(d["seeds"][i]),
                        steps=steps,
                        temp=1,
                        links=[-1] * (n - 1),
                        guide=1.55,
                        book="",
                        amount=0,
                        height=0,
                    )
                    row = page.evaluate(PROBE, spec)
                    assert np.array_equal(row.pop("readings"), d["y"][i])
                    row["ink"] = np.frombuffer(b64decode(row["ink"]), np.uint8).reshape(n * 64, 64)
                    results.append(row)
                raw = {k: np.stack([row[k] for row in results]) for k in results[0]}
                np.savez_compressed(dest, keys=np.arange(start, end), **raw)
                record.write_text(json.dumps(dict(cfg=cfg, sha=hash_of(dest)), indent=1) + "\n")
                print(
                    trial,
                    n,
                    end,
                    len(words),
                    round(np.mean(raw["ms"])),
                    round(monotonic() - tick, 2),
                    flush=True,
                )
        page.close()


def collect(a, n, trial, db, m):
    out = a.out / trial
    blocks = []
    cfg = None
    stamp = sha256()
    for start in range(0, m, 24):
        path = out / f"{n}-{start:04d}.npz"
        item = read(path.with_suffix(".json"))
        if cfg is None:
            cfg = item["cfg"]
        assert item["cfg"] == cfg and cfg["mode"] == trial and cfg["query"] == db["query"]
        assert cfg["limit"] == a.cut and cfg["method"] == DEFAULT and cfg["n"] == n
        assert (
            cfg["source"] == hash_of(HERE / "web/field.js")
            and cfg["probe"] == sha256(PROBE.encode()).hexdigest()
        )
        assert item["sha"] == hash_of(path)
        stamp.update(item["sha"].encode())
        with np.load(path) as z:
            blocks.append(dict(z))
    raw = {k: np.concatenate([r[k] for r in blocks]) for k in blocks[0]}
    assert np.array_equal(raw["keys"], np.arange(m))
    return raw, cfg, stamp.hexdigest()


def report(a):
    eye = Observe(a.root, "cpu")
    results = dict(split="test", judges=eye.stamps, cohorts={})
    for n in a.lengths:
        d, db = load(a.root, "test", n, answers=True)
        if a.cut:
            d = {k: v[: a.cut] for k, v in d.items()}
        size = len(d["y"])
        pg = d["id"][:, 0, 0]
        summary = results["cohorts"][n] = dict(
            query=db["query"], rows=size, pages=len(np.unique(pg)), runs={}, deltas={}
        )
        prev = {}
        for trial in TRIALS:
            raw, cfg, key = collect(a, n, trial, db, size)
            obs = read_trial(a.out / f"{trial}-{n}-seen.npz", key, d["y"], raw["ink"], eye, a.reuse)
            vals = details(eye, d, raw, obs, "specified")
            table = summarise(vals)
            show(f"{n} {trial}", table)
            actual = raw["ids"]
            assert np.all(
                np.where(
                    actual > eye.cfg["pad"],
                    eye.lookup[d["y"], np.maximum(actual - eye.cfg["pad"], 0)],
                    actual == d["y"],
                )
            )
            fine = d["v"] > 0
            assert (actual[fine] == eye.cfg["pad"] + d["v"][fine]).all()
            summary["runs"][trial] = dict(
                cfg=cfg,
                values=table,
                sha=key,
                implicit_forms=int(((actual > eye.cfg["pad"]) & ~fine).sum()),
                ms=np.quantile(raw["ms"], [0.1, 0.5, 0.9]).tolist(),
            )
            for ref, (base, alt, old, stat) in prev.items():
                assert base["sources"] == cfg["sources"] and base["table"] == cfg["table"]
                for k in ["tags", "pitch", "ids"]:
                    assert np.array_equal(raw[k], alt[k])
                diff = contrasts(vals, stat, pg, d["book"])
                change = (
                    abs(raw["ink"].astype("float32") - alt["ink"]).reshape(size, -1).mean(1) / 255.0
                )
                summary["deltas"][trial + "-" + ref] = dict(
                    differences=diff,
                    mae=float(change.mean()),
                    q95=float(np.quantile(change, 0.95)),
                    flips=int((obs["read"] != old["read"]).sum()),
                    flips_fine=int(((obs["form"] != old["form"]) & d["multi"]).sum()),
                )
            prev[trial] = (cfg, raw, obs, vals)
    (a.out / "scores.json").write_text(json.dumps(results, indent=1, allow_nan=False) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--chrome", default="/usr/bin/google-chrome")
    p.add_argument("--out", type=Path)
    p.add_argument("--lengths", nargs="+", type=int, choices=[4, 8], default=[4, 8])
    p.add_argument("--cut", type=int, default=0)
    p.add_argument("--reuse", action="store_true")
    p.add_argument("--trial", choices=[*TRIALS, "score", "all"], default="all")
    a = p.parse_args()
    if a.cut and not a.out:
        p.error("provide a separate output path for a limited run")
    if a.out is None:
        a.out = a.root / "portable/columns"
    for trial in TRIALS:
        if a.trial in (trial, "all"):
            run(a, trial)
    if a.trial in ("score", "all"):
        report(a)
