"""Add a held-reference calibration dialog to the tested offline editor."""

from argparse import ArgumentParser
import json
from pathlib import Path

from panel_context import read_json
from ribbon_page import WEB
from ribbon_pack import OUT
from ribbon_transfer import DESIGNS
from sources import ROOT, hash_of


def assemble(root, output=None):
    folder = root / OUT
    original = folder / "mixture.html"
    expected = read_json(folder / "session.json")["page"]
    if hash_of(original) != expected:
        raise ValueError("Recheck editor first")
    html = original.read_text()

    def insert(token, after):
        nonlocal html
        if html.count(token) != 1:
            raise ValueError(f"Expected one anchor {token!r}")
        html = html.replace(token, after)

    insert(
        "</head>",
        "<style>" + (WEB / "ribbon_check.css").read_text().rstrip() + "\n</style>\n</head>",
    )
    insert(
        '<dialog id="handModal">',
        (WEB / "ribbon_check.html").read_text().rstrip() + '\n<dialog id="handModal">',
    )
    insert(
        "自分の手本</option></select>",
        '自分の手本</option></select>\n <button id="tryHand">手本を隠して試す</button>',
    )
    insert(
        "let row=studio.make(plan,c,k,options);",
        "let row=rSafeDraft(plan,c,k,options,k===choice(c));",
    )
    insert(
        'const flag=bad?"128角で接触・途切れを確認":',
        'const flag=bad?"128角で接触・途切れを確認":row.recovered!=null?rRecovery(row):',
    )
    insert("mark+signature].join", '(row.recovered!=null?"RETRY ":"")+mark+signature].join')
    insert(
        '    "未選択の別形が不安定',
        """    "RETRY は交差を避けるため初稿を再計算した字。再計算した字と推定値の適用率　"+
      (rows.filter(v=>v.recovered!=null).map(v=>v.c+" "+rPercent(v.recovered)).join(" / ")||"なし"),
    "未選択の別形が不安定""",
    )
    insert(
        " <h3>画を選んで直す</h3>",
        """ <h3>手本の一部を隠して確かめる</h3>
 <p>手本にかなが2字以上あれば「手本を隠して試す」で、共通設定の候補を比較できます。個別の手直しをする前の作字で、隠したかなを再現できるか試します。提案は自動では反映しません。採点が安定しない場合や、漢字の手本だけの場合は標準から始めてください。初稿が交差して出力できない字は、同じ別形のまま、線を保護して推定値を平均に近づけます。再計算したときは検字表の RETRY を確認してください。</p>
 <h3>画を選んで直す</h3>""",
    )
    code = "\nconst rFitModes=" + json.dumps(DESIGNS, separators=(",", ":")) + ";\n"
    code += "\n".join(
        (WEB / f).read_text().rstrip() for f in ["ribbon_calibrate.js", "ribbon_check.js"]
    )
    assert "</script" not in code.lower()
    insert("</script>", code + "\n</script>")
    file = output or folder / "coach.html"
    file.write_text(html)
    print(file, file.stat().st_size, hash_of(file), flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--output", type=Path)
    assemble(**vars(p.parse_args()))
