"""Deploy the actual four contextual networks in one portable browser proof.

The generated page contains only learned parameters, counts, source
credits, and a new experimental proof font. No scanned pages and no
validation / test passages are emitted.
"""

import argparse
from base64 import b64encode
import json
from pathlib import Path
from html import escape

from sources import ROOT, HERE
from spelling_engine import engine
from spelling_data import RADIUS
from specimen import make_font


def json_safe(x):
    return json.dumps(x, separators=(",", ":"), ensure_ascii=False, allow_nan=False).replace(
        "<", "\\u003c"
    )


def numeric(root):
    e = engine(root)
    tokens = next(iter(e.net.models.values()))[1].keys
    weights = []
    for net, v in e.net.models.values():
        assert tokens == v.keys and net.window == RADIUS * 2 + 1
        assert net.target.embedding_dim == 48
        layer = {}
        for k, t in net.named_parameters():
            raw = t.detach().cpu().numpy().astype("<f4", copy=False).tobytes()
            layer[k] = b64encode(raw).decode("ascii")
        weights.append(layer)
    return dict(
        tokens=tokens, weights=weights, choices=e.a.choices.tolist(), chains=e.chains, **e.data
    )


def build(root, out):
    src = root / "jibo-demo"
    compiled = numeric(root)
    chars = [f["char"] for f in compiled["forms"]]
    f = make_font(src / "InkLabJibo.ttf", chars)
    base = HERE / "web"
    page = (base / "spelling.html").read_text()
    for marker, value in {
        "/*CSS*/": (base / "common.css").read_text(),
        "/*FONT*/": f,
        "/*PARAMS*/": json_safe(compiled),
        "/*ENGINE*/": (base / "spelling.js").read_text(),
        "<!--ACK-->": escape((src / "SOURCE.txt").read_text()),
    }.items():
        assert marker in page
        page = page.replace(marker, value)
    out.parent.mkdir(exist_ok=True, parents=True)
    out.write_text("\n".join(line.rstrip() for line in page.splitlines()) + "\n")
    print(out, out.stat().st_size, flush=True)


def verify(root, out, chrome):
    import numpy as np
    from playwright.sync_api import sync_playwright

    e = engine(root)
    tests = [
        ["はるのよのさくらの花", "", "", 1],
        ["山の花のさくころには", list(e.books)[4], "", 1],
        ["四の君にあはせ給", "", "𛂞は𛂞𛂋𛂋", 1],
        ["ゐろはにほへと。\nいろ𛂞にほへと、くれなゐ\n𠮷󠄂𛃻い", list(e.books)[0], "", 0.45],
        ["".join(e.code), "", "", 1.25],
        ["".join(e.a.modern), "", "", 0],
        [
            "ほとときすなくやさつきのあやめくさ\nたれかはしらむよゝのうつり",
            list(e.books)[-1],
            "",
            2,
        ],
    ]
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome, headless=True, args=["--disable-gpu"])
        errors = []
        page = browser.new_page(offline=True)
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.goto(out.resolve().as_uri())
        page.wait_for_selector("body.ready")
        delta = 0
        n = 0
        for args in tests:
            text, book, sample, strength = args
            expected = e.decide(text, book, sample, strength=strength)
            got = page.evaluate("a=>rule.choose(...a)", args)
            assert got["result"] == expected["result"], args
            for x, y in zip(expected["positions"], got["positions"], strict=True):
                assert [x[k] for k in ["sound", "index", "best", "char", "locked"]] == [
                    y[k] for k in ["sound", "index", "best", "char", "locked"]
                ]
                for a, b in zip(x["candidates"], y["candidates"], strict=True):
                    assert a["char"] == b["char"]
                    for field in ("pooled", "book", "probability"):
                        delta = max(delta, abs(a[field] - b[field]))
                        assert np.isclose(a[field], b[field], atol=1e-6)
                    n += 1
        print(f"Python / JS max probability difference {delta:.8g} over {n} candidates")
        if e.chains:
            trials = [
                ("ははのはは", "200003967", "", {1: "は"}),
                ("ははのはは", "200003967", "", {5: "𛂞"}),
                ("りけりのものの光\nりけり", "", "", {}),
                ("山の花のさくころに\nもとのものに", "", "の𛂙の", {2: "の"}),
                ("".join(e.code), "", "", {}),
                ("に" * 83, "", "", {2: "に", 80: "𛂋"}),
            ]
            tested = 0
            for txt, b, s, locks in trials:
                for mode in ("joint", "marginal"):
                    expected = e.decide(txt, b, s, locks, sequence=mode)
                    got = page.evaluate("a=>rule.choose(...a)", [txt, b, s, 1, locks, None, mode])
                    assert got["result"] == expected["result"], (
                        mode,
                        txt,
                        got["result"],
                        expected["result"],
                    )
                    for u, v in zip(expected["positions"], got["positions"], strict=True):
                        for r, t in zip(u["candidates"], v["candidates"], strict=True):
                            delta = max(delta, abs(r["probability"] - t["probability"]))
                            assert abs(r["probability"] - t["probability"]) < 2.0e-6
                            tested += 1
                    for u, v in zip(expected["links"], got["links"], strict=True):
                        assert (u["left"], u["right"]) == (v["left"], v["right"])
                        assert abs(u["same"] - v["same"]) < 2.0e-6
            print("repeated forms", tested, "maximum", delta)
        assert not errors, errors
        browser.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path, default=Path("presets/ink-lab/spelling.html"))
    p.add_argument("--chrome", default="/usr/bin/google-chrome")
    p.add_argument("--verify", action="store_true")
    a = p.parse_args()
    build(a.root, a.out)
    if a.verify:
        verify(a.root, a.out, a.chrome)
