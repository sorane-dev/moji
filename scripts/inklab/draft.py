"""作字実験室のローカル生成コマンド。事前学習の出力は work/inklab に置く。"""

import argparse
import json
from pathlib import Path
import unicodedata
import numpy as np
from PIL import Image

from cubic import build_otf, svg
from fontout import credits, proof_font, svg_path
from mask_vector import curves, glyph, svg_document, vectorize
from outline_data import FAMILIES
from print_data import Face, REF, KREF
from print_draft import chart, PressProof, weight, sheet_template
from score_cubic import VARIANTS
from sources import ROOT, FACES, fonts


def unique(text):
    chars = "".join(dict.fromkeys(text))
    if not chars or any(
        c.isspace() or (not c.isprintable() and unicodedata.category(c) != "Co") for c in chars
    ):
        raise ValueError("表示できる文字または私用領域の文字を指定してください")
    return chars


def sheet(out, key, images, columns=6):
    if len(images) < 1:
        raise ValueError("候補がありません")
    h, w = images[0].shape
    cols = min(len(images), columns)
    result = np.zeros((((len(images) + cols - 1) // cols) * h, w * cols), np.uint8)
    for j, im in enumerate(images):
        if im.shape != (h, w):
            raise ValueError("unexpected proof size")
        y, x = divmod(j, cols)
        result[y * h : y * h + h, x * w : x * w + w] = im
    Image.fromarray(255 - result).save(out / (key + ".png"))


def proof(out, path, codes, value=None):
    for size in (32, 192):
        face = Face(path, size, weight=value)
        images = [face.draw(chr(u)) for u in codes]
        if any(x is None for x in images):
            raise ValueError(f"書き出したフォントに空の字があります {path}")
        sheet(out, f"proof-{size}", images)


def make_weight(a):
    coords = {}
    shifts = {}
    info = []
    chars = unique(a.text)
    for c in chars:
        row, shape, change = weight(a.root, c, a.family, a.weight, a.font, a.index, a.engine)
        coords[ord(c)] = shape
        shifts[ord(c)] = change
        note = "試作用。" if a.font else a.family + " に基づく試作。SIL OFL 1.1。"
        (a.out / f"u{ord(c):x}.svg").write_text(svg_document([row["d"]], c, note))
        info.append(row)
    notice = None if a.font else credits([fonts(a.root)[a.family + "[wght]"]], a.out)
    path = a.out / "InkLabWeight-VF.ttf"
    path.write_bytes(
        proof_font(
            coords,
            "Ink Lab Weight",
            shift=shifts,
            asc=row["ascent"],
            notice=notice,
            axis=row["axis"],
        )
    )
    proof(a.out, path, coords, a.weight)
    return dict(kind="weight", font=path.name, values=info, input=str(a.font or a.family))


def make_compound(a):
    from composer import Composer

    letters = list(map(ord, a.text)) if a.text else list(range(0xE000, 0xE000 + len(a.ids)))
    if (
        len(letters) != len(a.ids)
        or len(set(letters)) != len(letters)
        or 32 in letters
        or max(letters) > 0x10FFFF
    ):
        raise ValueError("構成式と同数の異なる割当文字を指定してください")
    with Composer(a.root, a.style, a.device) as unit:
        results = [
            unit.build(expr, a.variant, a.balance, not a.isolated, a.dots, a.frame)
            for expr in a.ids
        ]
        forms = dict(zip(letters, [sum(x["paths"], []) for x in results], strict=True))
        notice = credits([unit.file], a.out)
        path = a.out / "InkLabComponents.otf"
        path.write_bytes(build_otf(forms, "Ink Lab Components", notice))
    for cp, row in zip(letters, results, strict=True):
        row["meta"]["cp"] = cp
        (a.out / f"u{cp:x}.svg").write_text(
            svg_document(row["meta"]["paths"], row["meta"]["ids"], notice + " SIL OFL 1.1")
        )
    for k in ("layout", "borrow", "alpha"):
        sheet(a.out, k, [r[k] for r in results])
    proof(a.out, path, letters)
    return dict(kind="compound", font=path.name, values=[r["meta"] for r in results])


def make_press(a):
    chars = unique(a.text)
    refs = chart(a.root, a.style, a.kana, a.font, a.index, a.sheet)
    info = dict(
        kind="press",
        style=str(a.font or ("sheet" if a.sheet else a.style)),
        text=chars,
        refs=REF + (KREF if a.kana else ""),
        steps=a.steps,
    )
    basis = None
    if a.ids:
        if len(a.ids) != len(chars) or len(chars) != len(a.text):
            raise ValueError("構成式と同数の異なる割当文字を指定してください")
        from composer import Composer

        basis = []
        inputs = []
        for name in ("gothic", "mincho"):
            with Composer(a.root, name, a.device) as unit:
                row = [unit.build(expr, dots=a.dots, frame=a.frame) for expr in a.ids]
                basis.append(row)
                inputs.append([r["meta"] for r in row])
        info["sources"] = inputs
    with PressProof(a.root, refs, a.steps, a.device, selection=a.base) as model:
        samples, final, details = model.render(chars, basis, a.engine)
    info.update(details)
    sheet(a.out, "field", samples)
    files = [fonts(a.root)[n] for n in FACES["content"]]
    if not (a.font or a.sheet) and a.style not in FACES["final"]:
        files.append(fonts(a.root)[a.style])
    notice = credits(files, a.out)
    custom = bool(a.font or a.sheet or a.style in FACES["final"])
    parts = {}
    for i, c in enumerate(chars):
        u = ord(c)
        if final is None:
            shape = glyph(curves(samples[i], scale=a.detail))
            raw = svg_path(*shape)
        else:
            shape = final[i]
            raw = svg(shape)
        parts[u] = shape
        note = "生成した輪郭の試し刷り。" if custom else notice + " SIL OFL 1.1"
        (a.out / f"u{u:x}.svg").write_text(svg_document([raw], c, note))
    if final is None:
        path = a.out / "InkLabStyle.ttf"
        path.write_bytes(proof_font(parts, "Ink Lab Style", notice=None if custom else notice))
    else:
        path = a.out / "InkLabStyle.otf"
        path.write_bytes(build_otf(parts, "Ink Lab Style", notice=None if custom else notice))
    proof(a.out, path, parts)
    info["font"] = path.name
    return info


def make_archive(a):
    from scribe_draft import create

    ink, note = create(
        a.root,
        a.text,
        a.count,
        a.seed,
        a.book,
        a.branch,
        a.connect,
        a.guide,
        a.steps,
        a.consistency,
        a.mode,
        a.device,
        a.refs,
    )
    sheet(a.out, "ink", ink)
    records = []
    for seed, image in zip(note["seeds"], ink, strict=True):
        v = vectorize(image, scale=a.detail)
        (a.out / f"draft-{seed}.svg").write_text(
            svg_document([v["d"]], a.text, note["notice"], v["height"])
        )
        Image.fromarray(255 - image).save(a.out / f"draft-{seed}.png")
        records.append({"seed": seed, "loops": v["loops"], "points": v["points"]})
    return dict(kind="archive", **note, values=records)


def make_edit(a):
    # Editors store absolute TT points. Recheck every flag before building glyf.
    chars = {}
    info = []
    for name in a.files:
        row = json.loads(name.read_text())
        cp = int(row["cp"])
        points = np.asarray(row["xy"], float).reshape(-1, 2)
        flags = np.asarray(row["flags"])
        if row.get("em") != 1000 or not 0 < cp <= 0x10FFFF or cp in chars or cp == 32:
            raise ValueError("割り当てか単位が不正です")
        if (
            len(points) > 16384
            or flags.shape != (len(points),)
            or not np.isin(flags, [0, 1, 2, 3]).all()
        ):
            raise ValueError("点の並びが不正です")
        if not np.isfinite(points).all() or np.max(np.abs(points)) > 2000 or not (flags[-1] & 2):
            raise ValueError("座標か輪郭の末尾が不正です")
        points[:, 1] += 880 - float(row.get("ascent", 880))
        chars[cp] = (points, (flags & 1) != 0, (flags & 2) != 0)
        info.append(row)
        (a.out / f"u{cp:x}.svg").write_text(svg_document([svg_path(*chars[cp])], chr(cp)))
    sources = {row.get("family") for row in info}
    notice = None
    if sources <= set(FAMILIES):
        notice = credits([fonts(a.root)[name + "[wght]"] for name in sorted(sources)], a.out)
    path = a.out / "InkLabRevised.ttf"
    path.write_bytes(proof_font(chars, "Ink Lab Revised", notice=notice))
    proof(a.out, path, chars)
    return dict(kind="edit", font=path.name, values=info)


def make_marks(a):
    from marks import Voicer
    from marks_output import compile_kana, words, shape_test, repair
    from cubic import svg
    from letter import raster
    import unicodedata as ud

    if not 0 <= a.gap <= 8:
        raise ValueError("点の間隔は 0〜8 の範囲で指定してください")
    units = words(a.text)
    with Voicer(a.root, a.style, a.font, a.index) as artist:
        cases = artist.voice(units, white=a.gap)
        if a.gap and not a.no_check:
            cases = repair(cases, min(1.4, a.gap * 0.65))
        file = a.out / "InkLabKana.otf"
        notice = None if a.font else credits([artist.file], a.out)
        blob, mapping = compile_kana(artist, cases, "Ink Lab Kana", notice)
        table = shape_test(blob, mapping)
        file.write_bytes(blob)
        results = []
        for entry in cases:
            n = entry["seq"]
            normal = ud.normalize("NFC", n)
            raw = [svg(p) for p in entry["paths"]]
            label = "-".join(f"u{ord(t):04x}" for t in normal)
            (a.out / (label + ".svg")).write_text(svg_document(raw, normal, notice or "作字試作"))
            results.append(
                dict(
                    seq=n,
                    nfc=normal,
                    reference=entry["source"],
                    gid=table[n],
                    paths=raw,
                    design=entry["design"].tolist(),
                    guard=entry["params"].tolist(),
                    proof=entry.get("proof"),
                )
            )
        for size in (32, 192):
            sheet(
                a.out, f"proof-{size}", raster([v["paths"][0] + v["paths"][1] for v in cases], size)
            )
    return dict(
        kind="marks", font=file.name, values=results, source=str(a.font or a.style), gap=a.gap
    )


def make_template(a):
    sheet_template(a.root, a.style, a.kana).save(a.out / "sheet.png")
    return dict(kind="template", order=REF + (KREF if a.kana else ""), cols=4, cell=128)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    commands = p.add_subparsers(required=True)

    def command(name, fn, help):
        part = commands.add_parser(name, help=help)
        part.set_defaults(run=fn)
        part.add_argument("--out", type=Path, required=True)
        return part

    import script_draft

    script_draft.arguments(command)
    import cast_draft

    cast_draft.arguments(command)
    import mixed_type

    mixed_type.arguments(command)
    import tree_draft

    tree_draft.arguments(command)
    import native_draft

    native_draft.arguments(command)
    import folio_draft

    folio_draft.arguments(
        command("folio", folio_draft.run, "手本から異なる字を起こし、二冊の書風を比べる")
    )
    import jibo_draft

    jibo_draft.arguments(
        command("jibo", jibo_draft.run, "同じ翻刻の異なる字形を選んで崩し字を生成")
    )
    import spelling_engine

    spelling_engine.arguments(
        command("spelling", spelling_engine.make, "文章から変体仮名を選び、試作フォントにする")
    )
    import linked_draft

    linked_draft.arguments(
        command(
            "linked", linked_draft.run, "字母を指定して一続きの縦の列を生成し、組版用の合字を作る"
        )
    )
    import column_draft

    column_draft.arguments(
        command("column", column_draft.run, "崩し字の縦の一行を、送りと墨の量も含めて生成")
    )
    import pen_draft
    import sorts_draft

    sorts_draft.arguments(command("sorts", sorts_draft.run, "翻字・字母・縦の送りから古活字を生成"))
    pen_draft.arguments(command("sketch", pen_draft.run, "手描きの線だけから字面と肉付けを生成"))
    w = command("weight", make_weight, "静的な二次輪郭から可変フォントを試作")
    w.add_argument("text")
    w.add_argument(
        "--family", choices=FAMILIES, default="NotoSerifJP", help="太さの規則を借りる書体"
    )
    w.add_argument("--engine", choices=["graph", "spacing"], default="spacing")
    w.add_argument("--weight", type=int, default=700)
    w.add_argument("--font", type=Path, help="手元の全角 TrueType フォント、標準太さを想定")
    w.add_argument("--index", type=int, default=0)
    e = command("edit", make_edit, "輪郭画面で直した JSON を静的 TrueType に戻す")
    e.add_argument("files", nargs="+", type=Path)
    c = command(
        "compound", make_compound, "左右・上下・囲みを組み、部品別 SVG と CFF 版 OTF を出力"
    )
    c.add_argument("ids", nargs="+", help="例　⿰氵⿱日月")
    c.add_argument("--text", help="割当文字。省略時は U+E000 から割当")
    c.add_argument("--style", choices=["mincho", "gothic"], default="mincho")
    c.add_argument("--variant", choices=VARIANTS, default="nudge")
    c.add_argument("--balance", type=float, default=0.0)
    c.add_argument("--isolated", action="store_true")
    m = command("marks", make_marks, "かなの清音と4字の見本から濁点・半濁点付きの字を組む")
    m.add_argument("text")
    m.add_argument("--font", type=Path)
    m.add_argument("--index", type=int, default=0)
    m.add_argument(
        "--style",
        choices=sum([FACES[k] for k in ("content", "train", "val", "test")], []),
        default="NotoSerifCJK-Regular",
    )
    m.add_argument("--gap", type=float, default=2.75)
    m.add_argument("--no-check", action="store_true", help="輪郭を出力した後の余白補正を省く")
    t = command("template", make_template, "手本画像の並びを確認")
    s = command("press", make_press, "別書体の文字または部品に、手本から学んだ書風を適用")
    for v in [t, s]:
        v.add_argument("--kana", action="store_true")
        v.add_argument(
            "--style",
            choices=sum([FACES[k] for k in ("content", "train", "val", "test", "final")], []),
            default="BIZUDMincho-Regular",
        )
    s.add_argument("text")
    s.add_argument("--ids", nargs="+")
    s.add_argument(
        "--base",
        choices=["auto", "overlap", "mincho", "gothic"],
        default="auto",
        help="元の曲線を一・三の横画で選ぶか、明示して指定",
    )
    s.add_argument(
        "--engine",
        choices=["budget", "stress", "field", "control", "net", "warp", "adapt"],
        default="budget",
        help="既定は黒みを調整した CFF 版。field は墨の予測から自由な二次輪郭を作成",
    )
    src = s.add_mutually_exclusive_group()
    src.add_argument("--font", type=Path)
    src.add_argument("--sheet", type=Path)
    s.add_argument("--index", type=int, default=0)
    s.add_argument("--steps", type=int, default=32)
    z = command("archive", make_archive, "古典籍の単字または縦二字から学んだ候補")
    z.add_argument("text")
    z.add_argument("--count", type=int, default=6)
    z.add_argument("--seed", type=int, default=3041)
    z.add_argument("--guide", type=float, default=1.65)
    z.add_argument("--steps", type=int, default=24)
    z.add_argument("--refs", type=Path, nargs="+", default=[])
    z.add_argument("--book", default="")
    z.add_argument("--branch", type=int)
    z.add_argument(
        "--mode",
        choices=["auto", "plain", "modes", "central", "adapted", "consensus"],
        default="auto",
    )
    z.add_argument("--connect", choices=["auto", "yes", "no"], default="auto")
    z.add_argument("--consistency", type=float)
    from frames import MODES

    for v in [c, s]:
        v.add_argument(
            "--dots", type=int, choices=[0, 1, 2], default=0, help="しんにゅうの点の数（0 で自動）"
        )
        v.add_argument("--frame", choices=MODES, default="spaced", help="囲みの内側の仕上げ")
    for v in [c, s, z]:
        v.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    for v in [s, z]:
        v.add_argument("--detail", type=float, default=1.0)
    a = p.parse_args()
    a.out.mkdir(exist_ok=True, parents=True)
    try:
        report = a.run(a)
        report["experimental"] = True
        (a.out / "recipe.json").write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n")
        print("出力", a.out)
    except (KeyError, ValueError, FileNotFoundError) as err:
        p.error(str(err))


if __name__ == "__main__":
    main()
