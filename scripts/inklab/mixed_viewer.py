"""Precompute local sheets for an offline type specimen."""

import argparse
import json
from pathlib import Path
import studio
from viewer import write_page
from sources import ROOT

EXAMPLES = [
    ("「緑の葉っぱ」", "BIZUDMincho-Regular"),
    ("「緑の葉っぱ」", "BIZUDGothic-Regular"),
    ("活字を組む", "BIZUDMincho-Regular"),
    ("漢字と仮名を鋳る", "BIZUDGothic-Regular"),
    ("清らかな湖", "ShipporiMincho-Regular"),
    ("橋を渡る", "BIZUDGothic-Bold"),
    ("答えを探す", "BIZUDMincho-Bold"),
    ("きゃっきゃと", "BIZUDGothic-Regular"),
]


def export(root, examples=EXAMPLES):
    path = root / "mixed-examples.json"
    page = []
    for text, name in examples:
        spec = {"kind": "mixed", "text": text, "style": name}
        row = studio.create(root, spec)
        page.append(row)
        print(text, name, row["info"]["notes"], flush=True)
    temp = path.with_suffix(".partial")
    temp.write_text(json.dumps(page, ensure_ascii=False, separators=(",", ":")))
    temp.replace(path)


def render(root):
    path = root / "mixed-examples.json"
    cases = json.loads(path.read_text()) if path.is_file() else []
    write_page(root, "mixed", dict(examples=cases, options=studio.options(root)["foundry"]))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--generate", action="store_true")
    p.add_argument("--only", action="store_true")
    a = p.parse_args()
    if a.generate:
        export(a.root)
    if not a.only:
        render(a.root)
