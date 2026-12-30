"""Obtain target keys from the OFL edition, Unicode and the project's PUP ledger.

The IPA-based RC is only opened in a separate, read-only comparison after
planning/building.  Alias groups are as important as the encoded keys.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from fontTools.ttLib import TTFont

from noto_parts import check, sha, unicode_map
from pan_registry import IVD_SHA

KAGE = {
    "Sans": (
        "Gothic",
        "fbb208ca18faee24dd9d110c9c33562dfb5bd5d222eea3595c9e122865bca1e6",
    ),
    "Serif": (
        "Mincho",
        "2a1140c84ea1b34a034e412e2353cdd3c4ee10067a55adff09f9f9d5348445ad",
    ),
}
# Apple Japanese grouping and variant hints. No glyph data in these constants.
# https://unicode.org/Public/MAPPINGS/VENDORS/APPLE/JAPANESE.TXT
HINTS = (0xF860, 0xF861, 0xF862, 0xF87A, 0xF87F)
TAG = "0.14.0"
FACES = ("MJ", "GJ")


def sequence(k):
    return " ".join(f"U+{c:04X}" for c in k)


def mapping(font):
    return {(cp,): n for cp, n in font.getBestCmap().items()} | unicode_map(font)


def aliases(m):
    result = defaultdict(list)
    for seq, name in sorted(m.items()):
        result[name].append(seq)
    return dict(result)


def equivalent(a, b):
    """Same domain and same equivalence relation, independent of GIDs."""
    check(
        a.keys() == b.keys(),
        f"Missing {len(a.keys() - b.keys())}, extra {len(b.keys() - a.keys())} keys",
    )
    fwd, rev = {}, {}
    for k, x in a.items():
        y = b[k]
        if fwd.setdefault(x, y) != y or rev.setdefault(y, x) != x:
            raise ValueError(f"Alias changed at {sequence(k)}")


def fingerprint(m):
    # Make the digest independent of the font's glyph order and names.
    h = hashlib.sha256()
    for keys in sorted(aliases(m).values()):
        h.update(("|".join(map(sequence, keys)) + "\n").encode("ascii"))
    return h.hexdigest()


def read_ivs(path):
    check(sha(path) == IVD_SHA, "Expected IVD 2026-08-03")
    approved = {}
    for line in path.read_text(encoding="utf8").splitlines():
        t = line.partition("#")[0].strip()
        if not t:
            continue
        seq, group, label = map(str.strip, t.split(";"))
        if group == "Moji_Joho" or (group, label) == ("Hanyo-Denshi", "JB1908"):
            pair = tuple(int(c, 16) for c in seq.split())
            check(pair not in approved, "Overlapping IVD records")
            approved[pair] = label
    check(
        len(approved) == 11393 and approved[0x51DE, 0xE0105] == "JB1908",
        "Unexpected IVD",
    )
    return approved


def decode(text):
    check(text.startswith("U+"), "Expected Unicode notation")
    return int(text.removeprefix("U+"), 16)


def read_pairs(payload):
    """Use only the two scalars and PUP number. No source glyph names or metrics."""
    pairs = {}
    for r in json.loads(payload)["combining_pup"]:
        seq = (decode(r["ucs1"]), decode(r["ucs2"]))
        cp = decode(r["pup"])
        check(seq not in pairs, "Duplicate combining sequence")
        pairs[seq] = cp
    check(
        len(pairs) == 202 and set(pairs.values()) == set(range(0x10022A, 0x1002F4)),
        "PUP range",
    )
    return pairs


def plan(kmj, kgj, ivs, svs, pairs, style):
    mj = {(cp,): n for cp, n in kmj.getBestCmap().items()}
    gj = {(cp,): n for cp, n in kgj.getBestCmap().items()}
    u = unicode_map(kmj)
    # Only the standardized CJK variants shared by both sets.
    uv = {k: u[k] for k in u.keys() & svs if k[1] < 0xE0100}
    check(len(uv) == 89 and set(ivs) <= u.keys(), "Unknown variation set")
    mj.update(uv)
    mj.update({k: u[k] for k in ivs})
    for cp in pairs.values():
        check((cp,) not in mj and (cp,) in gj, "Combining PUP face changed")
        if style == "Serif":
            gj.pop((cp,))
        mj[cp,] = f"pup{cp:X}"
    for cp in HINTS:
        check((cp,) not in mj, "Hint already encoded")
        mj[cp,] = f"hint{cp:X}"
    # Published Gothic also accepts all combining PUP characters via the GJ face.
    shared = {(p,) for p in pairs.values()} if style == "Sans" else set()
    check(
        mj.keys() & gj.keys() == {(32,), (160,)} | shared,
        "Unexpected cross-face overlap",
    )
    check((len(mj), len(gj)) == (76474, 9422 + len(shared)), "Wrong input count")
    check(
        (len(set(mj.values())), len(set(gj.values()))) == (60993, 9421 + len(shared)),
        "Alias count",
    )
    return mj, gj


class Baseline:
    def __init__(self, directory: Path, style: str):
        name, digest = KAGE[style]
        self.style = style
        self.family = f"BunsenKAGE{name}"
        root = f"{self.family}-v{TAG}"
        self.path = directory / (root + ".zip")
        check(sha(self.path) == digest, f"Expected OFL release {root}")
        with ZipFile(self.path) as z:
            self.data = z.read(f"{root}/{self.family}-VF.otc")
            self.pairs = read_pairs(z.read(root + "/DATA/backward-compat-pup.json"))
            self.notices = {
                p.removeprefix(root + "/"): z.read(p)
                for p in z.namelist()
                if p in (root + "/NOTICE.txt", root + "/OFL.txt")
                or p.startswith(root + "/LICENSES/")
            }
        self.mj, self.gj = [
            TTFont(BytesIO(self.data), fontNumber=i, lazy=True, recalcTimestamp=False)
            for i in range(2)
        ]
        check(
            self.mj["head"].unitsPerEm == self.gj["head"].unitsPerEm == 4096,
            "Unexpected UPM",
        )

    def target(self, ivd, noto):
        return plan(
            self.mj,
            self.gj,
            read_ivs(ivd),
            set(unicode_map(noto)),
            self.pairs,
            self.style,
        )
