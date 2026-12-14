"""Build a local, blind paired review of real contexts. Human votes are optional."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from legacy import FONTS
from print_data import Face, indices
from sources import ROOT, fonts
from viewer import write_page, gray64, read

# Original short fragments. Avoid punctuation, vertical glyph variants and
# more than one occurrence of the target anywhere in the context.
PROMPTS = [
    "小さな|飴を包む",
    "薄い|紙を重ねる",
    "夜の|暗い海岸",
    "友と|演奏を聴く",
    "湯の|温度を調べる",
    "静かな|岩の陰",
    "森の|猿を見た",
    "夕日に|輝く波",
    "一日の|食事を作る",
    "新しい|靴を履く",
    "森で|息を整える",
    "畑で|草を抜く",
    "古い雑|誌を読む",
    "長い|伝統を学ぶ",
    "音を|消してみる",
    "旅の|服を選ぶ",
    "水の|量を測る",
    "海の|潮が満ちる",
    "高い|頂に登る",
    "小川で魚を|釣る",
    "豆の収|穫を祝う",
    "時刻を|指で示す",
    "遠くに|鳩が飛ぶ",
    "山に|嵐が近づく",
    "船から|陸地が見える",
    "木の|葉がそよぐ",
    "雨の音を|待つ",
    "机で|鉛筆を削る",
    "村の|農家を訪れる",
    "風に|松が揺れる",
    "行き先を|何度も聞く",
    "花の|季節が始まる",
]
KANA = [
    "山の|かすみが晴れる",
    "朝は|くつを磨きます",
    "犬が|こちらへ来る",
    "森を|さんぽする",
    "空に|たくさんの雲",
    "海の|なかを泳ぐ",
    "木の|ほらに隠れる",
    "丘を|まわって帰る",
    "庭で|ゆきが積もる",
    "母の|めがねを探す",
    "黒い|カバンを置く",
    "小さな|モミの木",
]


def prompt(q):
    left, rest = q.split("|")
    c = rest[0]
    text = left + rest
    assert text.count(c) == 1
    return dict(text=text, pos=len(left), char=c)


def make(root, name, group):
    report = json.loads(read(root / "fused-test/summary.json"))
    native = json.loads(read(root / ("press-proof-test/" + name + ".json")))
    keys = (
        ["parts", "uniform", "ink", "fused", "stress", "legacy", "intact", "target"]
        if group == "kanji"
        else ["anchor", "calibrated", "refined", "budget", "mixed", "budget32", "target"]
    )
    a = group == "kanji"
    words = [prompt(item) for item in (PROMPTS if a else KANA)]
    chars = "".join(v["char"] for v in words)
    assert len(set(chars)) == len(chars)
    if a:
        choices = [report["chars"].index(c) for c in chars]
        ids = [report["ids"][i] for i in choices]
        with np.load(root / "fused-test" / (name + ".npz")) as f:
            layers = {k: f[k][choices] for k in keys if k != "stress"}
        with np.load(root / "lineal-test" / (name + ".npz")) as f:
            layers["stress"] = f["stress"][choices]
        info = json.loads(read(root / "lineal-test" / (name + ".json")))
        scores = info["results"]
    else:
        choices = indices(chars)
        ids = [""] * len(chars)
        layers = {}
        scores = json.loads(read(root / "press-assessment" / (name + ".json")))["kana"]
        for directory, cols in [
            ("press-test", ["anchor", "calibrated", "refined", "mixed"]),
            ("press-proof-test", ["budget"]),
            ("press-mixed-test", ["budget32"]),
        ]:
            with np.load(root / directory / (name + ".npz")) as f:
                sel = [f["idx"].tolist().index(i) for i in choices]
                for col in cols:
                    layers[col] = f["budget" if col == "budget32" else col][sel]
    face = Face(fonts(root)[name])
    tiles = {}
    for c in sorted(set("".join(q["text"] for q in words))):
        im = face.draw(c)
        if im is None:
            raise ValueError((name, c))
        tiles[c] = gray64(255 - im)
    for i, row in enumerate(words):
        ref = face.draw(row["char"])
        if a:
            assert np.array_equal(layers["target"][i], ref)
        candidates = {k: (ref if k == "target" else layers[k][i]) for k in keys}
        row["ids"] = ids[i]
        row["images"] = gray64(255 - np.hstack(list(candidates.values())))
        row["sha"] = sha256(np.hstack(list(candidates.values())).tobytes()).hexdigest()[:16]
    attached = report["faces"][name]["font"] if a else native["archive"]
    return dict(
        keys=keys,
        tiles=tiles,
        rows=words,
        scores=scores,
        file=attached["path"],
        lineal=info["file"] if a else None,
    )


def run(root):
    data = {k: {g: make(root, k, g) for g in ["kanji", "kana"]} for k in FONTS}
    write_page(root, "proof", data)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    run(**vars(p.parse_args()))
