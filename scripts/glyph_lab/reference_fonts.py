"""Build private comparison faces on the exact same mapping as the proof."""

import argparse
import base64
import html
import shutil
import tempfile
from pathlib import Path

import numpy as np
from comparison import read
from fidelity import Master
from highres import ACGJM
from metrics import save_json
from outline import compile_otf
from prepare import CATALOG, ROOT, SOURCES, digest
from quality import SIZES, compare


def build(root):
    from proof import verify

    out = root / "proof-reference"
    src = root / "gj/manifest.json"
    data = read(src)
    if (
        digest(ACGJM) != data["sources"][str(ACGJM)]
        or digest(CATALOG) != data["sources"][str(CATALOG)]
    ):
        raise ValueError("changed display references")
    original = Master(ACGJM, data["rows"])
    n = len(original.ids)
    catalogue = read(CATALOG)
    definitions = {x["figure_name"].lower(): x["kage"] for x in catalogue["items"]}
    plans = [
        (
            "control.ttf",
            "glyf",
            {"names": original.ids},
            ["--upem", "2048", "--ttf", "--reference", ACGJM],
            root / "fidelity/gj/256-direct-ttf.json",
        ),
        (
            "mincho.otf",
            "CFF ",
            {
                "glyphs": [definitions[k] for k in original.ids],
                "dependencies": catalogue["dependencies"],
            },
            [],
            root / "repair/gj/catalogue.json",
        ),
    ]
    targets = {s: original.images(s) for s in SIZES}
    out.mkdir(exist_ok=False)
    for name, outline, source, arguments, audit in plans:
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            path = Path(tmp) / name
            masks, nbytes, over = compile_otf(
                source, SIZES, font_args=arguments, font_output=path
            )
            expected = read(audit)
            check = compare(targets, masks, over, original.ids)
            if (
                check["sizes"] != expected["sizes"]
                or check["passed"] != expected["passed"]
                or [x["id"] for x in expected["rows"]] != original.ids
            ):
                raise ValueError(f"{name} does not match the audited font")
            if name == "mincho.otf":
                for s, tile in masks.items():
                    old = np.memmap(
                        root / f"repair/gj/catalogue-{s}.raw",
                        np.uint8,
                        "r",
                        shape=tile.shape,
                    )
                    if not np.array_equal(tile, old):
                        raise ValueError("catalogue differs from measured render")
            verify(path, n, masks, outline, over if name == "mincho.otf" else None)
            path.replace(out / name)
            print(name, nbytes, "renders", len(SIZES) * n, check["passed"], flush=True)
    for path, dest in [
        (ACGJM.with_name("LICENSE"), "SOURCE-LICENSE.txt"),
        (ROOT / "OFL.txt", "BUNSEN-OFL.txt"),
        (SOURCES / "glyphwiki/LICENSE.txt", "GLYPHWIKI.txt"),
    ]:
        shutil.copyfile(path, out / dest)
    save_json(
        out / "manifest.json",
        {
            "ordering": digest(src),
            "glyphs": n,
            "catalogue": digest(CATALOG),
            "source": digest(ACGJM),
            "files": {p.name: digest(p) for p in sorted(out.iterdir())},
            "scope": "Private comparison controls only. PUA codes correspond to proof-gj/mapping.csv.",
        },
    )


def embed(root, metadata):
    folder = root / "proof-reference"
    if not (folder / "manifest.json").exists():
        return "", ""
    report = read(folder / "manifest.json")
    if (
        metadata["sources"] != report["ordering"]
        or metadata["glyphs"] != report["glyphs"]
        or metadata["source_font_hash"] != report["source"]
        or digest(CATALOG) != report["catalogue"]
    ):
        raise ValueError("incompatible comparison fonts")
    for key in (
        "control.ttf",
        "mincho.otf",
        "BUNSEN-OFL.txt",
        "GLYPHWIKI.txt",
        "SOURCE-LICENSE.txt",
    ):
        if digest(folder / key) != report["files"][key]:
            raise ValueError("changed proof reference")
    css = ""
    for family, name, fmt in (
        ("VectorGJ", "control.ttf", "truetype"),
        ("BunsenGJ", "mincho.otf", "opentype"),
    ):
        data = base64.b64encode((folder / name).read_bytes()).decode("ascii")
        uri = f"data:font/{name[-3:]};base64,{data}"
        css += f'@font-face{{font-family:{family};src:url("{uri}") format("{fmt}");font-display:block}}\n'
    notice = (
        "\n\n文選明朝 v10\n"
        + (folder / "BUNSEN-OFL.txt").read_text()
        + "\n\nGlyphWiki\n"
        + (folder / "GLYPHWIKI.txt").read_text()
    )
    return css, html.escape(notice)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    build(p.parse_args().root)
