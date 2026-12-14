"""Typeset a line with generated kanji, kana and their dependent forms.

Missing glyphs must be visibly reported. The only types allowed through
unchanged are the listed punctuation and the prolonged sound mark.
"""

import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unicodedata as ud

import numpy as np
import uharfbuzz as hb

from atlas_draft import synthesize
from atlas_notice import copy
from bearings import calibrate, predict
from bearings_data import PROBES, ALPHABET, layout, shapes
from cast_draft import DEFAULT, METHODS, STYLES, prepare, make as cast
from cubic import build_otf, svg
from fontout import credits
from kana_data import OFFER
from kana_atlas import load as atlas
from letter import Letters, Reader, raster
from mask_vector import svg_document
from print_data import Face, REF, distance
from setting import proofs, shape
from small_kana import PAIRS, PILOT, compose, views, read
from sources import HERE, fonts, hash_of

SIGNS = "。、・「」『』ー！？（）…"
FORMATS = ["auto", "cast", "tree"]


def only(text):
    return "".join(dict.fromkeys(text))


def split_line(text):
    from marks_data import SIGNS as DOTS

    text = ud.normalize("NFC", text)
    if not text or any(c.isspace() or not c.isprintable() for c in text):
        raise ValueError("空白を含まない短い文を指定してください")
    if len(text) > 96 or len(set(text)) > 64:
        raise ValueError("1行96字、異なる字は64字までです")
    chars = only(text)
    kana = ""
    kanji = ""
    signs = ""
    small = ""
    marked = ""
    for c in chars:
        seq = ud.normalize("NFD", c)
        if c in SIGNS:
            signs += c
        elif c in ALPHABET:
            kana += c
        elif c in PAIRS:
            small += c
            kana += PAIRS[c]
        elif len(seq) == 2 and seq[0] in ALPHABET and seq[1] in DOTS:
            marked += c
            kana += seq[0]
        elif 0x3400 <= ord(c) <= 0x9FFF or 0x20000 <= ord(c) <= 0x334FF or c == "〇":
            kanji += c
        else:
            raise ValueError("漢字、現代かなと対応する約物を指定してください　" + c)
    if not kanji and not kana:
        raise ValueError("一字は漢字かかなを入れてください")
    return text, kanji, only(kana), small, marked, signs


class Case:
    def __init__(self, a):
        self.a = a
        self.root = a.root
        self.file = a.font or fonts(a.root)[a.style]
        self.name = self.file.name if a.font else a.style
        self.index = a.index
        self.shapes = {}
        self.alternate = {}
        self.combined = {}
        self.details = {}
        self.inputs = {}
        self.notes = []
        self.models = {}
        self.text, self.ideographs, self.bases, self.small, self.voiced, self.marks = split_line(
            a.text
        )
        if not 12 <= a.size <= 192:
            raise ValueError("試し刷りの大きさは12〜192pxです")
        if not -1.5 <= a.weight <= 1.5 or not -1.5 <= a.scale <= 1.5:
            raise ValueError("かなの黒みと字面は −1.5〜1.5 にしてください")
        if not 0.0 <= a.margin <= 80.0:
            raise ValueError("側面の最小余白は0〜80です")
        if a.index and not a.font:
            raise ValueError("コレクション番号には --font を指定してください")
        if a.font and a.companion and a.font.resolve() == a.companion.resolve():
            raise ValueError("調整例は別ファイルを指定してください")

    def register(self, c, contours, method, *, other=None, **details):
        if ord(c) in self.shapes:
            raise ValueError("割当の重複　" + c)
        if not contours or not all(np.isfinite(p).all() for _, p in contours):
            raise ValueError("輪郭を作れません　" + c)
        self.shapes[ord(c)] = contours
        if other is not None:
            index = 0x110000 + len(self.alternate)
            self.shapes[index] = other
            self.alternate[ord(c)] = index
        self.details[c] = dict(
            char=c,
            method=method,
            assignment=ord(c),
            vertical=other is not None,
            curves=len(contours),
            points=sum(len(p) for _, p in contours),
            **details,
        )

    def kanji(self):
        from cast_data import PROBES as IDEO
        from pieces_data import read_ids

        if not self.ideographs:
            return
        a = self.a
        rest = self.ideographs
        if a.ideograms != "tree" and not set(IDEO) & set(rest):
            plan, _ = prepare(a.root)
            dic = read_ids(a.root / "sources/IDS.TXT")
            regular = "".join(
                c for c in rest if c in dic and min(plan.response.bank.support(dic[c][0])) > 0
            )
            for i in range(0, len(regular), 32):
                target = regular[i : i + 32]
                with tempfile.TemporaryDirectory() as tmp:
                    folder = Path(tmp)
                    spec = SimpleNamespace(
                        root=a.root,
                        device=a.device,
                        font=a.font,
                        index=a.index,
                        style=a.style,
                        ids=[],
                        text=target,
                        exclude=self.ideographs,
                        engine=a.engine,
                        order="",
                        move="",
                        sheet=None,
                        out=folder,
                    )
                    try:
                        res = cast(spec)
                    except ValueError as e:
                        if a.ideograms == "cast":
                            raise
                        self.notes.append(
                            "二部品の手本を使えなかったため展開を試みました　" + str(e)
                        )
                        continue
                    self.models["cast"] = res["model"]
                    self.inputs["cast"] = only(self.inputs.get("cast", "") + res["order"])
                    with Letters(folder / res["font"]) as book:
                        for info in res["values"]:
                            c = info["char"]
                            self.register(
                                c,
                                book.read(c),
                                "cast",
                                formula=info["ids"],
                                witness=info["parts"],
                                train=info["train"],
                            )
                    rest = "".join(c for c in rest if c not in target)
        if rest:
            if a.ideograms == "cast":
                raise ValueError("二部品と手本で補えない字があります　" + rest)
            self.tree(rest)

    def tree(self, chars):
        import tree_draft
        from ids_tree import write
        from fragment_print import elevate
        from print_draft import PressProof, chart

        a = self.a
        folder = getattr(a, "tree_model", None) or self.root / "tree"
        model = folder / "model.safetensors"
        if not model.is_file():
            raise ValueError("構成を展開するモデルが必要な字があります　" + chars)
        unit = tree_draft.get_pen(self.root, a.device, model.stat().st_mtime_ns, folder)
        words = unit.source.book.rules
        ids = [write(words.one(c)) for c in chars]
        recipes = [unit.assembler.task(q, "backoff", c) for q, c in zip(ids, chars, strict=True)]
        art, _, _ = unit.execute(recipes)
        self.models["tree"] = hash_of(model)
        if set(self.ideographs) & set(REF) or a.ink == "plain":
            style = int(self.cut() == "mincho")
            contours = [elevate(v[style]) for v in art]
            how = "tree"
            self.notes.append("構成を展開した字は基準の二書体から選択　" + chars)
        else:
            # A supplied, generated pair is mandatory in this route.
            pair = [[dict(alpha=v[j], paths=[elevate(v[j])]) for v in art] for j in (0, 1)]
            support = chart(a.root, a.style, False, a.font, a.index)
            self.inputs["transfer"] = REF
            with PressProof(a.root, support, steps=24, device=a.device) as pen:
                field, contours, _ = pen.render(chars, pair, engine="field")
            contours = [elevate(a) for a in field]
            self.models["transfer"] = hash_of(self.root / "press/model.safetensors")
            how = "tree-style"
        for c, q, p, paths in zip(chars, ids, recipes, contours, strict=True):
            self.register(c, paths, how, formula=q, plan=p.dump(), train=c in unit.source.reg.whole)

    def cut(self):
        if self.a.cut != "auto":
            return self.a.cut
        return (
            "mincho"
            if any(key in self.name.lower() for key in ["mincho", "serif", "kaisei", "tegomin"])
            else "gothic"
        )

    def kana(self):
        if not self.bases:
            return
        a = self.a
        requested = set(self.text + self.bases)
        probes = (
            a.refs
            or "".join(c for c in only(PROBES + OFFER) if c not in requested and c in ALPHABET)[:4]
        )
        if (
            len(set(probes)) != len(probes)
            or set(probes) - set(ALPHABET)
            or set(probes) & requested
        ):
            raise ValueError("手本は作字対象やその清音と重ならないかなにしてください")
        if len(probes) > 16:
            raise ValueError("かなの手本は16字までです")
        observed = None
        if probes:
            face = Face(self.file, index=a.index)
            raw = [face.draw(c) for c in probes]
            if any(v is None for v in raw):
                raise ValueError("一部のかなの手本を読み込めません")
            observed = np.stack(raw)
        self.inputs["kana"] = probes
        artist = atlas(a.root)
        params = dict(weight=a.weight, size=a.scale)
        curves, records, _, _, _ = synthesize(
            artist, self.bases, probes, observed, params, forms=a.forms, move=a.move
        )
        self.models["atlas"] = artist.version
        for row in records:
            c = row["char"]
            self.register(c, curves[ord(c)], "atlas", form=row["mode"], valid=row["valid"])
            if not row["valid"]:
                self.notes.append("輪郭の接触を確認してください　" + c)
        if self.small:
            refs = "".join(
                c
                for c in only(PILOT + "".join(PAIRS))
                if c not in requested and PAIRS[c] not in requested
            )[:4]
            observations = views(read(a.root), self.file, a.index, refs)
            if observations:
                self.inputs["small"] = refs + "".join(PAIRS[c] for c in refs)
            shapes2, targets = compose(
                a.root, self.small, [curves[ord(PAIRS[c])] for c in self.small], observations
            )
            for c, (horizontal, vertical), t in zip(self.small, shapes2, targets, strict=True):
                self.register(
                    c, horizontal, "small", other=vertical, base=PAIRS[c], transform=t.tolist()
                )
            self.models["small"] = hash_of(a.root / "small-kana/model.npz")
        if self.voiced:
            self.add_marks(curves)

    def add_marks(self, base):
        from marks import Voicer, features
        from marks_data import reference, SUPPORT
        from marks_output import move, repair

        a = self.a
        existing = SUPPORT + "".join(ud.normalize("NFD", c)[0] for c in SUPPORT)
        self.inputs["dots"] = existing
        if set(self.text) & set(existing):
            self.notes.append(
                "濁点・半濁点の基準として本文と重なる見本を使用　"
                + only("".join(c for c in existing if c in self.text))
            )
        with Voicer(a.root, a.style, a.font, a.index) as voice:
            cases = []
            for c in self.voiced:
                letter, sign = ud.normalize("NFD", c)
                example = reference(letter, sign)
                j = SUPPORT.index(example)
                body = base[ord(letter)]
                planes = distance(raster([body])[0]), voice.images[j]
                info = dict(
                    seq=letter + sign,
                    base=body,
                    mark=voice.points[j],
                    rect=voice.boxes[j],
                    source=voice.origin[example],
                    planes=planes,
                )
                x = features(*planes, j, voice.boxes, voice.response)
                params = voice.adapted(x[None])[0]
                cases.append(voice.realize(info, params, 2.75))
                self.shapes.setdefault(ord(sign), move(voice.points[j], 0.0, delta=(-128.0, 0.0)))
                self.combined[letter + sign] = ord(c)
            for c, item in zip(self.voiced, repair(cases, 1.4), strict=True):
                self.register(
                    c,
                    sum(item["paths"], []),
                    "voiced",
                    base=item["seq"][0],
                    witness=item["source"],
                    proof=item.get("proof"),
                )

    def punctuation(self):
        if not self.marks:
            return
        # Punctuation belongs to the text surrounding the experimental
        # letters. Re-use it, record it and count it outside generation.
        with Letters(self.file, self.index) as src:
            font = shapes(self.file, self.index)
            names = src.font.getGlyphOrder()
            vertical, _ = layout(font, self.marks, True)
            horizontal, _ = layout(font, self.marks, False)
            for c, u, v in zip(self.marks, horizontal, vertical, strict=True):
                if not u or not v:
                    raise ValueError("書体に約物が見当たりません　" + c)

                def path(k):
                    pen = Reader(src.glyphs, src.scale, src.asc)
                    src.glyphs[names[k]].draw(pen)
                    return pen.paths

                self.register(c, path(u), "context", other=path(v) if u != v else None)
        self.inputs["punctuation"] = self.marks
        self.notes.append("約物・長音符は指定書体の既存字を使用　" + self.marks)

    def position(self):
        letters = only(self.bases + self.voiced + self.small)
        if not letters or self.a.spacing == "fixed":
            return {}
        a = self.a
        source = self.inputs.get("kana", "")
        guide = None
        if source and a.spacing != "generic":
            sibling = a.companion
            if not a.font and a.style.startswith("BIZUD"):
                key = a.style.replace("BIZUD", "BIZUDP")
                folder = a.root / "sources/proportional"
                path = folder / key.split("-")[0].lower() / (key + ".ttf")
                if path.is_file():
                    digests = json.loads((HERE / "proportional.json").read_text())
                    if digests[path.relative_to(folder).as_posix()] != hash_of(path):
                        raise ValueError("見本の版が異なります")
                    sibling = path
            guide = calibrate(self.file, source, a.index, sibling)
            if any(r is not None for r in guide):
                self.inputs["metrics"] = source
                if sibling:
                    self.models["companion"] = hash_of(sibling)
            else:
                self.notes.append("使用できる送りの手本がないため一般推定を使用しました")
        positions = {}
        code = [ord(c) for c in letters]
        axes = np.stack(
            [
                predict(
                    a.root, letters, raster([self.shapes[g] for g in ids]), guide, margin=a.margin
                )[:, j]
                for j, ids in enumerate((code, [self.alternate.get(k, k) for k in code]))
            ],
            1,
        )
        self.models["spacing"] = hash_of(a.root / "bearings/weights.npz")
        for c, value in zip(letters, axes, strict=True):
            key = ord(c)
            positions[key] = value
            if key in self.alternate:
                positions[self.alternate[key]] = value
            self.details[c]["spacing"] = value.tolist()
        return positions

    def make(self):
        from draft import sheet
        from marks_data import SIGNS as DOTS
        from marks_output import shape_test

        self.kanji()
        self.kana()
        self.punctuation()
        a = self.a
        metrics = self.position()
        provenance = copy(self.root, a.out)
        if a.font:
            author = None
        else:
            author = provenance + "\n" + credits([self.file], a.out)
        note = "漢字・かなの混植試作。字ごとの生成経路は recipe.json に記載。構成資料は BabelStone IDS。"
        if a.font:
            note += "持ち込みの書体の加工・頒布条件を確認してください。"
        else:
            note += "SIL OFL 1.1。収録書体の出典は同梱のテキストを参照。"
        font = a.out / "InkLabSetting.otf"
        blob = build_otf(
            self.shapes,
            "Ink Lab Setting",
            author,
            sequences=self.combined,
            zero_width=set(map(ord, DOTS)),
            positions=metrics,
            vertical=self.alternate,
        )
        font.write_bytes(blob)
        if self.combined:
            shape_test(blob, self.combined)
        check = hb.Font(hb.Face(blob))
        for v in (True, False):
            for prop in (True, False):
                initial, _ = shape(check, self.text, v, prop)
                decomp, _ = shape(check, ud.normalize("NFD", self.text), v, prop)
                assert [r["gid"] for r in initial] == [r["gid"] for r in decomp]
                assert len(initial) == len(self.text)
                for c, r in zip(self.text, initial, strict=True):
                    u = ord(c)
                    if u in self.alternate:
                        assert (
                            check.get_glyph_name(r["gid"])
                            == "component" + str(self.alternate[u] - 0x110000)
                        ) == v
                    expected = 1.0 + (
                        round(sum(metrics[u][int(v)])) * 0.001 if prop and u in metrics else 0.0
                    )
                    assert abs(r["advance"][int(v)] - expected) < 0.00001
        images = proofs(a.out, font, self.text, a.size)
        if any(r["clipped"] or r["overlaps"] for r in images.values()):
            self.notes.append("試し刷りの端や字間に接触がないか確認してください")
        seen = only(self.text + "".join(self.details))
        face = Face(font)
        sheet(a.out, "field", [face.draw(c) for c in seen])
        for c, t in self.details.items():
            for key, variant in [
                (ord(c), ""),
                *([(self.alternate[ord(c)], "-v")] if ord(c) in self.alternate else []),
            ]:
                (a.out / f"u{ord(c):x}{variant}.svg").write_text(
                    svg_document([svg(self.shapes[key])], c, note)
                )
        (a.out / "SOURCE.txt").write_text(note + "\n" + "\n".join(self.notes) + "\n")
        return dict(
            kind="mixed",
            text=self.text,
            method=a.ideograms,
            style=self.name,
            engine=a.engine,
            font=font.name,
            input_hash=hash_of(self.file),
            font_hash=hash_of(font),
            models=self.models,
            scale=a.scale,
            weight=a.weight,
            spacing=a.spacing,
            margin=a.margin,
            size=a.size,
            forms=a.forms,
            move=a.move,
            inputs=self.inputs,
            notes=self.notes,
            print=images,
            notice=note,
            values=[self.details[c] for c in seen],
        )


def run(a):
    return Case(a).make()


def arguments(command):
    q = command("mixed", run, "漢字とかなを組み、横・縦の字形と送りを一つの活字にする")
    q.add_argument("text")
    q.add_argument("--style", choices=STYLES, default=DEFAULT)
    q.add_argument("--font", type=Path)
    q.add_argument("--index", type=int, default=0)
    q.add_argument(
        "--companion", type=Path, help="同じ書体のプロポーショナル版を字送りの手本にする"
    )
    q.add_argument("--ideograms", choices=FORMATS, default="auto")
    q.add_argument("--engine", choices=METHODS, default="pressure")
    q.add_argument("--ink", choices=["plain", "transfer"], default="transfer")
    q.add_argument("--cut", choices=["mincho", "gothic", "auto"], default="auto")
    q.add_argument("--refs", default="")
    q.add_argument("--forms", default="")
    q.add_argument("--move", default="")
    q.add_argument("--weight", type=float, default=0.0)
    q.add_argument("--scale", type=float, default=0.0)
    q.add_argument("--spacing", choices=["fixed", "generic", "auto"], default="auto")
    q.add_argument("--margin", type=float, default=16.0)
    q.add_argument("--size", type=int, default=88)
    q.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
