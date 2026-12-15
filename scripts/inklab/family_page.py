"""A self-contained proof. Fit a new reference in the browser, use a new
arbitrary CFF from the component composer, or work with the entire study.
"""

from argparse import ArgumentParser
from base64 import b64encode
from io import BytesIO
import json
from pathlib import Path

from fontTools.ttLib import TTFont
import numpy as np
from cubic import build_otf
from design_kit import accepted, brief, pack, load, read_book, parameters, program, wasm
from family_port import KIT, Laws
from sources import ROOT, hash_of
from viewer import WEB, stylesheet

PAGE = KIT.parent / "family.html"


def pack_observations(net, book, style, imgs):
    glyphs = read_book(book, style)
    rows = net.reference([program(glyphs[c]) for c in book["ref"]], imgs)
    a = np.column_stack(
        [rows.letter, rows.p, rows.zero, rows.weight, rows.z, rows.effect.reshape(len(rows.p), -1)]
    )
    assert a.shape[1] == 95
    return pack(a.astype("<f4").tobytes())


def payload(kit):
    info, book, charts = load(kit)
    masks = json.loads((kit / "sheets.json").read_text())
    net = Laws(kit)
    matrix = {
        style: pack_observations(net, book, style, charts[info["anchors"][i]])
        for i, style in enumerate(["gothic", "mincho"])
    }
    weights = list(parameters(net))
    with TTFont(BytesIO(build_otf({}))) as seed:
        template = {
            k: b64encode(seed.getTableData(k)).decode("ascii")
            for k in ["head", "hhea", "maxp", "OS/2", "post", "vhea"]
        }
    return dict(
        net=pack(b"".join(x.tobytes() for _, _, x in weights)),
        layout=[[name, *dims] for name, dims, _ in weights],
        wasm=wasm(),
        credits={name: (kit / "licenses" / name).read_text() for name in info["licenses"]},
        info=info,
        book=book,
        chart=masks,
        observations=matrix,
        template=template,
        stamp=hash_of(kit / "config.json"),
        compatible=accepted(kit),
    )


def build(kit, out, core=False):
    bundle = payload(kit)
    review = kit / "review.json"
    if review.is_file() and not core:
        cfg = json.loads(review.read_text())
        assert cfg["version"] == 1 and cfg["stamp"] == bundle["stamp"]
        bundle["review"] = cfg
    data = brief(bundle)
    sfnt = (WEB / "native_write.js").read_text().split("function validatePreset(")[0]
    svg = (WEB / "pair_net.js").read_text().split("// LDL")[0]
    engine = (WEB / "design_net.js").read_text()
    content = "<script id=design-data type=application/json>" + data + "</script>\n"
    content += "<script>\n" + "\n".join([sfnt, svg, engine]) + "\n</script>\n"
    if core:
        page = (
            '<!doctype html><meta charset="utf-8">'
            + content
            + "<script>const ready=DesignEngine.open()</script>"
        )
    else:
        page = (WEB / "family.html").read_text()
        page = page.replace(
            "<!--STYLE-->",
            "<style>" + stylesheet() + "\n" + (WEB / "family.css").read_text() + "</style>",
        )
        page = page.replace(
            "<!--DESIGN-->",
            content
            + "<script>\n"
            + (WEB / "proposals.js").read_text()
            + "\n"
            + (WEB / "family.js").read_text()
            + "\n</script>\n",
        )
    out.parent.mkdir(exist_ok=True, parents=True)
    out.write_text(page)
    print(out, out.stat().st_size, hash_of(out))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--kit", type=Path, default=KIT)
    p.add_argument("--out", type=Path)
    p.add_argument("--core", action="store_true")
    a = p.parse_args()
    build(a.kit, a.out or (ROOT / "design/core.html" if a.core else PAGE), a.core)
