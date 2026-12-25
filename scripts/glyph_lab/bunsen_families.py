"""Apply the Bunsen family names to the four frozen variable collections.

The previous builders and release checksums remain reproducible. This last
pass reads those outputs, edits only identity fields and verifies every other
table directly on the new OTC. Usage and input hashes are in FAMILIES.md.
"""

import argparse
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from compact_collection import combine, inspect
from duo_otc import digest, install, require

VERSION = "0.13.0"
WEIGHTS = (300, 400, 500, 600, 700)
STYLES = ("Light", "Regular", "Medium", "SemiBold", "Bold")


@dataclass(frozen=True)
class Edition:
    label: str
    english: str
    previous: str
    source_sha: str
    zip_sha: str
    style: str

    @property
    def groups(self):
        return ("MJ", "GJ") if self.style == "Duo" else ("MJ", "GJ", "EX")

    @property
    def stem(self):
        return self.english.replace(" ", "")

    @property
    def source(self):
        return self.previous.split("-v0.")[0] + "-VF.otc"

    @property
    def filename(self):
        return self.stem + "-VF.otc"

    def family(self, group, japanese=False):
        require(group in self.groups, "face absent from this edition")
        # v0.10.0 used the unqualified "Bunsen Mincho GJ" in two collections.
        if japanese:
            return self.label + ("" if group == "MJ" else f" {group}面")
        return self.english + ("" if group == "MJ" else f" {group} Face")


EDITIONS = (
    Edition(
        "文選明朝",
        "Bunsen Mincho",
        "BunsenMincho-Duo-Compact-v0.11.0",
        "5608d926d0f5c20c397e99b5fb16324bbc608ee912563de1835caf34f81e3acd",
        "7dc8b1f63c58e370ed9fef1d521ba31dd913ed42c8fd845c5474b07ac833db54",
        "Duo",
    ),
    Edition(
        "文選明朝 画面版",
        "Bunsen Mincho Screen",
        "BunsenMincho-Duo-Screen-v0.11.0",
        "4721e019427c2bc08ad80581bd954ac0a8963fb31387514eee80ad2dcf754eb9",
        "6287f4e49f589c8ae7f72a8b3d616589006e0d8a414dfb47d7c906f0ab3d66f5",
        "Duo",
    ),
    Edition(
        "文選KAGE明朝",
        "Bunsen KAGE Mincho",
        "BunsenMincho-PanCJK-Compact-v0.12.0",
        "20817c26d893158f26db96bb800f5604691538c97e980eec769a503785257218",
        "dce1993b2d286b14f553671af6aa6ed7bccbd745e17b4b5d30174f3d52f76fbc",
        "Mincho",
    ),
    Edition(
        "文選KAGEゴシック",
        "Bunsen KAGE Gothic",
        "BunsenGothic-PanCJK-Compact-v0.12.0",
        "2c7d180c73351b0795f0c45d2ee306b1ff85ae7fd1d4b55b38ca9ea34d7e8b22",
        "35291c6f2afc93e28587901d628621be27fb2b8b40054711b0f0105d5366626e",
        "Gothic",
    ),
)


def identities(font, edition, group):
    """The fvar instances refer to name IDs, including a separate Regular PS ID."""
    en = edition.family(group)
    ja = edition.family(group, True)
    prefix = en.replace(" ", "")
    version = "Version " + VERSION
    fields = {
        (1, 0x409): en,
        (1, 0x411): ja,
        (3, 0x409): f"MOJI:{en} VF:{version}",
        (4, 0x409): en + " Regular",
        (4, 0x411): ja + " Regular",
        (5, 0x409): version,
        (6, 0x409): prefix + "-Regular",
        (25, 0x409): prefix,
    }
    (axis,) = font["fvar"].axes
    require(
        (axis.axisTag, axis.minValue, axis.defaultValue, axis.maxValue)
        == ("wght", 300, 400, 700),
        "unexpected axis",
    )
    for instance, weight, style in zip(
        font["fvar"].instances, WEIGHTS, STYLES, strict=True
    ):
        require(instance.coordinates == {"wght": weight}, "unexpected instance")
        require(
            font["name"].getDebugName(instance.subfamilyNameID) == style,
            "unexpected style",
        )
        require(256 <= instance.postscriptNameID <= 32767, "missing instance name")
        fields[instance.postscriptNameID, 0x409] = f"{prefix}-{style}"
    return fields


def rename_face(source, index, edition, dest):
    from fontTools.ttLib import TTFont
    from fontTools.ttLib.sfnt import SFNTWriter

    with TTFont(source, fontNumber=index, lazy=True, recalcTimestamp=False) as f:
        names = f["name"]
        for (name_id, lang), text in identities(
            f, edition, edition.groups[index]
        ).items():
            record = names.getName(name_id, 3, 1, lang)
            require(record is not None, f"missing name {name_id}/{lang}")
            record.string = text.encode(record.getEncoding())
        f["head"].fontRevision = float(VERSION.rsplit(".", 1)[0])
        # No decompilation/repacking of outlines, hints or layout tables.
        with dest.open("w+b") as stream:
            writer = SFNTWriter(stream, len(f.reader.tables), f.sfntVersion)
            for tag in f.reader.tables:
                writer[tag] = (
                    f[tag].compile(f) if tag in ("name", "head") else f.reader[tag]
                )
            writer.close()


def verify(source, target, edition):
    from fontTools.ttLib import TTFont

    require(digest(source) == edition.source_sha, "wrong source collection")
    require(target.stat().st_size <= 128_000_000, "collection size limit")
    parts = inspect(target)
    require(len(parts) == len(edition.groups), "face count")
    for i, group in enumerate(edition.groups):
        with (
            TTFont(source, fontNumber=i, lazy=True) as old,
            TTFont(target, fontNumber=i, lazy=True) as new,
        ):
            require(
                set(new.reader.keys()) == set(old.reader.keys()), "table set changed"
            )
            for tag in old.reader.tables:
                if tag == "name":
                    continue
                a, b = old.reader[tag], new.reader[tag]
                if tag == "head":
                    # Skip only fontRevision and checkSumAdjustment.
                    a, b = a[:4] + a[12:], b[:4] + b[12:]
                    require(
                        abs(new["head"].fontRevision - float(VERSION.rsplit(".", 1)[0]))
                        < 1 / 65536,
                        "wrong revision",
                    )
                require(a == b, f"{group}: {tag} changed")
            fields = identities(old, edition, group)
            expected = {
                (n.nameID, n.platformID, n.platEncID, n.langID): fields.get(
                    (n.nameID, n.langID), n.toUnicode()
                )
                for n in old["name"].names
            }
            actual = {
                (n.nameID, n.platformID, n.platEncID, n.langID): n.toUnicode()
                for n in new["name"].names
            }
            require(
                expected == actual and len(actual) == len(new["name"].names),
                f"{group}: names",
            )
            parts[i].update(
                family=edition.family(group),
                japanese=edition.family(group, True),
                glyphs=new["maxp"].numGlyphs,
            )
    return {
        "name": target.name,
        "sha256": digest(target),
        "bytes": target.stat().st_size,
        "faces": parts,
    }


def build(source, out, edition):
    require(digest(source) == edition.source_sha, "wrong source collection")
    out.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out) as staging:
        folder = Path(staging)
        faces = [folder / (g + ".ttf") for g in edition.groups]
        for i, path in enumerate(faces):
            rename_face(source, i, edition, path)
        target = folder / edition.filename
        combine(faces, target)
        result = verify(source, target, edition)
        install(target, out / target.name)
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="one v0.11.0 or v0.12.0 OTC")
    parser.add_argument("output", type=Path, help="output directory")
    args = parser.parse_args()
    token = digest(args.source)
    config = next((e for e in EDITIONS if e.source_sha == token), None)
    if config is None:
        parser.error("not a supported original variable collection")
    result = build(args.source, args.output, config)
    print(result["sha256"], result["name"], result["bytes"])
