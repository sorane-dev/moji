#!/usr/bin/env python3
"""Build a versioned search register from the pinned source catalog."""

import argparse
from contextlib import closing
import csv
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory

from character_register import CATALOG, LEGACY_PATH, LEGACY_REVISION, MIGRATION, dump_data, import_examples, publish


ROOT = CATALOG.parents[1]
BEFORE = "preview-before"
CORRECTED = "preview-corrected"
LABELS = {BEFORE: "訂正前（検証用）", CORRECTED: "訂正後"}
ACTIVATE = """
    INSERT INTO search_active_version (slot, publication_key) VALUES (1, ?)
    ON CONFLICT (slot) DO UPDATE SET publication_key = excluded.publication_key
"""


def connect(path):
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def review(db, proposal, revision, claim_id, action, reason):
    proposer_id = db.execute("SELECT proposer_id FROM proposals WHERE id = ?", (proposal,)).fetchone()[0]
    revision_id = db.execute("""
        INSERT INTO proposal_revisions (proposal_id, revision, claim_id, action, reason)
        VALUES (?, ?, ?, ?, ?)
    """, (proposal, revision, claim_id, action, reason)).lastrowid
    return db.execute("""
        INSERT INTO reviews (revision_id, reviewer_id, verdict, reason)
        VALUES (?, ?, 'approved', ?)
    """, (revision_id, proposer_id, reason)).lastrowid


def make_searchable(db, path, binary, version):
    output = subprocess.check_output([binary.resolve(), path, version], text=True)
    rows = csv.DictReader(output.splitlines())
    members = [
        (version, f"U+{int(row['member_codepoint'], 16):04X}", f"U+{int(row['representative_codepoint'], 16):04X}")
        for row in rows
    ]
    with db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM search_versions WHERE publication_key = ?", (version,)).fetchone():
            db.executemany("INSERT INTO search_cluster_members VALUES (?, ?, ?)", members)
            db.execute("INSERT INTO search_versions VALUES (?, ?)", (version, LABELS.get(version, f"{version} 版")))


def build(path, originals, binary, version, legacy=None):
    with TemporaryDirectory(dir=path.parent) as staging:
        candidate = Path(staging) / "register.sqlite"
        candidate.touch()
        with closing(connect(candidate)) as db:
            for migration in sorted(MIGRATION.parent.glob("*.sql")):
                db.executescript(migration.read_text())
            with db:
                db.execute("BEGIN IMMEDIATE")
                db.executemany("INSERT INTO namespaces VALUES (?, ?, ?, ?, ?, ?)", [
                    ("unicode", "unicode", "", "", "", 1),
                    ("mj", "mj", "", "", "", 1),
                    ("gj", "gj", "", "", "", 1),
                    ("gj-pua-20260818", "private-use", "", "acgjm", "2026-08-18", 1),
                ])
                snapshots, legacy_ids, _ = import_examples(db, originals, legacy, full_preview=True)
                approvals = ()
                if legacy_ids:
                    user_id = db.execute("INSERT INTO editorial_users DEFAULT VALUES").lastrowid
                    proposal = db.execute("INSERT INTO proposals (proposer_id) VALUES (?)", (user_id,)).lastrowid
                    approval = review(db, proposal, 1, legacy_ids["常用漢字表"], "include", "旧注釈の表示を検証用に再現")
                    approvals = (approval,)
                publish(db, version, snapshots, approvals)
                for kind, expected in [("listed_glyph", 9420), ("provisional_encoding", 9420)]:
                    count = db.execute("""
                        SELECT count(*) FROM published_relations WHERE publication_key = ? AND kind = ?
                    """, (version, kind)).fetchone()[0]
                    if count != expected:
                        raise ValueError(f"{kind}: expected {expected} records, got {count}")
                count = db.execute("""
                    SELECT count(*) FROM variant_cluster_edges WHERE publication_key = ? AND claim_id IN (
                        SELECT claim.id FROM source_claims AS claim WHERE claim.source_predicate = 'kJapaneseNewVariant'
                    )
                """, (version,)).fetchone()[0]
                if count != 364:
                    raise ValueError(f"Expected 364 Unihan Japanese new forms, got {count}")
            make_searchable(db, candidate, binary, version)
            with db:
                db.execute(ACTIVATE, (version,))
        os.link(candidate, path)


def approve(db, path, binary):
    with db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM publications WHERE key = ?", (CORRECTED,)).fetchone():
            proposal, claim_id = db.execute("""
                SELECT revision.proposal_id, result.claim_id
                FROM publication_claims AS result
                JOIN reviews AS review ON review.id = result.review_id
                JOIN proposal_revisions AS revision ON revision.id = review.revision_id
                WHERE result.publication_key = ? AND revision.reason = '旧注釈の表示を検証用に再現'
            """, (BEFORE,)).fetchone()
            evidence = db.execute("""
                SELECT record.id FROM source_records AS record
                JOIN source_snapshots AS snapshot ON snapshot.id = record.snapshot_id
                JOIN publication_inputs AS input ON input.snapshot_id = snapshot.id
                WHERE snapshot.source_key = 'joyo' AND record.locator = 'page:13:壱' AND input.publication_key = ?
            """, (BEFORE,)).fetchone()[0]
            approval = review(db, proposal, 2, claim_id, "exclude", "常用漢字表の13ページは壱（壹）と記載")
            db.execute("INSERT INTO review_evidence VALUES (?, ?)", (approval, evidence))
            snapshots = [row[0] for row in db.execute("""
                SELECT DISTINCT snapshot_id FROM publication_inputs WHERE publication_key = ? ORDER BY snapshot_id
            """, (BEFORE,))]
            publish(db, CORRECTED, snapshots, (approval,))
    make_searchable(db, path, binary, CORRECTED)


def audit(db):
    return [dict(row) for row in db.execute("""
        SELECT result.publication_key, result.status, claim.literal_subject, claim.literal_object, claim.qualifier,
               review.reason, evidence.locator, snapshot.uri
        FROM publication_claims AS result
        JOIN source_claims AS claim ON claim.id = result.claim_id
        JOIN reviews AS review ON review.id = result.review_id
        LEFT JOIN review_evidence AS proof ON proof.review_id = review.id
        LEFT JOIN source_records AS evidence ON evidence.id = proof.record_id
        LEFT JOIN source_snapshots AS snapshot ON snapshot.id = evidence.snapshot_id
        ORDER BY result.publication_key, result.claim_id, evidence.locator
    """)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("build", "build-public", "approve", "activate", "audit", "export"):
        command = commands.add_parser(name)
        command.add_argument("database", type=Path)
        if name in ("build", "build-public", "approve"):
            command.add_argument("--cluster-preview", type=Path, default=ROOT / "target/debug/cluster-preview")
        if name in ("build", "build-public"):
            command.add_argument("--originals", type=Path, required=True)
        if name == "build":
            command.add_argument("--gjs", type=Path, default=ROOT.parent / "gjs")
        if name == "build-public":
            command.add_argument("--version", required=True)
        if name == "activate":
            command.add_argument("version")
        if name == "export":
            command.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.command == "build":
        legacy = subprocess.check_output(["git", "-C", args.gjs, "show", f"{LEGACY_REVISION}:{LEGACY_PATH}"])
        build(args.database, args.originals, args.cluster_preview, BEFORE, legacy)
        return
    if args.command == "build-public":
        if not args.version or args.version in LABELS:
            parser.error("build-public requires a distinct publication version")
        build(args.database, args.originals, args.cluster_preview, args.version)
        return
    with connect(args.database) as db:
        if args.command == "approve":
            approve(db, args.database, args.cluster_preview)
        elif args.command == "activate":
            db.execute(ACTIVATE, (args.version,))
        elif args.command == "audit":
            print(json.dumps(audit(db), ensure_ascii=False, indent=2))
        else:
            db.execute("BEGIN")
            dump_data(db, args.output)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, sqlite3.Error, subprocess.CalledProcessError) as error:
        sys.exit(f"preview_register: {error}")
