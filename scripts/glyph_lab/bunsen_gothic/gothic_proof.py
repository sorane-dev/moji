"""Build a standalone comparison and review page with exact MJ and GJ glyphs."""

from __future__ import annotations

import argparse
import base64
import io
import json
from collections import defaultdict
from contextlib import ExitStack
from pathlib import Path

import numpy as np
from fontTools.subset import Options, Subsetter
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._c_m_a_p import CmapSubtable

if __package__:
    from .audit_gothic import CASES, read_cases
    from .classify_ipamj import build_reach
    from .gothic_data import ROOT, digest
    from .gothic_diacritics import alphabet
    from .gothic_feedback import SCHEMA, decisions
    from .gothic_screen import columns, read_screen, screen_ids
    from .gothic_sources import Sources
else:
    from audit_gothic import CASES, read_cases
    from classify_ipamj import build_reach
    from gothic_data import ROOT, digest
    from gothic_diacritics import alphabet
    from gothic_feedback import SCHEMA, decisions
    from gothic_screen import columns, read_screen, screen_ids
    from gothic_sources import Sources

TEMPLATE = Path(__file__).with_suffix(".html")
PRIVATE = 0xF0000
# Six severe losses and six previously unresolved forms. Use outline IDs even
# when the character also has an ordinary spelling with another default glyph.
FOCUS = (
    9463,
    39168,
    57886,
    7274,
    48250,
    9184,
    21004,
    61355,
    35622,
    48543,
    36419,
    59298,
)


def subset(path, face, ids, family):
    """Renumber private display characters after subsetting and check the decoded font."""
    if not ids or len(ids) > 0xFFFE or len(set(ids)) != len(ids):
        raise ValueError("Expected distinct glyphs fitting in plane 15")
    with TTFont(path, fontNumber=face, lazy=True, recalcTimestamp=False) as font:
        if min(ids) < 1 or max(ids) >= len(font.getGlyphOrder()):
            raise ValueError("Proof GID out of range")
        table = CmapSubtable.newSubtable(12)
        table.platformID, table.platEncID, table.language = 3, 10, 0
        table.cmap = {PRIVATE + j: font.getGlyphName(i) for j, i in enumerate(ids)}
        font["cmap"].tables = [table]
        for record in font["name"].names:
            if record.nameID in (1, 3, 4, 6, 16, 21, 25):
                record.string = family.encode(record.getEncoding())
        options = Options()
        options.hinting = False
        options.layout_features = []
        options.name_IDs = [0, 1, 2, 3, 4, 5, 6, 8, 9, 13, 14]
        options.drop_tables += ["GSUB", "GPOS", "GDEF", "BASE"]
        sub = Subsetter(options=options)
        sub.populate(unicodes=table.cmap.keys())
        sub.subset(font)
        expected = {PRIVATE + j: sub.glyph_index_map[i] for j, i in enumerate(ids)}
        out = io.BytesIO()
        font.flavor = "woff2"
        font.save(out)
        variable = "fvar" in font
    blob = out.getvalue()
    with TTFont(io.BytesIO(blob)) as decoded:
        actual = {
            cp: decoded.getGlyphID(name) for cp, name in decoded.getBestCmap().items()
        }
        if (
            not blob.startswith(b"wOF2")
            or actual != expected
            or (variable and "gvar" not in decoded)
        ):
            raise ValueError("Proof WOFF2 lost glyphs or weight variations")
    return blob


def priority(values, limit):
    """Show large present losses as well as letters that got worse individually."""
    keys = columns()
    risks = {}
    for size in (32, 64, 16):
        indexes = [
            j
            for j, key in enumerate(keys)
            if key.startswith("candidate_") and f"_{size}_" in key
        ]
        old = [keys.index(keys[j].replace("candidate_", "base_")) for j in indexes]
        now = values[:, indexes]
        counts = [np.maximum(0, now - values[:, old]).sum(axis=1), now.sum(axis=1)]
        for j in range(2):
            for k in np.argsort(-counts[j], kind="stable")[:limit]:
                if counts[j][k]:
                    risks.setdefault(int(values[k, 0]), []).append(
                        f"{size}px" + (" 増加" if j == 0 else " 残存")
                    )
    return risks


def sampled(ids, limit):
    """Cover the whole list, including its last GID, without changing proof order."""
    if limit is None or limit >= len(ids):
        return set(ids)
    if limit < 1:
        raise ValueError("Expected a positive edit sample")
    return {ids[i] for i in np.linspace(0, len(ids) - 1, limit, dtype=int)}


def edited_gids(path, fonts, limit=None, retained=()):
    """Only flag a repair as present when the proof contains the actual outlines."""
    data = json.loads(path.read_text())
    index = data["index"]
    patch = path.with_name("corrected.ttf")
    ids = data["gids"]
    if (
        type(index) is not int
        or index not in (0, 1)
        or not ids
        or len(set(ids)) != len(ids)
        or data["subset"] != digest(patch)
    ):
        raise ValueError("Unverified correction list")
    full = fonts[index]
    chosen = sampled(ids, limit)
    with TTFont(patch, lazy=True) as sub:
        if len(sub.getGlyphOrder()) != len(ids) + 1:
            raise ValueError("Incomplete correction list")
        for j, i in enumerate(ids, 1):
            if type(i) is not int or not 0 < i < len(full.getGlyphOrder()):
                raise ValueError("Invalid correction GID")
            if i not in chosen and (index, i) not in retained:
                continue
            a, b = full.getGlyphName(i), sub.getGlyphName(j)
            x, y = full["glyf"][a], sub["glyf"][b]
            if (
                x.endPtsOfContours != y.endPtsOfContours
                or x.flags != y.flags
                or x.coordinates != y.coordinates
                or full["hmtx"][a] != sub["hmtx"][b]
                or full["gvar"].variations[a] != sub["gvar"].variations[b]
            ):
                raise ValueError(f"Proof lacks claimed correction at GID {i}")
            yield index, i


def collect(args, plan, values, fonts, hashes):
    labels = defaultdict(list)
    counts = [len(t.getGlyphOrder()) for t in fonts]
    for path in args.follow_up:
        for key, row in decisions(path, counts, base=hashes["base"]).items():
            if row["verdict"] == "fix":
                labels[key].append("再確認")
    for i in FOCUS:
        labels[0, i].append("重点")
    sequences = {}
    for i, name, codes in read_cases(CASES):
        if fonts[0].getGlyphName(i) != name:
            raise ValueError("Unexpected regression glyph")
        labels[0, i].append("回帰検査")
        sequences[0, i] = codes
    for i, tags in priority(values, args.limit).items():
        labels[0, i].extend(tags)
    for i, (kind, _) in plan.items():
        if kind in ("kana", "ipa"):
            labels[0, i].append("変体仮名" if kind == "kana" else "IPAex別字形")
    for i in sorted(alphabet(args.proto)):
        labels[0, i].append("欧文・記号")
    for i in args.gids:
        if not 0 < i < counts[0]:
            raise ValueError("Additional proof GID out of range")
        labels[0, i].append("追加校正")
    for path in args.edits:
        for index, i in edited_gids(path, fonts, args.edits_limit, labels):
            labels[index, i].append("GJ補正" if index else "本文補正")
    for face, font in enumerate(fonts):
        for seq, i in sorted(
            build_reach(font).items(),
            key=lambda kv: (kv[0][0] >= 0xF0000, len(kv[0]), kv[0]),
        ):
            if (face, i) in labels:
                sequences.setdefault((face, i), seq)
    glyphs = {
        int(row[0]): row[1:].tolist() for row in values if (0, int(row[0])) in labels
    }
    ids = [[], []]
    entries = []
    for (face, i), tags in labels.items():
        entries.append(
            {
                "face": face,
                "gid": i,
                "name": fonts[face].getGlyphName(i),
                "codes": sequences.get((face, i), ()),
                "tags": list(dict.fromkeys(tags)),
                "character": PRIVATE + len(ids[face]),
                "stats": None if face else glyphs.get(i),
            }
        )
        ids[face].append(i)
    return entries, ids


def encoded(data):
    """Make a non-executable data block, including strings that look like markup."""
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace(
        "<", r"\u003c"
    )


def earlier(entries, current, previous):
    """Both sets of count columns must refer to the same original and release."""
    start = columns().index("candidate_300_16_lost")
    if current.shape != previous.shape or not np.array_equal(
        current[:, :start], previous[:, :start]
    ):
        raise ValueError("Inconsistent earlier screen")
    index = {int(r[0]): j for j, r in enumerate(previous)}
    for row in entries:
        if row["stats"] is not None:
            row["earlier"] = previous[index[row["gid"]], start:].tolist()


def run(args):
    if args.out.suffix.lower() != ".html" or args.out.exists():
        raise ValueError("Use a new .html file")
    src = Sources(args.proto)
    paths = {"source": src.mj, "base": args.base, "candidate": args.font}
    hashes = {k: digest(p) for k, p in paths.items()}
    plan = src.plan()
    summary, values = read_screen(args.screen, screen_ids(plan), hashes)
    if args.previous:
        paths["previous"] = args.previous
        hashes["previous"] = digest(args.previous)
        _, previous = read_screen(
            args.previous_screen,
            screen_ids(plan),
            {
                "base": hashes["base"],
                "candidate": hashes["previous"],
                "source": hashes["source"],
            },
        )
    with ExitStack() as stack:

        def opened(path, index):
            return stack.enter_context(TTFont(path, fontNumber=index, lazy=True))

        fonts = [opened(args.font, i) for i in (0, 1)]
        version = opened(args.base, 0)["name"].getDebugName(5)
        for index, f in enumerate(fonts):
            if opened(args.base, index).getGlyphOrder() != f.getGlyphOrder():
                raise ValueError("Changed collection order")
            if (
                args.previous
                and opened(args.previous, index).getGlyphOrder() != f.getGlyphOrder()
            ):
                raise ValueError("Incorrect earlier proof order")
        if opened(src.mj, 0).getGlyphOrder() != fonts[0].getGlyphOrder():
            raise ValueError("IPAmj order differs")
        entries, ids = collect(args, plan, values, fonts, hashes)
        if args.previous:
            earlier(entries, values, previous)
    css = []
    for index, group in enumerate(ids):
        if not group:
            continue
        for key, path in paths.items():
            if key == "source" and index:
                continue
            family = key + str(index)
            blob = subset(path, index, group, "BunsenProof" + family)
            data = base64.b64encode(blob).decode("ascii")
            css.append(
                "@font-face{font-family:"
                + family
                + ";src:url(data:font/woff2;base64,"
                + data
                + ") format('woff2');font-weight:"
                + ("400" if key == "source" else "300 700")
                + ";font-display:block}"
            )
    model = {
        "schema": SCHEMA,
        **hashes,
        "version": version,
        "sample": summary["sample"],
        "rows": entries,
    }
    template = TEMPLATE.read_text(encoding="utf-8")
    if template.count("/*FONTS*/") != 1 or template.count("/*DATA*/") != 1:
        raise ValueError("Missing proof template placeholders")
    text = template.replace("/*FONTS*/", "\n".join(css)).replace(
        "/*DATA*/", encoded(model)
    )
    if any(digest(p) != hashes[k] for k, p in paths.items()):
        raise ValueError("Input changed while generating proof")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8") as stream:
        stream.write(text)
    print(
        args.out, "MJ", len(ids[0]), "GJ", len(ids[1]), "bytes", args.out.stat().st_size
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("font", type=Path)
    p.add_argument("--base", type=Path, required=True)
    p.add_argument("--proto", type=Path, default=ROOT)
    p.add_argument("--screen", type=Path, required=True)
    p.add_argument(
        "--previous", type=Path, help="Earlier QA collection for direct comparison"
    )
    p.add_argument(
        "--previous-screen",
        type=Path,
        help="Verified earlier results against the same release",
    )
    p.add_argument(
        "--edits-limit",
        type=int,
        help="Sample each patch in addition to the priority GIDs",
    )
    p.add_argument(
        "--gids", type=int, nargs="+", default=[], help="Additional MJ GIDs to proof"
    )
    p.add_argument(
        "--edits", type=Path, action="append", default=[], help="Optional edits.json"
    )
    p.add_argument(
        "--follow-up",
        type=Path,
        action="append",
        default=[],
        help="Queue earlier fixes for a new review",
    )
    p.add_argument(
        "--limit",
        type=int,
        default=64,
        help="Highest per-size warning counts per category",
    )
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    if bool(args.previous) != bool(args.previous_screen):
        p.error("Use --previous and --previous-screen together")
    if args.edits_limit is not None and args.edits_limit < 1:
        p.error("Use a positive --edits-limit")
    if args.limit < 1:
        p.error("Positive --limit required")
    run(args)


if __name__ == "__main__":
    main()
