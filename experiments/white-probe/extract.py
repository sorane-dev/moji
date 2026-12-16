"""Replay the two glyphs of an offline comparison. Python standard library only.

Read the data inside white.html as JSON. Do not execute its script. Probe
the actual printed contours with a separately compiled native executable.
"""

import argparse
import base64
import gzip
import hashlib
import json
import math
import subprocess
from pathlib import Path


def check(ok, why):
    if not ok:
        raise ValueError(why)


def unpack(page):
    check(page.stat().st_size < 10 * 1024**2, "unexpected file size")
    source = page.read_text()
    spec = json.loads(source.split("const spec = ", 1)[1].split(";\n", 1)[0])
    raw = json.loads(source.split("let local = ", 1)[1].split(";\n", 1)[0])
    payload = base64.b64decode(raw["marks"], validate=True)
    check(
        len(payload) == spec["marks"]["size"]
        and hashlib.sha256(payload).hexdigest() == spec["marks"]["hash"],
        "data hash",
    )
    import io

    with gzip.GzipFile(fileobj=io.BytesIO(payload)) as data:
        text = data.read(16 * 1024**2)
    check(hashlib.sha256(text).hexdigest() == spec["proof"], "corrupt measurements")
    value = json.loads(text)
    check(value["format"] == 1, "unsupported format")
    return value


def main():
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("page", type=Path)
    arg.add_argument("--char", default="量")
    arg.add_argument("--cut", choices=("Regular", "Light", "Medium"), default="Regular")
    arg.add_argument("--face", choices=("ttf", "otf"), default="ttf")
    arg.add_argument("--site", type=int, default=1)
    arg.add_argument(
        "--verify", type=Path, help="verify every probe with this native binary"
    )
    args = arg.parse_args()
    data = unpack(args.page)
    key = f"u{ord(args.char):04x}"
    requests = []
    recorded = []
    for code, rec in data["cases"].items():
        if args.verify is None and code != key:
            continue
        for i, site in enumerate(rec["sites"], start=1):
            if args.verify is None and i != args.site:
                continue
            for label, original in site["volumes"].items():
                if args.verify is None and label != args.cut + "/" + args.face:
                    continue
                for (em, asc, d), v in zip(rec["paths"][label], original, strict=True):
                    item = {
                        "paths": [d],
                        "units": em,
                        "ascent": asc,
                        "start": site["start"],
                        "end": site["end"],
                        "tolerance": data["tolerance"],
                        "maximum": data["maximum"],
                    }
                    requests.append(
                        json.dumps(item, allow_nan=False, separators=(",", ":"))
                    )
                    recorded.append((code, label, i, v))
    check(requests, "no matching probe")
    if args.verify is None:
        print("\n".join(requests))
        return
    p = subprocess.run(
        [args.verify.resolve()],
        input="\n".join(requests) + "\n",
        stdout=subprocess.PIPE,
        text=True,
        check=True,
    )
    actual = list(map(json.loads, p.stdout.splitlines()))
    total = 0
    for (code, label, i, old), new in zip(recorded, actual, strict=True):
        check(
            old["limit"] == new["limit"]
            and math.isclose(old["diameter"], new["diameter"], abs_tol=1e-7),
            repr((code, label, i, old, new)),
        )
        total += 1
    check(total == 888, "unexpected cohort")
    print("Verified", total, "diameters and limiting events.")


if __name__ == "__main__":
    main()
