"""Save an editable shortlist and proof marks separately from glyph outlines."""

import json

import numpy as np
from PIL import Image, ImageDraw
from cubic import svg
from fontout import credits
from mask_vector import svg_document
from proof_advice import load


def parse(formulas, picks):
    if not picks.strip():
        return [None] * len(formulas)
    values = picks.split()
    if len(values) != len(formulas) or any(
        not v.isdecimal() or not 0 <= int(v) <= 21 for v in values
    ):
        raise ValueError("候補の番号は式の順に一つずつ指定してください。自動選択は0です")
    return [int(x) - 1 if int(x) else None for x in values]


def pin(image, points):
    im = Image.fromarray(255 - image).convert("RGB")
    draw = ImageDraw.Draw(im)
    for j, (x, y, weight) in reversed(list(enumerate(points))):
        color = ("#ce4328", "#dd7d52", "#e5a56b")[j]
        draw.ellipse((x - 12, y - 12, x + 12, y + 12), outline=color, width=2)
    return np.asarray(im)


def prepare(a, work, chars):
    from draft import sheet

    advisor = load(a.root)
    picks = parse(a.ids, a.picks)
    rows = advisor.generate(work, a.ids, a.policy, picks)
    credit = credits([work.source_file], a.out)
    decisions = []
    converted = []
    flagged = []
    images = []
    sheets = []
    for j, (ch, row) in enumerate(zip(chars, rows, strict=True)):
        recommendation = row["advice"]
        num = recommendation["selected"] - 1
        proposal = row["candidates"][num]
        proof = recommendation["cases"][num]
        decisions.append(recommendation)
        paths = proposal["paths"]
        metadata = [dict(r, clearance_shift=proposal["shift"]) for r in proposal["sources"]]
        converted.append(
            dict(
                formula=row["ids"],
                field=row["field"],
                count=row["count"],
                deviation=row["sd"],
                versions={"proof": (paths, metadata)},
            )
        )
        flagged.append(pin(proposal["ink"], proof["marks"]))
        images.append(proposal["ink"])
        key = f"try-{j + 1:02}"
        sheet(a.out, key, [case["ink"] for case in row["candidates"]], 7)
        sheets.append(key)
        for trial, case in zip(recommendation["cases"], row["candidates"], strict=True):
            stem = f"u{ord(ch):x}-try{trial['no']:02}.svg"
            trial["svg"] = stem
            note = "Ink Lab 試作。Noto CJK、SIL OFL 1.1。利用条件は同梱のテキストを参照。" + credit
            (a.out / stem).write_text(
                svg_document([svg(s) for s in case["paths"]], row["ids"], note)
            )
    columns = min(len(rows), 6)
    h, w = divmod(len(rows), columns)
    panel = np.full(((h + int(w > 0)) * 128, columns * 128, 3), 255, dtype="uint8")
    for idx, x in enumerate(flagged):
        y, x0 = divmod(idx, columns)
        panel[y * 128 : y * 128 + 128, x0 * 128 : x0 * 128 + 128] = x
    Image.fromarray(panel).save(a.out / "attention.png")
    summary = dict(model=advisor.version, policy=a.policy, sheets=sheets, review=decisions)
    (a.out / "review.json").write_text(
        json.dumps(summary, ensure_ascii=False, allow_nan=False, indent=1) + "\n"
    )
    return converted, summary, np.stack(images)
