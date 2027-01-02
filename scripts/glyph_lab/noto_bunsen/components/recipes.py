"""Project exact, unmoved CFF replacements to the Mincho parts manifest.

No scaler is inferred from outlines in another family. Return no proposal
when even one side cannot be traced to complete curves in the pinned TTC.
"""

from ..mincho import regional

FIELDS = (
    "keys",
    "slot",
    "donor",
    "region",
    "cid",
    "rings",
    "x",
    "y",
    "axis",
    "knots",
    "dx",
    "dy",
    "version",
)


def key(codes):
    return "+".join(f"{cp:X}" for cp in codes)


def equivalent(s, t):
    return s.key == t.key and s.offset == t.offset


def exchange_rows(label, body, donors, detail):
    row = body.entries[label]
    source = body.layouts[label]
    current = row["sequence"].split()
    if not current or not row["inputs"] or not source.split:
        return []
    # A CFF source is immutable. Reusing a proper subset of the old base
    # can keep the right-hand side bit-for-bit identical through the change.
    first = detail["donor"]
    right = source.pieces[1]
    match = []
    for name, part in donors.layouts.items():
        cid = donors.entries[name]["cid"]
        if cid and part.split and equivalent(part.pieces[1], right) and name != first:
            match.append((ord(cid[0]) != int(current[0].removeprefix("U+"), 16), name))
    if not match:
        return []
    keys = "|".join(key(codes) for codes in row["inputs"])
    result = []
    for i, item in enumerate((first, min(match)[1])):
        part = donors.layouts[item].pieces[i]
        char, region, cid = donors.entries[item]["cid"]
        indices = ",".join(str(j) for j in part.slots)
        result.append(
            [
                keys,
                str(i + 1),
                char,
                region,
                cid,
                indices,
                "0",
                "0",
                "-",
                "-",
                "0",
                "0",
                regional.CURRENT,
            ]
        )
    return result
