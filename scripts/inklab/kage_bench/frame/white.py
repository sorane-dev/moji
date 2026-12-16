"""Package the measured proof and the engine into a file:// page.

The browser receives the two generated outlines, never the reference fonts.
All measurements can be repeated locally with new starting points.
"""

import argparse
import base64
import gzip
from hashlib import sha256
from pathlib import Path

from sources import hash_of

from ..wasm_sources import notices
from .passages import compact
from .plates import HOME, ROOT, check, read

WEB = Path(__file__).with_name("web")


def packed(value):
    return (
        compact(value)
        .strip()
        .replace("<", r"\u003c")
        .replace("\u2028", r"\u2028")
        .replace("\u2029", r"\u2029")
    )


def package(repo, dump, policy, out):
    white = ROOT / "white"
    path = HOME / "export" / ("passages-" + policy + ".json")
    data = read(path)
    check(len(data["cases"]) == 71 and data["policy"] == policy, "missing marks")
    check(
        data["comparison"]["exterior"]["n"] == 296
        and data["comparison"]["pair"]["n"] == 16,
        "incomplete control",
    )
    props = {
        "proof": hash_of(path),
        "licenses": notices(read(white / "meta.json"), repo, dump),
    }
    local = {}
    for key, b in [
        ("engine", (white / "measure.wasm").read_bytes()),
        ("marks", gzip.compress(path.read_bytes(), compresslevel=9, mtime=0)),
    ]:
        check(not any(p in b for p in (b"/home/", b"/tmp/")), "remap build directories")
        props[key] = {
            "file": key + ".bin",
            "size": len(b),
            "hash": sha256(b).hexdigest(),
        }
        local[key] = base64.b64encode(b).decode()
    html = (WEB / "white.html").read_text()
    for k, v in [
        ("/*STYLE*/", (WEB / "white.css").read_text()),
        ("/*PROGRAM*/", (WEB / "white.js").read_text()),
        ("/*SPEC*/", packed(props)),
        ("/*INLINE*/", packed(local)),
    ]:
        check(html.count(k) == 1, "missing template " + k)
        check("</script" not in v.lower() and "/home/" not in v, "bad payload")
        html = html.replace(k, v)
    check(len(html.encode()) < 10 * 1024**2, "unexpected packaged size")
    out.parent.mkdir(exist_ok=True, parents=True)
    out.write_text(html)
    print(out.name, hash_of(out), out.stat().st_size)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("repo", type=Path)
    p.add_argument("dump", type=Path)
    p.add_argument("--policy", choices=("subset", "press"), default="press")
    p.add_argument("--out", type=Path, default=HOME / "export/white.html")
    args = p.parse_args()
    package(args.repo, args.dump, args.policy, args.out)
