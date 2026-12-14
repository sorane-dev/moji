"""Create modern and historical hiragana from a chosen annotated spelling."""

from functools import lru_cache
import re

import numpy as np

from historical_type import emit
from jibo_data import ACK, read
from jibo_model import METHODS, Set
from sources import hash_of

SEED = 5820714


@lru_cache(maxsize=2)
def system(root, device):
    return Set(root, device)


def options(root):
    train = read(root / "modes/config.json")
    forms = system(root, "cpu").forms
    return dict(
        books=train["train_books"],
        methods=list(METHODS),
        forms=[dict(row, modes=len(forms.leaves[i])) for i, row in enumerate(forms.entries, 1)],
    )


def spell(forms, txt, include):
    if not txt:
        raise ValueError("ひらがなか変体仮名を指定してください")
    result = []
    for c in txt:
        if c not in forms.keys:
            raise ValueError("字形情報を用意できていない文字です　" + c)
        v = forms.keys[c]
        sound = forms.item(v)["sound"]
        choices = (
            [i for i, item in enumerate(forms.entries, 1) if item["sound"] == sound]
            if include
            else [v]
        )
        for key in choices:
            if key not in result:
                result.append(key)
    return result


def parse_layout(forms, tokens, kind, variants):
    if tokens and kind != "pure":
        raise ValueError("字形群を直接選べるのは分類内の配置を使う方式です")
    choices = {}
    for part in tokens.split():
        key, _, no = part.partition("=")
        if re.fullmatch(r"U\+[0-9a-fA-F]{4,6}", key):
            key = chr(int(key[2:], 16))
        v = forms.keys.get(key)
        if v is None or v not in variants or not no.isdigit():
            raise ValueError("収録する文字ごとに「は=2 𛂞=1」の形で指定します")
        if v in choices:
            raise ValueError("同じ字に複数の字形番号があります")
        m = int(no)
        if not 1 <= m <= len(forms.leaves[v]):
            raise ValueError(f"この字は1〜{len(forms.leaves[v])}番です")
        choices[v] = m - 1
    return choices


def draw(a):
    if not 0 <= a.seed <= 10**12 or not 1 <= a.count <= 8:
        raise ValueError("乱数か候補数の範囲外です")
    if not 4 <= a.steps <= 48 or not 0 <= a.guide <= 3.5:
        raise ValueError("生成回数か誘導の範囲外です")
    if not 0 <= a.match <= 1.2:
        raise ValueError("配置の強さは0〜1.2です")
    model = system(a.root, a.device)
    forms = model.forms
    variants = spell(forms, a.text, a.all_forms)
    n = len(variants) * a.count
    if n > 560:
        raise ValueError("合計560個以内で試してください")
    cfg = read(a.root / "modes/config.json")
    if a.book and a.book not in cfg["train_books"]:
        raise ValueError("書名の番号が見つかりません")
    book = cfg["books"].index(a.book) + 1 if a.book else 0
    spec = METHODS[a.engine]
    if a.match and spec.layout == "blank":
        raise ValueError("配置なしの方式では配置の強さも0にしてください")
    lookup = parse_layout(forms, a.layout, spec.layout, variants)
    which = np.repeat(variants, a.count)
    rep = np.arange(len(which)) % a.count
    # Stable seeds across subsets and across different variants of a sound.
    # Each repeat has an independent seed even for the same variant.
    seeds = a.seed + 100 * forms.sound[which] + rep
    requests = [lookup.get(i) for i in which]
    result = model.generate(
        a.engine,
        which,
        seeds,
        guide=a.guide,
        steps=a.steps,
        book=book,
        choices=requests,
        consistency=a.match,
        batch=48,
    )
    items = []
    for j, v in enumerate(which):
        info = forms.item(v)
        m = result["mode"][j]
        items.append(
            dict(
                char=info["char"],
                code=f"U+{info['scalar']:04X}",
                sound=info["sound"],
                base=info["base"],
                mj=info["mj"],
                source=info["source"],
                examples=info["train"],
                variant=int(v),
                layout=int(m + 1) if m >= 0 else None,
                global_mode=int(result["global_mode"][j]),
                seed=int(seeds[j]),
                ink=result["ink"][j],
            )
        )
    return items


def run(a):
    rows = draw(a)
    spec = METHODS[a.engine]
    src = "jibo-model" if spec.trained else "modes"
    report = emit(a.out, rows, "Ink Lab Jibo", ACK, a.detail, a.threshold)
    return report | dict(
        kind="jibo",
        text=a.text,
        engine=a.engine,
        book=a.book,
        steps=a.steps,
        guide=a.guide,
        seed=a.seed,
        count=a.count,
        all_forms=a.all_forms,
        layout=a.layout,
        match=a.match,
        model=hash_of(a.root / src / "model.safetensors"),
        bank=hash_of(a.root / "jibo/bank.npz"),
        prior=hash_of(a.root / "modes/bank.npz"),
        lookup=read(a.root / "jibo/groups.json")["source"],
    )


def arguments(part):
    part.add_argument("text", help="例　は𛂞𛂣𛂦に𛂋𛂌")
    part.add_argument("--all-forms", action="store_true", help="各読みで学んだ全分類を収録")
    part.add_argument("--count", type=int, default=1, help="印字の変化を ss01 等に登録")
    part.add_argument("--engine", choices=list(METHODS), default="full")
    part.add_argument("--layout", default="", help="文字ごとの配置を固定　は=2 𛂞=1")
    part.add_argument("--book", default="")
    part.add_argument("--guide", type=float, default=1.65)
    part.add_argument("--detail", type=float, default=1.0)
    part.add_argument("--match", type=float, default=0.0)
    part.add_argument("--steps", type=int, default=18)
    part.add_argument("--seed", type=int, default=SEED)
    part.add_argument("--threshold", type=int, default=112)
    part.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
