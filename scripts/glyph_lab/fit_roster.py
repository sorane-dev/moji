"""Join released Mincho faces and the fit/gap audit by character sequence.

Only the GIDs in the *reference* font have the same meaning as those in
Duo. Match Pan-CJK by cmap / format 14. Keep unpaired records visible.
"""

import argparse
import csv
from collections import Counter, defaultdict
from contextlib import ExitStack
from pathlib import Path

from fontTools.ttLib import TTFont

from pan_plan import FILES, digest, reach, read, store, vertical

PIN = {
    "ipamjm.ttf": FILES["mj"][1],
    "acgjm.ttf": FILES["gj"][1],
    "duo.otc": "3dc1e10535abd1b5aa540e490984efefe68965a4354497f2defa119af7eca4e0",
    "pan.otc": "672bcc8225d1f59952c27d6921fbd377cf7fb89fbebc2dcbe004a9906446fb53",
    "prior.otc": "e48cf5384fd91d24c53c97a746d07c6df0408c776b4b2b9084f9af4f7b283be5",
}
SPACES = ({1, 2, 3, 217, 407, 1590, 1591, 1592, 1593, 1594}, {1})
PAN_SPACES = ({1, 215, 280}, {1})
COUNTS = ((61360, 65471), (9422, 9422))


def require(cond, msg):
    if not cond:
        raise ValueError(msg)


def identities(shared, other):
    """A many-to-one cmap must agree on all aliases, in both directions."""
    pairs, reverse = {}, {}
    for codes, gid in shared.items():
        if codes not in other:
            continue
        k = other[codes]
        require(
            pairs.setdefault(gid, k) == k and reverse.setdefault(k, gid) == gid,
            f"ambiguous glyph mapping {codes}",
        )
    return pairs


def vertical_pairs(matches, original, target):
    """Only pair separate vertical glyphs with an unambiguous common base."""
    links = defaultdict(set)
    seen = defaultdict(set)
    used = set(matches.values())
    for base, gid in original.items():
        k = target.get(matches.get(base))
        if k and k not in used and gid not in matches:
            links[gid].add(k)
            seen[k].add(gid)
    return {a: b for a, choices in links.items() if len(choices) == 1 for b in choices if len(seen[b]) == 1}


def audit_rows(directory):
    kinds = read(directory / "meta.json")["dicts"]["match_kinds"]
    out = {}
    with (directory / "index.tsv").open(encoding="utf-8") as f:
        for v in csv.DictReader(f, delimiter="\t"):
            face, gid = int(v["src"]), int(v["gid"])
            require(face in (0, 1) and (face, gid) not in out, "wrong or repeated audit row")
            out[face, gid] = (v["ref_diff"] or v["kage"], v["kage"], kinds[int(v["mk"])])
    return out


def encode(codes):
    return [" ".join(f"{c:04X}" for c in s) for s in sorted(codes)]


def mapping(directory, part, audit):
    with ExitStack() as stack:

        def face(name, index=part):
            return stack.enter_context(TTFont(directory / name, lazy=True, fontNumber=index))

        ref = face(("ipamjm.ttf", "acgjm.ttf")[part], -1)
        duo, pan, prior = [face(k + ".otc") for k in ("duo", "pan", "prior")]
        rm, dm, pm, old = [reach(f) for f in (ref, duo, pan, prior)]
        require(
            all(dm.get(k) == g for k, g in rm.items()) and len(dm) - len(rm) == (8 if not part else 0),
            "Duo must preserve the reference cmap",
        )
        require(old == pm and vertical(pan) == vertical(prior), "different Pan-CJK repertoires")
        require(vertical(ref) == vertical(duo), "different Duo vertical layout")
        for f in (duo, pan, prior):
            (axis,) = f["fvar"].axes
            require(
                (axis.axisTag, axis.minValue, axis.defaultValue, axis.maxValue) == ("wght", 300, 400, 700),
                "different weight axis",
            )
        if part == 1:
            require(dm == pm and set(duo.reader.keys()) == set(pan.reader.keys()), "wrong shared GJ face")
            for tag in duo.reader.keys():
                left, right = duo.reader[tag], pan.reader[tag]
                # Duo preserves the standalone checksum for exact OTF recovery.
                # An OTC reader ignores head.checkSumAdjustment (bytes 8..11).
                if tag == "head":
                    left, right = left[:8] + left[12:], right[:8] + right[12:]
                require(left == right, f"changed shared GJ table {tag}")
        nr, nk = COUNTS[part]
        require(
            [f["maxp"].numGlyphs for f in (ref, duo, pan, prior)] == [nr, nr, nk, nk], "wrong face size"
        )
        pairs = identities(dm, pm)
        verticals = vertical_pairs(pairs, vertical(duo), vertical(pan))
        used = set(pairs.values()) | set(verticals.values())
        by_d, by_p = defaultdict(list), defaultdict(list)
        for seq, g in dm.items():
            by_d[g].append(seq)
        for seq, g in pm.items():
            by_p[g].append(seq)
        rows = []
        for gid in range(1, nr):
            if gid in SPACES[part]:
                continue
            name = ref.getGlyphName(gid)
            k = pairs.get(gid, verticals.get(gid, 0))
            key = ""
            if gid in pairs:
                label, key, kind = audit.pop((part, gid))
                require(label.lower() == name.lower(), f"audit mismatch {part}/{gid}: {name} vs {label}")
                mode = {"ai_jgj_high": "ai", "ai_jgj_review": "review"}.get(kind, "common")
            else:
                mode = "vertical" if k else "duo"
            # Keep explicit aliases for search. Do not treat an unencoded alternate as a base.
            rows.append([part, gid, k, name.upper(), encode(by_d[gid]), key, mode])
        for gid in range(1, nk):
            if gid not in used and gid not in PAN_SPACES[part]:
                require(part == 0, "unexpected extra GJ")
                rows.append([part, 0, gid, "PAN-" + str(gid), encode(by_p[gid]), "", "pan"])
        return rows


def generate(fonts, audit, output):
    for path, token in PIN.items():
        require(digest(fonts / path) == token, "unexpected font " + path)
    source = audit_rows(audit)
    rows = mapping(fonts, 0, source) + mapping(fonts, 1, source)
    require(set(source) == {(1, 1)}, "missed audit entries")
    stats = Counter((r[0], r[6]) for r in rows)
    require(
        stats[(0, "common")] == 60783
        and stats[(1, "common")] == 6714
        and stats[(1, "ai")] == 2689
        and stats[(1, "review")] == 17,
        "unexpected audit scope",
    )
    for part, (a, b) in enumerate(COUNTS):
        for position, total, blank in ((1, a, SPACES[part]), (2, b, PAN_SPACES[part])):
            actual = [r[position] for r in rows if r[0] == part and r[position]]
            require(sorted(actual) == sorted(set(range(1, total)) - blank), "missing or repeated GIDs")
    output.mkdir(exist_ok=True, parents=True)
    store(
        output / "roster.json",
        {"version": 1, "fonts": PIN, "index": digest(audit / "index.tsv"), "rows": rows},
    )
    (output / "pairs.txt").write_text("".join(f"{g} {d} {k}\n" for g, d, k, *_ in rows), encoding="ascii")
    print(len(rows), stats, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("fonts", "audit", "output"):
        p.add_argument(key, type=Path)
    generate(**vars(p.parse_args()))
