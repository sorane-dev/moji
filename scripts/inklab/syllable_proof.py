"""Round-trip every GID in the product OTF and exercise shaping semantics."""

from argparse import ArgumentParser
from base64 import b64encode, b64decode
from pathlib import Path
from tempfile import TemporaryDirectory
import unicodedata as ud

import numpy as np
from fontTools.ttLib import TTFont
import uharfbuzz as hb

from elastic_curves import Convert
from family_port import KIT
from design_kit import read_book, load
from kana_data import PANEL, index, positions, read
from kana_fit import cubic
from marks_data import VOICED
from panel_context import PLATES, write
from print_data import Face
from metrics import topology
from sources import ROOT, hash_of
from syllables import FOLDER
from syllable_font import extras
from verify_field import browser
from verify_syllables import connect


PROOF = """
async ([raw,settings,part])=>{
 const letters=packed.samples.both;
 function encode(a){let s="";for(let j=0;j<a.length;j+=8192)s+=String.fromCharCode(...a.subarray(j,j+8192));return btoa(s)}
 const obs=Object.fromEntries(partition(Uint8Array.from(atob(raw),c=>c.charCodeAt(0)),16384).map((x,j)=>[letters[j],x]));
 const hand=prepareHand(packed,studio,obs);
 const imports=part?await importedPaths(packed.font,part):null;
 const edition=generatePage(packed,studio,hand,settings,imports);
 const result=await edition.font();
 const face=new FontFace("Test",result.bytes);
 await face.load();
 const x=[],slots=[],flags=[];
 for(const row of [...result.rows,...result.imports]){
   slots.push([row.c,row.r,row.b??null]);
   x.push(...row.x);
   if(row.mark?.stage||row.clipped)flags.push([row.c,row.mark?.stage??"bound"]);
 }
 return {otf:encode(result.bytes),slots,flags,retained:result.retained,
     points:encode(new Uint8Array(Float64Array.from(x).buffer)),template:packed.font.cmap,
     hidden:packed.font.hidden,imports:result.imports.length};
}
"""


def substitution(blob, table):
    face = hb.Font(hb.Face(blob))

    def ids(text, vertical=False, settings=None):
        buf = hb.Buffer()
        buf.add_str(text)
        buf.direction = "ttb" if vertical else "ltr"
        buf.script = "kana"
        buf.language = "ja"
        hb.shape(face, buf, settings or {})
        assert all((-q.y_advance if vertical else q.x_advance) == 1000 for q in buf.glyph_positions)
        return [q.codepoint for q in buf.glyph_infos]

    seen = 0
    for c in VOICED + "ゞヾ":
        s = ud.normalize("NFD", c)
        assert ids(s) == ids(c) and len(ids(c)) == 1
        seen += 1
    for c in extras():
        assert len(ids(c)) == 1
    for i, (rule, c, *args) in enumerate(table["hidden"]):
        j = i + len(table["template"]) + 2
        if rule == "alt":
            from kana_fit import KANA

            tag = f"cv{KANA.index(c) + 1:02}"
            assert ids(c, False, {tag: args[0]}) == [j]
        else:
            assert ids(c, rule in ["vert", "seqVert"]) == [j], (c, rule, ids(c, True), j)
    return seen + len(table["hidden"])


def check(blob, table, path):
    path.write_bytes(blob)
    padded = blob + b"\0" * (-len(blob) % 4)
    assert int(np.frombuffer(padded, ">u4").sum(dtype=np.uint64)) % 2**32 == 0xB1B0AFBA
    f = TTFont(path, checkChecksums=2)
    assert len(f.getBestCmap()) == 1 + len(table["template"]) + table["imports"]
    assert len(f.getGlyphOrder()) == len(table["slots"]) + 2
    checks = substitution(blob, table)
    pens = f.getGlyphSet()
    reference = np.frombuffer(b64decode(table["points"]), "<f8")
    cursor = 0
    face = Face(path)
    mismatch = []
    errors = []
    for i, (c, r, b) in enumerate(table["slots"]):
        gid = i + 2
        name = f.getGlyphName(gid)
        obj = Convert(pens, 0.128, 0.128 * 880)
        pens[name].draw(obj)
        if c == "　":
            assert len(obj.loops) == 0
            continue
        x, loops = cubic(obj.loops)
        assert r == loops, (i, c, r, loops)
        errors.append(abs(reference[cursor : cursor + x.size] - x.ravel()).max())
        cursor += x.size
        if c in "\u3099\u309a":
            continue
        image = face.draw_gid(gid)
        assert image is not None and image.max() > 32, (c, gid)
        if b is not None:
            a, h = topology(image >= 128)
            if (a, h) != (b, len(r) - b):
                mismatch.append([c, gid, b, len(r) - b, a, h])
    assert cursor == len(reference)
    assert max(errors) < 1e-6, max(errors)
    out = dict(
        bytes=len(blob),
        name=f["name"].getDebugName(6),
        cmap=len(f.getBestCmap()),
        glyphs=len(f.getGlyphOrder()),
        substitutions=checks,
        coords=len(reference),
        error=float(max(errors)),
        flags=table["flags"],
        repeated=table["retained"],
        raster=mismatch,
        sha=hash_of(path),
    )
    f.close()
    return out


def example(kind):
    _, book, _ = load(KIT)
    pairs = read_book(book, "mincho")
    marks = "朝機土き"
    if kind == 0:
        return dict(
            format="ink-lab-curves/1",
            style="mincho",
            rows=[dict(cp=ord(c), points=pairs[c].ravel().tolist()) for c in marks],
        )
    return dict(
        format="ink-lab-family/1",
        stamp=hash_of(KIT / "config.json"),
        config=dict(style="mincho", imported=[]),
        positions=[[c, pairs[c][:, :2].ravel().tolist()] for c in marks],
    )


def audit(page, root, splits, tmp):
    all_ink = read(root)
    report = {}
    for split in splits:
        for j, i in enumerate(positions(split)):
            n = PANEL[split][j]
            raw = b64encode(all_ink[i, index(PLATES["both"])].tobytes()).decode()
            doc = example(j) if split == "test" and j < 2 else None
            print(n, flush=True)
            table = page.evaluate(PROOF, [raw, {}, doc])
            assert table["imports"] == (3 if doc else 0)
            report[n] = out = check(b64decode(table["otf"]), table, tmp / "draft.otf")
            print(
                out["glyphs"],
                out["error"],
                out["substitutions"],
                len(out["flags"]),
                out["repeated"],
                len(out["raster"]),
                out["raster"][:5],
                flush=True,
            )
    return report


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--page", type=Path, default=ROOT / FOLDER / "syllables.html")
    p.add_argument("--chrome", default="/usr/bin/google-chrome")
    p.add_argument("--split", choices=["val", "test", "final"], nargs="+", default=["test"])
    a = p.parse_args()
    with TemporaryDirectory() as directory, browser(a.chrome) as b:
        tmp = Path(directory)
        html = tmp / "study.html"
        html.write_bytes(a.page.read_bytes())
        q = b.new_page()
        errors = connect(q, html)
        report = audit(q, a.root, a.split, tmp)
        assert not errors, errors
        write(a.root / FOLDER / "fonts.json", dict(page=hash_of(html), report=report))
