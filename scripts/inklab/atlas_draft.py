"""Compose a proof font from learned closed contours and inspect its alternates."""

from collections import defaultdict
from hashlib import sha256
import io
import re

from fontTools.ttLib import TTFont
import numpy as np
import uharfbuzz as hb

from atlas_notice import copy
from cubic import build_otf, svg, variant_tag
from kana_atlas import load
from kana_data import properties
from mask_vector import svg_document
from print_data import Face
from sources import hash_of


def controls(text, forms="", move=""):
    picks = {}
    for f in forms.split():
        if len(f) != 2 or f[0] not in text or f[0] in picks or f[1] not in "123456789":
            raise ValueError(
                "候補は作る字と形の番号を組にして、例のように指定してください。「き2 さ1」"
            )
        picks[f[0]] = int(f[1]) - 1
    moves = defaultdict(dict)
    for s in move.split():
        t = re.fullmatch(r"(.)/([1-7])/([-+]?(?:[0-9]+\.?[0-9]*|\.[0-9]+))", s)
        if t is None or t[1] not in text:
            raise ValueError("変形は「き/1/.12 さ/2/-.2」の形で指定してください")
        ch = t[1]
        k = int(t[2]) - 1
        d = float(t[3])
        if k in moves[ch] or not -0.65 <= d <= 0.65:
            raise ValueError("一つの軸に −0.65〜0.65 の値を一つ指定してください")
        moves[ch][k] = d
    return picks, moves


def synthesize(
    artist,
    text,
    letters,
    ref,
    adjustments,
    method="gentle",
    forms="",
    move="",
    detail=1.0,
    alternates=False,
):
    picks, moves = controls(text, forms, move)
    goal, plan, std, logits = artist.plan(text, letters, ref, **adjustments)
    shapes = {}
    records = []
    extra = {}
    variants = {}
    axis_info = {}
    for c, g, p, u in zip(text, goal, plan, std, strict=True):
        modes = artist.cfg["letters"][c]
        choice = picks.get(c)
        alt_keys = []
        form, row = artist.write(c, g, logits, method, choice, detail)
        if moves[c]:
            edit = np.zeros(row["dimensions"])
            for k, shift in moves[c].items():
                if k >= len(edit):
                    raise ValueError(f"{c} の選んだ形には第{k + 1}軸がありません")
                edit[k] = shift
            form, row = artist.write(c, g, logits, method, choice, detail, edit)
            row["edits"] = edit.tolist()
        row.update(desired=g.tolist(), estimated=p.tolist(), uncertainty=u.tolist())
        shapes[ord(c)] = form
        records.append(row)
        axis_info[c] = dict(
            choice=row["mode"],
            valid=row["valid"],
            dim=row["dimensions"],
            kept=row["fraction"],
            damping=row["damping"],
            options=len(modes),
        )
        if not alternates or len(modes) < 2:
            continue
        for i in range(len(modes)):
            if i + 1 == row["mode"]:
                continue
            other, d = artist.write(c, g, logits, method, i, detail)
            key = 0x110000 + len(extra)
            shapes[key] = other
            alt_keys.append(key)
            d.update(
                feature=variant_tag(c), value=len(alt_keys), glyph="component" + str(key - 0x110000)
            )
            extra[key] = d
        variants[c] = alt_keys
    return shapes, records, variants, extra, axis_info


def check_features(blob, face, extra):
    font = hb.Font(hb.Face(blob))
    printed = []
    with TTFont(io.BytesIO(blob)) as otf:
        cmap = otf.getBestCmap()
        if any(c > 0x10FFFF for c in cmap):
            raise ValueError("文字コードの範囲を確認してください")
        for record in extra.values():
            tag = record["feature"]
            gid = otf.getGlyphID(record["glyph"])
            for direction in ("ltr", "ttb"):
                b = hb.Buffer()
                b.add_str(record["char"])
                b.guess_segment_properties()
                b.direction = direction
                hb.shape(font, b, {tag: record["value"]})
                if len(b.glyph_infos) != 1 or b.glyph_infos[0].codepoint != gid:
                    raise ValueError("字形の切り替えに失敗しました " + tag)
            image = face.draw_gid(gid)
            if image is None:
                raise ValueError("空の異体字があります")
            record["printed_black"] = float(image.mean() / 255)
            printed.append(image)
    return printed


def generate(a, text, source, ref, adjustments):
    from draft import sheet, proof

    artist = load(a.root)
    credit = copy(a.root, a.out)
    notice = (
        "試作。40書体から得た輪郭の対応を基に三次曲線を生成。SIL OFL 1.1。Training-OFL.txt を参照。"
    )
    shapes, records, variants, extra, decisions = synthesize(
        artist,
        text,
        a.refs,
        ref,
        adjustments,
        a.atlas_method,
        a.forms,
        a.move,
        a.detail,
        a.alternates,
    )
    blob = build_otf(shapes, "Ink Lab Atlas", credit, variants=variants)
    path = a.out / "InkLabAtlas.otf"
    path.write_bytes(blob)
    proof(a.out, path, [ord(c) for c in text])
    face = Face(path)
    images = np.stack([face.draw(c) for c in text])
    sheet(a.out, "field", images)
    extra_images = check_features(blob, face, extra)
    if extra_images:
        sheet(a.out, "alternates", extra_images)
    for v, z in zip(records, properties(images), strict=True):
        v.update(printed=z.tolist(), printed_black=float(np.exp(z[0])))
    for key, d in [*((ord(r["char"]), r) for r in records), *extra.items()]:
        stem = f"u{d['cp']:x}"
        if key in extra:
            stem += "-" + d["feature"] + "-" + str(d["value"])
        d["svg"] = stem + ".svg"
        (a.out / d["svg"]).write_text(
            svg_document([svg(shapes[key])], d["char"], notice + " " + credit)
        )
    alternates = [
        {k: r[k] for k in ["char", "feature", "value", "mode", "valid", "svg"]}
        for r in extra.values()
    ]
    (a.out / "SOURCE.txt").write_text(
        notice
        + "\n"
        + credit
        + "\n"
        + "\n".join(
            f"{r['char']}　{r['feature']}={r['value']}　候補 {r['mode']}　{r['svg']}"
            for r in alternates
        )
        + "\n"
    )
    return dict(
        kind="kana",
        engine="atlas",
        mode=a.atlas_method,
        font=path.name,
        font_sha256=sha256(blob).hexdigest(),
        values=records,
        style=source,
        refs=a.refs,
        text=text,
        settings=adjustments,
        forms=a.forms,
        move=a.move,
        detail=a.detail,
        model=artist.version,
        style_model=hash_of(artist.folder / "style.json"),
        notice=notice,
        decisions=decisions,
        alternates=alternates,
        other_shapes=list(extra.values()),
        ink=[r["printed_black"] for r in records],
        planned=[float(np.exp(r["desired"][0])) for r in records],
        measurements=None if ref is None else properties(ref).tolist(),
        input_hash=hash_of(a.sheet or a.font) if a.sheet or a.font else None,
    )
