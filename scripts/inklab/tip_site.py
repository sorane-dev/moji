"""Split the offline release for static hosting. Standard library only.

All data are public models, observations and vector programs extracted
from the verified portable page. No font or KAGE engine is opened here.
The only site routes created are under ink-lab/. The root navigation
link and asset headers are reviewed separately in the hosting branch.
"""

import hashlib
import json
import re
import zlib
from argparse import ArgumentParser
from base64 import b64decode
from pathlib import Path


def digest(data):
    return hashlib.sha256(data).hexdigest()


def bundle(standalone):
    data = standalone.read_text()
    prefix, rest = data.split('<script id="tip-data" type="application/json">', 1)
    field, rest = rest.split("</script>", 1)
    middle, code = rest.split("<script>", 1)
    script, tail = code.rsplit("</script>", 1)
    return prefix + middle, json.loads(field), script, tail


def make_report(folder, source):
    # Keep both comparisons in the one-page report itself. Earlier large
    # experimental applications stay downloadable on the research branch.
    page = source.read_text()
    root = "https://github.com/sorane-dev/moji/blob/feat/ink-lab/docs/"
    page = re.sub(
        r'<a href="comparison\.html\?char=[^"]+">(<img [^>]+>)</a>', r"\1", page
    )
    page = page.replace(
        '<span class="screen">字を押すと検字画面が開きます。</span>', ""
    )
    nav = (
        '<nav><a href="../">筆端の実験室へ</a><a href="'
        + root
        + 'ink-lab.md">当日の各試作を見る</a></nav>'
    )
    page = re.sub(r"<nav>.*?</nav>", nav, page, flags=re.DOTALL)
    if "comparison.html" in page:
        raise ValueError("unexpected comparison link")
    folder.mkdir(exist_ok=True)
    upper, rest = page.split("<script>", 1)
    src, end = rest.rsplit("</script>", 1)
    (folder / "report.js").write_text(src.strip() + "\n")
    (folder / "index.html").write_text(
        upper + '<script src="report.js" defer></script>' + end
    )


def make_kage(folder, source, finish=False):
    """Host the proof under the existing site CSP, without inline script."""
    page = source.read_text()
    upper, rest = page.split("<script>", 1)
    program, end = rest.rsplit("</script>", 1)
    upper = upper.replace("script-src 'unsafe-inline'", "script-src 'self'")
    upper = upper.replace(
        '<nav aria-label="試し刷りの目次">',
        '<nav aria-label="試し刷りの目次"><a href="../">筆端の実験室</a>',
    )
    if "script-src 'self'" not in upper or "筆端の実験室" not in upper:
        raise ValueError("unknown KAGE proof")
    folder.mkdir(exist_ok=True)
    script = "finish.js" if finish else "kage.js"
    if finish:
        review = (
            "https://github.com/sorane-dev/moji/blob/feat/ink-lab/docs/ink-lab-kage.md"
        )
        if upper.count(review) != 1:
            raise ValueError("missing route to review")
        upper = upper.replace(review, "../kage/").replace(
            "KAGE 校正室 ↗", "KAGE 校正室"
        )
    elif (source.parent / "finish.html").is_file():
        upper = upper.replace(
            '<a href="../">筆端の実験室</a>',
            '<a href="../">筆端の実験室</a><a href="../finish/">筆端の試し刷り</a>',
        )
    if (source.parent / "proofs.html").is_file():
        anchor = '<a href="../">筆端の実験室</a>'
        if upper.count(anchor) != 1:
            raise ValueError("missing lab navigation")
        upper = upper.replace(anchor, anchor + '<a href="../proof/">外字の校正台</a>')
    (folder / script).write_text(program.strip() + "\n")
    (folder / "index.html").write_text(
        upper + f'<script defer src="{script}"></script>' + end
    )


def make_proofs(folder, source):
    """Split the self-contained proof into same-origin assets for the site CSP."""
    head, rest = source.read_text().split("<style>", 1)
    css, rest = rest.split("</style>", 1)
    body, scripts = rest.split("<script>", 1)
    payload, body_script = scripts.split("\n", 1)
    program, tail = body_script.rsplit("</script>", 1)
    if not payload.startswith("const sheets = ") or not payload.endswith(";"):
        raise ValueError("missing proof data")
    info = json.loads(payload.removeprefix("const sheets = ")[:-1])
    if info["meta"]["index"].keys() != info["cases"].keys():
        raise ValueError("partial proof data")
    folder.mkdir(exist_ok=True)
    (folder / "book.css").write_text(css)
    (folder / "book.js").write_text(program)
    (folder / "data.js").write_text(payload + "\n")
    (folder / "index.html").write_text(
        head
        + '<link rel="stylesheet" href="book.css">'
        + body
        + '<script src="data.js"></script><script src="book.js"></script>'
        + tail
    )


def write(source, folder):
    folder.mkdir(exist_ok=True, parents=True)
    html, content, program, tail = bundle(source / "nibs.html")
    # Each group is content-addressed and requested only on first use.
    files = folder / "kanji"
    files.mkdir(exist_ok=True)
    chunks = set()
    n = len(json.loads(zlib.decompress(b64decode(content["proofs"]))))
    for group in content["sections"]:
        data = b64decode(group.pop("blob"), validate=True)
        key = digest(data)
        path = files / (key[:18] + ".bin")
        path.write_bytes(data)
        group.update(file=path.relative_to(folder).as_posix(), sha=key)
        chunks.add(path.name)
        n += len(group["letters"])
    if n != len(set(content["letters"])) or n != (
        10049 if "extra" in content else 6355
    ):
        raise ValueError("incomplete alphabet")
    extras = set()
    for model in (
        "transfer",
        "practice",
        "studies",
        "pressure",
        "masters",
        "edge",
        "craft",
    ):
        if model not in content:
            continue
        entry = content[model]
        data = b64decode(entry.pop("data"), validate=True)
        if digest(zlib.decompress(data)) != entry["sha"]:
            raise ValueError("bad alternate generator")
        entry["file"] = model + "-" + entry["sha"][:16] + ".bin"
        extras.add(entry["file"])
        (folder / entry["file"]).write_bytes(data)
    for label in ("port", "reader", "pressure", "craft"):
        if label not in content:
            continue
        entry = content[label]
        code = zlib.decompress(b64decode(entry.pop("script"), validate=True))
        if digest(code) != entry["parser"]:
            raise ValueError("input worker changed")
        entry["worker"] = "read-" + entry["parser"][:16] + ".js"
        (folder / entry["worker"]).write_bytes(code)
    meta = json.dumps(
        content, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )
    payload = zlib.compress(meta.encode(), 9)
    name = "pen-" + digest(payload)[:16] + ".bin"
    (folder / name).write_bytes(payload)
    old = 'const tipsData=JSON.parse(document.querySelector("#tip-data").textContent);'
    if old not in program or "async function start(){" not in program:
        raise ValueError("unknown release")
    program = program.replace(old, "let tipsData;").replace(
        "key:tipsData.hands[0].id", "key:null"
    )
    start = """async function start(){
  const result=await fetch("./MODEL_FILE",{credentials:"omit"});
  if(!result.ok)throw Error("モデルを読み込めません。");
  const packed=await result.arrayBuffer();
  if(crypto.subtle&&bytesHex(new Uint8Array(await crypto.subtle.digest("SHA-256",packed)))!=="MODEL_DIGEST")throw Error("モデルが一致しません。");
  tipsData=await jsonPack(packed);
  state.key=tipsData.hands[0].id;"""
    program = program.replace(
        "async function start(){",
        start.replace("MODEL_FILE", name).replace("MODEL_DIGEST", digest(payload)),
    )
    html = html.replace('href="index.html"', 'href="/"').replace(
        'href="report.html"', 'href="report/"'
    )
    html, sep, rest = html.partition("<style>")
    if not sep:
        raise ValueError("missing style")
    css, end = rest.split("</style>", 1)
    html += (
        '<link rel="stylesheet" href="ink.css">'
        + end
        + '<script src="ink.js" defer></script>'
        + tail
    )
    (folder / "ink.css").write_text(css.strip() + "\n")
    (folder / "ink.js").write_text(program.strip() + "\n")
    if (source / "kage.html").is_file():
        make_kage(folder / "kage", source / "kage.html")
        hook = '<a href="#study">'
        if html.count(hook) != 1:
            raise ValueError("missing navigation")
        html = html.replace(hook, '<a href="kage/">KAGE 校正室</a>' + hook)
    if (source / "finish.html").is_file():
        make_kage(folder / "finish", source / "finish.html", True)
        hook = '<a href="kage/">'
        if html.count(hook) != 1:
            raise ValueError("missing KAGE navigation")
        html = html.replace(hook, '<a href="finish/">筆端の試し刷り</a>' + hook)
    if (source / "proofs.html").is_file():
        make_proofs(folder / "proof", source / "proofs.html")
        hook = '<a href="#study">'
        if html.count(hook) != 1:
            raise ValueError("missing proof navigation")
        html = html.replace(hook, '<a href="proof/">外字の校正台</a>' + hook)
    (folder / "index.html").write_text(html)
    make_report(folder / "report", source / "report.html")
    extra = {p.name for p in files.glob("*.bin")} - chunks
    if (
        extra
        or any(p.name != name for p in folder.glob("pen-*.bin"))
        or any(
            p.name not in extras
            for p in folder.glob("*-*.bin")
            if not p.name.startswith("pen-")
        )
    ):
        raise ValueError(
            "export to a fresh empty directory to avoid carrying stale binaries"
        )
    for p in sorted(folder.rglob("*")):
        if not p.is_file():
            continue
        if p.stat().st_size >= 25 * 1024**2:
            raise ValueError("oversized file")
        if (
            p.suffix != ".bin"
            and "kanji/" not in str(p)
            and any(x in p.read_text() for x in ("/home/", "127.0.0.1", "@@"))
        ):
            raise ValueError("non-public file")
    print(
        n,
        name,
        len(payload),
        "bytes",
        len(chunks),
        "blocks",
        sum(x.stat().st_size for x in files.iterdir()),
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, default=Path("presets/ink-lab"))
    p.add_argument("folder", type=Path)
    a = p.parse_args()
    write(a.source, a.folder)
