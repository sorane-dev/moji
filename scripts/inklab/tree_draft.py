"""From an IDS expression or an ideograph to independent cubic drafts."""

from functools import lru_cache
import numpy as np

from cubic import build_otf, svg
from fragment_print import elevate
from ids_tree import Lexis, parse, write
from mask_vector import svg_document
from pieces_data import STYLES
from print_data import Face
from role_notice import notices
from sources import hash_of
from tree_plan import MODES, Pen


@lru_cache(maxsize=2)
def get_pen(root, device, stamp, folder=None):
    return Pen(root, device, folder)


@lru_cache(maxsize=1)
def compact(root):
    return Lexis(root / "sources/IDS.TXT")


def request(a):
    from draft import unique

    text = a.text
    if text and len(unique(text)) != len(text):
        raise ValueError("割当文字は重複しないようにしてください")
    words = compact(a.root)
    if a.ids:
        ids = a.ids
        if a.mode == "inverse":
            raise ValueError("他の用例から単独の形を得る場合は割当文字だけを指定してください")
    else:
        ids = []
        for word in text:
            if word not in words.entries and a.mode not in ("backoff", "inverse"):
                raise ValueError("構成式を指定してください　" + word)
            ids.append(write(words.one(word)))
    if not 1 <= len(ids) <= 64:
        raise ValueError("1〜64件を指定してください")
    chars = text or "".join(chr(0xE000 + i) for i in range(len(ids)))
    if len(ids) != len(chars):
        raise ValueError("式と同数の割当文字を指定してください")
    if not all(len(q) <= 128 and parse(q) for q in ids):
        raise ValueError("構成式は128文字以内です")
    return chars, ids


def export(folder, text, masks, cut, credit, note, detail=1.25):
    if not 0.5 <= detail <= 2.0:
        raise ValueError("輪郭の細かさは0.5〜2を指定してください")
    shapes = {}
    details = []
    for c, x in zip(text, masks, strict=True):
        if int(x.max()) < 128:
            raise ValueError("輪郭を作れません　" + c)
        parts = elevate(x, detail)
        if not parts:
            raise ValueError("墨が足りません　" + c)
        shapes[ord(c)] = parts
        details.append(dict(loops=len(parts), points=sum(len(p) for _, p in parts)))
        if note is not None:
            (folder / f"u{ord(c):x}.svg").write_text(svg_document([svg(parts)], c, note))
    title = "Ink Lab Tree " + cut.title()
    out = folder / (title.replace(" ", "") + ".otf")
    out.write_bytes(build_otf(shapes, title, credit))
    face = Face(out)
    printed = np.stack([face.draw(c) for c in text])
    return out, details, printed


def run(a):
    from draft import sheet, proof

    text, ids = request(a)
    folder = getattr(a, "model", None) or a.root / "tree"
    model = folder / "model.safetensors"
    agent = get_pen(a.root, a.device, model.stat().st_mtime_ns, folder)
    picker = agent.assembler
    # A custom composition may never switch to drawing an unrelated
    # supplied assignment. Limit the symbol lookup to a catalog request.
    plans = [picker.task(q, a.mode, None if a.ids else c) for q, c in zip(ids, text, strict=True)]
    art, work, raw = agent.execute(plans)
    cut = STYLES.index(a.style)
    author = notices(a.root, a.out)
    note = "構成式と活字の用例から生成した輪郭。BabelStone IDS。Noto CJK、SIL OFL 1.1。" + author
    out, details, printed = export(a.out, text, art[:, cut], a.style, author, note, a.detail)
    proof(a.out, out, list(map(ord, text)))
    sheet(a.out, "field", printed)
    sheet(a.out, "estimate", art[:, cut])
    sheet(a.out, "paired", art[:, 1 - cut])
    sheet(a.out, "composition", raw[:, cut])
    training = set(agent.source.reg.whole)
    forms = {q for _, q, _ in agent.source.reg.records}
    values = []
    for i, (c, q, p, v) in enumerate(zip(text, ids, plans, details, strict=True)):
        values.append(
            dict(
                char=c,
                ids=q,
                index=int(work.index[i]),
                plan=p.dump(),
                assignment=ord(c),
                train=c in training or q in forms,
                black=float(printed[i].mean() / 255.0),
                **v,
            )
        )
    parts = []
    for j, node in enumerate(work.units):
        parts.append(
            dict(
                index=j,
                recipe=node.recipe,
                policy=node.flags["policy"],
                sources=work.dep.get(j, []),
                approximate=node.flags["alias"],
            )
        )
    (a.out / "SOURCE.txt").write_text(note + "\nhttps://www.babelstone.co.uk/CJK/IDS.TXT\n")
    return dict(
        kind="tree",
        text=text,
        ids=ids,
        mode=a.mode,
        style=a.style,
        model=hash_of(model),
        font=out.name,
        detail=a.detail,
        notice=note,
        steps=parts,
        values=values,
        source=agent.source.version,
    )


def arguments(command):
    a = command("tree", run, "三分割・囲みや重ね合わせを含む式を展開し、二書体を一緒に生成")
    a.add_argument("ids", nargs="*", help="入れ子の構成式。割当文字だけでも可")
    a.add_argument("--text", default="", help="割当文字。省略すると私用領域に収録")
    a.add_argument("--mode", choices=MODES, default="tree")
    a.add_argument("--style", choices=STYLES, default="mincho")
    a.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    a.add_argument("--detail", type=float, default=1.25)
