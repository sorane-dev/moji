"""Prepare an outline source and 4x4 print target for the local design CLI."""

from base64 import b64decode
from contextlib import closing
from dataclasses import dataclass
import json
from pathlib import Path

import numpy as np
from PIL import Image
from fontTools.ttLib import TTFont

from cut_geometry import prepare
from design_kit import read_book, program, load, accepted
from elastic_curves import Contours
from family_draw import Painter
from family_edit import Letter, blank, adjust
from family_port import Design, Laws
from family_optics import Style
from print_data import Face, REF
from sources import hash_of

STYLES = ("gothic", "mincho")
DEFAULT = "口杜松桜樺石語申州我長手青"
METHODS = ("edit", "tangent", "guard", "free", "linear")


def unique(text):
    return "".join(dict.fromkeys(c for c in text if not c.isspace()))


def valid(c):
    cp = ord(c)
    return 32 < cp <= 0x10FFFD and cp % 65536 < 65534 and not (0xD800 <= cp <= 0xDFFF)


def metadata(path, index):
    details = dict(sha256=hash_of(path), index=index)
    with TTFont(path, fontNumber=index, lazy=True) as f:
        details["names"] = {str(k): f["name"].getDebugName(k) for k in (0, 1, 2, 8, 13, 14)}
    return details


def sheet(path):
    with Image.open(path) as src:
        w, h = src.size
        if src.format != "PNG" or w != h or w % 4 or not 256 <= w <= 4096:
            raise ValueError("正方形で一辺256〜4096の4の倍数の手本 PNG を指定してください")
        img = src.convert("RGBA")
        white = Image.new("RGBA", src.size, "white")
        white.alpha_composite(img)
        mask = 255 - np.asarray(white.convert("L").resize((512, 512), Image.Resampling.LANCZOS))
        return mask.reshape(4, 128, 4, 128).transpose(0, 2, 1, 3).reshape(16, 128, 128)


def preview(images):
    if len(images) != 16:
        raise ValueError("台紙は16字です")
    data = images.reshape(4, 4, 128, 128).transpose(0, 2, 1, 3).reshape(512, 512)
    return Image.fromarray(255 - data)


def curves(entries):
    incoming = {}
    if len(entries) > 256:
        raise ValueError("持ち込みは256字までです")
    for item in entries:
        c = chr(item["cp"])
        if (not valid(c)) or c in incoming:
            raise ValueError("不正または重複した文字番号です")
        matrix = np.asarray(item["points"]).reshape(-1, 3)
        program(matrix)
        incoming[c] = matrix
    return incoming


def goal_images(kit, spec, path, index, profile, style, selection):
    if profile == "own":
        layers = spec["sheet"]
        if len(layers) != 16 or any(len(x) != 21848 for x in layers):
            raise ValueError("手本の記録が壊れています")
        return np.stack(
            [np.frombuffer(b64decode(s, validate=True), np.uint8).reshape(128, 128) for s in layers]
        )
    if path:
        if path.suffix.lower() == ".png":
            if index:
                raise ValueError("PNG は書体番号を指定できません")
            return sheet(path)
        face = Face(path, index=index)
        buf = np.zeros((16, 128, 128), np.uint8)
        for j, c in enumerate(REF):
            if c not in selection:
                continue
            v = face.draw(c)
            if v is not None:
                buf[j] = v
        return buf
    if profile == "none":
        return kit["Noto" + ("Serif" if style == "mincho" else "Sans") + "CJK-Regular"]
    return kit["BIZUD" + style.title() + "-" + profile.title()]


def cff_sources(path, index, text):
    with closing(Contours(path, index)) as font:
        missing = [c for c in text if ord(c) not in font.map]
        if missing:
            raise ValueError("原稿にない字　" + "".join(missing[:32]))
        return {c: font.get(c) for c in text}


def seen(chars, letters):
    return "".join(c for c in chars if c in letters)


@dataclass
class Job:
    model: Laws
    kit: Path
    info: dict
    profile: str
    style: str
    method: str
    reference: str
    text: str
    chart: np.ndarray
    outlines: dict
    guide: dict
    external: dict
    painter: Painter
    constant: Design
    saved: dict
    edits: list
    individual: list
    provenance: dict

    def paths(self, c):
        if c in self.outlines:
            return self.outlines[c]
        if c in self.external:
            return program(self.external[c])
        if c in self.guide:
            pair = self.guide[c]
            # Published character programs were loaded from a CFF onto a
            # float32 grid. Use the same multiplication for this experiment.
            if (
                self.method in ("tangent", "guard", "linear", "free")
                and c in self.provenance["query"]
            ):
                return [
                    (ops, np.rint(x / 0.128).astype(np.float32) * 0.128) for ops, x in program(pair)
                ]
            return program(pair)
        raise ValueError("原稿にない字　" + c)

    def source(self, c):
        if c in self.outlines:
            return "input"
        if c in self.external:
            return "composer"
        if c in self.provenance["chosen"]:
            return "restored"
        if c in self.provenance["traced"]:
            return "traced"
        if c in self.provenance["query"]:
            return "composed"
        return "stock"

    def draw(self, c):
        from cut_export import Design as Draft

        paths = self.paths(c)
        if self.method != "edit":
            return self.painter.draw(paths, [self.method])
        it = prepare(paths)
        law = Letter.create(it, self.model.modes(it))
        base = law.draw(self.constant.coefficients)
        for ch, i, k, num, _ in self.individual:
            if ch == c:
                if (
                    not 0 <= i < len(base)
                    or k not in (0, 1)
                    or not isinstance(num, int)
                    or abs(num) > 200
                ):
                    raise ValueError("個別の補正が範囲外です")
                base[i, k] += num
        if c in self.saved:
            val = np.asarray(self.saved[c])
            if (
                val.dtype.kind not in "iu"
                or val.size != base.size
                or np.abs(val.astype(float)).max() > 8000
            ):
                raise ValueError("記録した座標が不正です")
            base = val.reshape(base.shape)
        return Draft(paths, dict(edit=(base - law.x) * 0.128), it)

    def summary(self):
        return dict(
            style=self.style,
            source=self.provenance,
            method=self.method,
            profile=self.profile,
            text=self.text,
            reference=self.reference,
            in_reference=seen(self.text, self.reference),
            replayed=seen(self.text, self.saved),
            models=self.info["files"],
            hints=self.edits,
            locals=self.individual,
            coefficients=self.constant.coefficients.tolist(),
        )


def configure(a):
    info, book, alphas = load(a.kit)
    if book["ref"] != REF:
        raise ValueError("手本の配列が異なります")
    net = Laws(a.kit)
    spec = {}
    incoming = {}
    record = None
    proof = {}
    src = a.source
    if a.edits:
        if any(
            [
                a.source,
                a.goal,
                a.guide,
                a.refs,
                a.profile,
                a.width,
                a.method,
                a.index,
                a.goal_index,
                a.style,
                a.query,
            ]
        ):
            raise ValueError("編集の再開時に指定できるのは文字列・保存先・出典・キットです")
        record = json.loads(a.edits.read_text())
        if record.get("format") != "ink-lab-family/1" or record.get("stamp") not in accepted(a.kit):
            raise ValueError("同じ版の family.json を指定してください")
        spec = record["config"]
        incoming = curves(spec["imported"])
        proof = dict(record["positions"])
    if src is not None and src.suffix.lower() == ".json":
        d = json.loads(src.read_text())
        if d.get("format") != "ink-lab-curves/1":
            raise ValueError("curves.json が必要です")
        if a.style and d["style"] != a.style:
            raise ValueError("原稿の書体が違います")
        spec = dict(style=d["style"])
        incoming = curves(d["rows"])
        src = None
    style = spec.get("style", a.style or "mincho")
    k = STYLES.index(style)
    guide = read_book(book, style)
    if (a.index and not src) or (a.goal_index and not a.goal) or (a.guide_index and not a.guide):
        raise ValueError("書体番号に対応する入力を指定してください")
    if a.query and (a.text or src or incoming):
        raise ValueError("--query は収録した633字専用です")
    text = unique(
        book["query"]
        if a.query
        else a.text
        if a.text is not None
        else spec.get("line", "".join(incoming) or DEFAULT)
    )
    if not text or not all(map(valid, text)) or len(text) > 16000:
        raise ValueError("1〜16,000字を指定してください")
    profile = spec.get("profile", a.profile or ("none" if a.width else "regular"))
    if a.profile and a.goal:
        raise ValueError("手本とプロフィールはどちらか一方です")
    if a.width and (a.goal or profile != "none" or a.guide):
        raise ValueError("--width は原稿からの移動を指定します")
    refs = unique(a.refs or REF)
    if not all(c in REF for c in refs):
        raise ValueError("指定できる手本　" + REF)
    if not a.goal and profile == "none" and (a.guide or a.refs):
        raise ValueError("手本が無効です")
    target = goal_images(alphas, spec, a.goal, a.goal_index, profile, style, refs)
    if a.goal:
        profile = "user"
    valid_mask = (target.max((1, 2)) >= 128) & (target.min((1, 2)) < 128)
    if record:
        enabled = np.asarray(spec["enabled"])
        if enabled.shape != (16,) or enabled.dtype != bool or (enabled & ~valid_mask).any():
            raise ValueError("手本の指定が不正です")
    else:
        enabled = np.array([c in refs for c in REF]) & valid_mask & (profile != "none")
        if a.refs and profile != "none" and enabled.sum() != len(refs):
            raise ValueError("指定した手本の一部が空です")
        if profile != "none" and not enabled.any():
            raise ValueError("手本に墨がありません")
    used = "".join(c for c, on in zip(REF, enabled, strict=True) if on)
    method = a.method or ("edit" if record or a.width or not used else "tangent")
    if not used and method != "edit":
        raise ValueError("手本のない場合は edit を指定してください")
    if a.width and method != "edit":
        raise ValueError("太さの指示は edit 用です")
    if a.guide and not used:
        raise ValueError("--guide を使う場合は手本を指定してください")
    bookstyle = book["styles"][style]
    origin = dict(
        query=book["query"],
        stock=info["anchors"][k],
        draft=bookstyle["sha"],
        chosen="".join(c for c, f in zip(book["query"], book["chosen"], strict=True) if f),
        traced="".join(book["query"][i] for i in bookstyle["traced"]),
    )
    for tag, path, idx in [
        ("source", a.source, a.index),
        ("goal", a.goal, a.goal_index),
        ("guide", a.guide, a.guide_index),
    ]:
        if path:
            origin[tag] = (
                dict(sha256=hash_of(path))
                if path.suffix.lower() in (".png", ".json")
                else metadata(path, idx)
            )
    if record:
        origin["replay_file"] = hash_of(a.edits)
    changed = {}
    if src:
        changed = cff_sources(src, a.index, text)
    tone = None
    rule = blank(net)
    if used:
        if a.guide:
            ref = cff_sources(a.guide, a.guide_index, used)
            paths = [ref[c] for c in used]
            font = Face(a.guide, index=a.guide_index)
            src_ink = np.stack([font.draw(c) for c in used])
        else:
            paths = [program(guide[c]) for c in used]
            src_ink = alphas[info["anchors"][k]][enabled]
        solve = net.reference(paths, src_ink, simple=method == "linear")
        rule = solve.solve(target[enabled])
        if method in ("tangent", "guard"):
            tone = Style(a.kit / "optics.npz", k, src_ink, target[enabled])
    job = Job(
        net,
        a.kit,
        info,
        profile,
        style,
        method,
        used,
        text,
        target,
        changed,
        guide,
        incoming,
        Painter(net, {method: rule, "free": rule}, tone),
        rule,
        proof,
        [],
        [],
        origin,
    )
    for c in text:
        if not (src or c in guide or c in incoming):
            raise ValueError("収録字の外です。--source に原稿を指定してください　" + c)
    if record:
        if not isinstance(spec["mix"], int) or not 0 <= spec["mix"] <= 140:
            raise ValueError("手本の強さが不正です")
        if not len(record["positions"]) == len(proof) or set(proof) != set(unique(spec["line"])):
            raise ValueError("保存した字種が異なります")
        if len(spec["hints"]) + len(spec["locals"]) > 1024:
            raise ValueError("補正が多すぎます")
        job.edits = spec["hints"]
        job.individual = spec["locals"]
        base = Design(rule.coefficients * (spec["mix"] * 0.01), rule.gram)
        parts = {
            c: Letter.from_paths(net, job.paths(c)) for c in dict.fromkeys(h[0] for h in job.edits)
        }
        estimate = adjust(base, net.fit["ridge"], parts, job.edits, spec["scope"])
        theta = np.asarray(record["coefficients"], float)
        if (
            theta.shape != (30,)
            or not np.isfinite(theta).all()
            or np.linalg.norm(estimate - theta) > 0.8
        ):
            raise ValueError("手本と係数の記録が一致しません")
        # Recorded controls are authoritative for a browser proof. Reuse
        # its exact latent coefficients when adding previously absent letters.
        job.constant = Design(theta, rule.gram)
        origin["cpu_coefficient_difference"] = float(np.max(abs(theta - estimate)))
    if a.width:
        if max(map(abs, a.width)) > 200:
            raise ValueError("--width は ±200 以内です")
        body = Letter.from_paths(net, program(guide["口"]))
        for j, num in enumerate(a.width):
            left, right, *_ = body.handles(j)
            job.edits.append(["口", right, j, num, left])
        job.constant = Design(adjust(rule, net.fit["ridge"], {"口": body}, job.edits), rule.gram)
    return job
