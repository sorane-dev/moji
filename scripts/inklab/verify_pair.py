"""Compare a shipped pair editor to PyTorch, FontTools, HarfBuzz and FreeType."""

from argparse import ArgumentParser
from base64 import b64decode
from pathlib import Path
import json
from tempfile import TemporaryDirectory

import numpy as np
import torch

from counterform import restore, relation
from counterform_edit import adjust
from cubic import build_otf
from ids_tree import write
from pieces_data import STYLES
from portable_pair import PAGE
from rays_inventory import Inventory, geometry, ROLES
from sources import ROOT, hash_of
from tree_data import Corpus
from verify_field import browser, change, floats
from verify_forms import compare, loadfont

PROBE = """
async data=>{
 const pen=await pairReady,{style,query}=data;
 function pack(arr){
   const u=new Uint8Array(arr.buffer,arr.byteOffset,arr.byteLength);let s="";
   for(let i=0;i<u.length;i+=4096)s+=String.fromCharCode(...u.subarray(i,i+4096));
   return btoa(s);
 }
 const rows=[],log=[];
 for(const [c,k,a,b,choice] of query){
   const render=pen.draw(style,k,a,b,choice);
   const extra=[];
   if(log.length<3)for(const j of [1,2,3])extra.push(pack(pen.draw(style,k,a,b,choice,pen.mode,j)));
   const row=pairRow(c.codePointAt(0),render);
   rows.push(row);
   log.push({ms:render.ms,channels:extra,raw:pack(render.raw),
     motion:render.parts.map(s=>pack(Float32Array.from(s.step))),
     pos:row.parts.flatMap(p=>p.coords)});
 }
 const font=pen.font(style,rows.reverse());
 return {stamp:pen.stamp,method:pen.mode,log,otf:pack(font.bytes)};
}
"""


def testbook(stock, corpus, count):
    # Unseen in training, random roles, non-BMP, then a private-use
    # assignment independent of the IDS register.
    rng = np.random.default_rng(510)
    query = []
    selected = set()

    def put(c, node, other=False):
        if isinstance(node, str) or node[0] not in ROLES or c in selected:
            return
        op, k = node
        a, b = map(write, k)
        if any((op, j, key) not in stock.entries for j, key in enumerate([a, b])):
            return
        choice = [
            int(rng.integers(len(stock.entries[op, j, key]))) if other else 0
            for j, key in enumerate([a, b])
        ]
        query.append([c, op, a, b, choice])
        selected.add(c)

    for c in "杜蓋飴評":
        put(c, corpus.rules.one(c))
    for c, node in corpus.rules.entries.items():
        if ord(c) > 65535:
            put(c, node, True)
            if len([row[0] for row in query if ord(row[0]) > 65535]) >= 3:
                break
    put(chr(0xE011), ("⿰", ("木", "土")), True)
    put(chr(0xF0001), ("⿰", ("木", "土")), True)
    for i in rng.permutation(len(corpus.rows["test"])):
        c = corpus.rows["test"][i][0]
        put(c, corpus.rules.one(c), len(query) % 2 == 0)
        if len(query) >= count:
            break
    return query


@torch.inference_mode()
def test(page, root, style, corpus, count, model):
    net, cfg = restore(model)
    stock = Inventory(root, style)
    query = testbook(stock, corpus, count)
    run = page.evaluate(PROBE, dict(style=style, query=query))
    assert run["stamp"]["network"] == hash_of(model / "model.safetensors")
    assert run["stamp"][style] == stock.meta["sha"]
    errors = []
    local = []
    checks = []
    pixels = []
    references = {}
    times = []
    for (c, op, a, b, choice), row in zip(query, run["log"], strict=True):
        pair = stock.pair(op + a + b, choice)
        layers, origin = geometry(pair, style)
        view, z, link = origin[2]
        mask = torch.ones((1, len(z)), dtype=torch.bool)
        x = torch.from_numpy(z).float()[None]
        adj = torch.from_numpy(link).long()[None]
        if row["channels"]:
            bias = relation(x, adj, mask).numpy()
            check = [
                change(floats(v), u)[0]
                for u, v in zip(
                    [z, view.astype("f") / 255.0 - 0.25, bias], row["channels"], strict=True
                )
            ]
            checks.append(check)
        delta, log = net(x, torch.from_numpy(view)[None], adj, mask)
        raw = torch.cat([delta, log], -1).numpy()
        errors.append(change(raw, floats(row["raw"])))
        out, _ = adjust(
            layers,
            origin,
            delta[0].numpy().astype(float),
            log[0].numpy().astype(float),
            run["method"],
        )
        coords = np.zeros_like(origin[0], dtype=float)
        for (_, pts), take in zip(out[0] + out[1], origin[1], strict=True):
            coords[take] = pts
        step = coords - origin[0]
        local.append(change(step, np.concatenate([floats(v) for v in row["motion"]])))
        diff = np.rint(coords.reshape(-1) * 1000 / 128) - row["pos"]
        pixels.extend(abs(diff))
        assert abs(diff).max() <= 1, (c, max(abs(diff)))
        # Permit FP32 ties to round to the adjacent integer. Test the CFF
        # writer independently using the precise integer coordinates sent.
        pos = np.array(row["pos"], float).reshape(-1, 2) * 0.128
        references[ord(c)] = [
            (cmd, pos[take]) for (cmd, _), take in zip(out[0] + out[1], origin[1], strict=True)
        ]
        times.append(row["ms"])
    with TemporaryDirectory() as tmp:
        ref = Path(tmp) / "ref.otf"
        doc = Path(tmp) / "js.otf"
        doc.write_bytes(b64decode(run["otf"]))
        ref.write_bytes(build_otf(references, preserve=True))
        loadfont(page, doc)
        difference = compare(doc, ref, "".join(c for c, *_ in query))
    stats = dict(
        stamp=run["stamp"],
        method=run["method"],
        style=style,
        query=query,
        variables=len(pixels),
        mismatch=int(np.count_nonzero(pixels)),
        params=cfg["parameters"],
        ms=np.percentile(times, [5, 50, 95]).tolist(),
        channels=np.max(checks, axis=0).tolist(),
        delta=np.max(errors, axis=0).tolist(),
        smooth=np.max(local, axis=0).tolist(),
        image=difference,
    )
    print(
        style,
        len(query),
        {k: v for k, v in stats.items() if k not in ("query", "stamp")},
        flush=True,
    )
    assert max(stats["channels"]) < 1.0e-5
    assert max(stats["delta"]) < 0.0005 and max(stats["smooth"]) < 0.0005
    assert stats["mismatch"] / stats["variables"] < 0.0005
    return stats


def run(root, file, model, out, count, chrome):
    torch.set_num_threads(1)
    corpus = Corpus(root)
    with browser(chrome) as b:
        q = b.new_page()
        errors = []
        q.on("pageerror", lambda e: errors.append(str(e)))
        q.context.set_offline(True)
        q.goto(file.resolve().as_uri())
        results = [
            test(q, root, name, corpus, count, model or root / "rays-model") for name in STYLES
        ]
        assert not errors, errors
        if out:
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(
                json.dumps(
                    dict(file=hash_of(file), chrome=b.version, results=results),
                    ensure_ascii=False,
                    indent=1,
                )
                + "\n"
            )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--file", type=Path, default=PAGE)
    p.add_argument("--model", type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--count", type=int, default=48)
    p.add_argument("--chrome", default="/usr/bin/google-chrome")
    run(**vars(p.parse_args()))
