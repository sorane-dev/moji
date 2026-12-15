"""Add the optional print inspector to a previously verified kana editor."""

from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

from design_kit import brief, pack
from panel_context import read_json
from proof_bank import FOLDER, Inventory
from proof_press import PLANS, stamp
from sources import HERE, ROOT, hash_of

WEB = HERE / "web"


def bench(root, source, output):
    data = Inventory(root)
    code = read_json(data.folder / "code.json")
    assert code["rust"] == stamp() and data.page == hash_of(source)
    wasm = data.folder / "proof.wasm"
    assert hash_of(wasm) == code["binary"][wasm.name]
    plans = {k: PLANS[k] for k in ("display", "book", "fine")}
    revision = sha256((hash_of(wasm) + brief(plans)).encode()).hexdigest()
    kit = dict(code=pack(wasm.read_bytes()), plans=plans, revision=revision)
    base = source.read_text()

    def insert(tag, part):
        nonlocal base
        assert base.count(tag) == 1, tag
        base = base.replace(tag, part)

    # Preserve the exact source of the uncorrected editor for independent
    # export comparisons. This adds markup and two small lifecycle hooks.
    insert("</head>", "<style>" + (WEB / "proof_dialog.css").read_text() + "</style></head>")
    insert(
        '<button class="accent" id="export">',
        '<button id="openPress">試し刷り</button>\n  <button class="accent" id="export">',
    )
    insert(
        '<dialog id="fileModal">',
        (WEB / "proof_dialog.html").read_text() + '<dialog id="fileModal">',
    )
    insert(
        '<button id="otfOnly">', '<button id="filePress">印刷用に補正</button><button id="otfOnly">'
    )
    insert(
        'line:el("line").value,direction,size:+el("size").value};',
        'line:el("line").value,direction,size:+el("size").value,press:proofBoard.record()};',
    )
    insert(
        'message("編集データを復元しました。");',
        'proofBoard.restore(doc.press);message("編集データを復元しました。");',
    )
    insert(
        'document.body.id="ready";',
        'proofBoard.bind();\n    if(key.has("press"))await proofBoard.open(key.get("press"));\n    document.body.id="ready";',
    )
    js = "const pressKit=" + brief(kit) + ";\n" + (WEB / "proof_dialog.js").read_text()
    assert "</script" not in js.lower()
    insert("</script>", "\n" + js + "\n</script>")
    output.parent.mkdir(exist_ok=True, parents=True)
    output.write_text(base)
    print(output, output.stat().st_size, hash_of(output))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--source", type=Path, default=ROOT / "syllables/syllables.html")
    p.add_argument("--output", type=Path, default=ROOT / FOLDER / "syllables.html")
    bench(**vars(p.parse_args()))
