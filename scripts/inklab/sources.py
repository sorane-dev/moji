"""Pinned, independent font and IDS inputs. Only the CSV-like split is shared."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import file_digest, sha256
import json
from pathlib import Path
import time
from urllib.parse import quote
from urllib.request import urlopen
from zipfile import ZipFile

ROOT = Path("work/inklab")
HERE = Path(__file__).parent
FACES = json.loads((HERE / "faces.json").read_text())
CHARS = json.loads((HERE / "characters.json").read_text())
GOOGLE = (
    "https://raw.githubusercontent.com/google/fonts/97b86ff6f36da243cc5de16185f9e82eebec2970/ofl/"
)
NOTO = (
    "https://raw.githubusercontent.com/notofonts/noto-cjk/9b0f1436e455d902de067a2501422e5dc71ad16b/"
)
URLS = {
    "MJIH00201-xlsx.zip": "https://moji.or.jp/wp-content/mojikiban/oscdl/MJIH00201-xlsx.zip",
    "ipaex/IPAexfont00401.zip": "https://moji.or.jp/wp-content/ipafont/IPAexfont/IPAexfont00401.zip",
    "ipamj-reference-font/ipamjm00601.zip": "https://dforest.watch.impress.co.jp/library/i/ipamjfont/10750/ipamjm00601.zip",
    "IDS.TXT": "https://www.babelstone.co.uk/CJK/IDS.TXT",
}


def url_of(rel):
    if rel in URLS:
        return URLS[rel]
    key = rel.split("/", 1)[1]
    if key.startswith("Noto"):
        family = "Serif" if "Serif" in key else "Sans"
        return NOTO + family + ("/LICENSE" if key.endswith("LICENSE") else "/OTC/" + key)
    return GOOGLE + quote(key)


def hash_of(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def fetch(root=ROOT, cache=None, workers=4, ofl_only=False):
    out = root / "sources"

    def one(item):
        rel, expected = item
        path = out / rel
        if path.is_file() and hash_of(path) == expected:
            return
        path.parent.mkdir(exist_ok=True, parents=True)
        if cache and (cache / rel).exists() and hash_of(cache / rel) == expected:
            raw = (cache / rel).read_bytes()
        else:
            url = url_of(rel)
            print(url, flush=True)
            for i in range(3):
                try:
                    with urlopen(url, timeout=120) as f:
                        raw = f.read(80_000_000)
                    break
                except OSError:
                    if i == 2:
                        raise
                    time.sleep(1 + i)
        if sha256(raw).hexdigest() != expected:
            raise ValueError(f"checksum mismatch for {rel}. See faces.json for pinned versions")
        path.write_bytes(raw)

    with ThreadPoolExecutor(workers) as ex:
        items = FACES["files"].items()
        if ofl_only:
            items = [(path, digest) for path, digest in items if path not in URLS]
        list(ex.map(one, items))
    if ofl_only:
        return
    for name in ["ipaex/IPAexfont00401.zip", "ipamj-reference-font/ipamjm00601.zip"]:
        path = out / name
        with ZipFile(path) as z:
            for file in z.namelist():
                if file.endswith(".ttf") and Path(file).name in (
                    "ipamjm.ttf",
                    "ipaexm.ttf",
                    "ipaexg.ttf",
                ):
                    (path.parent / Path(file).name).write_bytes(z.read(file))


def fonts(root=ROOT):
    return {
        Path(p).stem: root / "sources" / p
        for p in [
            *FACES["files"],
            "ipamj-reference-font/ipamjm.ttf",
            "ipaex/ipaexg.ttf",
            "ipaex/ipaexm.ttf",
        ]
        if p.endswith((".ttf", ".ttc"))
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--cache", type=Path)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument(
        "--ofl-only", action="store_true", help="fetch just the OFL typefaces and their licenses"
    )
    fetch(**vars(p.parse_args()))
