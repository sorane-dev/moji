"""Package the example rules and calibrate replacements on local samples."""

from argparse import ArgumentParser
import json
from pathlib import Path
from shutil import copyfile
import numpy as np

from cubic import build_otf
from cut_design import family
from cut_port import KIT, Rule, Stylist
from cut_style import REFERENCES
from elastic_curves import Contours
from fontout import credits
from print_data import Face
from sources import fonts, hash_of, ROOT

SCRIPTS = ("kanji", "kana")
NAMES = {
    "mincho": ("NotoSerifCJK", 1, "明朝"),
    "gothic": ("NotoSansCJK", 1, "ゴシック"),
    "fine-mincho": ("NotoSerifCJK", 2, "明朝・細め"),
    "fine-gothic": ("NotoSansCJK", 2, "ゴシック・細め"),
    "ud-mincho": ("BIZUDMincho", 1, "UD 明朝"),
    "ud-gothic": ("BIZUDGothic", 1, "UD ゴシック"),
    "klee": ("KleeOne", 1, "楷書風"),
}
SAMPLE = (
    "杜松桜樺飴蓋図縄月明文字書海東風雪花林森木村温度朝活版印刷春夏秋冬雨雲晴"
    "調整線余白漢音語言永山水川千鳥飛行道歩東京京都高峠響鬱黒園田日曜園組紙読"
    "小径時雨窓辺光透重軽細太動加消部内外同間隙橋塚繁器時設計見本仮名混合新"
    "あいうえおかきくけこさしすせそたちつてとなにぬねのはひふへほまみむめも"
    "やゆよらりるれろわをんアイウエオカキクケコサシスセソタチツテトナニヌネノ"
    "ハヒフヘホマミムメモヤユヨラリルレロワヲンびビ、。々" + REFERENCES["kanji"]
)
DEMO = "".join(dict.fromkeys(SAMPLE))
DEFAULT_TEXT = "杜図縄雪響書きかたほねれわをアネヨ"


def load_rules(doc):
    return {script: Rule(**row) for script, row in doc["rules"].items()}


def make_rules(model, src, dst, refs=None, first=0, second=0, *, collect=None):
    # Avoid loading any target besides the actual support at inference.
    a = Face(src, index=first)
    b = Face(dst, index=second) if not dst.is_dir() else None
    source = Contours(src, index=first)
    rules = {}
    files = {}
    try:
        for script in SCRIPTS:
            text = refs[script] if refs is not None else REFERENCES[script]
            if not text:
                continue
            if len(text) > 64:
                raise ValueError("too many references")
            paths = []
            regular = []
            target = []
            for c in text:
                if ord(c) not in source.map:
                    raise ValueError(f"手本の標準側に「{c}」がありません")
                paths.append(source.get(c))
                x = a.draw(c)
                if b is None:
                    from PIL import Image

                    name = f"U+{ord(c):04X}.png"
                    file = dst / name
                    files[name] = hash_of(file)
                    with Image.open(file) as im:
                        if im.width != im.height or not 32 <= im.width <= 4096:
                            raise ValueError(f"{name} は32〜4096画素の正方形にしてください")
                        base = Image.new("RGBA", im.size, "white")
                        base.alpha_composite(im.convert("RGBA"))
                        y = 255 - np.asarray(
                            base.convert("L").resize((128, 128), Image.Resampling.LANCZOS)
                        )
                else:
                    y = b.draw(c)
                if y is None or x is None:
                    raise ValueError(f"手本の印字に「{c}」がありません")
                regular.append(x)
                target.append(y)
            rule = model.learn(text, paths, regular, target, script == "kana")
            rules[script] = rule.serialize()
            if collect is not None and script == "kanji":
                collect(rule, paths, regular, target, src, dst, first, second)
    finally:
        source.close()
    return dict(
        rules=rules, source=hash_of(src), target=files or hash_of(dst), indices=[first, second]
    )


def load_kit(base=KIT):
    path = base / "catalog.json"
    doc = json.loads(path.read_text(encoding="utf8"))
    if doc["format"] != 1:
        raise ValueError("unsupported kit format")
    for name, stamp in doc["files"].items():
        p = base / name
        if not p.resolve().is_relative_to(base.resolve()) or hash_of(p) != stamp:
            raise ValueError(f"changed or missing kit file {name}")
    return Stylist(base), doc


def build(root, out):
    out.mkdir(parents=True, exist_ok=True)
    for k, name in (("cut-model", "pressure"), ("gap-model", "opening")):
        copyfile(root / k / "model.safetensors", out / (name + ".safetensors"))
    kit = Stylist(out)
    catalogue = {}
    available = fonts(root)
    for key, (group, i, title) in NAMES.items():
        names = family(group)
        src, dst = available[names[0]], available[names[i]]
        entry = make_rules(kit, src, dst)
        credit = credits([src, dst], out / "Sources")
        info = [
            str(p.relative_to(out))
            for p in [out / "Sources" / (v.stem + "-OFL.txt") for v in [src, dst]]
        ]
        for name in info:
            raw = (out / name).read_text(encoding="utf8")
            (out / name).write_text(
                "\n".join(line.rstrip() for line in raw.splitlines()).rstrip() + "\n",
                encoding="utf8",
            )
        entry.update(title=title, fonts=[names[0], names[i]], credits=credit, notices=info)
        if i == 1:
            # In particular, the sample OTF contains no target-weight glyphs.
            face = Contours(src)
            chars = {ord(c): face.get(c) for c in DEMO if ord(c) in face.map}
            face.close()
            filename = key + ".otf"
            demo = out / filename
            title = "Ink Lab Start " + key.replace("-", " ").title()
            demo.write_bytes(build_otf(chars, title, credit, preserve=True))
            print(key, len(chars), hash_of(demo), flush=True)
            entry["example"] = filename
            entry["letters"] = "".join(map(chr, chars))
        else:
            other = catalogue[key.removeprefix("fine-")]
            entry.update(example=other["example"], letters=other["letters"])
        catalogue[key] = entry
    included = ["pressure.safetensors", "opening.safetensors"]
    for record in catalogue.values():
        included.extend([record["example"], *record["notices"]])
    doc = dict(
        format=1, profiles=catalogue, files={k: hash_of(out / k) for k in sorted(set(included))}
    )
    (out / "catalog.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf8"
    )
    load_kit(out)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path, default=KIT)
    build(**vars(p.parse_args()))
