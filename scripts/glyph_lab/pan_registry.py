"""Audit the compiled MJ face against Unicode IVD records and GlyphWiki aliases.

The IVD is used as text metadata only. Resolve links from IVS keys and
Moji_Joho registrations without looking at any third-party glyphs. A direct
GlyphWiki sequence key is only diagnostic, not proof of the renderer's route.
"""

import argparse
from collections import Counter, defaultdict
from pathlib import Path

import freetype as ft
from fontTools.ttLib import TTFont
from pan_font import prefix
from pan_identical import compare
from pan_open import CANDIDATE, KAGE, verified
from pan_plan import digest, reach, read, store

IVD_SHA = "2b466659c2bfde1c52e60bd9fc883ab14dfa5c583df024b80352420265d2cd87"
DUMP_SHA = "a19d114f52c42d519487fbbefa981dba5570bba35f2fb55c4f3bbc167b1fc759"
LINK = "99:0:0:0:0:200:200:"


def registrations(lines, lookup):
    total, mapped = Counter(), Counter()
    labels = defaultdict(set)
    mj = {}
    unique = set()
    for raw in lines:
        text = raw.split("#", 1)[0].strip()
        if not text:
            continue
        key, collection, name = map(str.strip, text.split(";"))
        code = tuple(int(u, 16) for u in key.split())
        if len(code) != 2 or not 0xE0100 <= code[1] <= 0xE01EF:
            raise ValueError("unexpected selector")
        total[collection] += 1
        if code not in lookup or lookup[code] == 0:
            continue
        gid = lookup[code]
        mapped[collection] += 1
        labels[code].add((collection, name))
        unique.add(code)
        if collection == "Moji_Joho":
            if mj.setdefault(gid, name) != name:
                raise ValueError("different MJ identifiers share a glyph ID")
    if len(set(mj.values())) != len(mj):
        raise ValueError("one registered MJ uses several glyph IDs")
    return dict(total=total, mapped=mapped, sequences=len(unique), mj_gids=len(mj)), mj, labels


def links(dump, wanted):
    # Keep only the small set of relevant definitions. Re-scan on a new
    # link target instead of retaining hundreds of MB of unrelated glyphs.
    selected = {}
    pending = set(wanted)
    for _ in range(32):
        if not pending:
            break
        with dump.open("rb") as f:
            keys = {s.encode("ascii") for s in pending}
            for line in f:
                key = line.partition(b"|")[0].strip()
                if key in keys:
                    selected[key.decode()] = line.rsplit(b"|", 1)[1].strip().decode()
        pending = {
            v[len(LINK) :]
            for v in selected.values()
            if v.startswith(LINK) and "$" not in v and ":" not in v[len(LINK) :]
        } - selected.keys()
        pending -= wanted
        if pending:
            wanted = wanted | pending
    return selected


def follow(table, name):
    chain = [name]
    while name in table:
        body = table[name]
        if not body.startswith(LINK) or "$" in body or ":" in body[len(LINK) :]:
            return chain, body
        name = body[len(LINK) :]
        if name in chain:
            raise ValueError("cycle in GlyphWiki aliases")
        chain.append(name)
    return chain, None


def audit(root, ivd, dump):
    path = root / "pan/Mincho/fonts" / (prefix("Mincho", "MJ") + ".otf")
    info = read(path.with_suffix(".json"))
    variants = read(path.with_suffix(".variants.json"))
    plan = root / "pan/plan-MJ.json"
    if (
        info.get("edition") not in (KAGE, CANDIDATE)
        or info["plan"] != digest(plan)
        or info["sha"] != digest(path)
        or variants["font"] != info["sha"]
        or info["variable"]
        or info["sample"]
        or variants["collapsed"]
    ):
        raise ValueError("unverified regular")
    base = verified(root, info["edition"])["release"]
    if variants["reference"] != digest(base) or digest(ivd) != IVD_SHA or digest(dump) != DUMP_SHA:
        raise ValueError("unverified reference data")
    rows = read(plan)["rows"]
    with TTFont(path, lazy=True) as font:
        lookup = reach(font)
    if lookup != {tuple(k): row["gid"] for row in rows for k in row["codes"]}:
        raise ValueError("changed codepoints or UVS")
    stats, mj, labels = registrations(ivd.read_text(encoding="utf-8").splitlines(), lookup)
    if stats["mapped"]["Moji_Joho"] != stats["total"]["Moji_Joho"] or len(mj) != 11390:
        raise ValueError("incomplete MJ registrations")
    pairs = variants["same128"]
    gids = {gid for pair in pairs for gid in pair}
    by_gid = {}
    for gid in gids:
        keys = []
        if gid in mj:
            keys.append("jmj-" + mj[gid][2:])
        seqs = sorted(rows[gid]["codes"], key=lambda q: (-len(q), -q[-1]))
        keys.extend("-".join(f"u{n:04x}" for n in q) for q in seqs)
        by_gid[gid] = keys
    bodies = links(dump, {k for lst in by_gid.values() for k in lst})
    prev = ft.Face(str(base), index=0)
    face = ft.Face(str(path))
    issues = []
    counts = Counter()
    for left, right in pairs:

        def describe(gid, other):
            shared = {q[0] for q in rows[other]["codes"]}
            codes = [q for q in rows[gid]["codes"] if q[0] in shared]
            choices = by_gid[gid]
            chain, body = follow(bodies, next((k for k in choices if k in bodies), choices[0]))
            key = max(codes, key=lambda q: (("Moji_Joho", mj.get(gid)) in labels[tuple(q)], len(q), q[-1]))
            return dict(
                gid=gid, mj=mj.get(gid), key=key, labels=sorted(labels[tuple(key)]), chain=chain
            ), body

        a, ab = describe(left, right)
        b, bb = describe(right, left)
        if not ab or not bb:
            alias = "missing"
        elif a["chain"][-1] == b["chain"][-1]:
            alias = "same_definition"
        elif ab == bb:
            alias = "same_body"
        else:
            alias = "different"
        detail = compare(prev, face, left, right)
        both = bool(a["mj"] and b["mj"])
        counts[alias] += 1
        counts["two_registered"] += both
        counts["registered_alias"] += both and alias in ("same_definition", "same_body")
        counts["equal_original_ink"] += detail["before"][1] == 0
        counts["equal_original_binary"] += detail["before"][2] == 0
        counts["equal_new_ink"] += detail["after"][1] == 0
        issues.append(dict(a=a, b=b, alias=alias, comparison=detail))
    report = dict(
        font=info["sha"],
        plan=info["plan"],
        release=variants["reference"],
        ivd=IVD_SHA,
        dump=DUMP_SHA,
        registration=stats,
        counts=counts,
        pairs=issues,
    )
    store(path.with_suffix(".ivd.json"), report)
    print(info["edition"], stats, dict(counts), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("ivd", type=Path)
    p.add_argument("dump", type=Path)
    audit(**vars(p.parse_args()))
