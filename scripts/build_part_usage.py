"""Index observed, version-resolved GlyphWiki component placements for offline lookup."""

import argparse
import hashlib
import json
import re
import sqlite3
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CODE = re.compile(r"^(u[0-9a-f]{4,5})(?:[-@]|$)")


def family(name, related="u3013"):
    """Keep encoded base identities separate, even across compatibility forms."""
    for value in (name, related):
        match = CODE.match(value)
        if match:
            cp = int(match[1][1:], 16)
            if cp != 0x3013 and not 0x2FF0 <= cp <= 0x2FFF:
                return match[1]
    return None


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify(path):
    sources = json.loads((ROOT / "data/sources.json").read_text())["sources"]
    source = next(r for r in sources if r["id"] == "glyphwiki")
    expected = next(
        a["sha256"] for a in source["artifacts"] if a["name"] == "dump.tar.gz"
    )
    if digest(path) != expected:
        raise ValueError("expected the frozen GlyphWiki archive in data/sources.json")
    return expected


def fields(path):
    with path.open() as f:
        for line in f:
            yield line.rstrip("\n").split("\t")


def index(folder, db, dump_hash):
    db.executescript("""
        CREATE TABLE metadata (key TEXT PRIMARY KEY,value TEXT NOT NULL);
        CREATE TABLE glyph (
            name TEXT PRIMARY KEY, related TEXT NOT NULL, family TEXT, raw TEXT NOT NULL
        ) WITHOUT ROWID;
        CREATE TABLE placement (
            parent TEXT NOT NULL, ordinal INTEGER NOT NULL, part TEXT NOT NULL,
            role TEXT NOT NULL, entry TEXT NOT NULL,
            x1 REAL, y1 REAL, x2 REAL, y2 REAL
        );
    """)
    db.execute("INSERT INTO metadata VALUES ('dump_sha256',?)", (dump_hash,))
    db.executemany(
        "INSERT INTO glyph VALUES (?,?,?,?)",
        ((n, r, family(n, r), s) for n, r, s in fields(folder / "definitions.tsv")),
    )
    db.executemany(
        "INSERT INTO placement VALUES (?,?,?,?,?,?,?,?,?)",
        fields(folder / "placements.tsv"),
    )
    db.executescript("""
        CREATE INDEX by_family ON glyph(family);
        CREATE INDEX by_part ON placement(part,role);
        CREATE UNIQUE INDEX by_parent ON placement(parent,ordinal);
        CREATE VIEW usage AS
            SELECT g.family,p.*,a.family AS parent_family FROM placement AS p
            JOIN glyph AS g ON g.name=p.part JOIN glyph AS a ON a.name=p.parent;
        ANALYZE;
    """)
    return dict(db.execute("SELECT role,count(*) FROM placement GROUP BY role"))


def browse(db, path):
    groups = {}
    query = """
        SELECT g.family,p.role,p.part,count(*) n,min(p.parent)
        FROM placement AS p JOIN glyph AS g ON g.name=p.part
        WHERE g.family IS NOT NULL
        GROUP BY g.family,p.role,p.part
        ORDER BY g.family,p.role,n DESC,p.part
    """
    for code, role, name, n, parent in db.execute(query):
        groups.setdefault(code, {}).setdefault(role, []).append((name, n, parent))
    template = Path(__file__).with_name("part_usage.html").read_text()
    count = db.execute("SELECT count(*) FROM placement").fetchone()[0]
    sha = db.execute("SELECT value FROM metadata WHERE key='dump_sha256'").fetchone()[0]
    payload = json.dumps(groups, ensure_ascii=False, separators=(",", ":")).replace(
        "<", "\\u003c"
    )
    page = template.replace("{{count}}", f"{count:,}").replace("{{hash}}", sha)
    path.write_text(page.replace("{{data}}", payload))
    print(len(groups), "indexed families")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dump", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument(
        "--extractor", type=Path, default=ROOT / "target/release/examples/part_usage"
    )
    args = parser.parse_args()
    if args.out.suffix.lower() != ".sqlite":
        parser.error("--out must end in .sqlite (the search page uses .html)")
    checksum = verify(args.dump)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.out.parent) as tmp:
        folder = Path(tmp)
        subprocess.run([args.extractor, args.dump, folder], check=True)
        path = folder / "usage.sqlite"
        db = sqlite3.connect(path)
        try:
            print(index(folder, db, checksum))
            browse(db, folder / "usage.html")
        finally:
            db.close()
        path.replace(args.out)
        (folder / "usage.html").replace(args.out.with_suffix(".html"))


if __name__ == "__main__":
    main()
