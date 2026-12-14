"""Write auditable glyphs from either IDS tokens or a measured kana plan."""

import json
from pathlib import Path
import numpy as np
from PIL import Image

from fontout import proof_font, svg_path
from kana_data import SEQUENCE, PANEL, QUERY, HIRA, KATA, properties, files, names
from mask_vector import curves, glyph, svg_document
from print_data import Face
from sources import hash_of
from fragment_print import ALL_METHODS as FRAGMENTS, branch

KANA_MOTIF = "ウへきル"
KANA_STYLE = "BIZUDMincho-Regular"
SEED = 541082
TRANSFORMS = ["transport", "counted", "moved"]
AXES = ("weight", "size", "stress", "horizontal", "vertical")
EXAMPLES = ["⿰口貝", "⿱口貝", "⿰日月", "⿱日月", "⿰木木", "⿱木木"]


def offer(root):
    options = {}
    roles = root / "role-data/lexicon.npz"
    if (root / "role-direct/model.safetensors").is_file() and roles.exists():
        with np.load(roles) as f:
            counts = {str(k): int(n) for k, n in zip(f["terms"], f["counts"]) if len(k) == 3}
        options["roles"] = dict(
            examples=EXAMPLES, counts=counts, flow=(root / "role-flow/model.safetensors").is_file()
        )
        if (root / "role-witness/table.npz").exists():
            for mode in ["direct", "flow"]:
                if (root / f"role-{mode}-witness/model.safetensors").is_file():
                    options["roles"][mode + "_witness"] = True
            options["roles"]["transforms"] = [
                k for k in TRANSFORMS if (root / f"role-{k}/model.safetensors").is_file()
            ]
        if (root / "role-arrange/model.safetensors").is_file():
            options["roles"]["fragments"] = [
                f
                for f in FRAGMENTS
                if (root / (branch(f)[0] + "-arrange") / "model.safetensors").is_file()
            ]
            if (root / "role-proof/model.json").exists():
                options["roles"]["fragments"].insert(0, "proof")
        more = root / "role-more/lexicon.npz"
        if more.exists():
            from role_expand import symbol

            with np.load(more) as f:
                full = {str(k): int(n) for k, n in zip(f["terms"], f["counts"]) if len(k) == 3}
            options["roles"]["more"] = full
            if (root / "role-swap/model.safetensors").exists():
                options["roles"]["symbols"] = "".join(sorted({symbol(k) for k in full}))
                options["roles"]["single"] = "".join(
                    c for c, q, j in json.loads((root / "role-more/training.json").read_text())
                )
    if (root / "kana-flow/model.safetensors").is_file():
        order = json.loads((root / "kana/design.json").read_text())["orders"]
        options["kana"] = dict(
            faces=names(),
            groups=PANEL,
            supported=SEQUENCE,
            kana=HIRA + KATA,
            order=order["all"],
            test=QUERY,
            first=KANA_MOTIF,
        )
        if (root / "kana-atlas/basis.json").exists():
            series = json.loads((root / "kana-atlas/basis.json").read_text())["letters"]
            options["kana"]["atlas"] = {
                c: [dict(n=len(e["classes"]), dim=e["dim"], topology=e["topology"]) for e in rows]
                for c, rows in series.items()
            }
    return options


def output(a, letters, masks, title, notice, configs, credit=None):
    from draft import sheet, proof

    if not 0.5 <= a.detail <= 2.0:
        raise ValueError("輪郭の細かさは 0.5〜2 で指定してください")
    parts = {}
    for c, mask, v in zip(letters, masks, configs, strict=True):
        coords = glyph(curves(mask, scale=a.detail))
        parts[ord(c)] = coords
        v.update(char=c, cp=ord(c), points=len(coords[0]), loops=int(coords[-1].sum()))
        path = svg_path(*coords)
        (a.out / f"u{ord(c):x}.svg").write_text(svg_document([path], c, notice))
    sheet(a.out, "field", masks)
    file = a.out / ("InkLab" + title + ".ttf")
    file.write_bytes(proof_font(parts, "Ink Lab " + title, notice=credit))
    proof(a.out, file, parts)
    face = Face(file)
    for v, c in zip(configs, letters, strict=True):
        v["printed_black"] = float(face.draw(c).mean() / 255)
    (a.out / "SOURCE.txt").write_text(notice + "\n")
    return file.name


def run_role(a):
    from draft import unique, sheet
    from roles import load

    if not a.ids:
        raise ValueError("構成式を一つ以上指定してください")
    if len(a.ids) > 64:
        raise ValueError("一度の上限は64式です")
    chars = a.text or "".join(chr(0xE000 + j) for j in range(len(a.ids)))
    if len(unique(chars)) != len(a.ids) or len(chars) != len(a.ids):
        raise ValueError("構成式と同数の異なる割当文字を指定してください")
    if getattr(a, "picks", "") and a.fragment != "proof":
        raise ValueError("候補を選ぶ場合は --fragment proof を使ってください")
    if getattr(a, "fragment", ""):
        from fragment_draft import run

        return run(a, chars)
    if (a.transform or a.witness) and a.dictionary != "strict":
        raise ValueError("代表例の参照は基本辞書で使えます")
    unit = load(a.root, a.device, a.flow, a.witness, a.transform)
    seeds = [a.seed + i for i in range(len(a.ids))]
    batches = []
    notes = []
    for i in range(0, len(a.ids), 12):
        diag = {}
        batches.append(
            unit.generate(
                a.ids[i : i + 12], a.style, seeds[i : i + 12], a.steps, a.dictionary, True, diag
            )
        )
        notes.append(diag)
    result, raw, support = map(np.concatenate, zip(*(t[:3] for t in batches)))
    sources = [v for b in batches for v in b[3]]
    notice = "構成式からの試作。Noto Sans CJK JP と Noto Serif CJK JP の印字を学習。© 2014–2021、2017–2024 Adobe。原資料の条件は SIL OFL 1.1。https://github.com/notofonts/noto-cjk"
    sheet(a.out, "sum", raw)
    versions = [
        dict(ids=q, occurrences=v.tolist(), evidence=e, seed=s if a.flow else None)
        for q, s, v, e in zip(a.ids, seeds, support, sources)
    ]
    from role_notice import notices

    credit = notices(a.root, a.out)
    font = output(a, chars, result, "Roles", notice, versions, credit)
    if a.transform:
        from sections import bands
        import torch

        material = {k: np.concatenate([v[k] for v in notes]) for k in notes[0]}
        if "moved" in material:
            for k in ("moved", "base", "trust"):
                sheet(a.out, "role-" + k, material[k])
            for j in range(2):
                sheet(a.out, "role-part" + str(j + 1), material["parts"][:, j])
        expected = material["profiles"].sum(-1)
        face = Face(a.out / font)
        measured = (
            bands(torch.from_numpy(np.stack([face.draw(c) for c in chars])).float() / 255.0)
            .sum(-1)
            .numpy()
        )
        np.savez_compressed(a.out / "edit.npz", observed=measured, **material)
        for rec, u, v in zip(versions, expected, measured, strict=True):
            k = 1 if rec["ids"][0] == "⿱" else 0
            rec.update(
                section_goal=float(u[k, 14:18].mean()),
                section_printed=float(v[k, 14:18].mean()),
                section_mae=float(abs(u - v).mean()),
            )
    return dict(
        kind="roles",
        font=font,
        style=a.style,
        ids=a.ids,
        witness=unit.cfg.get("witness"),
        engine=a.transform or ("flow" if a.flow else "direct"),
        sections=unit.cfg.get("sections"),
        seed=a.seed,
        steps=a.steps if a.flow else 0,
        detail=a.detail,
        occurrences=support.tolist(),
        values=versions,
        notice=notice,
        model=unit.fingerprint,
        lexicon=unit.bank.version,
        dictionary=a.dictionary,
        supplement=None if a.dictionary == "strict" else hash_of(a.root / "role-more/lexicon.npz"),
        transfer=hash_of(a.root / "role-swap/model.safetensors") if np.min(support) == 0 else None,
    )


def refs_from_args(a):
    letters = a.refs
    if any(ch not in SEQUENCE for ch in letters) or len(letters) != len(set(letters)):
        raise ValueError("手本は清音のかなと見本用漢字から、重複なく指定してください")
    if not letters:
        if a.sheet or a.font:
            raise ValueError("手本の文字を指定してください")
        return None
    if a.sheet and a.font:
        raise ValueError("手本の画像とフォントはどちらか一方にしてください")
    if a.sheet:
        cols = min(4, len(letters))
        rows = (len(letters) + cols - 1) // cols
        with Image.open(a.sheet) as im:
            w, h = im.size
            if max(im.size) > 8192 or w * rows != h * cols or w % cols or w // cols < 16:
                raise ValueError(f"画像には正方形のマスを横{cols}列、縦{rows}段で並べてください")
            base = Image.new("RGBA", im.size, "white")
            base.alpha_composite(im.convert("RGBA"))
            arr = 255 - np.array(
                base.convert("L").resize((128 * cols, 128 * rows), Image.Resampling.LANCZOS)
            )
        result = (
            arr.reshape(rows, 128, cols, 128)
            .transpose(0, 2, 1, 3)
            .reshape(-1, 128, 128)[: len(letters)]
        )
    else:
        font = a.font if a.font else files(a.root)[a.style]
        face = Face(font, index=a.index)
        masks = [face.draw(c) for c in letters]
        for c, v in zip(letters, masks, strict=True):
            if v is None:
                raise ValueError("見本の書体に「" + c + "」が見つかりません")
        result = np.stack(masks)
    if np.any(result.max((1, 2)) < 128) or np.any(result.mean((1, 2)) > 220):
        raise ValueError("手本のマスを確認してください。白地に黒の文字を想定しています")
    # Use the same summation order for a tiled image and the identical
    # unhinted glyphs read straight from a font. Non-contiguous strides in
    # a transposed sheet can otherwise change which way a handle rounds.
    return np.ascontiguousarray(result)


def template(a):
    from draft import sheet

    samples = refs_from_args(a)
    if samples is None:
        raise ValueError("手本の文字を指定してください")
    sheet(a.out, "sheet", samples, 4)
    return dict(kind="kana-sheet", order=a.refs, cols=min(4, len(a.refs)), cell=128)


def run_kana(a):
    from draft import unique
    from kana_flow import load
    from kana_controls import revise

    text = unique(a.text)
    letters = a.refs
    source = "手本なし"
    if any(c not in HIRA + KATA for c in text):
        raise ValueError("生成対象は清音・撥音のひらがなとカタカナ各46字です")
    if set(text) & set(letters):
        raise ValueError(
            "手本の「"
            + "".join(c for c in text if c in letters)
            + "」を生成対象から外すか手本を替えてください"
        )
    ref = refs_from_args(a)
    if letters:
        source = "見本画像" if a.sheet else a.font.name if a.font else a.style
    adjustments = {k: getattr(a, k) for k in AXES}
    if a.engine == "atlas":
        from atlas_draft import generate

        return generate(a, text, source, ref, adjustments)
    if any((a.forms, a.move, a.alternates)):
        raise ValueError("形の切り替えと軸の移動には atlas を指定してください")
    if a.engine == "cubic":
        from elastic_kana import generate

        return generate(a, text, source, ref, adjustments)
    unit = load(a.root, a.device)
    plan, uncertainty = unit.plan(text, ref, letters)
    desired = revise(unit.rules, text, plan, **adjustments)
    seeds = list(range(a.seed, a.seed + len(text)))
    consistency = getattr(a, "consistency", 0.0)
    images = unit.generate(text, desired, seeds, a.steps, a.guide, consistency=consistency)
    observed = properties(images)
    notice = "清音かなの生成試作。学習用40書体は SIL OFL 1.1。手本からは黒み、重心などの計測値だけを使用。生成結果には未校正の形が含まれます。"
    values = [
        dict(
            seed=s,
            estimated=x.tolist(),
            uncertainty=u.tolist(),
            desired=y.tolist(),
            predicted=z.tolist(),
        )
        for s, x, u, y, z in zip(seeds, plan, uncertainty, desired, observed, strict=True)
    ]
    font = output(a, text, images, "KanaFlow", notice, values)
    return dict(
        kind="kana",
        engine="flow",
        consistency=consistency,
        prior=unit.prior.version if consistency else None,
        font=font,
        values=values,
        style=source,
        refs=letters,
        text=text,
        steps=a.steps,
        detail=a.detail,
        settings=adjustments,
        model=unit.source,
        guide=a.guide,
        seed=a.seed,
        notice=notice,
        ink=[r["printed_black"] for r in values],
        planned=np.exp(desired[:, 0]).tolist(),
        measurements=None if ref is None else properties(ref).tolist(),
        input_hash=hash_of(a.sheet or a.font) if a.sheet or a.font else None,
    )


def arguments(command):
    a = command("roles", run_role, "構成式の記号だけから漢字を生成。部品の画像も不要")
    a.add_argument("ids", nargs="+")
    a.add_argument("--text", default="")
    a.add_argument("--style", choices=["mincho", "gothic"], default="mincho")
    a.add_argument("--flow", action="store_true")
    a.add_argument(
        "--transform", choices=TRANSFORMS, default="", help="用例の移動と黒い区間の本数を使う実験"
    )
    from proof_advice import STRATEGIES

    a.add_argument(
        "--picks", default="", help="校正案を入力順に一つずつ指定。0 で自動。例「5 0 1」"
    )
    a.add_argument("--policy", choices=STRATEGIES, default="cautious")
    a.add_argument(
        "--fragment",
        choices=[*FRAGMENTS, "proof"],
        default="",
        help="完成字の用例から抽出した二部品の三次曲線を配置",
    )
    a.add_argument(
        "--witness", action="store_true", help="各位置を含む別の完成字を一つずつ参照（基本辞書）"
    )
    a.add_argument(
        "--dictionary",
        choices=["strict", "more", "affine", "extend"],
        default="strict",
        help="既定の辞書、用例を追加した辞書、他の位置を拡縮、他の位置から学習によって補う",
    )
    b = command("kana", run_kana, "清音かなの文字コードと書風の計測値から生成")
    b.add_argument("text")
    from elastic_kana import CARRIERS, METHODS
    from kana_atlas import VARIANTS as ATLAS

    b.add_argument("--engine", choices=["flow", "cubic", "atlas"], default="flow")
    b.add_argument("--atlas-method", choices=ATLAS, default="gentle")
    b.add_argument("--forms", default="", help="字形候補の指定。例「き2 さ1」")
    b.add_argument("--move", default="", help="形ごとの主成分を動かす。例「き/1/.12」")
    b.add_argument("--alternates", action="store_true", help="別の形も cv01〜cv92 に収録")
    b.add_argument("--carrier", choices=CARRIERS, default="auto")
    b.add_argument("--mode", choices=METHODS, default="stable")
    b.add_argument(
        "--consistency",
        type=float,
        default=0.0,
        help="書風から推定した32×32の墨の分布に寄せる。0.2 から試す",
    )
    b.add_argument("--guide", type=float, default=1.24)
    for k in AXES:
        b.add_argument("--" + k, type=float, default=0.0)
    c = command("kana-sheet", template, "かなの手本シートを作る")
    for q in [b, c]:
        q.add_argument("--refs", default=KANA_MOTIF, help="書風の見本。空文字列なら手本なし")
        q.add_argument("--style", choices=names(), default=KANA_STYLE)
        q.add_argument("--font", type=Path)
        q.add_argument("--index", type=int, default=0)
        q.add_argument("--sheet", type=Path)
    for q in (a, b):
        q.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
        q.add_argument("--detail", type=float, default=1.0)
        q.add_argument("--steps", type=int, default=18)
        q.add_argument("--seed", type=int, default=SEED)
