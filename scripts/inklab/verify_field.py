"""Reproduce the browser draws on CPU. Check the plan, conditioning,
velocity and integrated gray image, separately for each codec.
"""

from argparse import ArgumentParser
from base64 import b64decode
from contextlib import contextmanager
import json
from pathlib import Path
import tempfile

import numpy as np
import torch

from column_bank import PITCH
from column_clarity import RELEASE
from jibo_data import read
from kuzu import sample
from linked_draft import encode
from linked_ink import CHOICES, Linked
from portable_field import package, quantize
from sources import HERE, ROOT, hash_of

TESTS = [
    ("山の花の色", "200008316", "clear", "?1?0"),
    ("山𛂙花の色", "200008316", "clear", "?1?0"),
    ("四の君にあはせ給", "", "quiet_extra", "?1?10??"),
    ("に𛂋", "", "tokens", "?"),
    ("はるのよにはなをみるかな", "200010454", "extra", "00?1??1101?"),
    ("月夜の春", "", "flow", "111"),
    ("あいの春山人", "200003076", "pressure", "?????"),
    ("山川草木", "100249376", "lucid", "???"),
]

PROBE = """
(spec)=>{
 const pack=x=>{
   const bytes=new Uint8Array(x.buffer,x.byteOffset,x.byteLength);
   let s='';for(let i=0;i<bytes.length;i+=4096)s+=String.fromCharCode(...bytes.subarray(i,i+4096));
   return btoa(s)
 };
 const start=performance.now();
 const {noise,uniforms}=field.draws(spec.seed,[...spec.text].length);
 const trace=[];
 const {tags,ids,readings,pitch,words,charts,blank,options}=field.prepare(spec,uniforms,null,trace);
 const clock=performance.now();
 const direct=field.velocity(noise,spec.testTime,false);
 const both=field.guided(noise,spec.testTime,{charts,options},spec.guide);
 const ray=performance.now();
 const ink=field.denoise({charts,options},noise,spec.steps,spec.guide);
 return {time:[clock-start,ray-clock,performance.now()-ray],tags,ids,readings,trace,pitch,
         words:pack(words),charts:pack(charts),blank:pack(blank),direct:pack(direct),
         both:pack(both),ink:pack(ink),noise:pack(noise),uniforms}
}
"""


def test_inputs(count, steps):
    for i, (text, book, key, layout) in enumerate(TESTS[:count]):
        assert len(text) == len(layout) + 1
        yield dict(
            text=text,
            book=book,
            links=[int(s) if s != "?" else -1 for s in layout],
            method=key,
            temp=1.0 if i < 2 else 0.92,
            amount=0 if i < 2 else 0.3,
            height=0 if i < 2 else -0.13,
            guide=1.0 if i == 3 else 1.55,
            seed=214170 + max(0, i - 1),
            steps=steps,
            testTime=0.29,
        )


def rng(seed, n):
    # Fixed 32-bit permutation followed by the polar transform.
    a = np.arange(1, 4 * n + 4096 * n + 1, dtype=np.uint32)
    a = a * np.uint32(0x9E3779B9) + np.uint32(seed)
    a = (a ^ (a >> 16)) * np.uint32(0x21F0AAAD)
    a = (a ^ (a >> 15)) * np.uint32(0x735A2D97)
    u = ((a ^ (a >> 15)).astype(np.float64) + 0.5) / 2**32
    r = np.sqrt(-2 * np.log(u[4 * n :: 2]))
    t = u[4 * n + 1 :: 2] * (2 * np.pi)
    return u[: 4 * n], np.c_[r * np.cos(t), r * np.sin(t)].astype("float32").reshape(1, n * 64, 64)


def floats(s):
    return np.frombuffer(b64decode(s), "<f4")


def change(a, b):
    a = np.asarray(a, dtype="float64").ravel()
    b = np.asarray(b, dtype="float64").ravel()
    assert a.shape == b.shape and np.isfinite(a).all() and np.isfinite(b).all()
    x = np.abs(a - b)
    return [float(np.max(x)), float(x.mean()), float(np.mean(x**2) ** 0.5)]


def round_system(s):
    net = s.network("spelled")
    with torch.no_grad():
        for key, v in net.named_parameters():
            if v.ndim == 2 and key.endswith(".weight") and v.numel() >= 8192:
                scale, c = quantize(v.numpy())
                v.copy_(torch.from_numpy(c * scale[:, None]))
        s.avg = (s.avg * 255).round().clip(0, 255) / 255


@torch.inference_mode()
def torch_draw(s, spec, run, level, noise, t):
    raw = "".join(
        s.cfg["forms"][s.items[c] - 1]["sound"] if c in s.items else c for c in spec["text"]
    )
    y, v = encode(s, spec["text"], raw, 1)
    b = torch.tensor([s.books.index(spec["book"]) + 1 if spec["book"] else 0])
    h = CHOICES[spec["method"]]
    p = s.planner(h.planner)
    net = s.network(h.paint)
    keys = torch.from_numpy(s.extended(y, v))
    tags = torch.tensor([run["tags"]])
    assert s.classes and run["ids"] == keys[0].tolist()
    assert run["readings"] == y[0].tolist()
    parts = []
    for j, z in enumerate(p(keys, b, tags)):
        if j == 1:
            z = z + h.clarity * s.bias[keys]
        q = torch.softmax(z / max(0.1, spec["temp"] * h.temp), dim=-1)[0]
        parts.append(q)
        expected = (q.cumsum(-1) < torch.tensor(level[j::4], dtype=torch.float32)[:, None]).sum(-1)
        if j == 0:
            expected[-1] = -1
            for k, forced in enumerate(spec["links"]):
                if forced >= 0:
                    expected[k] = forced
        assert torch.equal(tags[0, :, j], expected), (spec, tags[0, :, j], expected)
    pitch = np.exp(PITCH[tags[0, :, 2].numpy()] + spec["height"] * 0.108 / 0.28)
    charts = torch.tensor(s.avg[keys.numpy(), tags[:, :, 1].numpy()].reshape(1, -1, 16))
    if not h.chart:
        charts.zero_()
    token = net.token(keys, tags, spec["amount"], spec["height"])
    token = token + (h.force - 1) * (net.code(keys) - net.code.base(net.code.parent[keys]))
    words = token * 0.6 + net.book(b)[:, None] * 0.23
    other = net.code(torch.zeros_like(keys)) * 0.6 + net.book(b * 0)[:, None] * 0.23
    direct = net(torch.from_numpy(noise), torch.tensor([t]), keys, b, charts, token)
    pull = ("fade", h.pull, RELEASE.get(h.window)) if h.pull else 0
    ink = sample(
        net,
        keys,
        b,
        [0],
        spec["steps"],
        spec["guide"],
        charts=charts,
        embedding=token,
        consistency=pull,
        initial_noise=noise,
    )
    return dict(
        ink=ink,
        charts=charts,
        words=words,
        blank=other,
        direct=direct,
        trace=torch.cat(parts, -1),
        pitch=pitch,
    )


@contextmanager
def browser(chrome):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as toolkit:
        b = toolkit.chromium.launch(executable_path=chrome, headless=True, args=["--disable-gpu"])
        try:
            yield b
        finally:
            b.close()


def launch(b, root, doc, standard=False):
    q = b.new_page()
    with tempfile.TemporaryDirectory(dir=root / "portable") as part:
        file = Path(part) / "sample.html"
        src = (HERE / "web/field.js").read_text()
        data = json.dumps(doc, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
        file.write_text(
            "<!doctype html><meta charset=utf-8><script>"
            + src
            + "\nconst bundle="
            + data
            + ";</script>"
        )
        q.goto(file.resolve().as_uri())
        fused = q.evaluate(
            """async mode=>{window.field=await createField(bundle,mode);return field.fused}""",
            standard,
        )
    return q, fused


def verify(root, out, chrome, count, steps, model, saved, standard):
    local = {"root": root, "model": model}
    ref = Linked(**local)
    rounded = Linked(**local)
    round_system(rounded)
    results = dict(model=hash_of((model or root / "linked-ink") / "model.safetensors"), cases={})
    with browser(chrome) as b:
        results["chrome"] = b.version
        for quant, s in [(False, ref), (True, rounded)]:
            key = "int8" if quant else "float"
            base = root / "portable"
            if saved:
                doc = read(base / f"runtime{int(quant)}.json")
            else:
                doc = package(root, base, False, quant, model)
            assert doc["meta"]["sources"]["flow"] == results["model"]
            page, fast = launch(b, root, doc, standard)
            info = results["cases"][key] = dict(relaxed=fast, archive=doc["meta"]["sha"], items=[])
            print(key, "fused", fast)
            for i, spec in enumerate(test_inputs(count, steps)):
                run = page.evaluate(PROBE, spec)
                levels, x = rng(spec["seed"], len(spec["text"]))
                assert change(run["uniforms"], levels)[0] == 0
                assert change(floats(run["noise"]), x)[0] < 1.0e-5
                target = torch_draw(s, spec, run, levels, x, spec["testTime"])
                delta = {
                    name: change(
                        run[name] if name in ("trace", "pitch") else floats(run[name]), array
                    )
                    for name, array in target.items()
                }
                raw = (
                    target if not quant else torch_draw(ref, spec, run, levels, x, spec["testTime"])
                )
                total = change(floats(run["ink"]), raw["ink"])
                item = dict(spec=spec, ms=run["time"], errors=delta, to_full=total)
                info["items"].append(item)
                print(
                    i,
                    spec["text"],
                    "ms",
                    round(run["time"][-1]),
                    "max",
                    *(round(v[0], 7) for v in delta.values()),
                    "inkMAE",
                    round(total[1], 6),
                    flush=True,
                )
                assert (
                    max(v[0] for name, v in delta.items() if name not in ("ink", "direct")) < 3.0e-5
                )
                assert delta["direct"][0] < 0.001
                assert delta["ink"][1] < 0.001
            page.close()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, ensure_ascii=False, indent=1, allow_nan=False) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--chrome", default="/usr/bin/google-chrome")
    p.add_argument("--steps", type=int, default=12)
    p.add_argument("--count", type=int, default=len(TESTS))
    p.add_argument("--model", type=Path)
    p.add_argument("--standard", action="store_true")
    p.add_argument("--saved", action="store_true")
    p.add_argument("--out", type=Path, default=ROOT / "portable/verification.json")
    verify(**vars(p.parse_args()))
