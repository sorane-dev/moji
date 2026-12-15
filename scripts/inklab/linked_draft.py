"""Spell, plan, draw and set vertical text as an optional ligature.

Unicode scalars are kept intact including those in plane one. The alternate
is a local intervention. Only its form slots are replanned, keeping all
advances, density classes, contact requests, noise and other forms fixed.
Pixels are generated jointly, so the rest of the image is free to change.
"""

from pathlib import Path
import json

import numpy as np
from PIL import Image

from column_draft import read_links, table
from column_ink import arcs
from jibo_data import ACK, read
from linked_ink import CHOICES, Linked, system
from mask_vector import curves, glyph, svg_document
from score_kuzu import bridge_one
from sorts_font import font, proof, verify
from spelling_engine import assignments, engine
from sources import hash_of

URL = "https://creativecommons.org/licenses/by-sa/4.0/"
NOTE = (
    ACK
    + "　変体仮名と漢字を含む生成例。学習後に新たに生成し輪郭化。史料の複製・翻刻ではありません。"
)
LABEL = "Generated vertical ligatures. Derived from Jibo-labeled classical hiragana image dataset (Zeng, Chau, Atkins, 2026) https://doi.org/10.5281/zenodo.18765466 and Kuzushiji Dataset (CODH, NIJL et al.) https://doi.org/10.20676/00000340. CC BY-SA 4.0."
TITLES = {
    "100241706": "虚南留別志",
    "100249376": "御前菓子秘伝抄",
    "100249476": "飯百珍伝",
    "100249537": "料理珍味集",
    "200003076": "好色一代男",
    "200003967": "おらが春",
    "200004148": "椿説弓張月",
    "200005598": "傾城買四十八手",
    "200005798": "世間胸算用",
    "200006665": "吉利支丹物語",
    "200008316": "武家義理物語",
    "200010454": "源氏物語",
    "200014685": "南総里見八犬伝",
    "200015779": "浮世風呂",
    "200021637": "当世料理",
}
POLICIES = ("literal", "joint", "independent", "marginal")
DEFAULT = "quiet"
SEED = 214170


def inventory(root):
    if not (root / "linked-ink/model.safetensors").is_file():
        return None
    cfg = read(root / "linked-bank/config.json")
    base = read(root / "column-ink/config.json")
    with np.load(root / "linked-bank/bank.npz") as z:
        support = z["count"][cfg["pad"] + 1 :]
        rows = [
            {key: r[key] for key in ("char", "sound", "base", "mj")}
            | dict(slots=int((q > 0).sum()), examples=int(q.sum()))
            for r, q in zip(cfg["forms"], support, strict=True)
        ]
    font = ""
    if (root / "jibo-demo/InkLabJibo.ttf").is_file():
        from specimen import make_font

        font = make_font(root / "jibo-demo/InkLabJibo.ttf", [r["char"] for r in rows])
    return dict(
        font=font,
        titles=TITLES,
        chars="".join(map(chr, cfg["classes"])),
        forms=rows,
        books=base["train_books"],
        methods=list(CHOICES),
        default=DEFAULT,
        seed=SEED,
        credit=NOTE,
    )


def resolve(sys, a):
    if not 2 <= len(a.text) <= 12:
        raise ValueError("一列あたり2〜12字です")
    if a.book and a.book not in sys.training:
        raise ValueError("学習済みの書誌を指定してください")
    reverse = {r["char"]: r["sound"] for r in sys.cfg["forms"]}
    raw = "".join(reverse.get(c, c) for c in a.text)
    extra = "".join(dict.fromkeys(c for c in raw if c not in sys.mapping))
    if extra:
        raise ValueError("この列ではまだ描けません　" + extra)

    def replace(text, rules):
        letters = list(text)
        for pos, c in assignments(rules).items():
            if not 1 <= pos <= len(raw) or reverse.get(c) != raw[pos - 1]:
                raise ValueError(f"{pos}文字目の読みと指定を確認してください")
            letters[pos - 1] = c
        return "".join(letters)

    decision = None
    if a.policy == "literal" or not any(c in reverse for c in a.text):
        result = replace(a.text, a.fix)
    else:
        law = engine(a.root)
        decision = law.decide(
            a.text,
            a.volume or ("" if a.examples else a.book),
            a.examples,
            assignments(a.fix),
            a.context,
            a.sample,
            a.seed,
            a.policy,
        )
        assert decision["transcript"] == raw
        result = decision["result"]
    versions = [result]
    if a.compare:
        more = replace(result, a.compare)
        if more == result:
            raise ValueError("比較には別の字形を指定してください")
        versions.append(more)
    for text in versions:
        for char in text:
            if char in sys.items and not sys.present[sys.items[char]]:
                raise ValueError(char + " は連続字の学習例がありません。別の字形を選んでください")
    return raw, decision, versions


def encode(sys, text, raw, count):
    return tuple(
        np.tile(np.asarray(row, dtype=np.int64), (count, 1))
        for row in ([sys.mapping[c] for c in raw], [sys.items.get(c, 0) for c in text])
    )


def draw(sys, a, raw, versions):
    links = np.tile(read_links(a.links, len(raw)), (a.count, 1))
    b = np.full(a.count, sys.books.index(a.book) + 1 if a.book else 0, dtype=np.int64)
    rng = np.arange(a.seed, a.seed + a.count, dtype=np.int64)
    out = []
    original = None
    for text in versions:
        y, v = encode(sys, text, raw, a.count)
        pair = None if original is None else (out[0]["tags"], v != original)
        record = sys.generate(
            CHOICES[a.method],
            y,
            v,
            rng,
            b,
            a.steps,
            a.guide,
            links,
            a.temp,
            keep=pair,
            amount=a.amount,
            height=a.height,
        )
        if pair is not None:
            old, edit = pair
            assert np.array_equal(old[:, :, [0, 2, 3]], record["tags"][:, :, [0, 2, 3]])
            assert np.array_equal(old[~edit], record["tags"][~edit])
        out.append(record)
        original = v
    return out


def previews(sys, a, raw, versions):
    # These fallback sorts have their own generation. Ask for a disconnected
    # doubled letter and take the cell with least ink at its internal edge.
    chars = dict.fromkeys("".join(versions))
    by_letter = {c: s for text in versions for c, s in zip(text, raw, strict=True)}
    y = np.array([[sys.mapping[by_letter[c]]] * 2 for c in chars])
    v = np.array([[sys.items.get(c, 0)] * 2 for c in chars])
    b = np.full(len(chars), sys.books.index(a.book) + 1 if a.book else 0, dtype=np.int64)
    seeds = np.array([a.seed + 1981880 + ord(c) for c in chars], np.int64)
    cells = sys.generate(
        CHOICES[a.method],
        y,
        v,
        seeds,
        b,
        a.steps,
        a.guide,
        np.zeros((len(chars), 1), np.int64),
        a.temp,
        amount=a.amount,
    )
    rows = []
    for letter, im in zip(chars, cells["ink"], strict=True):
        options = [im[:64], im[64:]]
        losses = [
            float(options[j][-2:, :].sum() if j == 0 else options[j][:2, :].sum())
            if (options[j] > 127).sum() > 12
            else 1e8
            for j in range(2)
        ]
        best = options[int(np.argmin(losses))]
        if min(losses) > 1.0e7:
            raise ValueError(letter + " の単字が空です。乱数か墨の量を変えてください")
        rows.append(dict(text=letter, body=1, ink=best))
    return rows


def convert(ink, detail):
    nodes = curves(ink, scale=0.66 * detail)
    advance = round(ink.shape[0] * 1000 / ink.shape[1])
    if not 0 < advance <= 32600:
        raise ValueError("送りを小さくしてください")
    if not nodes:
        raise ValueError("線が残りません。生成の回数か墨量を増やしてください")
    return dict(_master=glyph(nodes), advance=advance, body=advance / 1000)


def write(a, versions, plans, rows):
    samples = []
    mats = []
    raw = []
    hints = []
    for form, (text, field) in enumerate(zip(versions, plans, strict=True)):
        for k, (im, advance, tags, hint) in enumerate(
            zip(*(field[n] for n in ("ink", "pitch", "tags", "chart")), strict=True)
        ):
            preview, edges = arcs(im, advance, scale=2)
            master = convert(preview, a.detail)
            line = dict(text=text, **master)
            rows.append(line)
            key = "AB"[form] + "-" + str(1 + k)
            shape = master["_master"]
            values = tags.tolist()
            values[-1][0] = None
            crossing = [bool(bridge_one(im, 64 * j, 9, 128)) for j in range(1, len(text))]
            stats = dict(
                name=key,
                version=form,
                text=text,
                seed=a.seed + k,
                decisions=values,
                crossed=crossing,
                advances=advance.round(6).tolist(),
                edges=(edges * 1000 / preview.shape[1]).round(2).tolist(),
                loops=int(shape[-1].sum()),
                points=len(shape[0]),
                advance=master["advance"],
            )
            if form:
                other = plans[0]["ink"][k]
                diff = np.abs(other.astype(float) - im).reshape(len(text), 64, 64)
                stats["difference"] = (diff.mean((1, 2)) / 255).round(6).tolist()
            samples.append((line, stats, preview))
            mats.append(preview)
            raw.append(im)
            q = (hint.clip(0, 1) * 255).round().astype("uint8")
            hints.append(arcs(q.repeat(4, axis=0).repeat(4, axis=1), advance, scale=2)[0])

    blob, fea = font(rows, "Ink Lab Linked", a.detail, 128, limit=12, credit=LABEL, url=URL)
    lookup = verify(blob, rows)
    path = a.out / "Linked.ttf"
    path.write_bytes(blob)
    path.with_suffix(".fea").write_text(fea)
    (a.out / "shaping.json").write_text(json.dumps(lookup, ensure_ascii=False, indent=1) + "\n")
    prints = []
    for row, entry, ink in samples:
        key = entry["name"]
        entry.update(feature=row["set"], glyph=row["glyph"])
        doc = svg_document([row["svg"]], row["text"], NOTE, row["advance"])
        (a.out / (key + ".svg")).write_text(doc)
        im = proof(blob, row["text"], 128, variant=row["set"])
        assert im.shape == ink.shape
        Image.fromarray(255 - ink).save(a.out / (key + ".png"))
        Image.fromarray(255 - im).save(a.out / ("set-" + key + ".png"))
        prints.append(im)
    table(mats, a.out / "ink.png")
    table(raw, a.out / "cells.png")
    table(hints, a.out / "hints.png")
    table(prints, a.out / "proof.png")
    table([proof(blob, t, 128, join=False) for t in versions], a.out / "apart.png")
    return [entry for _, entry, _ in samples]


def run(a):
    if not (
        1 <= a.count <= 6
        and 0 <= a.seed <= 10**12
        and 6 <= a.steps <= 40
        and 0 <= a.guide <= 3.5
        and 0.1 <= a.temp <= 3
        and -1.25 <= a.amount <= 1.25
        and -1 <= a.height <= 1
        and 0.5 <= a.detail <= 2
    ):
        raise ValueError("列の生成条件が範囲外です")
    custom = getattr(a, "model", None)
    sys = Linked(a.root, a.device, custom) if custom else system(a.root, a.device)
    raw, decision, variants = resolve(sys, a)
    plans = draw(sys, a, raw, variants)
    fallback = previews(sys, a, raw, variants)
    data = write(a, variants, plans, fallback)
    (a.out / "sequence.txt").write_text("\n".join(variants) + "\n")
    (a.out / "SOURCE.txt").write_text(NOTE + "\n")
    if decision:
        (a.out / "choices.json").write_text(
            json.dumps(decision, ensure_ascii=False, indent=1) + "\n"
        )
    checks = sys.hashes.copy()
    if decision:
        for name in ("profiles.json", "chain.json"):
            path = a.root / "spelling" / name
            if path.is_file():
                checks[name] = hash_of(path)
    args = "text book seed count steps guide temp amount height method links policy fix compare context volume examples sample detail".split()
    return dict(
        kind="linked",
        transcript=raw,
        versions=variants,
        font="Linked.ttf",
        credit=NOTE,
        decision=decision,
        candidates=data,
        checks=checks,
        indexing=["connection", "slot", "pitch", "amount"],
        **{k: getattr(a, k) for k in args},
    )


def arguments(p):
    p.add_argument("text")
    p.add_argument("--policy", choices=POLICIES, default="literal")
    p.add_argument("--book", default="", help="書風と字母の出現頻度を参照する本")
    p.add_argument("--volume", default="", help="字母の出現頻度だけ別の本から採る")
    p.add_argument("--examples", default="", help="字母の出現頻度だけ用例から採る")
    p.add_argument("--fix", default="", help="入力の一部の字形を固定　例 2=の")
    p.add_argument("--compare", default="", help="一部だけ字形を変更した別の列　例 2=𛂙")
    p.add_argument("--sample", action="store_true")
    p.add_argument("--context", type=float, default=1.0)
    p.add_argument("--method", choices=CHOICES, default=DEFAULT)
    p.add_argument(
        "--links", default="auto", help="まとめて yes / no / auto または字間ごとに 1 / 0 / ?"
    )
    p.add_argument("--count", type=int, default=2)
    p.add_argument("--seed", type=int, default=SEED)
    p.add_argument("--guide", type=float, default=1.55)
    p.add_argument("--temp", type=float, default=1.0)
    p.add_argument("--amount", type=float, default=0.0)
    p.add_argument("--height", type=float, default=0.0)
    p.add_argument("--steps", type=int, default=20)
    p.add_argument("--detail", type=float, default=1.0)
    p.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    p.add_argument("--model", type=Path)
