"""Build the two draft TTFs, or verify and package the offline study."""

import argparse
import json
import shutil
import subprocess
from hashlib import sha256
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from prepare import EXE, HERE, LAB, NOTO_LICENSE_SHA, ROOT, digest, inventory

PRESET = ROOT / "presets/type-lab"


def fonts(root):
    inventory(root)
    for face, style in (("Serif", "Mincho"), ("Sans", "Gothic")):
        folder = root / "fonts" / style.lower()
        subprocess.run(
            [
                EXE,
                "draw",
                "--dict",
                root / "dictionary.json",
                "--chars",
                root / "jis.txt",
                "--face",
                f"Noto{face}CJK-Regular",
                "--out",
                folder,
                "--font-only",
            ],
            cwd=ROOT,
            check=True,
        )
        shutil.copyfile(folder / "proof.ttf", root / "fonts" / f"MojiDraft-{style}.ttf")


def cargo(*args):
    return subprocess.check_output(
        ["cargo", *args, "--offline", "--locked"], cwd=ROOT, text=True
    )


def third_party():
    """Include the notices shipped with the browser's dependency tree."""
    target = "wasm32-unknown-unknown"
    deps = cargo(
        "tree",
        "--target",
        target,
        "-p",
        "moji-type-lab",
        "-e",
        "normal",
        "--prefix",
        "none",
        "--format",
        "{p}",
    )
    used = {tuple(line.split()[:2]) for line in deps.splitlines()}
    packages = json.loads(
        cargo("metadata", "--filter-platform", target, "--format-version", "1")
    )["packages"]
    notes = {}
    for pkg in packages:
        k = pkg["name"], "v" + pkg["version"]
        if k not in used:
            continue
        used.remove(k)
        if not pkg["source"]:
            continue
        folder = Path(pkg["manifest_path"]).parent
        documents = [
            p
            for p in sorted(folder.iterdir())
            if p.is_file()
            and p.name.upper().startswith(("LICENSE", "COPYING", "NOTICE", "COPYRIGHT"))
        ]
        if not documents and pkg["license"] == "Apache-2.0":
            documents = [ROOT / "LICENSE-APACHE"]
        if not documents:
            raise ValueError(f"check terms for {k}")
        notes[" ".join(k) + "   " + pkg["license"]] = documents
    if used:
        raise ValueError(f"missing Cargo metadata {used}")
    names = {}
    for name, docs in notes.items():
        for doc in docs:
            names.setdefault(doc.read_text(errors="replace").strip(), []).append(name)
    return "\n\n".join(
        "\n".join(ids) + "\n\n" + text for text, ids in names.items()
    ).encode()


def package(root):
    files = {}

    def add(path, name=None, sha=None):
        if sha and digest(path) != sha:
            raise ValueError(f"checksum mismatch for {path}")
        dest = name or path.relative_to(ROOT).as_posix()
        if dest in files:
            raise ValueError(dest)
        files[dest] = path.read_bytes()

    add(HERE / "start.txt", "はじめに.txt")
    for path in [
        "LICENSE",
        "LICENSE-APACHE",
        "LICENSE-MIT",
        "docs/type-lab.md",
        "docs/kage-ai-editor.md",
        "docs/kage-jis-mincho.md",
        "data/sources.json",
        "scripts/type_lab/fonts.json",
        "scripts/type_lab/external.json",
    ]:
        add(ROOT / path)
    files["licenses/WASM.txt"] = third_party()
    for manifest in ("fonts", "external"):
        for name, sha in json.loads((HERE / (manifest + ".json")).read_text()).items():
            if name.endswith("OFL.txt"):
                add(root / "sources" / manifest / name, "licenses/" + name, sha)
    for group in ("Sans", "Serif"):
        name = f"Noto{group}-LICENSE"
        add(
            root / "sources/fonts" / name, "licenses/" + name + ".txt", NOTO_LICENSE_SHA
        )
    for page in ("index", "specimen", "review", "compare"):
        add(root / (page + ".html"), page + ".html")
    results = json.loads((root / "results.json").read_text())
    if not all(
        key in results
        for key in ("optics", "additional", "external", "beyond", "layout", "nested")
    ):
        raise ValueError("run the complete evaluation first")
    for key, file in (
        ("model", "optics.safetensors"),
        ("layout_model", "layout.safetensors"),
        ("profiles", "profiles.json"),
    ):
        add(PRESET / file, sha=results[key])
    rh = json.loads((PRESET / "rhythm-training.json").read_text())
    add(PRESET / "rhythm.safetensors", sha=rh["sha256"])
    if (
        rh["model"] != results["model"]
        or rh["sha256"].encode() not in files["index.html"]
    ):
        raise ValueError("rebuild editor with the selected fitting weights")
    for file in (
        "training.json",
        "rhythm-training.json",
        "layout.json",
        "GLYPHWIKI.txt",
        "NOTICE.md",
        "sample.json",
        "parity.json",
    ):
        add(PRESET / file)
    for dest, src in (
        ("audit", "fonts/audit"),
        ("refine", "fonts/refine"),
        ("results", "results"),
        ("reader", "reader/results"),
        ("screen", "screen16/results"),
        ("texture", "texture/results"),
        ("rhythm-cv", "rhythm/cv"),
        ("rhythm", "rhythm/results"),
        ("transfer", "transfer/results"),
    ):
        add(root / (src + ".json"), "presets/type-lab/" + dest + ".json")

    def report(key):
        return json.loads(files["presets/type-lab/" + key + ".json"])

    for key in ("rhythm", "transfer"):
        row = report(key)
        if (
            row["model"] != results["model"]
            or row["dictionary"] != results["dictionary"]
            or row["sha256" if key == "rhythm" else "rhythm"] != rh["sha256"]
        ):
            raise ValueError(f"rerun {key} with the selected models")
    for key in ("texture", "reader"):
        if report(key)["generator"] != results["model"] or report(key)[
            "inventory"
        ] != digest(root / "jis.txt"):
            raise ValueError(
                f"rerun {key} with the selected generator and character list"
            )
    if (
        report("transfer")["reader"] != report("reader")["sha256"]
        or report("texture")["samples"] != report("reader")["samples"]
    ):
        raise ValueError("mismatched classifier or text sample")
    add(
        root / "dictionary.json", "work/type-lab/dictionary.json", results["dictionary"]
    )
    add(root / "dump.sha256", "work/type-lab/dump.sha256")
    for name in ("jis", "common", "train", "val", "test", "probes"):
        filename = name + ".txt"
        add(
            root / filename,
            "work/type-lab/" + filename,
            results["test"] if name == "test" else None,
        )
    for k in ("model", "layout_model", "dictionary"):
        if results[k].encode() not in files["index.html"]:
            raise ValueError("rebuild the editor with this dictionary and model")
    audit = json.loads((root / "fonts/audit.json").read_text())
    if (
        digest(root / "fonts/audit.json")
        != json.loads((root / "fonts/refine.json").read_text())["audit"]
    ):
        raise ValueError("review no longer matches audit")
    for style, info in audit["fonts"].items():
        name = f"fonts/MojiDraft-{style}.ttf"
        add(root / name, name, info["sha256"])
    output = root / "MojiTypeLab.zip"
    files["SHA256SUMS"] = "".join(
        sha256(data).hexdigest() + "  " + k + "\n" for k, data in sorted(files.items())
    ).encode()
    with ZipFile(output.with_suffix(".tmp"), "w") as z:
        for k, data in sorted(files.items()):
            item = ZipInfo("MojiTypeLab/" + k)
            item.external_attr = 0o100644 << 16
            z.writestr(item, data, compress_type=ZIP_DEFLATED, compresslevel=9)
    with ZipFile(output.with_suffix(".tmp")) as z:
        if z.testzip() is not None or any(
            z.read("MojiTypeLab/" + name) != data for name, data in files.items()
        ):
            raise ValueError("archive validation failed")
    output.with_suffix(".tmp").replace(output)
    output.with_suffix(".zip.sha256").write_text(
        digest(output) + "  " + output.name + "\n"
    )
    print(digest(output), output, output.stat().st_size)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["fonts", "zip"])
    p.add_argument("--root", type=Path, default=LAB)
    opt = p.parse_args()
    (fonts if opt.action == "fonts" else package)(opt.root.resolve())
