"""Deterministic, allow-listed release archives. No workspace directory globbing."""

import json
from hashlib import sha256
from pathlib import Path, PurePosixPath
from shutil import copyfileobj
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

from pan_package import guard
from pan_plan import digest
from pan_publish import REPOSITORY, TAG, VERSION

LAB = Path(__file__).resolve().parent
ROOT = LAB.parents[1]
LINK = f"{REPOSITORY}/releases/tag/{TAG}"
DOWNLOAD = f"{REPOSITORY}/releases/download/{TAG}"
PREFIX = "BunsenMincho-Duo"
STAMP = (2026, 12, 24, 0, 0, 0)
LIMIT = 2 * 1024**3


def filename(stem):
    return f"{stem}-v{VERSION}.zip"


def encode(obj):
    return (json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n").encode()


def checksum(data):
    return digest(data) if isinstance(data, Path) else sha256(data).hexdigest()


def sanitize(name):
    key = PurePosixPath(name)
    guard(
        key.parts
        and ".." not in key.parts
        and not key.is_absolute()
        and str(key) == name
        and name.isascii()
        and all(c.isalnum() or c in "-._/" for c in name),
        "unsafe archive name",
    )


class Bundle:
    def __init__(self, stem, kind, style, variant, description):
        self.name = filename(stem)
        sanitize(self.name)
        self.entry = {
            "filename": self.name,
            "kind": kind,
            "style": style.lower(),
            "variant": variant,
            "description": description,
        }
        self.files = {}
        self.sums = {}

    def add(self, name, data, expected=None):
        sanitize(name)
        guard(name not in self.files, f"duplicate path {name}")
        if isinstance(data, str):
            data = data.encode("utf-8")
        guard(isinstance(data, bytes) or isinstance(data, Path) and data.is_file(), f"missing {name}")
        if isinstance(data, bytes):
            guard(not any(p in data for p in (b"/home/", b"/Users/")), f"nonportable path in {name}")
        token = checksum(data)
        guard(not expected or token == expected, f"mismatched SHA-256 for {name}")
        self.files[name] = data
        self.sums[name] = token

    def compiler(self, collection=False):
        names = ["rebuild.py", "pan_codec.py"]
        if collection:
            names.append("rebuild_collection.py")
        for name in names:
            self.add(name, LAB / name)
        for name in ("LICENSE-MIT", "LICENSE-APACHE"):
            self.add("code/" + name, ROOT / name)
        self.add(
            "code/NOTICE.txt",
            "Python compiler code only. Copyright (c) 2026 moji contributors.\n"
            "SPDX-License-Identifier: MIT OR Apache-2.0\n" + LINK + "\n",
        )
        self.add("requirements.txt", "fonttools==4.69.1\n")

    def write(self, out, meta):
        out.mkdir(exist_ok=True, parents=True)
        root = self.name.removesuffix(".zip") + "/"
        self.add("manifest.json", encode({"tag": TAG, "source": LINK, "package": self.entry, **meta}))
        self.add("SHA256SUMS.txt", "".join(f"{h}  {k}\n" for k, h in sorted(self.sums.items())))
        path = out / self.name
        tmp = path.with_suffix(".partial")
        with ZipFile(tmp, "w", compression=ZIP_DEFLATED) as z:
            for name, content in sorted(self.files.items()):
                info = ZipInfo(root + name, STAMP)
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                info.compress_type = (
                    ZIP_STORED if name.endswith((".gz", ".zip", ".woff2")) else ZIP_DEFLATED
                )
                with z.open(info, "w") as dest:
                    if isinstance(content, Path):
                        with content.open("rb") as stream:
                            copyfileobj(stream, dest, 1024 * 1024)
                    else:
                        dest.write(content)
        guard(tmp.stat().st_size < LIMIT, "archive exceeds release asset limit")
        with ZipFile(tmp) as z:
            guard(z.namelist() == [root + name for name in sorted(self.files)], "unknown entries")
            for name, expected in self.sums.items():
                with z.open(root + name) as stream:
                    h = sha256()
                    while part := stream.read(1024 * 1024):
                        h.update(part)
                    guard(h.hexdigest() == expected, f"archive content changed {name}")
        tmp.replace(path)
        print(path.name, path.stat().st_size, digest(path), flush=True)
        return path
