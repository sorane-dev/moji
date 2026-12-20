use std::fs::{self, File};
use std::io::Write;
use std::path::Path;

use moji_search_ingest::export::export_d1_sql;
use moji_search_ingest::{BuildOptions, build_register, query_counts, schema};
use rusqlite::Connection;
use zip::ZipWriter;
use zip::write::SimpleFileOptions;

fn write_file(path: &Path, content: &str) {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).unwrap();
    }
    fs::write(path, content).unwrap();
}

fn create_synthetic_originals(root: &Path) {
    write_file(
        &root.join("unicode-ucd/Blocks.txt"),
        "4E00..9FFF; CJK Unified Ideographs\n",
    );
    write_file(
        &root.join("unicode-ucd/UnicodeData.txt"),
        "58F1;CJK UNIFIED IDEOGRAPH-58F1;Lo;0;L;;;;;N;;;;;\n\
         58F9;CJK UNIFIED IDEOGRAPH-58F9;Lo;0;L;;;;;N;;;;;\n\
         6F22;CJK UNIFIED IDEOGRAPH-6F22;Lo;0;L;;;;;N;;;;;\n",
    );

    let unihan_dir = root.join("unicode-unihan");
    fs::create_dir_all(&unihan_dir).unwrap();
    let zip_file = File::create(unihan_dir.join("Unihan.zip")).unwrap();
    let mut zip = ZipWriter::new(zip_file);
    let opts = SimpleFileOptions::default();

    zip.start_file("Unihan_Readings.txt", opts).unwrap();
    zip.write_all(
        b"U+58F1\tkJapaneseOn\tICHI ITSU\n\
          U+58F9\tkJapaneseOn\tICHI\n\
          U+6F22\tkJapaneseOn\tKAN\n\
          U+6F22\tkDefinition\tHan people; Chinese\n",
    )
    .unwrap();

    zip.start_file("Unihan_IRGSources.txt", opts).unwrap();
    zip.write_all(
        b"U+58F1\tkRSUnicode\t33.4\n\
          U+58F1\tkTotalStrokes\t7\n\
          U+58F9\tkRSUnicode\t33.9\n\
          U+58F9\tkTotalStrokes\t12\n\
          U+6F22\tkRSUnicode\t85.11\n\
          U+6F22\tkTotalStrokes\t13\n",
    )
    .unwrap();

    zip.start_file("Unihan_DictionaryIndices.txt", opts).unwrap();
    zip.write_all(b"U+6F22\tkMorohashi\t17843\n").unwrap();

    zip.start_file("Unihan_DictionaryLikeData.txt", opts)
        .unwrap();
    zip.write_all(b"U+6F22\tkCangjie\tETLO\n").unwrap();

    zip.start_file("Unihan_OtherMappings.txt", opts).unwrap();
    zip.write_all(
        b"U+6F22\tkJIS0213\t1,20,33\n\
          U+6F22\tkJis0\t2021\n",
    )
    .unwrap();

    zip.start_file("Unihan_Variants.txt", opts).unwrap();
    zip.write_all(
        b"U+58F9\tkJapaneseNewVariant\tU+58F1\n\
          U+58F9\tkSemanticVariant\tU+4E00\n",
    )
    .unwrap();
    zip.finish().unwrap();

    write_file(
        &root.join("unicode-ivd/IVD_Collections.txt"),
        "Moji_Joho; https://moji.or.jp/\n",
    );
    write_file(
        &root.join("unicode-ivd/IVD_Sequences.txt"),
        "36A2 E0100; Moji_Joho; MJ000583\n\
         36A2 E0101; Moji_Joho; MJ000584\n",
    );

    write_file(
        &root.join("opencc-variants/JPShinjitaiCharacters.txt"),
        "壹\t壱\n",
    );
    write_file(
        &root.join("mozc-variants/variant_rule.txt"),
        "國\t国\n",
    );

    write_file(
        &root.join("mj-shrink/MJSU.1.2.0.json"),
        r#"{"meta":{},"content":[{"MJ文字図形名":"MJ000583","変換先":{"JIS X 0213":"1-16-01","UCS":"U+4FAE"},"備考":"JIS包摂規準"}]}"#,
    );
    write_file(
        &root.join("toki-shrink/TKSU0930.json"),
        r#"{"meta":{},"content":[{"登記統一文字番号":"00000123","変換先":{"JIS X 0213":"1-16-02","UCS":"U+5974"},"備考":"非漢字"}]}"#,
    );

    write_file(
        &root.join("mj-components/mjdc.comp.xml"),
        "<?xml version=\"1.0\" encoding=\"utf-8\"?>\n\
         <mjdc:要素情報一覧 version=\"005.01\">\n\
         \t<mjdc:要素情報 MJ文字図形=\"http://mojikiban.ipa.go.jp/MJ000001.png\">\n\
         \t\t<mjdc:要素図形>http://mojikiban.ipa.go.jp/MJ006357.png</mjdc:要素図形>\n\
         \t\t<mjdc:要素図形>http://mojikiban.ipa.go.jp/MJ006368.png</mjdc:要素図形>\n\
         \t</mjdc:要素情報>\n\
         </mjdc:要素情報一覧>\n",
    );

    write_file(
        &root.join("cjkvi-ids/ids.txt"),
        "U+6F22\t漢\t⿰氵𦰩\n\
         U+58F1\t壱\t⿱士冖七\n",
    );

    write_file(
        &root.join("mj-hentaigana/hentaigana.tsv"),
        "MJ097631\tえ\t1B001\t8863\tHENTAIGANA LETTER E-1\t\t\thttps://example.org/ninjal\tゑ\n",
    );
}

#[test]
fn builds_base_and_full_layers_and_roundtrips_d1_export() {
    let base_dir = std::env::temp_dir().join(format!("moji-ingest-test-{}", std::process::id()));
    let _ = fs::remove_dir_all(&base_dir);
    create_synthetic_originals(&base_dir);

    // 1. Base-only (SA-free)
    let mut base_conn = Connection::open_in_memory().unwrap();
    let base_report = build_register(
        &mut base_conn,
        &base_dir,
        &BuildOptions {
            publication_key: "pub-base".to_owned(),
            label: "Base Only".to_owned(),
            include_mj_cc_by_sa: false,
            include_ids: false,
            activate: true,
        },
    )
    .unwrap();
    assert_eq!(base_report.shrinkmaps, 0);
    assert_eq!(base_report.hentaigana, 0);
    assert_eq!(base_report.ids_entries, 0);
    assert_eq!(base_report.components, 2);
    assert!(base_report.characters >= 4);
    assert_eq!(base_report.ivd_sequences, 2);
    assert!(base_report.cluster_members >= 4);
    let mj_rows: i64 = base_conn
        .query_row(
            "SELECT COUNT(*) FROM search_publication_attributions WHERE license_layer = 'mj-cc-by-sa'",
            [],
            |r| r.get(0),
        )
        .unwrap();
    assert_eq!(mj_rows, 0);

    // 2. All layers (base + mj-cc-by-sa)
    let mut full_conn = Connection::open_in_memory().unwrap();
    let full_report = build_register(
        &mut full_conn,
        &base_dir,
        &BuildOptions {
            publication_key: "pub-all".to_owned(),
            label: "All Layers".to_owned(),
            include_mj_cc_by_sa: true,
            include_ids: true,
            activate: true,
        },
    )
    .unwrap();
    assert_eq!(full_report.shrinkmaps, 2);
    assert_eq!(full_report.hentaigana, 1);
    assert_eq!(full_report.ids_entries, 2);

    // 2a. Codemap export
    let codemap_path = base_dir.join("codemap.json");
    let codemap = moji_search_ingest::codemap::export_codemap_json(
        &full_conn,
        "pub-all",
        &codemap_path,
    )
    .unwrap();
    assert_eq!(codemap.blocks.len(), 1);
    assert_eq!(codemap.blocks[0].total, 3);
    assert_eq!(full_report.components, 2);
    // BuildReport.characters must match query_counts exact distinct count
    assert_eq!(
        full_report.characters,
        query_counts(&full_conn, "pub-all").unwrap().characters
    );

    // 2b. Relate bundle export (variants & core slices, base vs all)
    let relate_dir = base_dir.join("relate-out");
    let (_, var_manifest) = moji_search_ingest::relate::export_relate_bundle(
        &full_conn,
        "pub-all",
        moji_search_ingest::relate::RelateSlice::Variants,
        Some(moji_search_core::license::LicenseLayer::Base),
        &relate_dir,
    )
    .unwrap();
    assert!(var_manifest.node_count >= 2);
    assert!(var_manifest.variant_edge_count >= 2);
    let (_, core_manifest) = moji_search_ingest::relate::export_relate_bundle(
        &full_conn,
        "pub-all",
        moji_search_ingest::relate::RelateSlice::Core,
        None,
        &relate_dir,
    )
    .unwrap();
    assert!(core_manifest.reading_count >= 3);
    assert!(core_manifest.reading_edge_count >= 3);
    assert!(relate_dir.join(&var_manifest.data_file).exists());
    assert!(relate_dir.join(&core_manifest.data_file).exists());

    // 2c. eval_diff against a synthetic baseline SQLite DB
    let base_db_path = base_dir.join("baseline.db");
    let base_sql = Connection::open(&base_db_path).unwrap();
    base_sql
        .execute_batch(
            "CREATE TABLE characters (id INTEGER PRIMARY KEY, codepoint_hex TEXT);
             CREATE TABLE variant_clusters (character_id INTEGER, cluster_id INTEGER);
             INSERT INTO characters VALUES (1, '58F1'), (2, '58F9');
             INSERT INTO variant_clusters VALUES (1, 10), (2, 10);",
        )
        .unwrap();
    drop(base_sql);
    let diff = moji_search_ingest::eval_diff::eval_diff(&full_conn, "pub-all", &base_db_path).unwrap();
    let overlap = diff.cluster_overlap.unwrap();
    assert_eq!(overlap.shared_members, 2);
    assert_eq!(overlap.same_group_pairs_matched, overlap.same_group_pairs_total);

    let fk_errors: i64 = full_conn
        .query_row("SELECT COUNT(*) FROM pragma_foreign_key_check", [], |r| r.get(0))
        .unwrap();
    assert_eq!(fk_errors, 0);

    let integrity: String = full_conn
        .query_row("PRAGMA integrity_check", [], |r| r.get(0))
        .unwrap();
    assert_eq!(integrity, "ok");

    // 3. Deterministic D1 SQL export & re-import
    let mut sql_buf = Vec::new();
    let exported_rows = export_d1_sql(&full_conn, &mut sql_buf).unwrap();
    assert!(exported_rows > 0);
    let sql_text = String::from_utf8(sql_buf).unwrap();

    let restored = Connection::open_in_memory().unwrap();
    schema::apply_all(&restored).unwrap();
    restored.execute_batch(&sql_text).unwrap();

    let before = query_counts(&full_conn, "pub-all").unwrap();
    let after = query_counts(&restored, "pub-all").unwrap();
    assert_eq!(before.characters, after.characters);
    assert_eq!(before.readings, after.readings);
    assert_eq!(before.meanings, after.meanings);
    assert_eq!(before.admin_codes, after.admin_codes);
    assert_eq!(before.dict_refs, after.dict_refs);
    assert_eq!(before.ivd_sequences, after.ivd_sequences);
    assert_eq!(before.variant_edges, after.variant_edges);
    assert_eq!(before.variant_closures, after.variant_closures);
    assert_eq!(before.cluster_members, after.cluster_members);
    assert_eq!(before.shrinkmaps, after.shrinkmaps);

    let _ = fs::remove_dir_all(&base_dir);
}
