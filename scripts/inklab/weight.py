"""Infer an editable weight axis on local Japanese outlines with no PyTorch.

Examples
--------
python scripts/inklab/weight.py --profile ud-mincho --text 杜図縄雪書きかた --out work/ud
python scripts/inklab/weight.py --source new.otf --profile gothic --text 杜桜 --out work/new
python scripts/inklab/weight.py --source own.otf --goal samples --text 道風 --out work/my
"""

from argparse import ArgumentParser
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
import json

from fontTools.ttLib import TTFont
from cut_export import BASE, OPEN, CLOSED, kana, Design, write_bundle
from cut_port import KIT, METHODS
from cut_profiles import NAMES, DEFAULT_TEXT, load_kit, load_rules, make_rules, REFERENCES
from elastic_curves import Contours
from sources import hash_of


def settings(a, kit, profile, src, collect=None):
    if a.goal:
        if not a.source:
            raise ValueError("--goal と一緒に --source を指定してください")
        guides = a.guide or src
        number = a.guide_index if a.guide else a.index
        return make_rules(
            kit,
            guides,
            a.goal,
            dict(kanji=a.kanji, kana=a.kana),
            number,
            a.goal_index,
            collect=collect,
        )
    if (
        a.guide
        or a.guide_index
        or a.goal_index
        or a.kanji != REFERENCES["kanji"]
        or a.kana != REFERENCES["kana"]
    ):
        raise ValueError("手本を変更する場合は --goal を指定してください")
    return profile


def take_source(path, index):
    with TTFont(path, fontNumber=index, lazy=True) as f:
        return dict(
            sha256=hash_of(path),
            index=index,
            metadata={str(i): f["name"].getDebugName(i) for i in (0, 1, 2, 8, 13, 14)},
        )


def notices(a, folder, spec, src):
    out = folder / "Sources"
    out.mkdir()
    sources = [take_source(src, a.index)]
    if a.goal:
        if a.guide:
            sources.append(take_source(a.guide, a.guide_index))
        if not a.goal.is_dir():
            sources.append(take_source(a.goal, a.goal_index))
    else:
        for name in spec["notices"]:
            copyfile(a.kit / name, out / Path(name).name)
    (out / "inputs.json").write_text(
        json.dumps(sources, ensure_ascii=False, indent=1) + "\n", encoding="utf8"
    )
    for i, name in enumerate(a.notice):
        (out / f"input-{i + 1}.txt").write_text(name.read_text(encoding="utf8"), encoding="utf8")
    if not a.source and not a.goal:
        return spec["credits"], {}
    # Do not assign OFL to an arbitrary input. Keep the supplied
    # copyright and licence metadata even for a local proof.
    names = {i: sources[0]["metadata"][str(i)] for i in (0, 13, 14)}
    return None, names


def unique(text):
    return "".join(dict.fromkeys(c for c in text if not c.isspace()))


def make(a, folder, model=None, doc=None):
    if model is None:
        model, doc = load_kit(a.kit)
    spec = doc["profiles"][a.profile]
    src = a.source or a.kit / spec["example"]
    bridge = None
    if a.method == "bridge":
        from section_apply import Bridge

        if a.editor and a.static_only:
            raise ValueError("断面の画面には可変フォントの出力が必要です")
        bridge = Bridge(a)
    elif a.edits or a.editor or a.ids:
        raise ValueError("--editor、--ids、--edits は --method bridge と一緒に指定してください")
    config = settings(a, model, spec, src, bridge.calibrate if bridge else None)
    rules = load_rules(config)
    weight = (
        a.weight
        if a.weight is not None
        else (
            700
            if a.goal
            else 300
            if a.profile.startswith("fine-")
            else 600
            if a.profile == "klee"
            else 700
        )
    )
    if not (1 <= weight <= 1000 and weight != BASE):
        raise ValueError("--weight は400以外の1〜1000")
    if not a.source and a.index:
        raise ValueError("--index は持ち込みの書体用です")
    mode = a.method
    methods = METHODS if a.full else ((CLOSED, OPEN) if mode in (CLOSED, OPEN) else (mode,))
    if bridge and not a.full:
        methods = ()
    glyphs = {}
    with closing(Contours(src, index=a.index)) as face:
        text = unique(a.text or "")
        if a.all:
            text = unique("".join(chr(j) for j in sorted(face.map) if j >= 0x3000))
        if not text:
            raise ValueError("一文字以上を指定してください")
        missing = "".join(c for c in text if ord(c) not in face.map)
        if missing:
            raise ValueError("入力の書体にない文字　" + missing[:30])
        for c in text:
            key = "kana" if kana(c) else "kanji"
            if key not in rules:
                raise ValueError("手本がありません　" + key)
            try:
                if bridge:
                    glyphs[c] = bridge.draw(model, c, face.get(c), rules[key], methods)
                else:
                    glyphs[c] = Design.infer(model, face.get(c), rules[key], methods)
            except (ValueError, IndexError, KeyError) as e:
                raise ValueError(f"「{c}」を処理できません　{e}") from e
    note, names = notices(a, folder, spec, src)
    tag = hash_of(src)[:8] + hash_of(a.kit / "catalog.json")[:4]
    record = dict(
        version=1,
        profile=a.profile if not a.goal else "custom",
        calibration=config,
        source=hash_of(src),
        index=a.index,
        networks={k: v for k, v in doc["files"].items() if k.endswith(".safetensors")},
        seen="".join(c for c in glyphs if c in "".join(q.letters for q in rules.values())),
    )
    if bridge:
        record["bridge"] = bridge.report()
        tag += bridge.archive + (bridge.hash or "") + json.dumps(bridge.requests, sort_keys=True)
    token = sha256(
        json.dumps([tag, weight, mode, text, config], sort_keys=True).encode()
    ).hexdigest()[:12]
    write_bundle(
        folder,
        glyphs,
        token,
        mode,
        weight,
        note,
        names,
        record,
        static_only=a.static_only,
        debug=a.full,
    )
    if bridge and a.editor:
        from section_page import emit

        emit(folder, glyphs, record, bridge.packed, spec["title"] if not a.goal else "持ち込み")
    info = (
        "作字実験室　太さを作る\n\n"
        "base.otf は入力の選んだ文字を全角の試し刷り用に変換した標準、result.otf は推定結果です。"
        "原書体の組版機能や和文以外の送り幅は引き継ぎません。\n"
    )
    if not a.static_only:
        info += f"variable.otf の wght は400が標準、{weight}が指定した端です。\n"
        if mode in (CLOSED, OPEN):
            info += "CNTR は100で残りそうな隙間を保護し、0で閉じそうな一部の隙間をさらに詰めます。標準では変化しません。\n"
    info += (
        "SVG の全角は1,000単位。report.json に予測の条件と検査値、Sources に出所を記録しました。"
        "試し刷り用です。曲線の折れ、重なり、組み合わせた線の欠落を確認してください。\n"
    )
    if bridge:
        info += (
            "漢字には断面の推定と黒い部分の接触予測を使いました。かな・約物は airref のままです。\n"
        )
        if a.editor:
            info += "editor.html で線幅や接触を調整できます。\n"
    if a.source:
        info += "配布する際は入力の書体と手本の利用条件、名称、必要な表示を確認してください。\n"
    (folder / "README.txt").write_text(info, encoding="utf8")
    return record


def generate(a, model=None, doc=None):
    dest = a.out
    if dest.exists():
        raise ValueError(f"出力先は新しいディレクトリを指定してください　{dest}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dest.parent) as tmp:
        folder = Path(tmp) / "proof"
        folder.mkdir()
        record = make(a, folder, model, doc)
        folder.rename(dest)
    return record


def parser():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--kit", type=Path, default=KIT)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--source", type=Path, help="input font containing the desired regular outlines")
    p.add_argument("--index", type=int, default=0, help="TTC face index in source")
    setting = p.add_mutually_exclusive_group()
    setting.add_argument("--text", default=DEFAULT_TEXT)
    setting.add_argument(
        "--all", action="store_true", help="use all mapped codepoints from U+3000 up"
    )
    donor = p.add_mutually_exclusive_group()
    donor.add_argument("--profile", choices=NAMES, default="mincho")
    donor.add_argument("--goal", type=Path, help="reference font or directory of U+XXXX.png prints")
    p.add_argument("--goal-index", type=int, default=0)
    p.add_argument("--guide", type=Path, help="regular reference font if different from source")
    p.add_argument("--guide-index", type=int, default=0)
    p.add_argument("--kanji", default=REFERENCES["kanji"])
    p.add_argument("--kana", default=REFERENCES["kana"])
    p.add_argument("--weight", type=int, help="coordinate label for the predicted end of wght")
    p.add_argument("--method", choices=(*METHODS, "bridge"), default=OPEN)
    p.add_argument(
        "--ids", type=Path, help="optional BabelStone IDS.TXT to flag vertical or horizontal seams"
    )
    p.add_argument(
        "--editor",
        action="store_true",
        help="include offline editor for bridge widths and contacts",
    )
    p.add_argument("--edits", type=Path, help="replay a bridge edits JSON on the same glyphs")
    p.add_argument(
        "--full", action="store_true", help="also record all control vertices and baselines"
    )
    p.add_argument(
        "--notice",
        type=Path,
        action="append",
        default=[],
        help="include input licence or attribution text",
    )
    p.add_argument("--static-only", action="store_true")
    return p


def main():
    cli = parser()
    a = cli.parse_args()
    try:
        doc = generate(a)
    except (ValueError, FileNotFoundError) as exc:
        cli.error(str(exc))
    print(a.out, len(doc["letters"]), doc["profile"], doc["selected"], doc["axes"], doc["weight"])
    if doc["seen"]:
        print("手本にもある文字", doc["seen"])


if __name__ == "__main__":
    main()
