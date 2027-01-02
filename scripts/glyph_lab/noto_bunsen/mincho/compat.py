"""Optional MJ face with different defaults and identical variation sequences.

The override table contains only registered character identifiers. Look up the
two actual glyphs inside this build, independent of either font's GID order.
"""

from __future__ import annotations

from fontTools.fontBuilder import FontBuilder
from fontTools.ttLib import TTFont
from noto_parts import check, sha

from ..repertoire import fingerprint, mapping, read_ivs
from . import build
from .sources import rows

FONT = "BunsenMinchoOFL-Compat-Regular.ttf"
HASH = "2f2a742642cc0826c3fced54805639d81ab4855860057be834d31ffd836b2c1e"


def defaults(keys, sequences):
    inv = {(k[0], ident): k for k, ident in sequences.items()}
    changed = {}
    for row in rows("compatibility.tsv"):
        cp = ord(row["char"])
        current, target = (keys[inv[cp, row[field]]] for field in ("jis", "compatible"))
        check(
            (cp,) not in changed and current != target and keys[cp,] == current,
            "Incorrect default pair",
        )
        changed[cp,] = target
    check(len(changed) == 122, "Unexpected MJ default count")
    return keys | changed


def write(font, plan, sequences, path):
    keys = defaults(plan.keys, sequences)
    fb = FontBuilder(font=font)
    main = {k[0]: n for k, n in keys.items() if len(k) == 1}
    variants = [(*k, n) for k, n in sorted(keys.items()) if len(k) == 2]
    fb.setupCharacterMap(main, uvs=variants)
    fb.setupNameTable(build.names(0, compatible=True), mac=False)
    fb.save(path)


def verify(out, folder):
    path = out / FONT
    with (
        TTFont(out / build.FONT, fontNumber=0, lazy=True) as base,
        TTFont(path, lazy=True, checkChecksums=2) as font,
    ):
        for table in font.reader.tables:
            data = font.reader[table]
            if table not in ("head", "cmap", "name"):
                check(
                    data == base.reader[table], f"Changed compatibility table {table}"
                )
        check(
            font["name"].getDebugName(6) == build.names(0, compatible=True)[6],
            "MJ compat name",
        )

        def gids(f):
            return {k: f.getGlyphID(n) for k, n in mapping(f).items()}

        keys = gids(font)
        check(
            keys == defaults(gids(base), read_ivs(folder / "IVD_Sequences.txt")),
            "Incorrect MJ compat GIDs",
        )
        check(fingerprint(keys) == HASH, "Changed compatibility aliases")
    return {
        "filename": FONT,
        "sha256": sha(path),
        "alias_sha256": HASH,
        "changed_defaults": 122,
    }
