"""Write a CFF and layered SVGs from an IDS and a replayable edit list.

Edits refer to identified series and to points in the *predicted* outline,
so a stale edit cannot be silently moved to a different drawing program.
The browser never supplies a font path, an SVG, or arbitrary code.
"""

from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from cubic import build_otf, svg
from elastic_curves import polygon, render
from loop_axes import rotation, structure
from loop_data import reconstruct
from loop_custom import ENGINES, branch_pen
from mask_vector import svg_document
from print_data import Face
from role_notice import notices
from sources import hash_of
from tree_draft import MODES, STYLES, request

LEVELS = ["左右の幅", "高さ", "黒の面積", "残る動き"]


def portable(part, lib, info):
    x, tags, ends, *_ = polygon(part)
    x = np.rint(x / 0.128).astype(np.int32)
    bits = tags == 1
    stop = ends.astype(np.int32) + 1
    digest = sha256(x.astype("<i4").tobytes() + bits.tobytes() + stop.astype("<i4").tobytes())
    motions = np.empty((0, len(x), 2))
    names = []
    if info["kind"] == "role" and info["group"] >= 0 and not info.get("parent"):
        t = lib.book.get(info["group"])
        assert np.array_equal(bits, t.anchor) and np.array_equal(stop, t.ends)
        if t.rank:
            if t.count >= 18 and t.rank >= 4:
                try:
                    _, motion, _, vertical = rotation(t)
                except ValueError:
                    pass
                else:
                    motions = motion * 0.72
                    names = LEVELS.copy()
                    if vertical != 1:
                        names[1] = "黒の重心"
            if not len(motions):
                motions = t.axes[:4] * (0.65 / 0.128)
                names = ["学習した変化 " + str(i + 1) for i in range(len(motions))]
    deltas = np.rint(motions).astype(np.int32)
    valid = np.flatnonzero(np.any(deltas != 0, axis=(1, 2)))
    deltas = deltas[valid]
    digest.update(deltas.astype("<i4").tobytes())
    return dict(
        **info,
        base=x.ravel().tolist(),
        on=bits.astype(np.uint8).tolist(),
        ends=stop.tolist(),
        programs=structure(SimpleNamespace(anchor=bits, ends=stop)),
        names=[names[j] for j in valid],
        axes=[u.ravel().tolist() for u in deltas],
        stamp=digest.hexdigest()[:24],
    )


def checked(v, dim, maximum):
    if not isinstance(v, list) or len(v) != dim:
        raise ValueError("編集する値の個数が違います")
    if not all(type(e) is int and abs(e) <= maximum for e in v):
        raise ValueError("調整の範囲を超えました")
    return np.array(v, dtype=int)


def inventory(layer, paths, lib):
    from loop_lend import bounds, fit_box
    from loop_flex import mask_of

    if layer["kind"] == "trace":
        return []
    key = (layer["operator"], layer["position"], layer["key"])
    box = bounds(mask_of(paths))
    choices = []
    for proposal in lib.peers(key, limit=9, include=True, exclude=[layer["group"]]):
        if proposal.group == layer["group"]:
            continue
        part = fit_box(proposal.paths, box)
        item = portable(
            part,
            lib,
            dict(
                kind="reused" if proposal.group >= 0 else "whole",
                key=layer["key"],
                count=proposal.count,
                group=proposal.group,
                examples=proposal.source,
            ),
        )
        choices.append(item)
        if len(choices) >= 7:
            break
    return choices


def replay(layer, edit):
    if edit is not None:
        if not isinstance(edit, dict):
            raise ValueError("編集する層の指定が不正です")
        ix = edit.get("choice", 0)
        if type(ix) is not int or not 0 <= ix <= len(layer.get("choices", [])):
            raise ValueError("部品の出所を確認してください")
        if ix:
            layer = layer["choices"][ix - 1]
    pts = np.array(layer["base"], np.int32).reshape(-1, 2)
    if edit is not None:
        if not isinstance(edit, dict) or edit.get("stamp") != layer["stamp"]:
            raise ValueError("編集前と輪郭が異なります。作り直してください")
        count = len(layer["axes"])
        v = checked(edit.get("axis", [0] * count), count, 100)
        offset = checked(edit.get("move", [0, 0]), 2, 250)
        size = checked(edit.get("scale", [0, 0]), 2, 35)
        points = edit.get("nodes", [])
        if not isinstance(points, list) or len(points) > len(pts):
            raise ValueError("点の指定が不正です")
        delta = np.zeros_like(pts)
        used = set()
        for row in points:
            j, dx, dy = checked(row, 3, max(len(pts), 250))
            if not 0 <= j < len(pts) or j in used or max(abs(dx), abs(dy)) > 250:
                raise ValueError("点の移動が範囲外です")
            delta[j] = dx, dy
            used.add(j)
        base = pts.min(0) + pts.max(0)
        d = np.asarray(layer["axes"], dtype=np.int64).reshape(count, len(pts), 2)
        # Integer intermediate in 1/10000 units. floor(.5+x) also agrees
        # with JavaScript's Math.round at negative halfway cases.
        u = pts * 100 + np.einsum("a,anb->nb", v, d)
        pts = (u * 100 + (u - base[None] * 50) * size[None] + 5000) // 10000 + delta + offset
        if abs(pts - 500).max() > 1100:
            raise ValueError("輪郭が版面から離れすぎています")
    hidden = edit.get("hidden", []) if edit else []
    n = len(layer["ends"])
    if (
        not isinstance(hidden, list)
        or len(hidden) >= n
        or not all(type(i) is int and 0 <= i < n for i in hidden)
        or len(set(hidden)) != len(hidden)
    ):
        raise ValueError("出力する輪郭を一つ以上残してください")
    result = []
    start = 0
    for j, last in enumerate(layer["ends"]):
        if j not in hidden:
            result.append(reconstruct(pts[start:last], np.array(layer["on"][start:last])))
        start = last
    return result


def clean(edits):
    if not isinstance(edits, dict) or len(edits) > 64:
        raise ValueError("編集する字の指定が不正です")
    for symbol, layers in edits.items():
        if (
            not isinstance(symbol, str)
            or len(symbol) != 1
            or not isinstance(layers, list)
            or len(layers) > 128
        ):
            raise ValueError("編集する部品の指定が不正です")
        for layer in layers:
            if layer is not None and (
                not isinstance(layer, dict)
                or set(layer).difference(
                    {"stamp", "choice", "axis", "move", "scale", "nodes", "hidden"}
                )
            ):
                raise ValueError("編集項目の形式を確認してください")
    return edits


def restore(a):
    """Allow only drawing parameters to be read from an external file."""
    if a.text or a.ids:
        raise ValueError("--restore には文字と構成式を指定しません")
    if a.restore.stat().st_size > 8_000_000:
        raise ValueError("調整の記録が大きすぎます")
    doc = json.loads(a.restore.read_text())
    if not isinstance(doc, dict) or doc.get("kind") != "native":
        raise ValueError("edits.json を指定してください")
    if (
        not isinstance(doc.get("text"), str)
        or not isinstance(doc.get("ids"), list)
        or not all(isinstance(t, str) for t in doc["ids"])
    ):
        raise ValueError("文字や式の指定が不正です")
    a.text, a.ids = doc["text"], doc["ids"]
    for key, options in [("style", STYLES), ("engine", ENGINES), ("mode", MODES)]:
        value = doc.get(key)
        if value not in options:
            raise ValueError("不明な作字条件　" + key)
        setattr(a, key, value)
    a.detail = doc.get("detail", 1.25)
    a.edits = clean(doc.get("edits"))


def evidence(ink, guide):
    a = ink.astype("float32") / 255.0
    b = guide.astype("float32") / 255.0
    left = np.maximum(b - a, 0.0).sum() / max(1.0, b.sum())
    right = np.maximum(a - b, 0.0).sum() / max(1.0, a.sum())
    return dict(missing=float(left), surplus=float(right))


def run(a):
    from draft import sheet, proof

    if getattr(a, "restore", None):
        restore(a)
    if type(a.detail) not in (int, float) or not 0.5 <= a.detail <= 2.0:
        raise ValueError("輪郭の細かさは0.5〜2を指定してください")
    text, ids = request(a)
    edits = a.edits
    if isinstance(edits, Path):
        edits = json.loads(edits.read_text())
    if isinstance(edits, dict) and "edits" in edits:
        edits = edits["edits"]
    edits = clean({} if edits is None else edits)
    if set(edits).difference(text):
        raise ValueError("出力しない字への編集が含まれています")
    pen, plans, lib, field, generated = branch_pen(
        a.root, a.style, ids, text, a.mode, a.engine, a.detail, bool(a.ids), a.device
    )
    k = STYLES.index(a.style)
    credit = notices(a.root, a.out)
    note = "Noto CJK の活字の学習例と BabelStone IDS による作字試験。SIL OFL 1.1。" + credit
    layers = []
    shapes = {}
    lex = pen.source.reg
    for j, (ch, q, plan, (parts, info)) in enumerate(zip(text, ids, plans, generated, strict=True)):
        changes = edits.get(ch, [None] * len(parts))
        if len(changes) != len(parts):
            raise ValueError("この字の層の数は変更できません")
        paths = []
        record = []
        for part, meta, e in zip(parts, info, changes, strict=True):
            v = portable(part, lib, meta)
            v["choices"] = inventory(v, part, lib)
            paths.append(replay(v, e))
            record.append(v)
        outlines = [p for h in paths for p in h]
        shapes[ord(ch)] = outlines
        xy, tag, end, *_ = polygon(outlines)
        x = render(xy, tag, end)
        trace = any(v.get("traced") for v in record)
        layers.append(
            dict(
                char=ch,
                assignment=ord(ch),
                ids=q,
                layers=record,
                edited=ch in edits,
                train=bool(ch in lex.whole or q in lex.nested),
                plan=plan.dump(),
                traced=trace,
                points=len(xy),
                loops=len(end),
                **evidence(x, field[j, k]),
            )
        )
        (a.out / f"u{ord(ch):x}.svg").write_text(svg_document([svg(h) for h in paths], ch, note))
    title = "Ink Lab Forms " + a.style.title()
    file = a.out / (title.replace(" ", "") + ".otf")
    file.write_bytes(build_otf(shapes, title, credit))
    proof(a.out, file, list(map(ord, text)))
    face = Face(file)
    printed = np.stack([face.draw(ch) for ch in text])
    sheet(a.out, "field", printed)
    sheet(a.out, "estimate", field[:, k])
    for row, image in zip(layers, printed, strict=True):
        row["black"] = float(image.mean() / 255.0)
    (a.out / "SOURCE.txt").write_text(note + "\nhttps://www.babelstone.co.uk/CJK/IDS.TXT\n")
    params = dict(
        kind="native",
        ids=a.ids,
        text=a.text,
        style=a.style,
        engine=a.engine,
        mode=a.mode,
        edits=edits,
        detail=a.detail,
    )
    (a.out / "edits.json").write_text(json.dumps(params, ensure_ascii=False, indent=1) + "\n")
    return dict(
        kind="native",
        ids=ids,
        text=text,
        style=a.style,
        engine=a.engine,
        mode=a.mode,
        model=hash_of(a.root / "tree/model.safetensors"),
        revision=hash_of(a.root / "counterform/model.safetensors")
        if a.engine == "spacing"
        else None,
        book=lib.book.stamp if lib is not None else None,
        specified=bool(a.ids),
        notice=note,
        values=layers,
        edits=edits,
        font=file.name,
        sha=hash_of(file),
    )


def arguments(command):
    p = command("native", run, "学習した部品の輪郭を組み、編集できる SVG と CFF に書き出す")
    p.add_argument("ids", nargs="*", help="構成式を空白で区切る")
    p.add_argument("--text", default="", help="式がないときはこの文字の構成式を引く")
    p.add_argument("--mode", choices=MODES, default="backoff")
    p.add_argument("--style", choices=STYLES, default="mincho")
    p.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    p.add_argument("--engine", choices=ENGINES, default="outline")
    p.add_argument("--detail", type=float, default=1.25)
    group = p.add_mutually_exclusive_group()
    group.add_argument("--edits", type=Path, help="部品や制御点の調整のみを記録から適用")
    group.add_argument("--restore", type=Path, help="edits.json から作字条件と調整を読み込む")
