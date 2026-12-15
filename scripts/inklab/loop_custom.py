"""Assemble editable cubic layers, including nested IDS requests.

Look up only the training drawings of the leaves. When no intact
outline can be sourced, the affected layer or glyph is reported as
traced. The caller can insist on intact outlines.
"""

from functools import lru_cache

from elastic_axes import contact
from fragment_print import elevate
from ids_tree import parse, write
from loop_flex import mask_of, residual, loss
from loop_lend import Library, Proposal, fit_box, expected, polish, screen, compose
from loop_model import Lexicon
from loop_press import Unsupported
from pieces_data import STYLES

ENGINES = ["outline", "strict", "seated", "image", "optical", "counts", "guard", "spacing"]


@lru_cache(maxsize=2)
def archive(root, style, stamp):
    return Library(root, Lexicon(root, style))


def drawing(root, style):
    folder = root / "loop-model" / style
    return archive(root, style, (folder / "config.json").stat().st_mtime_ns)


def by_role(lib, q, marks):
    """Provenance after native group selection and substitution."""
    picked = {ev["slot"]: ev for ev in marks["borrow"]}
    keys = marks["keys"]
    complete = "winners" in marks
    layers = []
    for j, key in enumerate(keys):
        if j in picked:
            p = picked[j]
            source = p["source"]
            group = p["group"]
            n = p["support"]
            stage = "whole" if group == -1 else "reused"
        else:
            if complete:
                group = marks["winners"][j]["group"]
            else:
                group = lib.book.keys[lib.book.index[key]][0]
            t = lib.book.get(group)
            source, n, stage = t.examples, t.count, "role"
        layers.append(dict(kind=stage, key=key[2], examples=source, count=n, group=group))
    return layers


def provisional(lib, key, child, box):
    """Place a provisional layer when at least one role is entirely new."""
    if child is not None:
        return fit_box(child[0], box), dict(
            kind="nested",
            key=key[2],
            group=-1,
            count=0,
            examples="",
            recipe=child[1],
            traced=child[2],
        )
    tok = lib.book.index.get(key, 0)
    entries = lib.book.keys.get(tok, [])
    if entries:
        t = lib.book.get(entries[0])
        return t.paths(t.center), dict(
            kind="role", key=key[2], group=t.group, count=t.count, examples=t.examples
        )
    option = next(lib.peers(key, limit=1), None)
    if option is None:
        raise Unsupported("輪郭を推定できない部品　" + key[2])
    return fit_box(option.paths, box), dict(
        kind="whole" if option.group == -1 else "reused",
        key=key[2],
        group=option.group,
        count=option.count,
        examples=option.source,
    )


def nesting(lib, q, guide, children):
    op, items = parse(q)
    keys = [(op, j, write(node)) for j, node in enumerate(items)]
    boxes = [lib.boxes.get(key[:2]) for key in keys]
    if any(v is None for v in boxes):
        raise Unsupported("配置の用例なし　" + op)
    initial = [provisional(lib, key, children.get(j), boxes[j]) for j, key in enumerate(keys)]
    forms = [part for part, info in initial]
    info = [it for part, it in initial]
    maps = [mask_of(v) for v in forms]
    field = guide.astype("float32") / 255.0
    surface = contact(guide)
    for j in sorted(range(len(keys)), key=lambda j: -info[j]["count"]):
        other = residual(maps, j)
        m = info[j]
        candidates = [(forms[j], m)]
        if j in children:
            item = Proposal(children[j][0], "", -1, 0, 1.0)
            desired = expected(field, other, boxes[j])
            _, _, selected = screen(item, field, other, boxes[j], desired)
            candidates.append((selected, m))
        elif info[j]["count"] < 8:
            for item in lib.peers(keys[j], limit=3):
                desired = expected(field, other, boxes[j])
                _, _, selected = screen(item, field, other, boxes[j], desired)
                src = dict(
                    kind="whole" if item.group == -1 else "reused",
                    key=keys[j][2],
                    group=item.group,
                    count=item.count,
                    examples=item.source,
                )
                candidates.append((selected, src))
        best = loss(field, maps[j], other)
        for entry, provenance in candidates:
            v = polish(entry, other, field, surface, op)
            z = mask_of(v)
            score = loss(field, z, other)
            if score < best:
                forms[j], info[j], maps[j], best = v, provenance, z, score
    return forms, info


def traced(recipe, guide, reason, detail=1.25):
    forms = elevate(guide, detail)
    if not forms or guide.max() < 128:
        raise Unsupported("この字を組む手がかりが不足しています　" + recipe)
    return [forms], [
        dict(kind="trace", key=recipe, examples="", group=-1, count=0, traced=True, reason=reason)
    ]


def bottom_up(lib, work, raw, style, engine, detail):
    s = STYLES.index(style)
    result = []
    counts = None
    if engine in ("counts", "guard"):
        from loop_totals import Totals

        counts = Totals(lib.corpus.folder.parent, lib)
    if engine in ("optical", "counts", "guard", "spacing"):
        from body_balance import query, retouch

        advice = query(lib, work.units)
    for i, unit in enumerate(work.units):
        q = unit.recipe
        guide = raw[i, s]
        try:
            if engine == "image":
                raise Unsupported("画像からの輪郭化を指定")
            if unit.flags["policy"] == "inverse":
                raise Unsupported("他の文字から単独の字を復元")
            if work.dep.get(i):
                children = {}
                for j, k in work.dep[i]:
                    layer, info = result[k]
                    children[j] = (
                        [p for portion in layer for p in portion],
                        work.units[k].recipe,
                        any(bool(h.get("traced")) for h in info),
                        layer,
                        info,
                    )
                forms, meta = nesting(lib, q, guide, children)
            elif engine == "seated":
                from loop_press import Draft
                from loop_flex import fit

                g = Draft(lib.book, q, guide)
                forms = fit(g, "seated")
                meta = by_role(lib, q, g.describe() | dict(borrow=[]))
            else:
                forms, marks = compose(lib, q, guide, method="balance")
                meta = by_role(lib, q, marks)
            if not all(len(f) for f in forms):
                raise Unsupported("部品が空になりました")
            if engine in ("optical", "counts", "guard", "spacing") and i in advice:
                forms, meta = retouch(lib, forms, meta, guide, advice[i], counts=counts)
                if engine == "guard":
                    from loop_guard import review

                    forms, meta = review(lib, forms, meta, guide, advice[i], counts)
        except Unsupported as e:
            if engine in ("strict", "seated"):
                raise
            forms, meta = traced(q, guide, str(e), detail)
        if not any(m["kind"] == "trace" for m in meta):
            op, _ = parse(q)
            next_forms = []
            next_meta = []
            for slot, (drawing, m) in enumerate(zip(forms, meta, strict=True)):
                if m["kind"] == "nested":
                    child = children[slot]
                    start = 0
                    for sub, about in zip(child[3], child[4], strict=True):
                        next_forms.append(drawing[start : start + len(sub)])
                        start += len(sub)
                        next_meta.append(
                            about | dict(parent=q, location=[slot, *about.get("location", [])])
                        )
                    assert start == len(drawing)
                else:
                    next_forms.append(drawing)
                    next_meta.append(m | dict(operator=op, position=slot, location=[slot]))
            forms, meta = next_forms, next_meta
        result.append((forms, meta))
    ordered = [result[i] for i in work.index]
    if engine == "spacing":
        from counterform_edit import revise, valid, SELECTED

        rows = []
        for i, (parts, ports) in zip(work.index, ordered, strict=True):
            f = work.units[i].recipe
            rows.append((parts, ports, f, valid(ports, f)))
        return revise(lib.corpus.folder.parent, style, rows, raw[work.index, s], SELECTED)
    return ordered


def branch_pen(root, style, ids, chars, mode, engine, detail, custom, device):
    from tree_draft import get_pen

    file = root / "tree/model.safetensors"
    pen = get_pen(root, device, file.stat().st_mtime_ns, root / "tree")
    plans = [
        pen.assembler.task(q, mode, None if custom else c) for q, c in zip(ids, chars, strict=True)
    ]
    raw, work, values = pen.execute(plans)
    lib = drawing(root, style) if engine != "image" else None
    layers = bottom_up(lib, work, values, style, engine, detail)
    return pen, plans, lib, raw, layers
