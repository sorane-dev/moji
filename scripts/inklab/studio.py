"""Typed, bounded inputs shared by the local UI and its regression tests."""

from base64 import b64encode, b64decode
import io
import json
import math
from functools import lru_cache
from pathlib import Path
import tempfile
from types import SimpleNamespace
from zipfile import ZipFile, ZIP_DEFLATED

from PIL import Image
import draft
import pen_draft
import cast_draft
import tree_draft
import native_draft
import mixed_type
import column_draft
import linked_draft
import jibo_draft
import folio_draft
import frames
import script_draft
import sorts_draft
from sources import FACES
from outline_data import FAMILIES
from print_data import REF, KREF

STYLES = sum([FACES[k] for k in ("content", "test", "val", "train")], [])
ACTIONS = {
    "jibo": jibo_draft.run,
    "folio": folio_draft.run,
    "mixed": mixed_type.run,
    "tree": tree_draft.run,
    "native": native_draft.run,
    "cast": cast_draft.make,
    "cast-sheet": cast_draft.describe,
    "roles": script_draft.run_role,
    "kana": script_draft.run_kana,
    "kana-sheet": script_draft.template,
    "column": column_draft.run,
    "linked": linked_draft.run,
    "sorts": sorts_draft.run,
    "sketch": pen_draft.run,
    "law": pen_draft.run,
    "compound": draft.make_compound,
    "marks": draft.make_marks,
    "press": draft.make_press,
    "weight": draft.make_weight,
    "archive": draft.make_archive,
    "template": draft.make_template,
}


def string(obj, k, default="", limit=64):
    s = obj.get(k, default)
    if (
        not isinstance(s, str)
        or len(s) > limit
        or any(0xD800 <= ord(c) <= 0xDFFF or ord(c) < 32 for c in s)
    ):
        raise ValueError(f"{k} は{limit}字までの文字列で指定してください")
    return s


def select(obj, k, values, default):
    v = string(obj, k, default)
    if v not in values:
        raise ValueError(f"{k} の指定が正しくありません")
    return v


def number(obj, k, default, lower, upper, integer=False):
    v = obj.get(k, default)
    if (
        type(v) not in (int, float)
        or not lower <= v <= upper
        or not math.isfinite(v)
        or (integer and int(v) != v)
    ):
        raise ValueError(f"{k} は {lower}〜{upper} です")
    return int(v) if integer else float(v)


def stringlist(obj, key, limit, length):
    items = obj.get(key, [])
    if not isinstance(items, list) or len(items) > limit:
        raise ValueError(f"{key} は最大{limit}件です")
    return [string({"item": item}, "item", limit=length) for item in items]


def image(data, dest):
    if len(data) > 6_000_000:
        raise ValueError("画像一枚の上限は約4 MBです")
    raw = b64decode(data, validate=True)
    with Image.open(io.BytesIO(raw), formats=("PNG", "JPEG")) as im:
        if (
            im.width * im.height > 6_000_000
            or max(im.size) > 4096
            or getattr(im, "is_animated", False)
        ):
            raise ValueError("画像は静止画で長辺4096画素、合計600万画素までです")
        im.load()
    dest.write_bytes(raw)
    return dest


@lru_cache(maxsize=1)
def options(root):
    from scribe_draft import inventory

    sorts = (root / "sorts/bank.npz").is_file()
    letters = "".join(sorts_draft.composition(root).ids) if sorts else ""
    foundry = dict(
        styles=cast_draft.STYLES,
        default=cast_draft.DEFAULT,
        engines=cast_draft.METHODS,
        modes=tree_draft.MODES,
        probes=cast_draft.PROBES,
    )
    return dict(
        foundry=foundry,
        scripts=script_draft.offer(root),
        frames=frames.availability(root),
        column=column_draft.inventory(root),
        sorts=letters,
        polish=(root / "recurring/model.safetensors").is_file(),
        styles=STYLES,
        families=FAMILIES,
        refs=REF,
        krefs=KREF,
        brush=(root / "brush/model.safetensors").is_file(),
        **inventory(root),
    )


def trace(root, obj):
    if obj.get("kind") == "sorts":
        text = string(obj, "text", limit=3)
        return dict(text=text, variants=sorts_draft.describe(root, text))
    src = select(obj, "source", pen_draft.SOURCE_IDS, "tomoe")
    letter = string(obj, "text", limit=1)
    if not letter:
        raise ValueError("一文字選んでください")
    p, part = pen_draft.reference(root, src, letter)
    return dict(
        sheet=pen_draft.points(p), part=part, notice=pen_draft.NOTICE[src], source=src, text=letter
    )


def process(root, obj, folder):
    kind = select(obj, "kind", ACTIONS, "")
    out = folder / "data"
    out.mkdir()
    params = SimpleNamespace(
        root=root, out=out, device="cpu", font=None, index=0, sheet=None, steps=32
    )
    a = params
    a.text = string(
        obj,
        "text",
        limit=32 if kind in ("marks", "mixed", "jibo") else 2 if kind == "archive" else 12,
    )
    a.detail = number(obj, "detail", 1.0, 0.5, 2.0)
    if kind == "mixed":
        a.style = select(obj, "style", cast_draft.STYLES, cast_draft.DEFAULT)
        a.companion = None
        a.ideograms = select(obj, "ideograms", mixed_type.FORMATS, "auto")
        a.engine = select(obj, "engine", cast_draft.METHODS, "pressure")
        a.ink = select(obj, "ink", ("transfer", "plain"), "transfer")
        a.cut = select(obj, "cut", ("mincho", "gothic", "auto"), "auto")
        a.refs = string(obj, "refs", limit=16)
        a.forms = string(obj, "forms", limit=144)
        a.move = string(obj, "move", limit=1080)
        a.spacing = select(obj, "spacing", ("fixed", "generic", "auto"), "auto")
        a.weight = number(obj, "weight", 0.0, -1.5, 1.5)
        a.scale = number(obj, "scale", 0.0, -1.5, 1.5)
        a.margin = number(obj, "margin", 16.0, 0.0, 80.0)
        a.size = number(obj, "size", 88, 12, 192, True)
    if kind == "native":
        a.ids = stringlist(obj, "ids", 12, 128)
        a.style = select(obj, "style", tree_draft.STYLES, "mincho")
        a.mode = select(obj, "mode", tree_draft.MODES, "backoff")
        a.detail = number(obj, "detail", 1.25, 0.5, 2.0)
        a.engine = select(obj, "engine", native_draft.ENGINES, "outline")
        a.edits = native_draft.clean(obj.get("edits", {}))
        if (
            a.engine in ("counts", "guard")
            and not (root / "loop-totals" / (a.style + ".npz")).is_file()
        ):
            raise ValueError("部品の点数を推定するには loop_totals を実行してください")
        if (
            a.engine in ("optical", "counts", "guard", "spacing")
            and not (root / "body-model/config.json").is_file()
        ):
            raise ValueError("部品の位置を学習してください。body_data と body_model が必要です")
        if a.engine == "spacing" and not (root / "counterform/model.safetensors").is_file():
            raise ValueError("線と余白の補正には train_counterform で学習した重みが必要です")
        if not (root / "tree/model.safetensors").is_file() or (
            a.engine != "image" and not (root / "loop-model" / a.style / "config.json").is_file()
        ):
            raise ValueError("学習済みの輪郭がありません。手順を確認してください")
    if kind in ("cast", "cast-sheet", "tree"):
        a.ids = stringlist(obj, "ids", 12, 128 if kind == "tree" else 3)
        if kind == "tree":
            a.style = select(obj, "style", tree_draft.STYLES, "mincho")
            a.mode = select(obj, "mode", tree_draft.MODES, "tree")
            a.detail = number(obj, "detail", 1.25, 0.5, 2.0)
        else:
            a.style = select(obj, "style", cast_draft.STYLES, cast_draft.DEFAULT)
            a.engine = select(obj, "engine", cast_draft.METHODS, "pressure")
            a.move = string(obj, "move", limit=1280)
            a.order = string(obj, "order", limit=38)
            if kind == "cast" and obj.get("sheet"):
                a.sheet = image(string(obj, "sheet", limit=6_000_000), folder / "sheet.png")
        if kind != "cast-sheet" and not (root / kind / "model.safetensors").is_file():
            raise ValueError("この方式の学習モデルは準備中です")
    if kind in ("roles", "kana"):
        a.seed = number(obj, "seed", script_draft.SEED, 0, 10**12, True)
        a.steps = number(obj, "steps", 18, 4, 40, True)
    if kind == "roles":
        a.ids = stringlist(obj, "ids", 12, 3)
        a.flow = obj.get("flow") is True
        a.witness = obj.get("witness") is True
        from proof_advice import STRATEGIES

        a.fragment = select(obj, "fragment", ["", "proof", *script_draft.FRAGMENTS], "")
        a.policy = select(obj, "policy", STRATEGIES, "cautious")
        a.picks = string(obj, "picks", "", 56)
        if a.fragment == "proof" and not (root / "role-proof/model.json").is_file():
            raise ValueError("校正モデルがありません")
        a.transform = select(obj, "transform", ["", *script_draft.TRANSFORMS], "")
        a.dictionary = select(obj, "dictionary", ["strict", "more", "affine", "extend"], "strict")
        a.style = select(obj, "style", ("mincho", "gothic"), "mincho")
        from roles import model_name

        if not (root / model_name(a.flow, a.witness, a.transform) / "model.safetensors").is_file():
            raise ValueError("この方式はまだ準備中です")
    if kind in ("kana", "kana-sheet"):
        a.refs = string(obj, "refs", script_draft.KANA_MOTIF, 108)
        a.style = select(obj, "style", script_draft.names(), script_draft.KANA_STYLE)
        if kind == "kana":
            from elastic_kana import METHODS, CARRIERS
            from kana_atlas import VARIANTS as ATLAS

            a.engine = select(obj, "engine", ("flow", "cubic", "atlas"), "flow")
            if a.engine == "atlas" and not (root / "kana-atlas/basis.json").is_file():
                raise ValueError("この方式の学習データが見つかりません")
            a.atlas_method = select(obj, "atlas", ATLAS, "gentle")
            a.forms = string(obj, "forms", "", 48)
            a.move = string(obj, "move", "", 1080)
            a.alternates = obj.get("alternates") is True
            a.carrier = select(obj, "carrier", CARRIERS, "auto")
            a.mode = select(obj, "mode", METHODS, "stable")
            if obj.get("sheet"):
                a.sheet = image(string(obj, "sheet", limit=6_000_000), folder / "style.png")
            a.guide = number(obj, "guide", 1.24, 0, 3)
            a.consistency = number(obj, "consistency", 0.0, 0, 2)
            for name in script_draft.AXES:
                setattr(a, name, number(obj, name, 0, -1.5, 1.5))
    if kind == "folio":
        a.book = string(obj, "book", limit=32)
        a.other = string(obj, "other", limit=32)
        a.labels = string(obj, "labels", limit=16)
        if obj.get("sheet"):
            a.sheet = image(string(obj, "sheet", limit=6_000_000), folder / "sheet.png")
        a.refs = [
            image(t, folder / f"sample-{j}.png")
            for j, t in enumerate(stringlist(obj, "refs", 16, 6_000_000))
        ]
        a.columns = number(obj, "columns", 0, 0, 16, True)
        a.method = select(obj, "method", folio_draft.METHODS, "panel")
        a.steps = number(obj, "steps", 18, 4, 32, True)
        a.take = number(obj, "take", 0, 0, 16, True)
        a.between = number(obj, "between", 0, 0, 3, True)
        a.favor = number(obj, "favor", 0, 0, 1) if obj.get("favor") is not None else None
        a.amount = number(obj, "amount", 1, 0, 1.8)
        a.guide = number(obj, "guide", 1.55, 0, 3.5)
        a.seed = number(obj, "seed", folio_draft.SEED, 0, 10**12, True)
        a.threshold = number(obj, "threshold", 112, 50, 190, True)
        a.count = number(obj, "count", 1, 1, 6, True)
        a.rounds = number(obj, "rounds", 144, 1, 144, True)
        if len(set(a.text)) * a.count * (a.between + 2 if a.other else 1) > 60:
            raise ValueError("一度に生成するのは60字分までです")
    if kind == "jibo":
        a.engine = select(obj, "engine", jibo_draft.METHODS, "full")
        a.seed = number(obj, "seed", jibo_draft.SEED, 0, 10**12, True)
        a.count = number(obj, "count", 1, 1, 4, True)
        a.all_forms = obj.get("all_forms") is True
        a.book = string(obj, "book", limit=32)
        a.layout = string(obj, "layout", limit=360)
        a.steps = number(obj, "steps", 18, 4, 36, True)
        a.threshold = number(obj, "threshold", 112, 50, 190, True)
        a.guide = number(obj, "guide", 1.65, 0, 3.5)
        a.match = number(obj, "match", 0.0, 0.0, 1.2)
        formset = jibo_draft.system(root, "cpu").forms
        if len(jibo_draft.spell(formset, a.text, a.all_forms)) * a.count > 48:
            raise ValueError("画面での生成は異体を含め一度に48個までです")
    if kind == "linked":
        if not (root / "linked-ink/model.safetensors").is_file():
            raise ValueError("字母を指定する列のモデルがまだありません")
        a.method = select(obj, "method", linked_draft.CHOICES, linked_draft.DEFAULT)
        a.policy = select(obj, "policy", linked_draft.POLICIES, "literal")
        a.book = string(obj, "book", limit=32)
        a.volume = string(obj, "volume", limit=32)
        a.examples = string(obj, "examples", limit=256)
        a.fix = string(obj, "fix", limit=96)
        a.compare = string(obj, "compare", limit=96)
        a.links = string(obj, "links", "auto", 11)
        a.count = number(obj, "count", 1, 1, 3, True)
        a.steps = number(obj, "steps", 20, 6, 32, True)
        a.seed = number(obj, "seed", linked_draft.SEED, 0, 10**12, True)
        a.guide = number(obj, "guide", 1.55, 0, 3.5)
        a.amount = number(obj, "amount", 0, -1.25, 1.25)
        a.height = number(obj, "height", 0, -1, 1)
        a.context = number(obj, "context", 1, 0, 2)
        a.temp = number(obj, "temp", 1, 0.1, 3)
        a.sample = obj.get("sample") is True
    if kind == "column":
        a.method = select(
            obj,
            "method",
            ["planned", *column_draft.STRATEGIES, *column_draft.EDGES, *column_draft.CHOICES],
            "planned",
        )
        a.book = string(obj, "book", limit=32)
        a.seed = number(obj, "seed", 188108, 0, 10**12, True)
        a.count = number(obj, "count", 3, 1, 6, True)
        a.steps = number(obj, "steps", 20, 8, 40, True)
        a.guide = number(obj, "guide", 1.55, 0, 3.5)
        a.amount = number(obj, "amount", 0, -1.25, 1.25)
        a.height = number(obj, "height", 0, -1, 1)
        a.temp = number(obj, "temp", 1, 0.1, 3)
        a.consistency = number(obj, "consistency", 0, 0, 1.25)
        a.links = string(obj, "links", "auto", 11)
        a.independent = obj.get("independent") is True
        a.manual = obj.get("manual")
        if not (a.root / "column-ink/model.safetensors").is_file():
            raise ValueError("行の生成モデルが見つかりません")
    if kind == "sorts":
        a.extra = stringlist(obj, "extra", 6, 10)
        a.jibo = string(obj, "jibo", limit=3)
        a.body = number(obj, "body", 0, 0, 4, True)
        a.mode = select(obj, "mode", ("joint", "alone", "plain"), "joint")
        a.seed = number(obj, "seed", 878221, 0, 10**12, True)
        a.count = number(obj, "count", 2, 1, 5, True)
        a.steps = number(obj, "steps", 22, 8, 40, True)
        a.guide = number(obj, "guide", 1.55, 0, 3.5)
        a.optical = select(obj, "optical", ("none", "fine", "uniform", "balanced"), "none")
        a.threshold = number(obj, "threshold", 106, 72, 156, True)
        a.polish = obj.get("polish") is True
        if (1 + len(a.extra)) * a.count > 12:
            raise ValueError("追加を含めて候補は一度に12個までです")
    if kind == "law":
        raw = obj.get("law")
        if not isinstance(raw, dict):
            raise ValueError("筆の記録を指定してください")
        law = pen_draft.decode_law(raw)
        src = select(raw, "source", pen_draft.NOTICE, "input")
        weight = number(raw, "weight", 0, -1, 1)
        a.law = folder / "law.json"
        a.law.write_text(
            json.dumps(pen_draft.recipe_law(law, src, weight, raw.get("smooth", True) is True))
        )
        a.points = None
        a.source = src
        a.seed = 0
        a.variation = a.strength = a.contrast = None
    if kind == "sketch":
        a.engine = select(obj, "engine", pen_draft.METHODS, "nib")
        a.law = None
        a.steps = 14
        a.seed = number(obj, "seed", 4182, 0, 10**12, True)
        a.contrast = number(obj, "contrast", 1, 0, 1)
        a.weight = number(obj, "weight", 0, -1, 1)
        a.strength = number(obj, "strength", 1, 0, 1.5)
        a.prepared = obj.get("prepared") is True
        a.variation = None
        a.attribution = select(obj, "attribution", pen_draft.NOTICE, "input")
        raw = obj.get("pen")
        if not isinstance(raw, dict) or not isinstance(raw.get("strokes"), list):
            raise ValueError("枠内に描いてください")
        a.points = folder / "pen.json"
        payload = json.dumps(
            {k: raw[k] for k in ("width", "height", "strokes") if k in raw}, allow_nan=False
        )
        if len(payload) > 1_600_000:
            raise ValueError("入力点が多すぎます")
        a.points.write_text(payload)
    if kind in ("press", "compound"):
        a.ids = stringlist(obj, "ids", 6, 15)
        a.dots = number(obj, "dots", 0, 0, 2, True)
        a.frame = select(obj, "frame", frames.MODES, "spaced")
        if a.ids:
            if len(a.ids) > 4 and kind == "press":
                raise ValueError("一度に書風を移す構成式は4字までです")
            if not a.text:
                a.text = "".join(chr(0xE000 + i) for i in range(len(a.ids)))
        elif kind == "compound":
            raise ValueError("構成式を指定してください")
    if kind == "compound":
        a.style = select(obj, "style", ("mincho", "gothic"), "mincho")
        a.isolated = obj.get("isolated") is True
        a.balance = number(obj, "balance", 0, -1, 1)
        a.variant = select(obj, "variant", draft.VARIANTS, "nudge")
    if kind in ("press", "marks", "template"):
        a.style = select(obj, "style", STYLES, "BIZUDMincho-Regular")
        a.kana = obj.get("kana") is True
    if kind == "press":
        a.engine = select(
            obj,
            "engine",
            ("budget", "stress", "field", "control", "net", "warp", "adapt"),
            "budget",
        )
        a.base = select(obj, "base", ("auto", "overlap", "mincho", "gothic"), "auto")
        a.steps = number(obj, "steps", 32, 0, 48, True)
        if obj.get("sheet"):
            a.sheet = image(string(obj, "sheet", limit=6_000_000), folder / "sheet.png")
    if kind == "marks":
        a.gap = number(obj, "gap", 2.75, 0, 8)
        a.no_check = obj.get("no_check") is True
    if kind == "weight":
        a.family = select(obj, "family", FAMILIES, "NotoSerifJP")
        a.weight = number(obj, "weight", 700, 200, 900, True)
        a.engine = "spacing"
    if kind == "archive":
        a.book = string(obj, "book", limit=32)
        a.seed = number(obj, "seed", 3041, 0, 10**12, True)
        a.count = number(obj, "count", 4, 1, 8, True)
        a.steps = number(obj, "steps", 24, 8, 40, True)
        a.guide = number(obj, "guide", 1.65, 0, 3.5)
        a.mode = select(obj, "mode", ("auto", "plain", "central", "consensus"), "auto")
        a.connect = select(obj, "connect", ("auto", "yes", "no"), "auto")
        a.branch = number(obj, "branch", 0, 0, 48, True) or None
        a.consistency = (
            number(obj, "consistency", 0, 0, 1.3) if obj.get("consistency") is not None else None
        )
        a.refs = [
            image(t, folder / f"sample-{j}.png")
            for j, t in enumerate(stringlist(obj, "refs", 12, 6_000_000))
        ]
    report = ACTIONS[kind](a)
    report["experimental"] = True
    if kind == "sketch":
        (out / "strokes.json").write_text(payload)
    if kind == "archive":
        (out / "SOURCE.txt").write_text(
            report["notice"]
            + "\nhttps://doi.org/10.20676/00000340\nhttps://creativecommons.org/licenses/by-sa/4.0/\n"
        )
    (out / "recipe.json").write_text(
        json.dumps(report, ensure_ascii=False, allow_nan=False, indent=1) + "\n"
    )
    return report


def create(root, obj):
    with tempfile.TemporaryDirectory(prefix="inklab-") as base:
        folder = Path(base)
        report = process(root, obj, folder)
        buf = io.BytesIO()
        preview = {}
        files = []
        paths = sorted((folder / "data").iterdir())
        with ZipFile(buf, "w", compression=ZIP_DEFLATED, compresslevel=5) as z:
            for p in paths:
                files.append(p.name)
                z.write(p, p.name)
                if p.suffix == ".png" and not p.stem.startswith("draft-"):
                    preview[p.stem] = b64encode(p.read_bytes()).decode("ascii")
        # Send a compact summary. Full coordinates are kept with the outputs.
        summary = {
            k: v
            for k, v in report.items()
            if k not in ("embedding", "sources", "values", "other_shapes")
        }
        svg = {p.name: p.read_text() for p in paths if p.suffix == ".svg"}
        if obj["kind"] in ("roles", "tree", "native", "cast", "mixed", "jibo", "folio"):
            summary["values"] = report["values"]
        if obj["kind"] in ("law", "sketch"):
            summary["assignment"] = obj.get("text", "")
        law = next((json.loads(p.read_text()) for p in paths if p.name.endswith("-law.json")), None)
        font = None
        if obj["kind"] in ("cast", "tree", "native", "mixed", "jibo", "folio", "linked"):
            font = b64encode((folder / "data" / report["font"]).read_bytes()).decode("ascii")
        return dict(
            font=font,
            zip=b64encode(buf.getvalue()).decode("ascii"),
            preview=preview,
            law=law,
            files=files,
            info=summary,
            svg=svg,
        )
