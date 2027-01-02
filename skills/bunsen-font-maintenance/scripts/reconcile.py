#!/usr/bin/env python3
"""Reconcile Japanese review TSVs by figure ID. Read-only, stdlib only."""

import argparse
import csv
import hashlib
import json
import pathlib
import re
import sys

Path = pathlib.Path


def data(directory):
    results = directory / "screen-info.json"
    index = directory / "summary.json"
    source = directory / "structure.tsv"
    if results.is_file():
        info = json.loads(results.read_text(encoding="utf-8"))
        expected = sum(info["counts"].values())
        if (
            hashlib.sha256(source.read_bytes()).hexdigest()
            != info["output_sha256"]["structure.tsv"]
        ):
            raise ValueError("inspection data digest mismatch")
        if (
            index.is_file()
            and json.loads(index.read_text(encoding="utf-8"))["proof"] != info["proof"]
        ):
            raise ValueError("mixed font editions in data directory")
    else:
        info = json.loads(index.read_text(encoding="utf-8"))
        expected = info["summary"]["registry"]
    with (directory / "structure.tsv").open(encoding="utf-8-sig", newline="") as f:
        rows = {}
        for row in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
            if row["figure"] in rows:
                raise ValueError("duplicate figure")
            rows[row["figure"]] = row
    if len(rows) != expected or not re.fullmatch("[0-9a-f]{64}", info["proof"]):
        raise ValueError("incomplete inspection data")
    return info["proof"], rows


def fields(key, row):
    face = key[:2]
    return [
        "" if face == "GJ" else "IPAmj:" + row["ref_gid"],
        "KAGE " + face + ":" + row["KAGE_gid"],
        "OFL " + face + ":" + row["OFL_gid"],
    ]


def safe(value):
    text = str(value or "").replace("\n", " ").replace("\r", " ").replace("\t", " ")
    return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) else text


def reconcile(source, current, prior=None):
    digest, table = data(current)
    old_digest, old_table = data(prior) if prior else ("", {})
    with source.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE)
        if not {
            "番号",
            "入力",
            "置換",
            "判定",
            "メモ",
            "SHA256",
            "IPAmj",
            "KAGE",
            "OFL GID",
        } <= set(reader.fieldnames or []):
            raise ValueError("expected an exported Bunsen proof TSV")
        for n, record in enumerate(reader, 2):
            if None in record or None in record.values():
                raise ValueError(f"malformed row {n}")
            label = record["番号"].upper()
            origin = record["SHA256"].lower()
            original = [record[k] for k in ("IPAmj", "KAGE", "OFL GID")]
            review = record["判定"] or ("メモあり" if record["メモ"] else "未確認")
            row = table.get(label)
            mapped = fields(label, row) if row else ["", "", ""]
            old = (
                table.get(label)
                if origin == digest
                else old_table.get(label)
                if origin == old_digest
                else None
            )
            if not re.fullmatch("[0-9a-f]{64}", origin):
                state = "SHA256不正"
            elif not row:
                state = "番号未照合"
            elif old is None and origin in (old_digest, digest):
                state = "旧版の番号なし"
            elif old and fields(label, old) != original:
                state = "旧GIDの対応を確認"
            elif origin == digest:
                state = "同一版"
            elif old:
                state = "旧版照合済・再確認"
            else:
                state = "旧版未照合・再確認"
            yield [
                n,
                label,
                state,
                review,
                record["メモ"],
                record["入力"],
                record["置換"],
                *mapped,
                row["review"] if row else "",
                row["reasons"] if row else "",
                origin,
                digest,
            ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("review", type=Path)
    parser.add_argument(
        "data", type=Path, help="current verification site data directory"
    )
    parser.add_argument("--prior", type=Path, help="earlier site data directory")
    args = parser.parse_args()
    w = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    w.writerow(
        [
            "行",
            "番号",
            "照合",
            "判定",
            "メモ",
            "旧入力",
            "旧置換",
            "IPAmj",
            "KAGE",
            "OFL GID",
            "自動検出",
            "検出理由",
            "旧SHA256",
            "新SHA256",
        ]
    )
    unresolved = 0
    for row in reconcile(args.review, args.data, args.prior):
        if row[2] not in ("同一版", "旧版照合済・再確認"):
            unresolved += 1
        w.writerow([safe(cell) for cell in row])
    if unresolved:
        print(f"{unresolved} 件は旧版との照合が必要です。", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
