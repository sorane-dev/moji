"""Extract the fixed reader library and one sample from the offline study.

Python standard library only. Never execute any HTML, script or WebAssembly.
The digest pins the compressed component database used for the experiment.
"""

import argparse
import json
import struct
import zlib
from base64 import b64decode
from hashlib import sha256
from pathlib import Path

DATABASES = {
    "11c22976645644a64b729e4f169d4a988d6fe32dabf82a47bf81cb638c45131d": 0,
    "857658a522775f4d529dc698c38569355f5bcf6d3b1da6cb6cca13a8a05ed327": 63664,
}


def load(html, field):
    start = html.index(field) + len(field)
    return json.JSONDecoder().raw_decode(html, start)[0]


def png(ink):
    if len(ink) != 128 * 128:
        raise ValueError("expected an em square")

    def chunk(tag, data):
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data))
        )

    header = struct.pack(">IIBBBBB", 128, 128, 8, 0, 0, 0, 0)
    rows = b"".join(
        b"\x00" + bytes(255 - v for v in ink[i : i + 128])
        for i in range(0, len(ink), 128)
    )
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("offline", type=Path)
    p.add_argument("out", type=Path, help="new directory")
    p.add_argument("--char", default="嵐", help="one of the prints included in the study")
    a = p.parse_args()
    html = a.offline.read_text(encoding="utf-8")
    source = load(html, "const spec = ")
    data = load(html, "let local = ")
    blob = b64decode(data["pack"], validate=True)
    digest = sha256(blob).hexdigest()
    if (
        digest not in DATABASES
        or source["pack"]["hash"] != digest
        or source.get("extras", 0) != DATABASES[digest]
    ):
        raise ValueError("wrong dictionary for this model")
    choices = {item["char"]: item for item in source["samples"]}
    if a.char not in choices or len(a.char) != 1:
        p.error("choose a sample from " + "".join(choices))
    sample = choices[a.char]
    stem = "arashi" if a.char == "嵐" else f"u{ord(a.char):04x}"
    image = png(b64decode(sample["ink"], validate=True))
    a.out.mkdir(parents=True, exist_ok=False)
    (a.out / "NOTICE.txt").write_text(source["licenses"], encoding="utf-8")
    (a.out / "parts.gz").write_bytes(blob)
    (a.out / (stem + ".png")).write_bytes(image)
    print(f"{a.char}  {source['count']} components  {DATABASES[digest]} extra  {digest}")


if __name__ == "__main__":
    main()
