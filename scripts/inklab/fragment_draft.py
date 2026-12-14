"""An editable outline per role. The OTF and both source proofs are exported."""

import json
import numpy as np
import torch

from cubic import build_otf, svg
from elastic_axes import imprint
from fragment_print import ready, branch
from fontout import credits
from mask_vector import svg_document
from print_data import Face
from role_notice import notices
from role_data import keys
from sections import bands
from sources import hash_of


def run(a, chars):
    from draft import proof, sheet

    if a.dictionary != "strict" or a.transform or a.witness or a.flow:
        raise ValueError("完成字からの部品抽出は基本の辞書で、出力を一つ選んで試してください")
    source, method = branch(a.fragment)
    fingerprint = tuple(
        (a.root / file).stat().st_mtime_ns
        for file in (
            source + "-arrange/model.safetensors",
            "role-direct/model.safetensors",
            source + "-parts/config.json",
        )
    )
    work = ready(a.root, a.style, fingerprint, cross=source)
    review = None
    if a.fragment == "proof":
        from proof_draft import prepare

        info, review, checked = prepare(a, work, chars)
    else:
        info = work.generate(a.ids, [method])
    forms = {}
    author = notices(a.root, a.out)
    credits([work.source_file], a.out)
    notice = "完成字の構成式と用例の輪郭からの試作。Noto CJK。SIL OFL 1.1。" + author
    values = []
    layers = [[], []]
    donors = [[], []]
    for c, row in zip(chars, info, strict=True):
        q = row["formula"]
        paths, records = row["versions"][method]
        forms[ord(c)] = sum(paths, [])
        file = a.out / f"u{ord(c):x}.svg"
        file.write_text(svg_document([svg(v) for v in paths], q, notice))
        evidence = []
        for i, item in enumerate(records):
            layers[i].append(imprint(paths[i]))
            donors[i].append(work.pieces.get(work.k, item["letter"])[..., 0])
            evidence.append(
                dict(
                    witness=item["letter"],
                    role=keys(q)[1 + i],
                    source=dict(id=item["formula"], examples=row["count"][i]),
                    **item,
                )
            )
        overlap = int(np.sum((layers[0][-1] > 127) & (layers[1][-1] > 127)))
        values.append(
            dict(
                char=c,
                cp=ord(c),
                ids=q,
                occurrences=row["count"],
                evidence=evidence,
                loops=len(forms[ord(c)]),
                points=sum(len(v) for op, v in forms[ord(c)]),
                placement_scale=row["deviation"],
                overlap=overlap,
            )
        )
    file = a.out / "InkLabParts.otf"
    file.write_bytes(build_otf(forms, "Ink Lab Parts", author))
    face = Face(file)
    printed = np.stack([face.draw(c) for c in chars])
    if review:
        np.testing.assert_array_equal(printed, checked)
        notice += "　校正用の丸は点検位置の推定で、フォントの字形には入りません。"
    proof(a.out, file, forms)
    sheet(a.out, "field", printed)
    sheet(a.out, "proposal", [r["field"] for r in info])
    for j in (0, 1):
        sheet(a.out, "donor" + str(j + 1), donors[j])
        sheet(a.out, "role-part" + str(j + 1), layers[j])
    folder = a.root / "role-sections"
    with np.load(folder / "table.npz") as cfg:
        effects = cfg["effects"].astype("float32")
    actual = bands(torch.from_numpy(printed).float() / 255.0).sum(-1).numpy()
    predicted = []
    for rec, r, x in zip(values, info, actual, strict=True):
        ids = list(work.model.bank.ids(rec["ids"]))
        u = effects[ids, work.k].sum((0, -1))
        predicted.append(u)
        k = int(rec["ids"][0] == "⿱")
        rec.update(
            section_goal=float(u[k, 14:18].mean()),
            section_printed=float(x[k, 14:18].mean()),
            section_mae=float(abs(u - x).mean()),
        )
    np.savez_compressed(a.out / "edit.npz", observed=actual, expected=np.stack(predicted))
    (a.out / "SOURCE.txt").write_text(notice + "\n")
    return dict(
        kind="roles",
        review=review,
        font=file.name,
        style=a.style,
        ids=a.ids,
        engine=a.fragment,
        fragment=a.fragment,
        separator=source,
        sections=json.loads((folder / "config.json").read_text())["version"],
        witness=True,
        occurrences=[x["count"] for x in info],
        values=values,
        notice=notice,
        model=work.model.fingerprint,
        placement=work.arrange.version,
        lexicon=work.bank.version,
        source=hash_of(work.source_file),
        dictionary="strict",
    )
