"""Use the archival models locally. All returned images are synthetic."""

from functools import lru_cache
import hashlib
import json
import numpy as np
from PIL import Image, ImageOps

from archive import ROOT, pair_split
from crops import crop
from fewshot import plans, estimate
from kuzu import load_scribe, sample, sequence
from modes import Bank, shrink
from pair_modes import JoinBank
from score_kuzu import bridge_one

NOTICE = "生成候補。史料ではありません。学習資料は『日本古典籍くずし字データセット』（国文研ほか所蔵／CODH加工）doi:10.20676/00000340、CC BY-SA 4.0。"


def source_image(file):
    with Image.open(file) as f:
        if f.width * f.height > 16_000_000:
            raise ValueError("手本は1600万画素までです")
        layer = ImageOps.exif_transpose(f).convert("RGBA")
        bg = Image.new("RGBA", layer.size, "white")
        bg.alpha_composite(layer)
        x = np.asarray(bg.convert("L"))
    v = crop(x, (0, 0, x.shape[1], x.shape[0]), False, 0)
    if v is None:
        raise ValueError("白地に墨の一字を切り出してください")
    return v[0]


@lru_cache(maxsize=5)
def load(root, name, device):
    return load_scribe(root / name, device)


@lru_cache(maxsize=2)
def choices(root, two):
    return JoinBank(root / "joining") if two else Bank(root / "modes")


@lru_cache(maxsize=2)
def supports(root):
    items = {}
    for part, code in [("support", "tokens"), ("holdout", "holdout-tokens")]:
        with (
            np.load(root / "modes" / (part + ".npz")) as data,
            np.load(root / "modes" / (code + ".npz")) as learned,
        ):
            assert np.array_equal(data["codes"], learned["codes"])
            for cp, ch, m in zip(data["codes"], data["charts"], learned["estimate"], strict=True):
                items[int(cp)] = (ch, m, part)
    return items


def inventory(root):
    # Other desks, including the CFF editor, can be used independently.
    files = root / "modes"
    join = root / "joining/config.json"
    pair_books = json.loads(join.read_text())["train_books"] if join.is_file() else []
    if not (files / "config.json").is_file() or not (files / "bank.npz").is_file():
        return dict(common="", supported="", branches={}, books=[], pair_books=pair_books)
    meta = json.loads((files / "config.json").read_text())
    bank = choices(root, False)
    extra = all(
        (files / (name + ".npz")).is_file()
        for name in ("support", "tokens", "holdout", "holdout-tokens")
    )
    common = "".join(map(chr, meta["classes"]))
    return dict(
        common=common,
        supported="".join(map(chr, sorted(supports(root)))) if extra else "",
        branches={ch: int(np.sum(bank.cls == j)) for j, ch in enumerate(common, 1)},
        books=meta["train_books"],
        pair_books=pair_books,
    )


def create(
    root=ROOT,
    text="か",
    n=6,
    seed=3041,
    book="",
    branch=None,
    connect="auto",
    guide=1.65,
    steps=24,
    consistency=None,
    mode="auto",
    device="cpu",
    refs=(),
):
    if not 1 <= n <= 32 or not 0 <= seed <= 10**12 or not 4 <= steps <= 80 or not 0 <= guide <= 4:
        raise ValueError("範囲外の生成設定です")
    if not 1 <= len(text) <= 2:
        raise ValueError("縦に続く一字か二字を入力してください")
    if consistency is not None and not 0 <= consistency <= 1.5:
        raise ValueError("誘導量を確認してください")
    if connect not in ("auto", "yes", "no"):
        raise ValueError("接続の指定を確認してください")
    if mode not in ("auto", "plain", "central", "adapted", "modes", "consensus"):
        raise ValueError("生成法を確認してください")
    two = len(text) == 2
    if mode == "consensus" and (not two or consistency):
        raise ValueError("単字を併用する方式は二字に限定し、手本への誘導はゼロにします")
    if two and (refs or branch is not None or mode in ("central", "adapted")):
        raise ValueError("二字には学習済みの字の組を指定してください")
    if not two and connect != "auto":
        raise ValueError("接続は二字で指定できます")
    name = ("pair" if two else "scribe") if mode == "plain" else "joining" if two else "modes"
    net, meta = load(root, name, device)
    seeds = list(range(seed, seed + n))
    notes = dict(
        text=text,
        model=name,
        mode=mode,
        seeds=seeds,
        guide=guide,
        steps=steps,
        book=book,
        notice=NOTICE,
        source="https://doi.org/10.20676/00000340",
    )
    charts = embedding = contact = None
    if refs or not two and ord(text) not in meta["classes"]:
        if name != "modes" or mode == "modes" or branch is not None:
            raise ValueError("この文字には手本が必要です")
        if book:
            raise ValueError("手本を使う場合、書籍の指定はできません")
        if refs:
            if not 1 <= len(refs) <= 24:
                raise ValueError("手本は1〜24例にしてください")
            hand = np.stack([source_image(p) for p in refs])
            hints = shrink(hand)
            token = estimate(net, hand[None], steps=96)[0]
            notes.update(
                input="user", fingerprints=[hashlib.sha256(v.tobytes()).hexdigest() for v in hand]
            )
        else:
            store = supports(root)
            if ord(text) not in store:
                raise ValueError("手本のない字です。CLI では --refs で手本の画像を指定できます")
            hints, token, part = store[ord(text)]
            notes.update(input=part)
        k = len(hints)
        policy = "central" if mode == "central" else "neighborhood" if k >= 3 else "one"
        candidate = plans(hints[None], k, policy)[0]
        charts = candidate[np.arange(n) % k]
        embedding = np.repeat(token[None], n, 0)
        y = np.zeros((n, 1), np.int64)
        book_id = 0
        if consistency is None:
            consistency = 0.8
        notes.update(support=k, policy=policy)
    else:
        labels, book_id = sequence(text, meta, book)
        y = np.tile(np.array(labels), (n, 1))
        if mode in ("central", "adapted"):
            raise ValueError("手本からの生成は未学習の字を指定してください")
        if mode == "plain":
            if branch is not None or connect != "auto" or consistency:
                raise ValueError("翻刻だけの方式には群・接続を指定できません")
        elif not two:
            if branch is not None and branch < 1:
                raise ValueError("群は1から始まります")
            bank = choices(root, False)
            pool = np.flatnonzero(bank.cls == labels[0]).tolist()
            results = [
                bank.lookup(labels[0], s, book_id, None if branch is None else branch - 1)
                for s in seeds
            ]
            charts = np.stack([v[0] for v in results])
            notes.update(
                branch=[pool.index(i) + 1 for _, i in results],
                count=[int(bank.freq[i]) for _, i in results],
                branches=len(pool),
            )
        else:
            bank = choices(root, True)
            desired = {"yes": True, "no": False, "auto": None}[connect]
            hints = [bank.lookup(labels, s, book_id, desired) for s in seeds]
            charts = np.asarray([t[0] for t in hints])
            contact = [t[1] for t in hints]
            if mode == "consensus":
                from seam_flow import Consensus, single_charts

                one, cfg = load(root, "modes", device)
                assert cfg["classes"] == meta["classes"] and cfg["books"] == meta["books"]
                net = Consensus(one, net, width=16, off=6)
                charts = np.concatenate(
                    [charts, single_charts(bank.single, y, seeds, book_id)], axis=2
                )
                notes.update(models=["joining", "modes"], window=dict(on=16, off=6, slope=5))
            notes.update(
                condition=[int(t - 1) for t in contact],
                groups=[t[2] for t in hints],
                excluded_pair=bool(pair_split(*[np.int64(ord(c)) for c in text])),
                base_probability=bank.probability(labels),
            )
    ratio = float(consistency or 0.0)
    notes["consistency"] = ratio
    images = sample(
        net,
        y,
        [book_id] * n,
        seeds,
        steps=steps,
        guide=guide,
        charts=charts,
        embedding=embedding,
        consistency=ratio,
        contact=contact,
    )
    ink = (images * 255).round().astype("uint8")
    if two:
        notes["crossing"] = [bool(bridge_one(img)) for img in ink]
    return ink, notes
