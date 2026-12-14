"""Collect a portable KAGE dictionary and measured type families. No Python ML dependencies."""

import argparse
import json
import subprocess
from hashlib import file_digest, sha256
from pathlib import Path
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LAB = ROOT / "work/type-lab"
EXE = ROOT / "target/release/moji-type-lab"
# Set before extracting metrics or optimizing. No probe character is a query.
PROBES = "一三川井口日中土大山青春海朝語機"
SPECIMENS = "永木林森明曜田書鬱國橋東西南北国門間水湖漢字東京活版印刷文選組見本画数多寡龍飛鳳風来美雲雨電読黒白書体新旧行事務標準外部品設計試作"
EVAL_FACES = (
    "NotoSerifCJK-Regular",
    "NotoSansCJK-Regular",
    "NotoSerifCJK-Bold",
    "NotoSansCJK-Bold",
    "BIZUDMincho-Regular",
    "BIZUDGothic-Regular",
    "BIZUDMincho-Bold",
    "BIZUDGothic-Bold",
)
GOOGLE = "https://raw.githubusercontent.com/google/fonts/97b86ff6f36da243cc5de16185f9e82eebec2970/ofl"
NOTO = "https://raw.githubusercontent.com/notofonts/noto-cjk/9b0f1436e455d902de067a2501422e5dc71ad16b"
NOTO_LICENSE_SHA = "6a73f9541c2de74158c0e7cf6b0a58ef774f5a780bf191f2d7ec9cc53efe2bf2"
DUMP_SHA = "bcf1240ddd5971528c214f412aceb8ea6e552956f0b317411936a507c40a0b7e"


def kanji():
    """JIS X 0213:2004 kanji, in plane/row/cell order."""
    return "".join(
        (prefix + bytes([160 + row, 160 + cell])).decode("euc_jis_2004")
        for prefix, rows in [
            (b"", range(14, 95)),
            (b"\x8f", (1, 3, 4, 5, 8, *range(12, 16), *range(78, 95))),
        ]
        for row in rows
        for cell in range(1, 87 if prefix and row == 94 else 95)
    )


def common(chars):
    def is_common(ch):
        try:
            ch.encode("euc_jp", "strict")
        except UnicodeEncodeError:
            return False
        return len(ch.encode("euc_jp")) == 2

    return "".join(filter(is_common, chars))


def digest(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def inventory(out):
    jis = kanji()
    chars = common(jis)
    assert len(set(jis)) == 10050 and len(set(chars)) == 6355
    all_kanji = "".join(
        chr(cp) for a, b in [(0x3400, 0x4DC0), (0x4E00, 0xA000)] for cp in range(a, b)
    )
    texts = {
        "jis": jis,
        "common": chars,
        "probes": PROBES,
        "dictionary": "".join(
            dict.fromkeys(
                all_kanji + jis + "𠮷𩸽𠮟𠮀𠂉𠆢𠂤𠃌𠃊𠂇𠂊𠘨𠮛𠂎𠂢𠁣𠂒𠂉𡈽𫝆𫞂𰻞"
            )
        ),
    }
    for name, text in texts.items():
        (out / f"{name}.txt").write_text(text, encoding="utf-8")


def fetch_fonts(out, manifest="fonts"):
    assets = json.loads((HERE / (manifest + ".json")).read_text())
    if manifest == "fonts":
        for family in ["Sans", "Serif"]:
            assets[f"Noto{family}-LICENSE"] = NOTO_LICENSE_SHA
    for name, expected in assets.items():
        dest = out / "sources" / manifest / name
        if not dest.exists():
            dest.parent.mkdir(exist_ok=True, parents=True)
            if name.startswith("Noto"):
                family = "Serif" if "Serif" in name else "Sans"
                url = (
                    f"{NOTO}/{family}/LICENSE"
                    if name.endswith("-LICENSE")
                    else f"{NOTO}/{family}/OTC/{name}"
                )
                local = Path("/usr/share/fonts/opentype/noto") / name
                if local.exists() and digest(local) == expected:
                    dest.symlink_to(local)
                    continue
            else:
                url = f"{GOOGLE}/{name}"
            print(url, flush=True)
            with urlopen(url, timeout=90) as response:
                data = response.read(40_000_000)
            if sha256(data).hexdigest() != expected:
                raise ValueError(f"unexpected checksum {name}")
            dest.write_bytes(data)
        if digest(dest) != expected:
            raise ValueError(f"unexpected checksum {dest}")


def pack(out, allow_rolling):
    dump = out / "sources/glyphwiki/dump.tar.gz"
    if not dump.exists():
        subprocess.run(
            [
                "python3",
                ROOT / "scripts/fetch_sources.py",
                "--out",
                out / "sources",
                "--allow-rolling",
                "glyphwiki",
            ],
            check=True,
        )
    version = digest(dump)
    if version != DUMP_SHA and not allow_rolling:
        raise ValueError(
            f"GlyphWiki changed ({version}). Use --rolling to start a new experiment."
        )
    subprocess.run(
        [
            EXE,
            "pack",
            "--chars",
            out / "dictionary.txt",
            "--dump",
            dump,
            "--out",
            out / "dictionary.json",
        ],
        check=True,
    )
    (out / "dump.sha256").write_text(version + "\n")


def measure(out):
    fonts = [
        out / "sources/fonts" / name
        for name in json.loads((HERE / "fonts.json").read_text())
        if name.endswith((".ttc", ".ttf"))
    ]
    subprocess.run(
        [
            EXE,
            "measure",
            "--chars",
            out / "common.txt",
            "--dict",
            out / "dictionary.json",
            "--out",
            out / "samples",
            *fonts,
        ],
        check=True,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=LAB)
    p.add_argument("--rolling", action="store_true")
    p.add_argument(
        "stage",
        choices=["pack", "fonts", "measure", "external", "all"],
        nargs="?",
        default="all",
    )
    args = p.parse_args()
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    inventory(out)
    if args.stage in ("all", "pack"):
        pack(out, args.rolling)
    if args.stage in ("all", "fonts"):
        fetch_fonts(out)
    if args.stage == "external":
        fetch_fonts(out, "external")
    if args.stage in ("all", "measure"):
        measure(out)


if __name__ == "__main__":
    main()
