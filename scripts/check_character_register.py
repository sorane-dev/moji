#!/usr/bin/env python3
"""Exercise the schema with a small set of pinned originals and legacy records."""

import argparse
import csv
from hashlib import sha256
from pathlib import Path
import sqlite3
import subprocess

from character_register import (
    CATALOG, JAPANESE_VARIANT_PARSER, LEGACY_PATH, LEGACY_REVISION, MIGRATION,
    claim, dump_data, identifier, import_examples, import_legacy_row, publish, remember,
)


def cluster_examples(db):
    first, middle, last = [("unicode", value) for value in ("U+7532", "U+4E59", "U+4E19")]

    def edge(key, left, right):
        raw = f"{left[1]} {right[1]}"
        snapshot = remember(db, "source_snapshots", {
            "source_key": key, "version": "1", "artifact": "example", "sha256": sha256(raw.encode()).hexdigest(),
        }, {"uri": None, "terms": "Synthetic cluster fixture", "permits_public_index": 1})
        claim_id = claim(db, snapshot, "line:1", raw, "edge", "fixture equivalence", "variant_equivalent", left, right)
        return snapshot, claim_id

    def proposal():
        return db.execute("INSERT INTO proposals (proposer_key) VALUES ('cluster-contributor')").lastrowid

    def approve(revision_id):
        return db.execute("""
            INSERT INTO reviews (revision_id, reviewer_key, verdict, reason)
            VALUES (?, 'cluster-reviewer', 'approved', '合成例の判断')
        """, (revision_id,)).lastrowid

    def reject_claim(claim_id):
        revision = db.execute("""
            INSERT INTO proposal_revisions (proposal_id, revision, claim_id, action, reason)
            VALUES (?, 1, ?, 'exclude', '資料一件を採用しない')
        """, (proposal(), claim_id)).lastrowid
        return approve(revision)

    def pair_review(proposal_id, revision, first_id, second_id, action):
        revision_id = db.execute("""
            INSERT INTO proposal_revisions (proposal_id, revision, first_id, second_id, purpose, action, reason)
            VALUES (?, ?, ?, ?, 'variant_cluster', ?, 'クラスタでの字の組に対する判断')
        """, (proposal_id, revision, first_id, second_id, action)).lastrowid
        return approve(revision_id)

    original_a, support_a = edge("fixture-a", first, middle)
    original_b, support_b = edge("fixture-b", middle, first)
    original_bridge, bridge = edge("fixture-bridge", middle, last)
    original_direct, direct = edge("fixture-direct", first, last)
    inputs = (original_a, original_b, original_bridge, original_direct)
    source_exclusion = reject_claim(support_a)
    publish(db, "cluster-source-exclusion", inputs, (source_exclusion,))
    assert {row[0] for row in db.execute("""
        SELECT claim_id FROM variant_cluster_edges WHERE publication_key = 'cluster-source-exclusion'
    """)} == {support_b, bridge, direct}

    first_id, second_id = sorted((identifier(db, *first), identifier(db, *last)))
    pair_proposal = proposal()
    separate = pair_review(pair_proposal, 1, first_id, second_id, "separate")
    publish(db, "cluster-conflict", inputs, (source_exclusion,), (separate,))
    bridge_exclusion = reject_claim(bridge)
    publish(db, "cluster-resolved", inputs, (source_exclusion, bridge_exclusion), (separate,))

    withdraw = pair_review(pair_proposal, 2, first_id, second_id, "withdraw")
    publish(db, "cluster-withdrawn", inputs, (source_exclusion, bridge_exclusion), (withdraw,))
    assert {row[0] for row in db.execute("""
        SELECT claim_id FROM published_relations WHERE publication_key = 'cluster-resolved'
    """)} == {support_b, direct}
    assert [tuple(row) for row in db.execute("""
        SELECT publication_key, review_id FROM variant_cluster_separations ORDER BY publication_key
    """)] == [("cluster-conflict", separate), ("cluster-resolved", separate)]
    return separate, support_b, bridge


def exercise(db, originals, legacy):
    db.executescript(MIGRATION.read_text())
    db.execute("BEGIN IMMEDIATE")
    db.executemany("INSERT INTO namespaces VALUES (?, ?, ?, ?, ?, ?)", [
        ("unicode", "unicode", "", "", "", 1),
        ("mj", "mj", "", "", "", 1),
        ("gj", "gj", "", "", "", 1),
        ("gj-pua-20260818", "private-use", "", "acgjm", "2026-08-18", 1),
        ("org-a", "local", "example-a", "external", "1", 0),
        ("org-b", "local", "example-b", "external", "1", 0),
    ])
    assert identifier(db, "org-a", "U+E000") != identifier(db, "org-b", "U+E000")
    snapshots, legacy_ids, evidence = import_examples(db, originals, legacy)
    assert import_examples(db, originals, legacy) == (snapshots, legacy_ids, evidence)
    unihan_snapshot = snapshots[0]
    publish(db, "unihan-japanese-new", (unihan_snapshot,), parser_version=JAPANESE_VARIANT_PARSER)
    assert db.execute("""
        SELECT count(*) FROM variant_cluster_edges WHERE publication_key = 'unihan-japanese-new'
    """).fetchone()[0] == 364

    legacy_claim = legacy_ids["常用漢字表"]
    proposal = db.execute("INSERT INTO proposals (proposer_key) VALUES ('demo-contributor')").lastrowid
    prior_revision = db.execute("""
        INSERT INTO proposal_revisions (proposal_id, revision, claim_id, action, reason)
        VALUES (?, 1, ?, 'include', '試験用に誤った出典を以前の公開版へ反映')
    """, (proposal, legacy_claim)).lastrowid
    prior_approval = db.execute("""
        INSERT INTO reviews (revision_id, reviewer_key, verdict, reason)
        VALUES (?, 'demo-reviewer', 'approved', '合成した旧版の採用判断')
    """, (prior_revision,)).lastrowid
    publish(db, "before-review", snapshots, (prior_approval,))
    revisions = []
    for revision, reason in [(2, "常用漢字表の参照を再確認"), (3, "PDF 13ページは壱（壹）")]:
        revisions.append(db.execute("""
            INSERT INTO proposal_revisions (proposal_id, revision, claim_id, action, reason)
            VALUES (?, ?, ?, 'exclude', ?)
        """, (proposal, revision, legacy_claim, reason)).lastrowid)
    approval_sql = """
        INSERT INTO reviews (revision_id, reviewer_key, verdict, reason)
        VALUES (?, 'demo-reviewer', 'approved', '原表の新旧字体と異なる')
    """
    try:
        db.execute(approval_sql, (revisions[0],))
    except sqlite3.IntegrityError as error:
        assert "proposal revision is stale" in str(error)
    else:
        raise AssertionError("A stale proposal revision was approved")
    approval = db.execute(approval_sql, (revisions[1],)).lastrowid
    db.execute("INSERT INTO review_evidence VALUES (?, ?)", (approval, evidence))
    publish(db, "after-review", snapshots, (approval,))

    # This edited source is intentionally synthetic. A change of input must not reuse a prior review.
    amended = legacy.decode().splitlines()[503].replace(",一,U+4E00,", ",壱,U+58F1,")
    amended_snapshot = remember(db, "source_snapshots", {
        "source_key": "gjs-v2n", "version": "synthetic-next", "artifact": LEGACY_PATH,
        "sha256": sha256(amended.encode()).hexdigest(),
    }, {"uri": None, "terms": "Synthetic test data", "permits_public_index": 0})
    amended_claim = import_legacy_row(db, amended_snapshot, amended)["常用漢字表"]
    publish(db, "new-input", tuple(amended_snapshot if source == snapshots[2] else source for source in snapshots))

    # A public source flag alone cannot make an organization's local identifier public.
    scoped_example = "sample organization's U+E000 designation"
    local_snapshot = remember(db, "source_snapshots", {
        "source_key": "synthetic-local", "version": "1", "artifact": "example",
        "sha256": sha256(scoped_example.encode()).hexdigest(),
    }, {"uri": None, "terms": "Synthetic test data", "permits_public_index": 1})
    claim(db, local_snapshot, "line:1", scoped_example, "designation", "local designator", "listed_glyph",
          ("org-a", "U+E000"))
    publish(db, "scope-check", (local_snapshot,))
    assert not db.execute("SELECT 1 FROM published_relations WHERE publication_key = 'scope-check'").fetchall()

    def status(version, claim_id):
        return tuple(db.execute("""
            SELECT status, review_id FROM publication_claims WHERE publication_key = ? AND claim_id = ?
        """, (version, claim_id)).fetchone())

    assert status("before-review", legacy_claim) == ("included", prior_approval)
    assert status("after-review", legacy_claim) == ("excluded", approval)
    assert [row[0] for row in db.execute("SELECT publication_key FROM published_relations WHERE claim_id = ?",
                                         (legacy_claim,))] == ["before-review"]
    assert status("after-review", legacy_ids["東京文化財研究所"]) == ("pending", None)
    assert status("new-input", amended_claim) == ("pending", None)
    assert db.execute("SELECT count(*) FROM source_records WHERE snapshot_id = ?", (snapshots[2],)).fetchone()[0] == 1
    assert db.execute("SELECT record_id FROM review_evidence WHERE review_id = ?", (approval,)).fetchone()[0] == evidence
    related = {tuple(row) for row in db.execute("""
        SELECT kind, object_value, source_key FROM published_relations
        WHERE publication_key = 'after-review' AND subject_namespace = 'unicode' AND subject_value = 'U+58F9'
    """)}
    assert related == {
        ("japanese_new_form", "U+58F1", "joyo"), ("japanese_new_form", "U+58F1", "unicode-unihan"),
        ("semantic_variant", "U+4E00", "unicode-unihan"), ("semantic_variant", "U+5F0C", "unicode-unihan"),
        ("specialized_semantic_variant", "U+4E00", "unicode-unihan"),
    }
    assert {tuple(row) for row in db.execute("""
        SELECT ivs.subject_value, shrink.object_value
        FROM published_relations AS ivs JOIN published_relations AS shrink
          ON (ivs.publication_key, ivs.object_namespace, ivs.object_value) =
             (shrink.publication_key, shrink.subject_namespace, shrink.subject_value)
        WHERE ivs.publication_key = 'after-review' AND ivs.kind = 'registered_ivs' AND shrink.kind = 'shrink'
    """)} == {("U+36A2 U+E0100", "U+4FAE"), ("U+36A2 U+E0101", "U+5974")}
    assert [row[0] for row in db.execute("""
        SELECT object_value FROM published_relations
        WHERE publication_key = 'after-review' AND kind = 'mj_mapping' AND subject_value = 'U+36A2'
    """)] == ["MJ000584"]
    assert {tuple(row) for row in db.execute("""
        SELECT kind, object_namespace, object_value, locator FROM published_relations
        WHERE publication_key = 'after-review' AND subject_namespace = 'gj' AND subject_value = 'GJ000001'
    """)} == {
        ("listed_glyph", None, None, "page:570:GJ000001"),
        ("provisional_encoding", "gj-pua-20260818", "U+100000", "characters-map.pdf:page:1:GJ000001"),
    }
    conflict = cluster_examples(db)
    assert not db.execute("PRAGMA foreign_key_check").fetchall()
    db.commit()
    return conflict


def check_cluster_preview(binary, database, gjs, conflict):
    def preview(version):
        return subprocess.run([binary, database, version], capture_output=True, text=True)

    def membership(text):
        return {int(row["member_codepoint"], 16): row["cluster_id"] for row in csv.DictReader(text.splitlines())}

    def groups(by_member, members):
        grouped = {}
        for member in members:
            grouped.setdefault(by_member.get(member, member), set()).add(member)
        return {frozenset(group) for group in grouped.values()}

    a, b, c = map(ord, "甲乙丙")
    for version, expected in [
        ("cluster-source-exclusion", {frozenset({a, b, c})}),
        ("cluster-resolved", {frozenset({a, b}), frozenset({c})}),
        ("cluster-withdrawn", {frozenset({a, b, c})}),
    ]:
        result = preview(version)
        assert result.returncode == 0, result.stderr
        by_member = membership(result.stdout)
        assert set(by_member) == {a, b, c}, result.stdout
        assert groups(by_member, {a, b, c}) == expected, result.stdout
    result = preview("cluster-conflict")
    review, support, bridge = conflict
    assert result.returncode == 2 and not result.stdout, result
    assert f"pair review {review}" in result.stderr, result.stderr
    assert f"U+7532 -> U+4E59 via claims [{support}]" in result.stderr, result.stderr
    assert f"U+4E59 -> U+4E19 via claims [{bridge}]" in result.stderr, result.stderr
    missing = preview("unknown-publication")
    assert missing.returncode == 1 and not missing.stdout and "unknown publication" in missing.stderr

    baseline = gjs / "public/datasets/variant-clusters/dict20261129d/full/clusters.csv"
    baseline_bytes = baseline.read_bytes()
    assert sha256(baseline_bytes).hexdigest() == "573613f37c56fddca2edcb75cb40dfeb046572d736069e4ca17b3fcec3735ea7"
    baseline_members = membership(baseline_bytes.decode())
    sample = set(map(ord, "壹壱一"))
    real = preview("after-review")
    assert real.returncode == 0, real.stderr
    real_members = membership(real.stdout)
    assert set(real_members) == set(map(ord, "壹壱")), real.stdout
    assert sample <= baseline_members.keys()
    assert groups(real_members, sample) == groups(baseline_members, sample)

    unihan = preview("unihan-japanese-new")
    assert unihan.returncode == 0, unihan.stderr
    unihan_members = membership(unihan.stdout)
    assert len(unihan_members) == 726 and unihan_members.keys() <= baseline_members.keys()
    unihan_groups = groups(unihan_members, unihan_members)
    baseline_groups = groups(baseline_members, unihan_members)
    assert unihan_groups == baseline_groups, (unihan_groups - baseline_groups, baseline_groups - unihan_groups)
    print("Rust preview checked: surviving source, blocked indirect merge, resolved and withdrawn judgments.")
    print(f"Unihan Japanese new forms: 364 relations, {len(unihan_members)} members, "
          f"{len(unihan_groups)} projected clusters match GJS full membership.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("originals", type=Path)
    parser.add_argument("--gjs", type=Path, default=CATALOG.parents[2] / "gjs")
    parser.add_argument("--database", type=Path, help="save the checked database to a new file")
    parser.add_argument("--sql-out", type=Path, help="export the fixture rows for an empty migrated database")
    parser.add_argument("--cluster-preview", type=Path, help="check this compiled Rust binary using --database")
    args = parser.parse_args()
    if args.cluster_preview and not args.database:
        parser.error("--cluster-preview requires --database")
    legacy = subprocess.check_output(["git", "-C", args.gjs, "show", f"{LEGACY_REVISION}:{LEGACY_PATH}"])
    with sqlite3.connect(":memory:") as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        conflict = exercise(db, args.originals, legacy)
        if args.database:
            with args.database.open("xb"):
                pass
            with sqlite3.connect(args.database) as destination:
                db.backup(destination)
        if args.sql_out:
            dump_data(db, args.sql_out)
    print("SQLite character register checked: v2n review, revision history, IVS, GJ and namespace isolation.")
    if args.cluster_preview:
        check_cluster_preview(args.cluster_preview.resolve(), args.database, args.gjs, conflict)


if __name__ == "__main__":
    main()
