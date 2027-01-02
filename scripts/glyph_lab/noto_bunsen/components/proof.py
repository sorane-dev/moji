"""Write local comparison artifacts. Never modify a production manifest."""

from collections import Counter

from noto_parts import HASHES, check, sha

from ..mincho.quickproof.scope import figure_list
from . import assembler, font, library, recipes, records


def prepare(body, donors, target, restrict=None):
    check(
        body.meta["kind"] == "bunsen"
        and donors.meta["kind"] == "noto"
        and donors.meta["font"] == HASHES["Serif"],
        "Expected Bunsen and Noto component libraries",
    )
    items = set(restrict) if restrict else set(body.layouts)
    check(
        items and items <= body.layouts.keys(),
        "Requested figure not present in component library",
    )
    results = {}
    for label in sorted(items):
        before = body.layouts[label].shape
        if target is not None and label not in target:
            results[label] = assembler.Result(
                body.glyph(label), before, "hold", {"reason": "No target reading"}
            )
        else:
            shape = before if target is None else target[label]
            results[label] = assembler.compose(label, body, donors, shape)
    return results


def write_plan(out, results, body, donors):
    rows = []
    candidates = []
    for gid, (label, r) in enumerate(results.items(), 1):
        entry = body.entries[label]
        before = body.layouts[label]
        info = r.detail
        cid = (
            donors.entries[info["donor"]]["cid"]
            if r.action == "exchange"
            else info.get("source", [])
        )
        if r.action == "exchange":
            candidates.extend(recipes.exchange_rows(label, body, donors, info))
        rows.append(
            [
                label,
                entry["sequence"],
                entry["gid"],
                gid,
                before.shape.left,
                before.shape.head,
                r.requested.left,
                r.requested.head,
                r.action,
                " ".join(cid),
                info.get("reason", ""),
            ]
        )
    records.table(
        out / "proof.tsv",
        [
            "figure",
            "sequence",
            "source_gid",
            "proof_gid",
            "part",
            "head",
            "wanted_part",
            "wanted_head",
            "action",
            "donor",
            "hold",
        ],
        rows,
    )
    records.table(out / "proposed-parts.tsv", recipes.FIELDS, candidates)
    records.lines(
        out / "steps.jsonl",
        (
            {
                "id": k,
                "action": v.action,
                "target": v.requested.tree(),
                "detail": v.detail,
            }
            for k, v in results.items()
        ),
    )
    return len({row[0] for row in candidates})


def assemble(args):
    body = library.Bank.load(args.base)
    donors = library.Bank.load(args.donors)
    target = records.trees(args.target) if args.target else None
    restrict = figure_list(args.selection) if args.selection else None
    results = prepare(body, donors, target, restrict)
    counts = Counter(r.action for r in results.values())
    with records.destination(args.dest, "assemble") as (out, meta):
        meta.update(
            base=sha(args.base / "summary.json"),
            donors=sha(args.donors / "summary.json"),
            target=sha(args.target) if args.target else None,
            selection=sha(args.selection) if args.selection else None,
            source_font=body.meta["font"],
            donor_font=donors.meta["font"],
            figures=len(results),
            actions=dict(counts),
            outside=sorted(target.keys() - body.layouts.keys())
            if target is not None
            else [],
            proposed=write_plan(out, results, body, donors),
        )
        meta["routes"] = font.build(out, args.base, body, results)
        if args.verify:
            meta["verification"] = font.compare(args.verify, body, results)
    print(
        "Assembled",
        len(results),
        "figures",
        dict(counts),
        "proposals",
        meta["proposed"],
    )
    if args.verify:
        print("Differences", len(meta["verification"]["different"]))
    failed = (
        counts["hold"]
        or (not restrict and meta["outside"])
        or (args.verify and meta["verification"]["different"])
    )
    return int(args.strict and bool(failed))
