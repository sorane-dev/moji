"""Freeze reviewable sets of generated CFFs for an offline editor."""

import argparse
from base64 import b64encode
from pathlib import Path
from types import SimpleNamespace
import json

from fontTools.ttLib import TTFont

from native_draft import run
from sources import ROOT, hash_of
from viewer import pack_json, write_page

GROUPS = [
    ("作例と難例", "杜蓋順亘縄図巛平巫州壷藕", "guard"),
    ("同じ字の初期案", "杜蓋順亘縄図巛平巫州壷藕", "outline"),
    ("木とその位置", "柿樺杵桜松棲栃棒栄渠采呆", "optical"),
    ("さんずいの間隔", "汁氾演温涯消沢潮泊漠洋洛", "optical"),
    ("草冠の高さ", "蔚葛茎薩草蒼著蔑葉苜蕈藪", "optical"),
    ("糸と貝", "給綾紺紙約縮賢貢財敗負賺", "optical"),
    ("囲みと奥行き", "逢遷迥逅閨閼圓圄圜屋府腐", "optical"),
]


def sources(root):
    from tree_data import Corpus

    held = {v[0] for v in Corpus(root).rows["test"]}
    for style in ("mincho", "gothic"):
        for j, (name, text, engine) in enumerate(GROUPS):
            assert len(text) == len(set(text)) == 12 and set(text) <= held
            folder = root / "form-viewer" / f"{style}-{j}"
            yield (
                name,
                SimpleNamespace(
                    out=folder,
                    root=root,
                    style=style,
                    text=text,
                    ids=[],
                    mode="backoff",
                    edits=None,
                    engine=engine,
                    detail=1.25,
                    device="cpu",
                ),
            )


def draw(root):
    for name, a in sources(root):
        a.out.mkdir(exist_ok=True, parents=True)
        doc = run(a)
        print(
            name,
            a.style,
            a.text,
            a.engine,
            [t["char"] for t in doc["values"] if t["traced"]],
            flush=True,
        )
        assert not any(t["train"] for t in doc["values"])
        (a.out / "recipe.json").write_text(
            json.dumps(doc, ensure_ascii=False, separators=(",", ":"))
        )


def build(root, out):
    groups = []
    credit = {}
    for name, a in sources(root):
        folder = a.out
        doc = json.loads((folder / "recipe.json").read_text())
        assert doc["text"] == a.text and doc["style"] == a.style and doc["engine"] == a.engine
        original = folder / doc["font"]
        assert hash_of(original) == doc["sha"]
        for p in folder.glob("*.txt"):
            credit[p.name] = p.read_text()
        with TTFont(original) as font:
            tags = ["OS/2", "cmap", "head", "hhea", "maxp", "name", "post", "vhea"]
            seed = {k: b64encode(font.getTableData(k)).decode("ascii") for k in tags}
            order = font.getGlyphOrder()
            assert order[:2] == [".notdef", "space"] and list(
                map(font.getGlyphID, [font.getBestCmap()[ord(c)] for c in sorted(a.text)])
            ) == list(range(2, len(order)))
            assert len(order) == len(a.text) + 2
        for v in doc["values"]:
            v.pop("plan", None)
            for layer in v["layers"]:
                for item in [layer, *layer["choices"]]:
                    item.pop("programs", None)
        group = dict(
            label=name,
            preview=dict(
                estimate=b64encode((folder / "estimate.png").read_bytes()).decode("ascii")
            ),
            info=doc,
            template=seed,
        )
        groups.append(group)
    out.parent.mkdir(parents=True, exist_ok=True)
    write_page(
        out.parent,
        "native",
        dict(packed=pack_json(dict(groups=groups, credits=credit))),
        filename=out.stem,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--draw", action="store_true")
    p.add_argument("--out", type=Path, default=Path("presets/ink-lab/forms.html"))
    args = p.parse_args()
    if args.draw:
        draw(args.root)
    build(args.root, args.out)
