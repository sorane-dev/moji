#!/usr/bin/env python3
"""Promote already audited Mincho/Gothic packages to a coordinated set version.

Only OpenType version metadata is changed. All outline, variation and layout
tables are checked byte-for-byte against the audited package before archiving.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

from fontTools.ttLib import TTCollection, TTFont
from fontTools.ttLib.sfnt import calcChecksum, readTTCHeader

from compact_collection import combine, digest, extract

MAC_EPOCH = 2_082_844_800
SFNT_CHECKSUM = 0xB1B0AFBA


def repair_collection_checksums(path: Path) -> None:
    with TTCollection(path, lazy=True) as collection, path.open("r+b") as stream:
        offsets = readTTCHeader(stream).offsetTable
        for font, offset in zip(collection.fonts, offsets, strict=True):
            tables = font.reader.tables
            stream.seek(offset)
            directory = stream.read(12 + 16 * len(tables))
            total = calcChecksum(directory) - offset * len(tables)
            total += sum(table.checkSum for table in tables.values())
            stream.seek(tables["head"].offset + 8)
            stream.write(struct.pack(">I", (SFNT_CHECKSUM - total) & 0xFFFFFFFF))


def version_number(value: str) -> float:
    match = re.fullmatch(r"(\d+)\.(\d+)\.\d+", value)
    if not match:
        raise ValueError(f"invalid version: {value}")
    return int(match[1]) + int(match[2]) / 100


def bump_font(source: Path, output: Path, old_version: str, new_version: str, epoch: int) -> dict:
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        root = Path(tmp)
        parts = []
        with TTCollection(source, lazy=True, recalcTimestamp=False) as before:
            for index, old in enumerate(before.fonts):
                font = TTFont(source, fontNumber=index, recalcTimestamp=False, recalcBBoxes=False)
                for record in font["name"].names:
                    try:
                        value = record.toUnicode()
                    except Exception:
                        continue
                    if old_version in value:
                        record.string = value.replace(old_version, new_version).encode(record.getEncoding())
                font["head"].fontRevision = version_number(new_version)
                font["head"].modified = epoch + MAC_EPOCH
                part = root / f"face-{index}.ttf"
                font.save(part)
                font.close()
                parts.append(part)
        with TTCollection(source, lazy=True) as original:
            is_gothic = "gothic" in (original[0]["name"].getDebugName(1) or "").lower()
        if is_gothic:
            collection = TTCollection()
            collection.fonts = [TTFont(part, recalcTimestamp=False) for part in parts]
            collection.save(output, shareTables=False)
            for font in collection.fonts:
                font.close()
            repair_collection_checksums(output)
        else:
            combine(parts, output)
        with TTCollection(source, lazy=True) as before, TTCollection(output, lazy=True, checkChecksums=2) as after:
            if len(before.fonts) != len(after.fonts):
                raise ValueError("font face count changed")
            for old, new in zip(before.fonts, after.fonts, strict=True):
                if set(old.reader.keys()) != set(new.reader.keys()):
                    raise ValueError("font table inventory changed")
                for table in old.reader.keys():
                    if table not in {"name", "head"} and old.reader[table] != new.reader[table]:
                        raise ValueError(f"non-metadata table changed: {table}")
                if abs(new["head"].fontRevision - version_number(new_version)) > 1 / 65536:
                    raise ValueError("font revision was not updated")
    return {"before_sha256": digest(source), "after_sha256": digest(output), "bytes": output.stat().st_size}


def file_map(path: Path) -> dict[str, bytes]:
    with ZipFile(path) as archive:
        return {name: archive.read(name) for name in archive.namelist() if not name.endswith("/")}


def rewrite_json(data: bytes, old_version: str, new_version: str, hashes: dict[str, str]) -> bytes:
    value = json.loads(data)

    def walk(item):
        if isinstance(item, dict):
            for key, child in list(item.items()):
                if isinstance(child, str):
                    item[key] = hashes.get(child, child.replace(old_version, new_version))
                else:
                    walk(child)
        elif isinstance(item, list):
            for index, child in enumerate(item):
                if isinstance(child, str):
                    item[index] = hashes.get(child, child.replace(old_version, new_version))
                else:
                    walk(child)

    walk(value)
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()


def write_archive(path: Path, entries: dict[str, bytes], epoch: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.fromtimestamp(epoch, UTC).timetuple()[:6]
    with ZipFile(path, "x", compression=ZIP_DEFLATED, compresslevel=9) as archive:
        for name in sorted(entries):
            info = ZipInfo(name, stamp)
            info.compress_type = (
                ZIP_STORED if name.lower().endswith((".otc", ".zip", ".woff2", ".png", ".webp"))
                else ZIP_DEFLATED
            )
            info.external_attr = 0o100644 << 16
            archive.writestr(info, entries[name], compresslevel=9 if info.compress_type == ZIP_DEFLATED else None)


def promote_archive(source: Path, output: Path, new_version: str, epoch: int) -> dict:
    old_version = "0.23.0"
    entries = file_map(source)
    font_names = [name for name in entries if name.endswith(".otc")]
    if len(font_names) != 1:
        raise ValueError(f"expected exactly one OTC in {source}")
    font_name = font_names[0]
    with TemporaryDirectory() as tmp:
        target = Path(tmp) / Path(font_name).name
        before_split = Path(tmp) / "before"
        after_split = Path(tmp) / "after"
        before_split.mkdir()
        after_split.mkdir()
        old_font = Path(tmp) / "source.otc"
        with ZipFile(source) as archive:
            old_font.write_bytes(archive.read(font_name))
        with TTCollection(old_font, lazy=True) as collection:
            font_epoch = collection[0]["head"].modified - MAC_EPOCH
            if any(face["head"].modified - MAC_EPOCH != font_epoch for face in collection.fonts):
                raise ValueError("faces have different build timestamps")
        info = bump_font(old_font, target, old_version, new_version, font_epoch)
        old_parts = extract(old_font, before_split)
        new_parts = extract(target, after_split)
        hashes = {info["before_sha256"]: info["after_sha256"]}
        hashes.update({digest(a): digest(b) for a, b in zip(old_parts, new_parts, strict=True)})
        entries[font_name] = target.read_bytes()
        report_path = next((n for n in entries if n.endswith("QA/verification.json")), None)
        if report_path:
            report = json.loads(entries[report_path])
            report = update_json_versions(report, old_version, new_version, hashes)
            if isinstance(report.get("collection"), dict):
                report["collection"]["sha256"] = info["after_sha256"]
                report["collection"]["bytes"] = info["bytes"]
                for face, part in zip(report["collection"].get("faces", []), new_parts, strict=False):
                    face["sha256"] = digest(part)
            entries[report_path] = (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode()
        for name, content in list(entries.items()):
            if name.endswith(".json") and name != report_path:
                entries[name] = rewrite_json(content, old_version, new_version, hashes)
            elif name.endswith((".txt", ".md", ".html", ".py")):
                try:
                    text = content.decode("utf-8")
                except UnicodeDecodeError:
                    continue
                for old, new in hashes.items():
                    text = text.replace(old, new)
                text = text.replace(old_version, new_version)
                if name.endswith("bunsen_mincho.py"):
                    text = text.replace("fontRevision = 0.23", f"fontRevision = {version_number(new_version):.2f}")
                entries[name] = text.encode()
        # Rename the package root and any version-bearing filenames.
        renamed = {}
        for name, content in entries.items():
            renamed[name.replace(old_version, new_version)] = content
        entries = renamed
        sums_name = next((n for n in entries if n.endswith("SHA256SUMS.txt")), None)
        if sums_name:
            root_prefix = str(Path(sums_name).parent)
            rows = []
            for name, content in sorted(entries.items()):
                if name == sums_name:
                    continue
                rel = name[len(root_prefix) + 1 :] if root_prefix != "." and name.startswith(root_prefix + "/") else name
                rows.append(f"{hashlib.sha256(content).hexdigest()}  {rel}\n")
            entries[sums_name] = "".join(rows).encode("ascii")
        root = next((name.split("/", 1)[0] for name in entries if "/" in name), "")
        if root:
            entries[f"{root}/QA/reversion.json"] = (
                json.dumps(
                    {"from": old_version, "to": new_version, **info,
                     "changed_tables": ["name", "head"],
                     "unchanged_tables": "all remaining tables byte-identical per face"},
                    ensure_ascii=False, indent=2,
                ) + "\n"
            ).encode()
            # Include the reversion receipt in the package's internal checksum list.
            if sums_name:
                rows = []
                for name, content in sorted(entries.items()):
                    if name == sums_name:
                        continue
                    rel = name[len(root) + 1 :] if name.startswith(root + "/") else name
                    rows.append(f"{hashlib.sha256(content).hexdigest()}  {rel}\n")
                entries[sums_name] = "".join(rows).encode("ascii")
        write_archive(output, entries, epoch)
        return {**info, "archive_sha256": digest(output)}


def promote_source_archive(source: Path, output: Path, old_version: str, new_version: str,
                           font_hashes: dict[str, str], epoch: int) -> str:
    entries = file_map(source)
    revised = {}
    for name, content in entries.items():
        name = name.replace(old_version, new_version)
        if name.endswith(".json"):
            content = rewrite_json(content, old_version, new_version, font_hashes)
        elif name.endswith((".txt", ".md", ".py")):
            try:
                text = content.decode("utf-8")
            except UnicodeDecodeError:
                text = ""
            if text:
                for old, new in font_hashes.items():
                    text = text.replace(old, new)
                text = text.replace(old_version, new_version)
                if name.endswith("gothic_release.py"):
                    text = text.replace("FONT_REVISION = 0.23", f"FONT_REVISION = {version_number(new_version):.2f}")
                if name.endswith("bunsen_mincho.py"):
                    text = text.replace("fontRevision = 0.23", f"fontRevision = {version_number(new_version):.2f}")
                content = text.encode()
        revised[name] = content
    sums_name = next((n for n in revised if n.endswith("SHA256SUMS.txt")), None)
    if sums_name:
        root = sums_name.rsplit("/", 1)[0]
        lines = []
        for name, content in sorted(revised.items()):
            if name == sums_name:
                continue
            rel = name[len(root) + 1 :] if name.startswith(root + "/") else name
            lines.append(f"{hashlib.sha256(content).hexdigest()}  {rel}\n")
        revised[sums_name] = "".join(lines).encode("ascii")
    write_archive(output, revised, epoch)
    return digest(output)


def update_json_versions(value, old_version, new_version, hashes):
    if isinstance(value, dict):
        result = {}
        for key, child in value.items():
            if isinstance(child, str):
                result[key] = hashes.get(child, child.replace(old_version, new_version))
            else:
                result[key] = update_json_versions(child, old_version, new_version, hashes)
        return result
    if isinstance(value, list):
        return [update_json_versions(child, old_version, new_version, hashes) if not isinstance(child, str)
                else hashes.get(child, child.replace(old_version, new_version)) for child in value]
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mincho", type=Path, required=True, help="audited Mincho v0.23 ZIP")
    parser.add_argument("--gothic", type=Path, required=True, help="audited Gothic v0.23 ZIP")
    parser.add_argument("--gothic-source", type=Path, required=True, help="editable Gothic v0.23 source ZIP")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--version", default="0.24.0")
    parser.add_argument("--epoch", type=int, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    reports = {}
    for style, source in (("mincho", args.mincho), ("gothic", args.gothic)):
        target = args.out / source.name.replace("0.23.0", args.version)
        reports[style] = promote_archive(source, target, args.version, args.epoch)
    gothic_report = reports["gothic"]
    source_target = args.out / args.gothic_source.name.replace("0.23.0", args.version)
    reports["gothic_sources"] = {"archive_sha256": promote_source_archive(
        args.gothic_source, source_target, "0.23.0", args.version,
        {gothic_report["before_sha256"]: gothic_report["after_sha256"]}, args.epoch)}
    for path in sorted(args.out.glob("*.zip")):
        print(hashlib.sha256(path.read_bytes()).hexdigest(), path.name)
    promotion = args.out / "promotion.json"
    promotion.write_text(json.dumps({"version": args.version, "epoch": args.epoch, "fonts": reports}, indent=2) + "\n")
    sums = []
    for path in sorted(args.out.iterdir()):
        if path.is_file() and path.name != "SHA256SUMS.txt":
            sums.append(f"{digest(path)}  {path.name}\n")
    (args.out / "SHA256SUMS.txt").write_text("".join(sums), encoding="ascii")


if __name__ == "__main__":
    main()
