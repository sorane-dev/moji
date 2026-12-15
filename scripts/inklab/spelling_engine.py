"""Select a historical kana form per occurrence using a transcript.

Unmarked kana are queries. Supplementary-plane kana are constraints.
Overrides use one-based Unicode scalar positions (including other text).
A labelled example is a string of forms, not neighbouring answer labels.
"""

from argparse import Namespace
from functools import lru_cache
from pathlib import Path
import json
import re

import numpy as np

from jibo_data import read, ACK
from score_spelling import NETWORKS, Ensemble, combine
from sources import ROOT, hash_of
from spelling_data import load, context, RADIUS
from spelling_count import prob, pooled, Inventory


def profiles(root):
    a = Inventory(root)
    d = load(root, "train")
    cfg = read(root / "spelling/config.json")
    examples = {}
    for k in np.unique(d["b"]):
        name = cfg["books"][k - 1]
        rows = d["v"][d["b"] == k]
        examples[name] = np.bincount(rows, minlength=len(a.codes)).tolist()
    hist = np.sum(list(examples.values()), 0)[a.choices]
    with np.load(root / "spelling/counts.npz") as z:
        assert np.array_equal(hist, z["hist"])
    return examples


def package(root):
    path = root / "spelling"
    cfg = read(path / "ensemble.json")
    assert cfg["base"]["bank"] == hash_of(path / "counts.npz")
    assert cfg["training"] == hash_of(path / "train.npz")
    roster = read(root / "jibo/groups.json")["classes"]
    keep = "char sound source base mj scalar".split()
    entry = dict(
        books=profiles(root),
        forms=[{k: r[k] for k in keep} for r in roster],
        settings=cfg,
        source=ACK,
    )
    (path / "profiles.json").write_text(json.dumps(entry, ensure_ascii=False, indent=1) + "\n")
    print("book profiles", len(entry["books"]), sum(sum(b) for b in entry["books"].values()))


class Engine:
    def __init__(self, root=ROOT):
        self.data = read(root / "spelling/profiles.json")
        self.net = Ensemble(root, NETWORKS)
        self.a = a = self.net.a
        self.options = self.data["settings"]
        self.chains = {}
        file = root / "spelling/chain.json"
        if file.is_file():
            fitted = read(file)
            if fitted["sources"]["profiles.json"] != hash_of(root / "spelling/profiles.json"):
                raise ValueError("連続する仮名の推定器を作り直してください")
            self.chains = {k: v["fit"][v["selected"]] for k, v in fitted["cases"].items()}
        if self.net.info != self.options["models"]:
            raise ValueError("文字列の学習モデルに対応する profiles.json が必要です")
        self.books = self.data["books"]
        self.forms = self.data["forms"]
        if not all(all(a.forms[i][k] == v for k, v in m.items()) for i, m in enumerate(self.forms)):
            raise ValueError("変体仮名の一覧と学習時の一覧が一致しません")
        self.code = {v["char"]: i + 1 for i, v in enumerate(self.forms)}
        self.sound = {v["char"]: v["sound"] for v in self.forms}
        self.bank = dict(hist=np.sum(list(self.books.values()), 0)[a.choices])

    def histogram(self, book="", sample=""):
        if book and sample:
            raise ValueError("手本の本か、用例を一つだけ指定してください")
        if book and book not in self.books:
            raise ValueError("学習した本の中から指定してください")
        h = np.array(self.books[book]) if book else np.zeros(len(self.code) + 1, dtype=int)
        for c in sample:
            if c in self.code:
                h[self.code[c]] += 1
        if sample and not h.sum():
            raise ValueError("手本に収録したかながありません")
        return h

    def profile(self, x, h, strength=1.0):
        a = self.a
        labels = a.lookup[x[:, RADIUS]]
        prior = pooled(a, self.bank, labels)
        counts = h[a.choices[labels]]
        weights = self.options["base"]["scale"]
        local = prob(counts, prior, weights)
        mode = "supported" if h.sum() else "unseen"
        alpha = self.options["calibration"][mode]["ensemble"]["scale"]
        delta = self.net.adjust(x)["ensemble"]
        score = combine(local, delta, alpha * strength)
        return labels, prior, local, delta, score

    def decide(
        self,
        text,
        book="",
        sample="",
        fixed=None,
        strength=1.0,
        random=False,
        seed=34057,
        sequence="independent",
    ):
        if not text or len(text) > 4096 or not 0 <= strength <= 2:
            raise ValueError("本文は1〜4096字、文脈の強さは0〜2で入力してください")
        if not 0 <= seed <= 10**12:
            raise ValueError("乱数の種の範囲外です")
        frozen = dict(fixed or {})
        raw = "".join(self.sound.get(c, c) for c in text)
        for pos, c in frozen.items():
            if not 1 <= pos <= len(text) or self.sound.get(c) != raw[pos - 1]:
                raise ValueError(f"{pos}文字目と指定したかなの読みが合いません")
        for j, c in enumerate(text, 1):
            if c != raw[j - 1] and j not in frozen:
                frozen[j] = c
        h = self.histogram(book, sample)
        a = self.a
        cp = np.array(list(map(ord, raw)))
        ix = np.flatnonzero(a.lookup[cp])
        if not len(ix):
            raise ValueError("対象となる平仮名または変体仮名がありません")
        # LF separates independent columns. Opaque characters within
        # a column still provide a context category, never a variant hint.
        breaks = np.flatnonzero(cp == 10)
        prev = np.r_[-1, breaks][np.searchsorted(breaks, ix)]
        end = np.r_[breaks, len(text)][np.searchsorted(breaks, ix)]
        x = context(cp, ix, ix - prev - 1, end - prev - 1)
        labels, prior, local, delta, q = self.profile(x, h, strength)
        out = list(text)
        rng = np.random.default_rng(seed)
        info = []
        for j, idx in enumerate(ix):
            pos = int(idx) + 1
            row = []
            for n, v in enumerate(a.choices[labels[j]]):
                if not v:
                    break
                r = self.forms[v - 1]
                row.append(
                    dict(
                        char=r["char"],
                        variant=int(v),
                        code=f"U+{r['scalar']:04X}",
                        base=r["base"],
                        mj=r["mj"],
                        source=r["source"],
                        probability=float(q[j, n]),
                        count=int(h[v]),
                        book=float(local[j, n]),
                        pooled=float(prior[j, n]),
                        delta=float(delta[j, n]),
                    )
                )
            m = int(np.argmax(q[j]))
            for r in row:
                r["rank"] = 1 + sum(b["probability"] > r["probability"] for b in row)
            if pos in frozen:
                choice = frozen[pos]
            elif random:
                p = np.array([b["probability"] for b in row])
                choice = row[int(rng.choice(len(p), p=p / p.sum()))]["char"]
            else:
                choice = row[m]["char"]
            out[idx] = choice
            info.append(
                dict(
                    index=pos,
                    sound=raw[idx],
                    best=row[m]["char"],
                    char=choice,
                    locked=pos in frozen,
                    candidates=row,
                )
            )
        doc = dict(
            text=text,
            transcript=raw,
            result="".join(out),
            positions=info,
            reference=book,
            examples=int(h.sum()),
            seed=seed,
            random=random,
            strength=strength,
            models={k: v["sha"] for k, v in self.net.info.items()},
            source=ACK,
        )
        if sequence == "independent":
            return doc
        if sequence not in ("joint", "marginal"):
            raise ValueError("文字ごと・組・位置ごとのいずれかを指定してください")
        if not self.chains:
            raise ValueError("fit_alternation.py で同音仮名の組を学習してください")
        from alternation import revise

        cfg = self.chains["supported" if h.sum() else "unseen"]
        return revise(doc, cfg, "sample" if random else sequence, rng)


@lru_cache(maxsize=1)
def engine(root):
    return Engine(root)


def assignments(raw):
    found = {}
    for pair in raw.split():
        m = re.fullmatch(r"(\d+)=(.)", pair)
        if not m:
            raise ValueError("字の固定は 1=は 4=𛂋 の形で指定します")
        key = int(m[1])
        if key in found:
            raise ValueError("同じ位置を二回指定しました")
        found[key] = m[2]
    return found


def spell(a):
    return engine(a.root).decide(
        a.text,
        a.volume,
        a.examples,
        assignments(a.fix),
        a.context,
        a.sample,
        a.seed,
        getattr(a, "sequence", "independent"),
    )


def make(a):
    from jibo_draft import run

    doc = spell(a)
    seq = doc["result"]
    chars = "".join(dict.fromkeys(z["char"] for z in doc["positions"]))
    print(doc["transcript"], "=>", seq, "/ 生成する文字", chars, flush=True)
    (a.out / "sequence.txt").write_text(seq + "\n")
    (a.out / "choices.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n")
    if a.text_only:
        return dict(kind="spelling", decision=doc)
    recipe = run(Namespace(**(vars(a) | dict(text=chars))))
    return recipe | dict(kind="spelling", decision=doc)


def arguments(part, font=True):
    if font:
        import jibo_draft

        jibo_draft.arguments(part)
        part.add_argument("--text-only", action="store_true", help="予測した文字と候補表だけを出力")
    else:
        part.add_argument("text")
        part.add_argument("--seed", default=34057, type=int)
    g = part.add_mutually_exclusive_group()
    g.add_argument("--volume", default="", help="字形の比率を借りる学習資料の番号")
    g.add_argument("--examples", default="", help="平仮名と変体仮名で表した手本列")
    part.add_argument("--context", type=float, default=1.0, help="文脈の強さ。0で頻度だけを使う")
    part.add_argument(
        "--sequence",
        choices=["independent", "joint", "marginal"],
        default="independent",
        help="同音仮名の選び方。独立・同時確率最大・周辺確率最大",
    )
    part.add_argument("--sample", action="store_true", help="確率に応じて候補の一つを選ぶ")
    part.add_argument("--fix", default="", help="1から数えた文字位置ごとに固定　1=は 4=𛂋")


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    a = p.parse_args()
    package(a.root)
