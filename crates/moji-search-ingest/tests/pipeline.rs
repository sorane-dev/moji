use std::fs::{self, File};
use std::io::{Cursor, Write};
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
          U+6F22\tkTotalStrokes\t13\n\
          U+F900\tkCompatibilityVariant\tU+8C48\n",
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
          U+6F22\tkJis0\t2021\n\
          U+4E9E\tkJinmeiyoKanji\t2010:U+4E9C\n",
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
        &root.join("nijl-variants/kokusho_itaiji.sql"),
        "INSERT INTO synonyms VALUES ('ア', 'あ');\n\
         INSERT INTO synonyms VALUES ('齋', '斎');\n\
         INSERT INTO synonyms VALUES ('斉', '斎');\n",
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

    // Joyo fallback text fixture (includes traditional parenthesized form + bracketed 許容字体 + space-sep old form)
    write_file(
        &root.join("joyo/joyokanjihyo.txt"),
        "壱（壹） イチ  壱番\n\
         餌［餌］ ジ    好餌\n\
         弁   辨   ベン  弁償\n\
         亀（   ）キ    亀裂\n",
    );

    // Jinmei e-Gov API v2 JSON fixture (with text kanji inside 別表第三 第六十条関係)
    write_file(
        &root.join("jinmei/family-register-rules.json"),
        r#"{
          "law_full_text": {
            "tag": "LawBody",
            "children": [
              {
                "tag": "AppdxTable",
                "children": [
                  {"tag": "AppdxTableTitle", "children": ["別表第二"]},
                  {"tag": "RelatedArticleNum", "children": ["（第三十条の二関係）"]},
                  {"tag": "Item", "children": ["片仮名"]}
                ]
              },
              {
                "tag": "AppdxTable",
                "children": [
                  {"tag": "AppdxTableTitle", "children": ["別表第三"]},
                  {"tag": "RelatedArticleNum", "children": ["（第六十条、第六十八条の四関係）"]},
                  {"tag": "Item", "children": ["阿葵茜"]},
                  {"tag": "Remarks", "children": ["注括弧内の漢字"]}
                ]
              }
            ]
          }
        }"#,
    );

    // GJ CSV fallback fixture
    write_file(
        &root.join("gj-repertoire/gj-codes.csv"),
        "figure_name,provisional_codepoint,repertoire_pdf_page,encoding_pdf_page\n\
         GJ000001,U+100000,570,1\n",
    );

    // Digital Agency JIS X 0213 substitution map fixtures (GJ=base, MJ=mj-cc-by-sa)
    write_file(
        &root.join("gj-substitute-map/substitute_jisx0213_gj_1.0.txt"),
        "代替元文字図形名\t代替変換先文字コード\t代替変換区分\r\n\
         GJ000001\tU+58F1\t1\r\n\
         GJ000541\tU+304A\t1\r\n\
         GJ000006\tU+30E2\t2\r\n\
         GJ000002\t\t3\r\n",
    );
    write_file(
        &root.join("gj-substitute-map/substitute_jisx0213_mj_1.0.txt"),
        "代替元文字コード\t代替変換先文字コード\t代替変換区分\r\n\
         U+0021\tU+0021\t0\r\n\
         U+58F9\tU+58F1\t1\r\n\
         <U+36A2,U+E0100>\tU+58F1\t1\r\n\
         <U+36A2,U+E0101>\t\t3\r\n",
    );

    // Synthetic MJ list XLSX (Strict OOXML + <rPh> phonetic tag + UCS-mapped & MJ-only rows)
    let mj_dir = root.join("mj-list");
    fs::create_dir_all(&mj_dir).unwrap();
    let mj_xlsx = File::create(mj_dir.join("mji.00602.xlsx")).unwrap();
    let mut z = ZipWriter::new(mj_xlsx);
    let sst = r#"<?xml version="1.0" encoding="UTF-8"?>
<sst xmlns="http://purl.oclc.org/ooxml/spreadsheetml/main">
  <si><t>MJ文字図形名</t><rPh><t>モジ</t></rPh></si>
  <si><t>対応するUCS</t></si>
  <si><t>実装したMoji_JohoコレクションIVS</t></si>
  <si><t>戸籍統一文字番号</t></si>
  <si><t>住基ネット統一文字コード</t></si>
  <si><t>漢字施策</t></si>
  <si><t>X0213</t></si>
  <si><t>X0212</t></si>
  <si><t>部首1(参考)</t></si>
  <si><t>総画数(参考)</t></si>
  <si><t>読み(参考)</t></si>
  <si><t>大漢和</t></si>
  <si><t>新大字典</t></si>
  <si><t>MJ000583</t></si>
  <si><t>U+36A2</t></si>
  <si><t>36A2_E0100</t></si>
  <si><t>001340</t></si>
  <si><t>J+36A2</t></si>
  <si><t>人名用漢字</t></si>
  <si><t>1-16-01</t></si>
  <si><t>16-01</t></si>
  <si><t>カン・あや</t></si>
  <si><t>1234</t></si>
  <si><t>5678</t></si>
  <si><t>MJ999999</t></si>
</sst>"#;
    let sheet = r#"<?xml version="1.0" encoding="UTF-8"?>
<worksheet xmlns="http://purl.oclc.org/ooxml/spreadsheetml/main">
  <sheetData>
    <row r="1">
      <c r="A1" t="s"><v>0</v></c>
      <c r="B1" t="s"><v>1</v></c>
      <c r="C1" t="s"><v>2</v></c>
      <c r="D1" t="s"><v>3</v></c>
      <c r="E1" t="s"><v>4</v></c>
      <c r="F1" t="s"><v>5</v></c>
      <c r="G1" t="s"><v>6</v></c>
      <c r="H1" t="s"><v>7</v></c>
      <c r="I1" t="s"><v>8</v></c>
      <c r="J1" t="s"><v>9</v></c>
      <c r="K1" t="s"><v>10</v></c>
      <c r="L1" t="s"><v>11</v></c>
      <c r="M1" t="s"><v>12</v></c>
    </row>
    <row r="2">
      <c r="A2" t="s"><v>13</v></c>
      <c r="B2" t="s"><v>14</v></c>
      <c r="C2" t="s"><v>15</v></c>
      <c r="D2" t="s"><v>16</v></c>
      <c r="E2" t="s"><v>17</v></c>
      <c r="F2" t="s"><v>18</v></c>
      <c r="G2" t="s"><v>19</v></c>
      <c r="H2" t="s"><v>20</v></c>
      <c r="I2"><v>9</v></c>
      <c r="J2"><v>10</v></c>
      <c r="K2" t="s"><v>21</v></c>
      <c r="L2" t="s"><v>22</v></c>
      <c r="M2" t="s"><v>23</v></c>
    </row>
    <row r="3">
      <c r="A3" t="s"><v>24</v></c>
    </row>
  </sheetData>
</worksheet>"#;
    z.start_file("xl/sharedStrings.xml", opts).unwrap();
    z.write_all(sst.as_bytes()).unwrap();
    z.start_file("xl/worksheets/sheet1.xml", opts).unwrap();
    z.write_all(sheet.as_bytes()).unwrap();
    z.finish().unwrap();
}

fn create_hentaigana_xlsx_zip(path: &Path) {
    let mut inner = Cursor::new(Vec::new());
    {
        let mut z = ZipWriter::new(&mut inner);
        let opts = SimpleFileOptions::default();
        let sst = r#"<?xml version="1.0" encoding="UTF-8"?>
<sst xmlns="http://purl.oclc.org/ooxml/spreadsheetml/main">
  <si><t>MJ文字図形名</t></si>
  <si><t>CharacterName</t></si>
  <si><t>UCS符号位置</t></si>
  <si><t>字母のUCS符号位置</t></si>
  <si><t>音価１</t></si>
  <si><t>音価２</t></si>
  <si><t>音価３</t></si>
  <si><t>戸籍統一文字番号</t></si>
  <si><t>学術用変体仮名番号</t></si>
  <si><t>国語研URL</t></si>
  <si><t>MJ090002</t></si>
  <si><t>HENTAIGANA LETTER A-WO</t></si>
  <si><t>U+1B005</t></si>
  <si><t>U+60E1</t></si>
  <si><t>あ</t></si>
  <si><t>を</t></si>
  <si><t>010020010</t></si>
  <si><t>https://cid.ninjal.ac.jp/kana/detail/010020010</t></si>
</sst>"#;
        let sheet = r#"<?xml version="1.0" encoding="UTF-8"?>
<worksheet xmlns="http://purl.oclc.org/ooxml/spreadsheetml/main">
  <sheetData>
    <row r="1">
      <c r="A1" t="s"><v>0</v></c>
      <c r="B1" t="s"><v>1</v></c>
      <c r="C1" t="s"><v>2</v></c>
      <c r="D1" t="s"><v>3</v></c>
      <c r="E1" t="s"><v>4</v></c>
      <c r="F1" t="s"><v>5</v></c>
      <c r="G1" t="s"><v>6</v></c>
      <c r="H1" t="s"><v>7</v></c>
      <c r="I1" t="s"><v>8</v></c>
      <c r="J1" t="s"><v>9</v></c>
    </row>
    <row r="2">
      <c r="A2" t="s"><v>10</v></c>
      <c r="B2" t="s"><v>11</v></c>
      <c r="C2" t="s"><v>12</v></c>
      <c r="D2" t="s"><v>13</v></c>
      <c r="E2" t="s"><v>14</v></c>
      <c r="F2" t="s"><v>15</v></c>
      <c r="I2" t="s"><v>16</v></c>
      <c r="J2" t="s"><v>17</v></c>
    </row>
  </sheetData>
</worksheet>"#;
        z.start_file("xl/sharedStrings.xml", opts).unwrap();
        z.write_all(sst.as_bytes()).unwrap();
        z.start_file("xl/worksheets/sheet1.xml", opts).unwrap();
        z.write_all(sheet.as_bytes()).unwrap();
        z.finish().unwrap();
    }
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).unwrap();
    }
    let outer = File::create(path).unwrap();
    let mut oz = ZipWriter::new(outer);
    oz.start_file("MJIH00201.xlsx", SimpleFileOptions::default())
        .unwrap();
    oz.write_all(&inner.into_inner()).unwrap();
    oz.finish().unwrap();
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
    assert_eq!(base_report.shrinkmaps, 3);
    assert_eq!(base_report.hentaigana, 1);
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
    for table in [
        "search_characters",
        "search_readings",
        "search_admin_codes",
        "search_ivs_admin_codes",
        "search_dict_refs",
        "search_hentaigana",
        "search_shrinkmaps",
        "search_variant_edges",
    ] {
        let sql = format!("SELECT COUNT(*) FROM {table} WHERE license_layer = 'mj-cc-by-sa'");
        let n: i64 = base_conn.query_row(&sql, [], |r| r.get(0)).unwrap();
        assert_eq!(n, 0, "expected 0 mj-cc-by-sa rows in {table} for base build");
    }

    let gj_h_sound: String = base_conn
        .query_row(
            "SELECT sound_value FROM search_hentaigana WHERE publication_key = 'pub-base' AND mj_code = 'GJ000541' AND license_layer = 'base'",
            [],
            |r| r.get(0),
        )
        .unwrap();
    assert_eq!(gj_h_sound, "お");
    let gj_edge_n: i64 = base_conn
        .query_row(
            "SELECT COUNT(*) FROM search_variant_edges WHERE publication_key = 'pub-base' AND source_key = 'gj-substitute-map' AND license_layer = 'base'",
            [],
            |r| r.get(0),
        )
        .unwrap();
    assert_eq!(gj_edge_n, 3);

    // Verify base-layer joyo, jinmei, and gj records
    let joyo_n: i64 = base_conn
        .query_row(
            "SELECT COUNT(*) FROM search_admin_codes WHERE publication_key = 'pub-base' AND system = 'joyo'",
            [],
            |r| r.get(0),
        )
        .unwrap();
    assert_eq!(joyo_n, 4);
    let jinmei_n: i64 = base_conn
        .query_row(
            "SELECT COUNT(*) FROM search_admin_codes WHERE publication_key = 'pub-base' AND system = 'jinmei'",
            [],
            |r| r.get(0),
        )
        .unwrap();
    assert_eq!(jinmei_n, 4); // 3 from jinmei JSON fixture + 1 from Unihan kJinmeiyoKanji (U+4E9E)
    let sai_rep: String = base_conn
        .query_row(
            "SELECT representative_value FROM search_cluster_members WHERE publication_key = 'pub-base' AND member_value = 'U+658E'",
            [],
            |r| r.get(0),
        )
        .unwrap();
    let sai_members: i64 = base_conn
        .query_row(
            "SELECT COUNT(*) FROM search_cluster_members WHERE publication_key = 'pub-base' AND representative_value = ?1",
            [&sai_rep],
            |r| r.get(0),
        )
        .unwrap();
    assert_eq!(sai_members, 3); // 斎 + 齋 + 斉 from NIJL fixture (kana pair ア->あ ignored)
    let gj_in_58f1: i64 = base_conn
        .query_row(
            "SELECT COUNT(*) FROM search_cluster_members
             WHERE publication_key = 'pub-base' AND member_value = 'GJ000001'
               AND representative_value = (SELECT representative_value FROM search_cluster_members WHERE publication_key = 'pub-base' AND member_value = 'U+58F1')",
            [],
            |r| r.get(0),
        )
        .unwrap();
    assert_eq!(gj_in_58f1, 1);
    let gj_n: i64 = base_conn
        .query_row(
            "SELECT COUNT(*) FROM search_admin_codes WHERE publication_key = 'pub-base' AND system = 'gj'",
            [],
            |r| r.get(0),
        )
        .unwrap();
    assert_eq!(gj_n, 1);
    let gj_rel_n: i64 = base_conn
        .query_row(
            "SELECT COUNT(*) FROM published_relations WHERE publication_key = 'pub-base' AND kind IN ('listed_glyph', 'provisional_encoding')",
            [],
            |r| r.get(0),
        )
        .unwrap();
    assert_eq!(gj_rel_n, 2);

    // 2. All layers (base + mj-cc-by-sa, with MJIH00201 XLSX-in-ZIP)
    let _ = fs::remove_file(base_dir.join("mj-hentaigana/hentaigana.tsv"));
    create_hentaigana_xlsx_zip(&base_dir.join("mj-hentaigana/MJIH00201-xlsx.zip"));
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
    assert_eq!(full_report.shrinkmaps, 5);
    assert_eq!(full_report.hentaigana, 2);
    let mj_sub_edge_n: i64 = full_conn
        .query_row(
            "SELECT COUNT(*) FROM search_variant_edges WHERE publication_key = 'pub-all' AND source_key = 'gj-substitute-map-mj' AND license_layer = 'mj-cc-by-sa'",
            [],
            |r| r.get(0),
        )
        .unwrap();
    assert_eq!(mj_sub_edge_n, 2);
    let onka_n: i64 = full_conn
        .query_row(
            "SELECT COUNT(*) FROM search_hentaigana_onka WHERE publication_key = 'pub-all' AND mj_code = 'MJ090002'",
            [],
            |r| r.get(0),
        )
        .unwrap();
    assert_eq!(onka_n, 2);
    assert!(full_report.ivs_admin_codes >= 4);
    let mj_reading_n: i64 = full_conn
        .query_row(
            "SELECT COUNT(*) FROM search_readings WHERE publication_key = 'pub-all' AND license_layer = 'mj-cc-by-sa'",
            [],
            |r| r.get(0),
        )
        .unwrap();
    assert_eq!(mj_reading_n, 2);
    let mj_dict_n: i64 = full_conn
        .query_row(
            "SELECT COUNT(*) FROM search_dict_refs WHERE publication_key = 'pub-all' AND license_layer = 'mj-cc-by-sa'",
            [],
            |r| r.get(0),
        )
        .unwrap();
    assert_eq!(mj_dict_n, 2);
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
    assert!(codemap.blocks[0].total >= 3);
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

#[test]
fn ingest_frequency_kjapanese_curated_separations_and_confusables() {
    let base_dir = std::env::temp_dir().join(format!(
        "moji-search-ingest-enrich-{}",
        std::process::id()
    ));
    let _ = fs::remove_dir_all(&base_dir);
    let originals = base_dir.join("originals");

    let unihan_dir = originals.join("unicode-unihan");
    fs::create_dir_all(&unihan_dir).unwrap();
    write_file(
        &unihan_dir.join("Unihan_Readings.txt"),
        "U+6F22\tkJapanese\tカン\n\
         U+6C34\tkJapanese\tスイ みず\n",
    );
    write_file(
        &unihan_dir.join("Unihan_DictionaryLikeData.txt"),
        "U+6C34\tkFrequency\t1\n\
         U+6C34\tkGradeLevel\t1\n\
         U+6F22\tkFrequency\t2\n",
    );
    write_file(
        &unihan_dir.join("Unihan_OtherMappings.txt"),
        "U+6C34\tkJis0\t3165\n\
         U+6F22\tkJis0\t2021\n",
    );
    // Mozc false-positive pair (戝 vs 財) must be kept separated even if present in variant_rule.txt.
    write_file(
        &originals.join("mozc-variants/variant_rule.txt"),
        "戝\t財\n國\t国\n",
    );
    // UTS #39 confusables fixture
    write_file(
        &originals.join("unicode-security/confusables.txt"),
        "# Test confusables\n\
         2F00 ; 4E00 ; MA # Kangxi radical one -> CJK one\n\
         6C34 ; 6C35 ; MA # water\n",
    );

    let mut conn = Connection::open_in_memory().unwrap();
    build_register(
        &mut conn,
        &originals,
        &BuildOptions {
            publication_key: "pub-enrich".to_owned(),
            label: "Enrich Test".to_owned(),
            include_mj_cc_by_sa: false,
            include_ids: false,
            activate: true,
        },
    )
    .unwrap();

    // 1. Unihan kJapanese readings imported as normalized kana (priority 5)
    let on_hit: i64 = conn
        .query_row(
            "SELECT COUNT(*) FROM search_readings r
             JOIN identifiers i ON i.id = r.identifier_id
             WHERE r.publication_key = 'pub-enrich' AND i.value = 'U+6C34'
               AND r.reading_type = 'on' AND r.normalized_value = 'すい'",
            [],
            |r| r.get(0),
        )
        .unwrap();
    assert_eq!(on_hit, 1);
    let kun_hit: i64 = conn
        .query_row(
            "SELECT COUNT(*) FROM search_readings r
             JOIN identifiers i ON i.id = r.identifier_id
             WHERE r.publication_key = 'pub-enrich' AND i.value = 'U+6C34'
               AND r.reading_type = 'kun' AND r.normalized_value = 'みず'",
            [],
            |r| r.get(0),
        )
        .unwrap();
    assert_eq!(kun_hit, 1);

    // 2. Frequency score ranks 水 (kFrequency=1, kGradeLevel=1, JIS1) above 漢 (kFrequency=2, JIS1)
    let water_freq: f64 = conn
        .query_row(
            "SELECT c.freq_score FROM search_characters c
             JOIN identifiers i ON i.id = c.identifier_id
             WHERE c.publication_key = 'pub-enrich' AND i.value = 'U+6C34'",
            [],
            |r| r.get(0),
        )
        .unwrap();
    let kan_freq: f64 = conn
        .query_row(
            "SELECT c.freq_score FROM search_characters c
             JOIN identifiers i ON i.id = c.identifier_id
             WHERE c.publication_key = 'pub-enrich' AND i.value = 'U+6F22'",
            [],
            |r| r.get(0),
        )
        .unwrap();
    assert!(water_freq > kan_freq && kan_freq > 0.0, "water={water_freq} kan={kan_freq}");

    // 3. Curated Mozc separation keeps 戝 (U+621D) and 財 (U+8CA1) out of the same cluster,
    //    while 國 (U+570B) and 国 (U+56FD) remain clustered.
    let separated_members: i64 = conn
        .query_row(
            "SELECT COUNT(*) FROM search_cluster_members
             WHERE publication_key = 'pub-enrich' AND member_value IN ('U+621D', 'U+8CA1')",
            [],
            |r| r.get(0),
        )
        .unwrap();
    assert_eq!(separated_members, 0);
    let kuni_members: i64 = conn
        .query_row(
            "SELECT COUNT(*) FROM search_cluster_members
             WHERE publication_key = 'pub-enrich' AND member_value IN ('U+570B', 'U+56FD')",
            [],
            |r| r.get(0),
        )
        .unwrap();
    assert_eq!(kuni_members, 2);

    // 4. UTS #39 confusables imported cleanly in base layer
    let conf_count: i64 = conn
        .query_row(
            "SELECT COUNT(*) FROM search_confusables
             WHERE publication_key = 'pub-enrich' AND license_layer = 'base'",
            [],
            |r| r.get(0),
        )
        .unwrap();
    assert_eq!(conf_count, 2);

    let _ = fs::remove_dir_all(&base_dir);
}

#[test]
fn export_d1_handles_nul_bytes_and_chunked_roundtrip() {
    use moji_search_ingest::export::export_d1_chunks;

    let base_dir = std::env::temp_dir().join(format!(
        "moji-search-ingest-chunks-{}",
        std::process::id()
    ));
    let _ = fs::remove_dir_all(&base_dir);
    let chunk_dir = base_dir.join("chunks");

    let conn = Connection::open_in_memory().unwrap();
    schema::apply_all(&conn).unwrap();
    conn.execute(
        "INSERT INTO namespaces (key, scheme, owner_key, collection, version, is_public)
         VALUES ('unicode', 'unicode', '', '', '', 1)",
        [],
    )
    .unwrap();
    conn.execute(
        "INSERT INTO publications (key, policy_version) VALUES ('pub-nul', 'phase1-v1')",
        [],
    )
    .unwrap();
    conn.execute(
        "INSERT INTO search_versions (publication_key, label) VALUES ('pub-nul', 'pub-nul')",
        [],
    )
    .unwrap();
    conn.execute(
        "INSERT INTO search_active_version (slot, publication_key) VALUES (1, 'pub-nul')",
        [],
    )
    .unwrap();
    conn.execute(
        "INSERT INTO identifiers (id, namespace_key, value) VALUES (1, 'unicode', 'U+0000'), (2, 'unicode', 'U+0041')",
        [],
    )
    .unwrap();
    conn.execute(
        "INSERT INTO search_characters
         (publication_key, identifier_id, codepoint, hex, char_text, plane, license_layer)
         VALUES ('pub-nul', 1, 0, '0000', ?1, 0, 'base'),
                ('pub-nul', 2, 65, '0041', ?2, 0, 'base')",
        rusqlite::params!["\0", "a\0'b"],
    )
    .unwrap();

    // 1. Single-file export round-trips NUL bytes cleanly.
    let mut sql_buf = Vec::new();
    export_d1_sql(&conn, &mut sql_buf).unwrap();
    let sql_text = String::from_utf8(sql_buf).unwrap();
    assert!(sql_text.contains("char(0)"));
    assert!(!sql_text.contains('\0'));

    let single = Connection::open_in_memory().unwrap();
    schema::apply_all(&single).unwrap();
    single.execute_batch(&sql_text).unwrap();
    let nul_val: String = single
        .query_row(
            "SELECT char_text FROM search_characters WHERE codepoint = 0",
            [],
            |r| r.get(0),
        )
        .unwrap();
    let mixed_val: String = single
        .query_row(
            "SELECT char_text FROM search_characters WHERE codepoint = 65",
            [],
            |r| r.get(0),
        )
        .unwrap();
    assert_eq!(nul_val, "\0");
    assert_eq!(mixed_val, "a\0'b");

    // 2. Chunked export produces wipe + chunk_001 + analyze and round-trips load -> wipe -> reload.
    let report = export_d1_chunks(&conn, &chunk_dir).unwrap();
    assert_eq!(report.chunk_files, 1);
    assert!(report.statements > 0);
    assert_eq!(report.rows, 8);
    assert!(chunk_dir.join("000_wipe.sql").exists());
    assert!(chunk_dir.join("chunk_001.sql").exists());
    assert!(chunk_dir.join("999_analyze.sql").exists());

    let wipe_sql = fs::read_to_string(chunk_dir.join("000_wipe.sql")).unwrap();
    let chunk_sql = fs::read_to_string(chunk_dir.join("chunk_001.sql")).unwrap();
    let analyze_sql = fs::read_to_string(chunk_dir.join("999_analyze.sql")).unwrap();
    assert!(!chunk_sql.contains('\0'));

    let chunked = Connection::open_in_memory().unwrap();
    schema::apply_all(&chunked).unwrap();
    chunked.execute_batch(&chunk_sql).unwrap();
    chunked.execute_batch(&analyze_sql).unwrap();
    chunked.execute_batch(&wipe_sql).unwrap();
    let after_wipe: i64 = chunked
        .query_row("SELECT COUNT(*) FROM search_characters", [], |r| r.get(0))
        .unwrap();
    assert_eq!(after_wipe, 0);
    chunked.execute_batch(&chunk_sql).unwrap();
    chunked.execute_batch(&analyze_sql).unwrap();
    let fk_errors: i64 = chunked
        .query_row("SELECT COUNT(*) FROM pragma_foreign_key_check", [], |r| r.get(0))
        .unwrap();
    assert_eq!(fk_errors, 0);
    let nul_chunked: String = chunked
        .query_row(
            "SELECT char_text FROM search_characters WHERE codepoint = 0",
            [],
            |r| r.get(0),
        )
        .unwrap();
    let mixed_chunked: String = chunked
        .query_row(
            "SELECT char_text FROM search_characters WHERE codepoint = 65",
            [],
            |r| r.get(0),
        )
        .unwrap();
    assert_eq!(nul_chunked, "\0");
    assert_eq!(mixed_chunked, "a\0'b");

    let _ = fs::remove_dir_all(&base_dir);
}

