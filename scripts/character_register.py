"""Load source-backed character records and pin the inputs of a publication."""

import csv
from hashlib import sha256
import json
import re
import subprocess
from zipfile import ZipFile

from extract_gj_codes import extract_codes
from fetch_sources import CATALOG, verify


MIGRATION = CATALOG.parents[1] / "db/migrations/0001_character_register.sql"
LEGACY_REVISION = "fa8d9c95884acf60c1d13002bda3c4b5d7fe7621"
LEGACY_PATH = "data/sources/custom/v2n_annotated_jp.csv"
PARSER_VERSION = "schema-fixture-1"
JAPANESE_VARIANT_PARSER = "unihan-japanese-new-1"


def remember(db, table, key, fields):
    columns = {**key, **fields}
    condition = " AND ".join(f"{name} = ?" for name in key)
    existing = db.execute(f"SELECT * FROM {table} WHERE {condition}", tuple(key.values())).fetchone()
    if existing:
        if any(existing[name] != value for name, value in fields.items()):
            raise ValueError(f"{table}: contents changed at {key}")
        return existing["id"]
    parameters = ", ".join("?" for _ in columns)
    return db.execute(
        f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({parameters})", tuple(columns.values())
    ).lastrowid


def identifier(db, namespace, value):
    return remember(db, "identifiers", {"namespace_key": namespace, "value": value}, {})


def claim(db, snapshot, locator, raw, key, predicate, kind, subject, target=None, qualifier=None, literals=None,
          *, parser_version=PARSER_VERSION):
    record = remember(db, "source_records", {"snapshot_id": snapshot, "locator": locator}, {"raw_text": raw})
    literal_subject, literal_object = literals or (subject[1], target[1] if target else None)
    return remember(
        db, "source_claims", {"record_id": record, "parser_version": parser_version, "claim_key": key},
        {"source_predicate": predicate, "qualifier": qualifier, "kind": kind,
         "literal_subject": literal_subject, "literal_object": literal_object,
         "subject_id": identifier(db, *subject), "object_id": identifier(db, *target) if target else None},
    )


def pdf_match(pdf, page, pattern):
    text = subprocess.check_output(
        ["pdftotext", "-f", str(page), "-l", str(page), "-enc", "UTF-8", "-layout", "-", "-"],
        input=pdf,
    ).decode("utf-8")
    match = re.search(pattern, text)
    if match is None:
        raise ValueError(f"Missing expected record on PDF page {page}: {pattern}")
    return match[0]


def import_examples(db, originals, legacy, *, full_preview=False):
    catalog = {entry["id"]: entry for entry in json.loads(CATALOG.read_text())["sources"]}

    def artifact(source_key, name, member=None):
        source = catalog[source_key]
        entry = next(item for item in source["artifacts"] if item["name"] == name)
        path = originals / source_key / name
        verify(path, entry)
        snapshot = remember(db, "source_snapshots", {
            "source_key": source_key, "version": source["version"], "artifact": name, "sha256": entry["sha256"],
        }, {"uri": entry["url"], "terms": source["terms"], "permits_public_index": 1})
        if member is None:
            return snapshot, path.read_bytes()
        with ZipFile(path) as archive:
            [path_in_zip] = [path for path in archive.namelist() if path.rsplit("/", 1)[-1] == member]
            return snapshot, archive.read(path_in_zip)

    old_form = ("unicode", "U+58F9")
    new_form = ("unicode", "U+58F1")
    variants_id, variants = artifact("unicode-unihan", "Unihan.zip", "Unihan_Variants.txt")
    variant_kinds = {
        "kJapaneseNewVariant": "japanese_new_form",
        "kSemanticVariant": "semantic_variant",
        "kSpecializedSemanticVariant": "specialized_semantic_variant",
    }
    for line_no, line in enumerate(variants.decode().splitlines(), 1):
        if not (line.startswith("U+58F9\t") or "\tkJapaneseNewVariant\t" in line):
            continue
        source, predicate, targets = line.split("\t")
        if predicate not in variant_kinds:
            continue
        for token in targets.split():
            value, _, references = token.partition("<")
            endpoints = ("unicode", source), ("unicode", value)
            if source == old_form[1] or (full_preview and predicate == "kJapaneseNewVariant"):
                claim(db, variants_id, f"Unihan_Variants.txt:{line_no}", line, token, predicate,
                      variant_kinds[predicate], *endpoints, references or None)
            if not full_preview and predicate == "kJapaneseNewVariant":
                claim(db, variants_id, f"Unihan_Variants.txt:{line_no}", line, token, predicate,
                      "japanese_new_form", *endpoints, parser_version=JAPANESE_VARIANT_PARSER)

    joyo_id, joyo = artifact("joyo", "joyokanjihyo_20101130.pdf")
    joyo_row = pdf_match(joyo, 13, r"壱（壹）[^\n]*")
    joyo_claim = claim(db, joyo_id, "page:13:壱", joyo_row, "parenthesized-form", "本表の括弧内の字体",
                       "japanese_new_form", old_form, new_form, literals=("壹", "壱"))

    snapshots = [variants_id, joyo_id]
    legacy_ids = {}
    if legacy is not None:
        legacy_id = remember(db, "source_snapshots", {
            "source_key": "gjs-v2n", "version": LEGACY_REVISION, "artifact": LEGACY_PATH,
            "sha256": sha256(legacy).hexdigest(),
        }, {"uri": None, "terms": "Local-only fixture simulating prior acceptance", "permits_public_index": 1})
        snapshots.append(legacy_id)
        legacy_ids = import_legacy_row(db, legacy_id, legacy.decode().splitlines()[503])

    ivd_id, ivd = artifact("unicode-ivd", "IVD_Sequences.txt")
    mj_id, shrink = artifact("mj-shrink", "MJSU.1.2.0.json")
    unihan_id, mappings = artifact("unicode-unihan", "Unihan.zip", "Unihan_DictionaryLikeData.txt")
    for line_no, line in enumerate(mappings.decode().splitlines(), 1):
        if line.startswith("U+36A2\tkMojiJoho\t"):
            base, predicate, tokens = line.split("\t")
            for token in tokens.split():
                glyph, _, selector = token.partition(":")
                sequence = f"{base} U+{selector}" if selector else base
                claim(db, unihan_id, f"Unihan_DictionaryLikeData.txt:{line_no}", line, token, predicate,
                      "mj_mapping", ("unicode", sequence), ("mj", glyph), literals=(base, token))
    for line_no, line in enumerate(ivd.decode().splitlines(), 1):
        if line.startswith(("36A2 E0100; Moji_Joho;", "36A2 E0101; Moji_Joho;")):
            sequence, collection, glyph = (value.strip() for value in line.split(";"))
            value = " ".join(f"U+{part}" for part in sequence.split())
            claim(db, ivd_id, f"line:{line_no}", line, glyph, "IVD_Sequences", "registered_ivs",
                  ("unicode", value), ("mj", glyph), collection, literals=(sequence, glyph))
    for index, entry in enumerate(json.loads(shrink)["content"]):
        glyph = entry["MJ文字図形名"]
        if glyph in ("MJ000583", "MJ000584"):
            claim(db, mj_id, f"/content/{index}", json.dumps(entry, ensure_ascii=False), "UCS", "変換先/UCS",
                  "shrink", ("mj", glyph), ("unicode", entry["変換先"]["UCS"]))

    gj_id, repertoire = artifact("gj-repertoire", "character-specification.pdf")
    font_id, mapping = artifact("gj-reference-font", "acgjm-20260818.zip", "characters-map.pdf")
    if full_preview:
        figures = extract_codes(originals / "gj-repertoire/character-specification.pdf",
                                originals / "gj-reference-font/acgjm-20260818.zip")
        for name, value, repertoire_page, mapping_page in figures:
            glyph = ("gj", name)
            claim(db, gj_id, f"page:{repertoire_page}:{name}", name, "figure", "文字図形名", "listed_glyph", glyph)
            claim(db, font_id, f"characters-map.pdf:page:{mapping_page}:{name}", f"{value} {name}",
                  "codepoint", "暫定符号", "provisional_encoding", glyph, ("gj-pua-20260818", value))
    else:
        glyph = ("gj", "GJ000001")
        repertoire_item = pdf_match(repertoire, 570, r"GJ000001[ \t]+\U00100000")
        mapping_item = pdf_match(mapping, 1, r"U\+100000[ \t]*GJ000001")
        claim(db, gj_id, "page:570:GJ000001", repertoire_item, "figure", "文字図形名", "listed_glyph", glyph)
        claim(db, font_id, "characters-map.pdf:page:1:GJ000001", mapping_item, "codepoint", "暫定符号",
              "provisional_encoding", glyph, ("gj-pua-20260818", "U+100000"))

    joyo_record = db.execute("SELECT record_id FROM source_claims WHERE id = ?", (joyo_claim,)).fetchone()[0]
    return (*snapshots, ivd_id, mj_id, gj_id, font_id), legacy_ids, joyo_record


def import_legacy_row(db, snapshot, line):
    _, source, _, target, predicate, references, _, _ = next(csv.reader([line]))
    return {
        reference: claim(db, snapshot, "line:504", line, reference, predicate, "legacy_citation",
                         ("unicode", source), ("unicode", target), reference)
        for reference in references.split(",")
    }


def publish(db, version, snapshots, review_ids=(), pair_review_ids=(), *, parser_version=PARSER_VERSION):
    db.execute("INSERT INTO publications (key, policy_version) VALUES (?, 'variants-1')", (version,))
    db.executemany("INSERT INTO publication_inputs VALUES (?, ?, ?)",
                   ((version, snapshot, parser_version) for snapshot in snapshots))
    decisions = {}
    for review_id in review_ids:
        claim_id, action = db.execute("""
            SELECT revision.claim_id, revision.action
            FROM reviews AS review JOIN proposal_revisions AS revision ON revision.id = review.revision_id
            WHERE review.id = ? AND review.verdict = 'approved' AND revision.claim_id IS NOT NULL
        """, (review_id,)).fetchone()
        if claim_id in decisions:
            raise ValueError(f"Multiple decisions for claim {claim_id}")
        decisions[claim_id] = ("included" if action == "include" else "excluded", review_id)
    for claim_id, kind in db.execute("""
        SELECT claim.id, claim.kind
        FROM publication_inputs AS input
        JOIN source_records AS record USING (snapshot_id)
        JOIN source_claims AS claim ON claim.record_id = record.id AND claim.parser_version = input.parser_version
        WHERE input.publication_key = ?
    """, (version,)):
        disposition = decisions.pop(claim_id, ("pending" if kind == "legacy_citation" else "included", None))
        db.execute("INSERT INTO publication_claims VALUES (?, ?, ?, ?)", (version, claim_id, *disposition))
    if decisions:
        raise ValueError("Publication has decisions outside its selected input")
    for review_id in pair_review_ids:
        pair = db.execute("""
            SELECT revision.first_id, revision.second_id, revision.purpose
            FROM reviews AS review JOIN proposal_revisions AS revision ON revision.id = review.revision_id
            WHERE review.id = ? AND revision.first_id IS NOT NULL
        """, (review_id,)).fetchone()
        db.execute("INSERT INTO publication_pair_reviews VALUES (?, ?, ?, ?, ?)", (version, *pair, review_id))


def dump_data(db, path):
    tables = db.execute("SELECT name FROM sqlite_schema WHERE type = 'table' ORDER BY name <> 'editorial_users', rowid").fetchall()
    inserts = [statement for statement in db.iterdump() if statement.startswith('INSERT INTO "')]

    def by_id(table):
        prefix = f'INSERT INTO "{table}" VALUES('
        return {int(statement[len(prefix):].split(",", 1)[0]): statement
                for statement in inserts if statement.startswith(prefix)}

    def write_batches(stream, table):
        prefix = f'INSERT INTO "{table}" VALUES'
        values = []
        size = 0
        for statement in inserts:
            if not statement.startswith(prefix):
                continue
            value = statement[len(prefix):-1]
            length = len(value.encode("utf-8")) + 2
            if values and (len(values) >= 100 or size + length > 32_000):
                stream.write(prefix + ",\n".join(values) + ";\n")
                values = []
                size = 0
            values.append(value)
            size += length
        if values:
            stream.write(prefix + ",\n".join(values) + ";\n")

    with path.open("x", encoding="utf-8") as stream:
        for (table,) in tables:
            if table == "proposal_revisions":
                revision_rows = by_id(table)
                review_rows = by_id("reviews")
                # At replay time each review must still target the latest revision of its proposal.
                for revision_id, review_id in db.execute("""
                    SELECT revision.id, review.id
                    FROM proposal_revisions AS revision LEFT JOIN reviews AS review ON review.revision_id = revision.id
                    ORDER BY revision.proposal_id, revision.revision
                """):
                    stream.write(revision_rows[revision_id] + "\n")
                    if review_id is not None:
                        stream.write(review_rows[review_id] + "\n")
                continue
            if table == "reviews":
                continue
            write_batches(stream, table)
