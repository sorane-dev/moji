"""File boundary between the readers and the outline tools."""

from __future__ import annotations

import csv
import json
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from noto_parts import check, sha

from .model import Structure


def dump(path, value):
    path.write_text(
        json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf8",
    )


def lines(path, records):
    with path.open("w", encoding="utf8", newline="") as stream:
        for record in records:
            stream.write(
                json.dumps(
                    record, ensure_ascii=False, sort_keys=True, separators=(",", ":")
                )
                + "\n"
            )


def table(path, header, rows):
    with path.open("w", encoding="utf8", newline="") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


def trees(path, *, model=Structure):
    """One line per identity. Coordinates and donor slots are not instructions."""
    result = {}
    with path.open(encoding="utf8") as stream:
        for raw in stream:
            record = json.loads(raw)
            label = record["id"]
            check(
                isinstance(label, str)
                and label
                and label not in result
                and set(record) == {"id", "tree"},
                f"Repeated or invalid identity {label}",
            )
            result[label] = model.parse(record["tree"])
    return result


def report(folder, stage):
    meta = json.loads((folder / "summary.json").read_text(encoding="utf8"))
    check(meta["stage"] == stage and meta["schema"] == 1, "Wrong component report")
    for name, digest in meta["files"].items():
        rel = Path(name)
        check(
            not rel.is_absolute()
            and ".." not in rel.parts
            and (folder / rel).resolve().is_relative_to(folder.resolve())
            and (folder / rel).is_file()
            and sha(folder / rel) == digest,
            "Changed report file " + name,
        )
    return meta


@contextmanager
def destination(path, stage):
    check(not path.exists(), f"Choose a new directory: {path}")
    path.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=path.parent) as tmp:
        out = Path(tmp) / "report"
        out.mkdir()
        meta = {"schema": 1, "stage": stage}
        yield out, meta
        meta["files"] = {
            p.relative_to(out).as_posix(): sha(p)
            for p in sorted(out.rglob("*"))
            if p.is_file()
        }
        dump(out / "summary.json", meta)
        check(not path.exists(), "Report already exists")
        out.rename(path)
