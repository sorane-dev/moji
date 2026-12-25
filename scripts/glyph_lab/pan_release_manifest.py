"""Verify every member and link the source, font, web and model packages."""

import argparse
import json
import re
from hashlib import sha256
from pathlib import Path
from shutil import copyfileobj
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import duo_otc
from duo_master import ARCHIVE, LICENSE, TERMS
from pan_archive import DOWNLOAD, LAB, LIMIT, LINK, PREFIX, encode, filename, sanitize
from pan_package import guard
from pan_plan import GROUPS, digest, read
from pan_publish import TAG, VERSION

PREVIOUS = "1bd75b89422ba48b108711a4cd3a04d948a5f33fa8660cf9a5333f930b2731c1"
STYLES = ("Mincho", "Gothic")
FORMATS = ("OTC", "VF-OTC", "WOFF2", "Sources")
DUO_TERMS = {"MJ": "IPA-1.0", "GJ": "OFL-1.1"}
MANIFEST = "release-manifest.json"
SUMS = "SHA256SUMS.txt"
SUPPLEMENT = filename(PREFIX + "-OTC")


def catalog():
    names = [f"Bunsen{s}-PanCJK-{form}" for s in STYLES for form in FORMATS]
    return [filename(stem) for stem in names + [PREFIX, PREFIX + "-Sources", "Bunsen-Models"]]


def checksums(text):
    result = {}
    for row in text.splitlines():
        h, key = row.split("  ", 1)
        sanitize(key)
        guard(key not in result and re.fullmatch("[0-9a-f]{64}", h), "bad checksum entry")
        result[key] = h
    return result


def check_contents(z, root):
    sums = checksums(z.read(root + SUMS).decode("utf-8"))
    guard(sorted(z.namelist()) == sorted(root + name for name in [*sums, SUMS]), "mismatched file list")
    for name, key in sums.items():
        with z.open(root + name) as f:
            h = sha256()
            text = name.endswith((".txt", ".tsv", ".py", ".json", ".css", ".html"))
            tail = b""
            while block := f.read(1024**2):
                h.update(block)
                if text:
                    data = tail + block
                    guard(
                        not any(p in data for p in (b"/home/", b"/Users/", b"file:///")),
                        f"local path in {name}",
                    )
                    tail = block[-12:]
            guard(key == h.hexdigest(), "changed archive member " + name)
    return sums


def verify_scope(meta, sums):
    kind = meta["package"]["kind"]
    if kind in ("source", "duo-source"):
        for name in ("rebuild.py", "pan_codec.py"):
            guard(sums[name] == digest(LAB / name), "source compiler differs from repository")
        if kind == "source":
            guard(
                sums["rebuild_collection.py"] == digest(LAB / "rebuild_collection.py"),
                "collection compiler differs from repository",
            )
    if kind in ("duo", "duo-source", "duo-otc"):
        guard(meta["font_licenses"] == DUO_TERMS and "font_license" not in meta, "wrong Duo terms")
        if kind == "duo-otc":
            guard(
                meta["face_order"] == list(duo_otc.FACES)
                and meta["shared_tables"] == 0
                and set(meta["collections"]) == set(duo_otc.HASHES)
                and meta["source_package"] == filename(PREFIX)
                and meta["development_package"] == filename(PREFIX + "-Sources")
                and sums["duo_otc.py"] == digest(LAB / "duo_otc.py"),
                "wrong Duo collection",
            )
            fonts = {
                n for n in sums if n.lower().endswith((".otf", ".ttf", ".otc", ".ttc", ".woff", ".woff2"))
            }
            guard(fonts == {duo_otc.name("collection", v) for v in duo_otc.HASHES}, "unexpected Duo fonts")
        else:
            guard(set(meta.get("faces", meta.get("otf"))) == set(DUO_TERMS), "Duo requires MJ and GJ only")
        mj, gj = ("Duo/MJ/", "Mincho/GJ/") if kind == "duo-source" else ("MJ/", "GJ/")
        guard(
            sums[mj + TERMS] == LICENSE
            and sums[mj + "Original/ipamjm00601.zip"] == ARCHIVE
            and mj + "REPLACE.txt" in sums
            and gj + "OFL.txt" in sums
            and gj + "LICENSES/ACGJM-OFL.txt" in sums
            and mj + "OFL.txt" not in sums,
            "incomplete original, license or replacement information",
        )
        guard(
            all(
                "EX" not in n
                and "Gothic" not in n
                and (kind == "duo-otc" or not n.endswith((".otc", ".woff2")))
                for n in sums
            ),
            "unexpected Duo contents",
        )
        return
    guard(not any("ipamj" in n.lower() or TERMS in n or "Duo" in n for n in sums), "wrong IPA material")
    guard(meta.get("font_license", meta.get("license")) == "OFL-1.1", "missing OFL designation")
    if kind != "models":
        guard(set(meta.get("faces", meta.get("otf"))) == set(GROUPS), "missing Pan-CJK face")


def inspect(path):
    root = path.stem + "/"
    guard(path.stat().st_size < LIMIT, "oversize release asset")
    with ZipFile(path) as z:
        sums = check_contents(z, root)
        info = json.loads(z.read(root + "manifest.json"))
        entry = info["package"].copy()
        kind = entry["kind"]
        guard(
            entry["filename"] == path.name and info["tag"] == TAG and info["source"] == LINK,
            "wrong edition",
        )
        verify_scope(info, sums)
        if kind == "duo-otc":
            guard(path.name == SUPPLEMENT, "wrong supplement name")
            for v in duo_otc.HASHES:
                name = duo_otc.name("collection", v)
                with TemporaryDirectory() as tmp:
                    path_in = Path(tmp) / name
                    with z.open(root + name) as src, path_in.open("xb") as out:
                        copyfileobj(src, out)
                    record = duo_otc.verify(path_in, v)
                guard(info["collections"][v] == dict(file=name, **record), "wrong embedded OTFs")
        fonts = []
        for name, key in sums.items():
            f = Path(name)
            if f.suffix.lower() not in (".otc", ".otf", ".ttf", ".woff2", ".ttc"):
                continue
            face = "all" if f.suffix == ".otc" else next(g for g in GROUPS if "-" + g in f.stem)
            if kind == "duo-otc":
                terms = {"font_licenses": DUO_TERMS}
            else:
                terms = {"license": DUO_TERMS[face] if kind == "duo" else info["font_license"]}
            fonts.append(
                {
                    "filename": f.name,
                    "archive": path.name,
                    "relative_path": root + name,
                    "style": entry["style"],
                    "variant": "vf" if "-VF" in f.name else "static",
                    "format": f.suffix[1:],
                    "face": face,
                    **terms,
                    "bytes": z.getinfo(root + name).file_size,
                    "sha256": key,
                }
            )
        expected = {"duo": 4, "duo-otc": 2, "woff2": 78, "otc-static": 1, "otc-vf": 1}
        guard(len(fonts) == expected.get(kind, 0), "unexpected font count")
        if kind == "duo":
            guard(
                all(f["relative_path"].startswith(root + f["face"] + "/") for f in fonts),
                "wrong license directory",
            )
        if kind == "models":
            guard(
                len(info["models"]) == 10
                and all(sums[k] == v["sha256"] for k, v in info["models"].items()),
                "incomplete checkpoint set",
            )
        if kind == "duo-source":
            info["predictor"] = json.loads(z.read(root + "Duo/MJ/recipe.json"))["model"]
        if kind in ("otc-vf", "duo"):
            info["qa"] = {
                n: json.loads(z.read(root + "QA/" + n))
                for n in ("MJ-fidelity.json", "MJ-corrections.json", "GJ-fidelity.json")
                if "QA/" + n in sums
            }
            if "QA/MJ-variants.json" in sums:
                v = json.loads(z.read(root + "QA/MJ-variants.json"))
                info["qa"]["variants"] = {
                    "groups": v["groups"],
                    "tested": v["tested"],
                    "same128": len(v["same128"]),
                    "collapsed": len(v["collapsed"]),
                }
    entry.update(
        bytes=path.stat().st_size,
        sha256=digest(path),
        raw_font_bytes=sum(f["bytes"] for f in fonts),
        entries=len(sums) + 1,
        url=DOWNLOAD + "/" + path.name,
    )
    print("checked", path.name, entry["entries"], "entries", flush=True)
    return entry, fonts, info


def match_faces(packages, files):
    results = {}
    for style in STYLES:
        static, vf, web, src = [packages[filename(f"Bunsen{style}-PanCJK-{form}")] for form in FORMATS]
        faces = static["faces"]
        guard(faces == vf["faces"] == web["faces"], "desktop and web checks disagree")
        for group, face in faces.items():
            for v, record in face["verification"].items():
                guard(
                    src["otf"][group][v] == record["single"]
                    and src["otc"][v] == record["sha256"] == files[record["file"]],
                    "OTC source mismatch",
                )
        results[style] = {"faces": faces, "web": web["web"], "qa": vf["qa"]}
    duo = packages[filename(PREFIX)]
    src = packages[filename(PREFIX + "-Sources")]
    for group, face in duo["faces"].items():
        for v, record in face["verification"].items():
            guard(
                src["otf"][group][v] == record["single"] == record["sha256"] == files[record["file"]],
                "Duo source mismatch",
            )
    guard(
        src["otf"]["GJ"] == packages[filename("BunsenMincho-PanCJK-Sources")]["otf"]["GJ"],
        "Duo must use the identical GJ face",
    )
    models = packages[filename("Bunsen-Models")]["models"]
    guard(src["predictor"] in {m["sha256"] for m in models.values()}, "missing MJ predictor")
    results["Duo"] = {"faces": duo["faces"], "font_licenses": DUO_TERMS, "qa": duo["qa"]}
    for style, result in results.items():
        for key in ("count", "visible", "positions"):
            result[key] = sum(f[key] for f in result["faces"].values())
        guard(
            result["count"] == (70782 if style == "Duo" else 125895)
            and result["visible"] == (70769 if style == "Duo" else 125888)
            and result["positions"] == 401 * result["visible"],
            "incomplete edition",
        )
    return results


def publish(out, previous, commit):
    guard(re.fullmatch("[a-f0-9]{40}", commit) and digest(previous) == PREVIOUS, "unknown release base")
    guard(
        {p.name for p in out.iterdir()} - {MANIFEST, SUMS} == set(catalog()), "unexpected output directory"
    )
    old = read(previous)
    archives, fonts, packages = [], [], {}
    for name in catalog():
        entry, rows, meta = inspect(out / name)
        archives.append(entry)
        fonts.extend(rows)
        packages[name] = meta
    guard(len(set(f["filename"] for f in fonts)) == len(fonts) == 164, "unexpected or duplicate fonts")
    results = match_faces(packages, {f["filename"]: f["sha256"] for f in fonts})
    coverage = {k: v for k, v in old["coverage"].items() if k.startswith(("unicode_", "ivd_", "svs_"))}
    coverage.update(
        scope="Pan-CJK",
        source_tag=old["tag"],
        source_manifest=PREVIOUS,
        total_otc_glyph_slots=125895,
        visible_glyphs_per_style=125888,
    )
    manifest = dict(
        schema_version=2,
        tag=TAG,
        short_version="v" + VERSION,
        commit=commit,
        prerelease=False,
        unicode_version=old["unicode_version"],
        ivd_version=old["ivd_version"],
        glyphwiki_snapshot=old["glyphwiki_snapshot"],
        coverage=coverage,
        editions=results,
        archives=archives,
        fonts=fonts,
    )
    data = encode(manifest)
    guard(b"/home/" not in data, "nonportable manifest")
    (out / MANIFEST).write_bytes(data)
    hashes = {a["filename"]: a["sha256"] for a in archives}
    hashes[MANIFEST] = digest(out / MANIFEST)
    (out / SUMS).write_text(
        "".join(f"{key}  {name}\n" for name, key in sorted(hashes.items())), encoding="utf-8"
    )


def supplemental_hashes(folder, manifest):
    """Check the added ZIP separately so the original release manifest stays unchanged."""
    path = folder / SUPPLEMENT
    sidecar = folder / (SUPPLEMENT + ".sha256")
    entry, _, info = inspect(path)
    guard(entry["kind"] == "duo-otc", "wrong supplement")
    expected = checksums(sidecar.read_text(encoding="ascii"))
    guard(expected == {SUPPLEMENT: entry["sha256"]}, "wrong supplement checksum")
    original = manifest["editions"]["Duo"]["faces"]
    for variant, collection in info["collections"].items():
        for face, data in collection["faces"].items():
            guard(
                original[face]["verification"][variant]["sha256"] == data["sha256"],
                "original Duo OTF does not match OTC",
            )
    expected[sidecar.name] = digest(sidecar)
    return expected


def verify_remote(out, release, supplement=None):
    data = read(release)
    guard(data["tag_name"] == TAG and not data["prerelease"], "wrong remote release")
    expected = checksums((out / SUMS).read_text(encoding="utf-8"))
    guard(set(expected) == set(catalog()) | {MANIFEST}, "incomplete local manifest")
    guard(expected[MANIFEST] == digest(out / MANIFEST), "changed release manifest")
    expected[SUMS] = digest(out / SUMS)
    paths = {n: out / n for n in expected}
    if supplement is not None:
        added = supplemental_hashes(supplement, read(out / MANIFEST))
        expected.update(added)
        paths.update({n: supplement / n for n in added})
    guard(sorted(a["name"] for a in data["assets"]) == sorted(expected), "changed remote asset list")
    for asset in data["assets"]:
        n = asset["name"]
        guard(
            asset["state"] == "uploaded"
            and asset["size"] == paths[n].stat().st_size
            and asset["digest"] == "sha256:" + expected[n],
            "unverified upload " + n,
        )
    print("matched", len(expected), "GitHub asset digests", data["html_url"], "draft", data["draft"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--commit")
    parser.add_argument("--remote", type=Path, help="Verify a GitHub release API response")
    parser.add_argument(
        "--supplement", type=Path, help="Directory containing the Duo OTC ZIP and its SHA-256 file"
    )
    opts = parser.parse_args()
    if opts.remote:
        verify_remote(opts.out, opts.remote, opts.supplement)
    elif opts.supplement:
        parser.error("--supplement requires --remote")
    elif opts.previous and opts.commit:
        publish(opts.out, opts.previous, opts.commit)
    else:
        parser.error("provide --previous and --commit, or --remote")
