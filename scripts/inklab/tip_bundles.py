"""KAGE+dependencies text for manual import and the browser stress test.

Reading an existing dump is optional. Nothing is uploaded. For more
examples supply code points with --text or a newline-free UTF-8 list.
"""

from argparse import ArgumentParser
from pathlib import Path
import json
from sources import ROOT

DUMP = Path("work/type-lab/sources/glyphwiki/dump_newest_only.txt")
HEADER = "name | related | data\n-----+---------+-----\n"


def table(path):
    entries = {}
    with path.open(encoding="utf-8-sig") as f:
        for row in f:
            if "|" not in row:
                continue
            p = row.strip().split("|")
            if len(p) == 3:
                entries[p[0].strip()] = p[-1].strip()
    return entries


def dependencies(code):
    for part in code.split("$"):
        fields = part.strip().split(":")
        if fields[0].strip() == "99" and len(fields) > 7:
            yield fields[7].strip()


def bundle(entries, ch):
    name = f"u{ord(ch):x}"
    picked = {}

    def visit(key):
        if key not in entries:
            key = key.split("@", 1)[0]
        if key in picked:
            return
        source = entries[key]
        picked[key] = source
        for item in dependencies(source):
            visit(item)

    visit(name)
    return HEADER + "".join(f"{key} | u3013 | {data}\n" for key, data in picked.items())


def main(a):
    folder = a.out
    folder.mkdir(exist_ok=True, parents=True)
    entries = table(a.dump)
    letters = a.text if not a.file else "".join(a.file.read_text().split())
    sets = []
    for c in dict.fromkeys(letters):
        b = bundle(entries, c)
        if len(letters) <= 64:
            target = folder / f"u{ord(c):x}-kage.txt"
            target.write_text(b)
            print(c, target, len(b))
        sets.append([c, b])
    with (folder / "archive.jsonl").open("w") as f:
        for line in sets:
            f.write(json.dumps(line, ensure_ascii=False, separators=(",", ":")) + "\n")
    print(len(sets))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--dump", type=Path, default=DUMP)
    p.add_argument("--text", default="𠮷髙﨑木小三水幅伯灘奩終裔襷檬臍蝴")
    p.add_argument("--file", type=Path)
    p.add_argument("--out", type=Path, default=ROOT / "nibs" / "bundles")
    main(p.parse_args())
