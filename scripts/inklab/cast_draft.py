"""A font extension proof using 14 fixed references and 2 contextual ones."""

from functools import lru_cache
from pathlib import Path
import numpy as np
from PIL import Image

from cast_data import Partition, PROBES, cmap
from cast_pairs import query_slots, observe
from cast_plan import Plan
from cast_print import Donors, DETAIL, KINDS, proof, moved
from cast_model import get, draw, undo, pixels
from cubic import build_otf, svg
from elastic_axes import imprint
from fontout import credits
from fragment_print import elevate
from mask_vector import svg_document
from print_data import Face
from role_notice import notices
from sources import FACES, fonts, hash_of

STYLES = sum([FACES[k] for k in ("test", "val", "content", "train")], [])
DEFAULT = "BIZUDMincho-Regular"
METHODS = KINDS + ["bare"]


@lru_cache(maxsize=1)
def dictionary(root, version):
    return Plan(root), Partition(root)


def prepare(root):
    return dictionary(
        root,
        tuple(
            (root / p).stat().st_mtime_ns
            for p in (
                "routed-arrange/model.safetensors",
                "routed-parts/config.json",
                "role-direct/model.safetensors",
                "role-data/config.json",
            )
        ),
    )


@lru_cache(maxsize=6)
def active(path, index, stamp):
    return cmap(path, index=index)


@lru_cache(maxsize=2)
def ready(root, device, key):
    return get(root, device)


def request(a):
    from draft import unique

    plan, book = prepare(a.root)
    ids = a.ids
    if not ids:
        from pieces_data import read_ids

        catalog = read_ids(a.root / "sources/IDS.TXT")
        ids = []
        for c in a.text:
            if c not in catalog:
                raise ValueError("この字には二部品の構成式がありません　" + c)
            ids.append(catalog[c][0])
    if not 1 <= len(ids) <= 32:
        raise ValueError("左右か上下の構成式を1〜32件指定してください")
    chars = a.text or "".join(chr(0xE000 + i) for i in range(len(ids)))
    if len(unique(chars)) != len(ids) or len(chars) != len(ids):
        raise ValueError("異なる割当文字を式と同数指定してください")
    for q in ids:
        if len(q) != 3 or q[0] not in "⿰⿱" or min(plan.response.bank.support(q)) <= 0:
            raise ValueError("この位置で学習した部品の用例がありません　" + q)
    if a.font and a.sheet:
        raise ValueError("手本はフォントかシートの一つにしてください")
    if a.index and not a.font:
        raise ValueError("コレクション番号はフォントを指定したときに使えます")
    ref = a.font or fonts(a.root)[a.style]
    mapping = active(ref, a.index, ref.stat().st_mtime_ns)
    avoid = set(chars) | set(getattr(a, "exclude", "")) | {c for c, q, _ in plan.rows if q in ids}
    if avoid & set(PROBES):
        raise ValueError(
            "作字対象が固定の手本14字と重なります　" + "".join(sorted(avoid & set(PROBES)))
        )
    if not all(mapping.get(c) for c in PROBES):
        raise ValueError("書体を測る14字がそろっていません")
    content, layout = plan.request(ids)
    turns = np.array([q[0] == "⿱" for q in ids])
    if a.engine == "bare":
        cond = dict(
            content=content,
            layout=layout,
            base=layout,
            box=layout,
            samples=np.ones_like(content),
            letters=np.empty((len(ids), 0), np.int32),
        )
    else:
        cond = query_slots(plan, ids, content, layout, mapping, avoid)
        if len(cond["positions"]) != len(ids):
            bad = " ".join(q for j, q in enumerate(ids) if j not in cond["positions"])
            raise ValueError(
                "指定書体の用例が不足しています　" + bad + "　14字のみの生成を選べます"
            )
    cond["vertical"] = turns
    support = ["".join(book.letters[i] for i in row) for row in cond["letters"]]
    order = "".join(dict.fromkeys(PROBES + "".join(support)))
    blocked = {mapping[c] for c in avoid if c in mapping}
    if any(mapping[c] in blocked for c in order):
        raise ValueError("手本と割当文字の字形番号が重なっています")
    if a.order and order != a.order:
        raise ValueError("手本の順序が違います。割当文字、式、手本を選ぶ書体を確認してください")
    used = {q for c, q, _ in plan.rows}
    seen = [q in used or c in book.keys for c, q in zip(chars, ids, strict=True)]
    result = dict(
        ids=ids,
        text=chars,
        order=order,
        contexts=support,
        per_letter=[len(set(PROBES + s)) for s in support],
        training=seen,
        cols=4,
        rows=(len(order) + 3) // 4,
        cell=128,
        probes=PROBES,
    )
    return result, cond, plan, book, ref


def read_sheet(file, order):
    n = (len(order) + 3) // 4
    with Image.open(file) as im:
        w, h = im.size
        if max(w, h) > 8192 or w % 4 or w * n != h * 4 or w < 96:
            raise ValueError(f"手本は正方形のマスを横4列、縦{n}段で並べてください")
        panel = Image.new("RGBA", im.size, "white")
        panel.alpha_composite(im.convert("RGBA"))
        values = 255 - np.asarray(
            panel.convert("L").resize((512, 128 * n), Image.Resampling.LANCZOS)
        )
    cells = values.reshape(n, 128, 4, 128).transpose(0, 2, 1, 3).reshape(-1, 128, 128)[: len(order)]
    if np.any(cells.max((1, 2)) < 120) or np.any(cells.mean((1, 2)) > 220):
        raise ValueError("手本の空欄、墨、紙の色を確認してください")
    return dict(zip(order, np.ascontiguousarray(cells), strict=True))


def observe_list(a, ref, meta):
    if a.sheet:
        if not a.order:
            raise ValueError("シートに並べた文字順を指定してください")
        return read_sheet(a.sheet, meta["order"])
    face = Face(ref, index=a.index)
    result = {c: face.draw(c) for c in meta["order"]}
    for c, v in result.items():
        if v is None or v.max() < 128 or v.sum() < 1500:
            raise ValueError("手本が空白です　" + c)
    return result


def origin(a, ref):
    credit = notices(a.root, a.out)
    note = "構成式と活字見本を使った候補。構成資料は BabelStone IDS、基準書体は Noto Sans CJK JP と Noto Serif CJK JP。"
    if not a.sheet and not a.font:
        credit += "\n" + credits([ref], a.out)
        note += "手本は " + a.style + "。書体の条件は同梱の SIL OFL 1.1 を参照。"
    elif a.sheet or a.font:
        # No blanket assignment of the user's outlines to the OFL.
        credit = None
        note += "持ち込みの手本を使用。加工や頒布の条件は手本の権利者の指定も確認してください。"
    return credit, note


def describe(a):
    from draft import sheet

    meta, _, _, _, file = request(a)
    art = observe_list(a, file, meta)
    _, note = origin(a, file)
    sheet(a.out, "sheet", list(art.values()), 4)
    (a.out / "order.txt").write_text(meta["order"] + "\n")
    (a.out / "SOURCE.txt").write_text(note + "\n")
    return dict(
        kind="cast-sheet",
        style=a.font.name if a.font else a.style,
        engine=a.engine,
        notice=note,
        **meta,
    )


def adjustments(spec, n):
    result = np.zeros((n, 2, 2))
    for part in spec.split():
        try:
            a, b, u, v = part.split("/")
            i, j = int(a) - 1, int(b) - 1
            if not 0 <= i < n or j not in [0, 1]:
                raise ValueError
            result[i, j] = float(u), float(v)
        except (TypeError, ValueError) as e:
            raise ValueError("移動は「文字の順番/部品番号/右へ/下へ」と指定してください") from e
    if not np.isfinite(result).all() or np.abs(result).max() > 0.2:
        raise ValueError("移動量は縦横とも全角の20%までです")
    return result


def make(a):
    from draft import sheet, proof as check

    meta, cond, plan, book, ref = request(a)
    art = observe_list(a, ref, meta)
    bare = a.engine == "bare"
    if bare:
        cond["chart"] = np.stack([art[c] for c in PROBES])[..., None]
    else:
        chart, support, seen, _ = observe(book, cond["letters"], art.__getitem__)
        assert set(seen) == set(art)
        cond.update(chart=chart, **support)
    model = a.root / "cast/model.safetensors"
    net, space, cfg = ready(a.root, a.device, model.stat().st_mtime_ns)
    if cfg["source"] != plan.version:
        raise ValueError("手本辞書と学習モデルの版が違います")
    result = draw(net, space, cond, keys=DETAIL, mask=(not bare, not bare))
    text = meta["text"]
    field = undo(pixels(result["field"]), cond["vertical"])
    motion = adjustments(a.move, len(text))
    if np.any(motion) and a.engine in ["traced", "bare"]:
        raise ValueError("二つの部品に分かれた方式で移動してください")
    credit, note = origin(a, ref)
    values = []
    shapes = {}
    side = [[], []]
    selection = [[], []]
    source = Donors(book, None if a.sheet or bare else ref, art, set(art), a.index)
    try:
        for j, (c, q) in enumerate(zip(text, meta["ids"], strict=True)):
            if bare:
                pair = [elevate(field[j])]
                desc = []
                shifts = {}
                if not pair[0]:
                    raise ValueError("空白の結果です　" + q)
            else:
                versions, desc, shifts = proof(source, cond, j, result, [a.engine])
                pair = versions[a.engine]
                if a.engine != "traced":
                    pair = moved(pair, motion[j])
                for k, u in enumerate(desc):
                    selection[k].append(art[u["char"]])
                    if len(pair) == 2:
                        side[k].append(imprint(pair[k]))
            shapes[ord(c)] = sum(pair, [])
            record = dict(
                char=c,
                ids=q,
                parts=desc,
                clearance=shifts,
                move=motion[j].tolist(),
                points=sum(len(v) for _, v in shapes[ord(c)]),
                loops=len(shapes[ord(c)]),
                assignment=ord(c),
                train=meta["training"][j],
            )
            values.append(record)
            (a.out / f"u{ord(c):x}.svg").write_text(svg_document([svg(s) for s in pair], q, note))
    finally:
        source.close()
    out = a.out / "InkLabCast.otf"
    out.write_bytes(build_otf(shapes, "Ink Lab Cast", credit))
    check(a.out, out, shapes)
    face = Face(out)
    cells = [face.draw(c) for c in text]
    for value, img in zip(values, cells, strict=True):
        value["black"] = float(img.mean() / 255.0)
    sheet(a.out, "field", cells)
    sheet(a.out, "estimate", field)
    for k in [0, 1]:
        if side[k]:
            sheet(a.out, "role-part" + str(k + 1), side[k])
        if selection[k]:
            sheet(a.out, "donor" + str(k + 1), selection[k])
    sheet(a.out, "sheet", list(art.values()), 4)
    (a.out / "SOURCE.txt").write_text(note + "\n")
    (a.out / "order.txt").write_text(meta["order"] + "\n")
    name = "手本シート" if a.sheet else a.font.name if a.font else a.style
    return dict(
        kind="cast",
        engine=a.engine,
        font=out.name,
        values=values,
        notice=note,
        style=name,
        input_hash=hash_of(a.sheet or ref),
        move=a.move,
        index=a.index,
        model=hash_of(model),
        components=cfg["source"],
        **meta,
    )


def arguments(command):
    new = command("cast", make, "見本14字と偏・旁などの用例2字から活字を補う")
    new.add_argument("--sheet", type=Path)
    new.add_argument("--move", default="", help="文字番号/部品番号/右/下。例 1/2/0/.01")
    new.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    template = command("cast-sheet", describe, "必要な見本字を選び、4列の画像にする")
    template.set_defaults(sheet=None)
    for arg in (new, template):
        arg.add_argument(
            "ids", nargs="*", help="左右か上下の構成を指定。省略時は割当文字から調べる"
        )
        arg.add_argument("--text", default="")
        arg.add_argument("--style", choices=STYLES, default=DEFAULT)
        arg.add_argument("--engine", choices=METHODS, default="pressure")
        arg.add_argument("--font", type=Path)
        arg.add_argument("--index", type=int, default=0)
        arg.add_argument(
            "--order", default="", help="シートの文字順。cast-sheet で作った order.txt の中身"
        )
