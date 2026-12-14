"""Fetch the page edition and its CC BY-SA provenance. No login needed."""

import argparse
import concurrent.futures
import hashlib
import json
from pathlib import Path
import time
import urllib.request

ROOT = Path("work/inklab")
CORPUS = "Kotomiya07/kuzushiji-dataset-coco"
REV = "3950c79d9436372197663ebaf0fdd1b11603ee29"


def fetch(item):
    folder, rel, sha, size = item
    path = folder / rel
    path.parent.mkdir(exist_ok=True, parents=True)

    def good(p):
        if p.is_file() and p.stat().st_size == size:
            with p.open("rb") as f:
                return hashlib.file_digest(f, "sha256").hexdigest() == sha
        return False

    if good(path):
        return
    url = f"https://huggingface.co/datasets/{CORPUS}/resolve/{REV}/{rel}"
    for i in range(4):
        try:
            tmp = path.with_suffix(".part")
            with urllib.request.urlopen(url, timeout=100) as src, tmp.open("wb") as dst:
                while chunk := src.read(1024**2):
                    dst.write(chunk)
            if not good(tmp):
                raise IOError(f"invalid hash or size for {rel}")
            tmp.replace(path)
            print(rel, size, sha, flush=True)
            return
        except OSError as ex:
            if i == 3:
                raise
            print(f"retry {rel}, {ex}", flush=True)
            time.sleep(2**i)


def download(root=ROOT, workers=2):
    folder = root / "sources" / "codh"
    folder.mkdir(exist_ok=True, parents=True)
    files = []
    for path in ["", "/data"]:
        with urllib.request.urlopen(
            f"https://huggingface.co/api/datasets/{CORPUS}/tree/{REV}{path}", timeout=40
        ) as src:
            for item in json.load(src):
                if item["type"] != "file" or item["path"].startswith("."):
                    continue
                name = item["path"]
                if "lfs" in item:
                    sha = item["lfs"]["oid"]
                else:
                    with urllib.request.urlopen(
                        f"https://huggingface.co/datasets/{CORPUS}/raw/{REV}/{name}", timeout=40
                    ) as source:
                        data = source.read()
                    if (
                        hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
                        != item["oid"]
                    ):
                        raise IOError(f"invalid git object {name}")
                    (folder / name).write_bytes(data)
                    sha = hashlib.sha256(data).hexdigest()
                files.append((folder, name, sha, item["size"]))
    (folder / "SHA256SUMS").write_text("".join(f"{h}  {name}\n" for _, name, h, _ in files))
    with concurrent.futures.ThreadPoolExecutor(workers) as pool:
        list(pool.map(fetch, files))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--workers", type=int, default=2)
    p.add_argument("--root", type=Path, default=ROOT)
    download(**vars(p.parse_args()))
