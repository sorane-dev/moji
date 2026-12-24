# 漢字検索再構築仕様書（`gjs` 移行と Neo4j Relate 検討）

この文書は、現在 `~/repo/gjs`（`gjs-9w9.pages.dev` / `gjs-api.masanork.workers.dev`）を参照している漢字検索機能を、`moji` リポジトリ上で再構築するための仕様書です。あわせて、Neo4j Labs の組み込みグラフデータベース **Relate**（`relatedb/relate`）の採用可否と適用範囲を検討し、段階的な実装計画を定義します。

関連文書: [構想と到達点](vision.md) · [構想と設計方針](design.md) · [データモデル](data-model.md) · [版付き検索プレビュー](search-preview.md) · [手書き文字検索](handwriting.md) · [データソースと原本からの再現](sources.md) · [実装ロードマップ](roadmap.md)

---

## 1. 概要・目的・スコープ

### 1.1 目的

現在の `moji` では、[`preview/`](../preview/src/lib.rs) に版付きの検索プレビュー（Unicode 18.0 日本語新字体364件・GJ 9,420件・MJ/IVS 代表例）が存在する一方、公開サイトの導線やデータ取得の一部で `~/repo/gjs` と `gjs-9w9.pages.dev` を参照し続けています。

- [`site/public/index.html`](../site/public/index.html) が `https://gjs-9w9.pages.dev/` および異体字辞書ページへ外部リンクしている
- [`site/worker.mjs`](../site/worker.mjs) が `/datasets/variant-clusters` および `/kage-drafts` を `https://gjs-9w9.pages.dev` へ 302 リダイレクトしている
- [`scripts/preview_register.py`](../scripts/preview_register.py) がローカル検証用の旧 `v2n` 注釈を `~/repo/gjs` の固定コミットから読んでいる
- [`scripts/build_handwriting_site.sh`](../scripts/build_handwriting_site.sh) が `gjs-variant-full`（`dict20261129d/full`）の `clusters.csv` とライセンス文書を同梱している

本仕様では、[`preview/`](../preview/src/lib.rs) の版付き検索基盤を拡張し、`gjs` が提供している漢字検索・文字詳細・異体字・IVD/IVS・部品/IDS・変体仮名・各種 API / MCP / CLI の全機能を **`moji` の一次資料台帳・Rust コア・Bunsen フォント・Pure Rust 手書き検索** の上に再構築します。これにより、実行時およびデータ生成時の `~/repo/gjs`・`gjs-9w9.pages.dev` 依存を段階的に解消します。

### 1.2 スコープ外

以下は本仕様の直接の対象外とし、別仕様で扱います。

- 組織・団体向け外字管理 SaaS の課金・テナント契約・認証基盤の詳細（既存の Access 試行構成は [版付き検索プレビュー](search-preview.md) に従う）
- KAGE AI 自動作字アルゴリズムの内部仕様およびフィットギャップ評価の運用
- `~/repo/gjs` 側の既存派生 DB（`gjs.db`）や手動編集ファイルの継続保守（比較・回帰検証の基準としてのみ利用）

---

## 2. `gjs` 現行機能の棚卸しと `moji` 再構築マッピング

### 2.1 実測データ規模（基準: `gjs/data/output/gjs.db`）

移行設計の前提として、手元の `/Users/masanork/repo/gjs/data/output/gjs.db`（SQLite **326 MB**）の実測行数を以下に記録します。

| テーブル | 行数 | 主な用途・備考 |
| --- | ---: | --- |
| `mj_elements` | 1,384,978 | MJ 要素情報（親 MJ × 要素 MJ の逆引き） |
| `admin_codes` | 835,566 | 行政・規格コード（`mj`, `koseki`, `juki`, `x0213`, `joyo`, `jinmei`, `cangjie` 等） |
| `dictionary_references` | 379,830 | 漢和辞典索引（大漢和・康熙・Nelson・漢語大字典等） |
| `readings` | 369,966 | 音訓・ピンイン・粤拼・ハングル・漢越音・中古音・注音 |
| `characters` | 297,269 | 全 Unicode 符号位置（CJK 統合/互換・Ext-A〜J・ハングル・西夏文字・各書記体系） |
| `meanings` | 217,270 | 英語意味（Unihan `kDefinition` 等） |
| `variant_closures` | 171,803 | 異体字の推移閉包（ホップ数付き、最大 4 ホップ） |
| `cns_sources` | 104,679 | CNS 11643 出典分類 |
| `cns_components` | 97,085 | CNS 11643 部品分解 |
| `stroke_sequences` | 94,917 | CNS 11643 筆順列 |
| `ids_entries` | 88,475 | IDS（漢字構造記述列） |
| `mj_shrinkmap` | 58,862 | MJ 縮退マップ（MJSU 1.2.0、CC BY-SA 2.1 JP） |
| `variant_clusters` | 45,815 | Union-Find による異体字クラスタ所属と代表字 |
| `variant_relations` | 40,588 | 直接の異体字辺（出典付き） |
| `ivd_sequences` | 26,258 | IVS（Adobe-Japan1, Moji_Joho 等） |
| `ivs_admin_codes` | 25,337 | MJ/IVS 単位の規格・住基コード等 |
| `char_frequencies` | 8,811 | 出現頻度スコア（読み検索の同順位内ソート用） |
| `confusables` | 4,302 | Unicode UTS #39 混同字 |
| `tk_shrinkmap` | 3,213 | 登記統一文字縮退マップ（TKSU、CC BY-SA 2.1 JP） |
| `hans_hant` | 2,789 | 繁簡変換ペア |
| `cns_component_refs` | 518 | CNS 部品 ID → 文字対応 |
| `hentaigana` | 399 | 変体仮名（MJIH / GJ 系、`hentaigana_onka`: 13） |
| `radicals` | 214 | 康熙部首（和名・英名・画数） |
| `unicode_blocks` | 24 | Unicode ブロック定義 |
| `ivd_collections` | 4 | IVD コレクション定義 |

### 2.2 機能別マッピング表

| 機能領域 | `gjs` 現行実装 | `moji` 既存資産 | 再構築方針 |
| --- | --- | --- | --- |
| 直接照会・入力種別自動判別 | `/api/lookup/:query`, `src/app/search/detect.ts` | [`preview/src/lib.rs`](../preview/src/lib.rs)（基本的な `U+`/`MJ`/`GJ`/単字/IVS 判定） | `detect.ts` の全規則を Rust（`moji-search-core`）へ移植し、版付き識別子（`gj-pua-20260818` 等）と統合 |
| 読み検索・ランク付け・規格フィルタ | `/api/search/reading`, `reading-search.ts`, `charset=` | なし | 正規化済み読み索引と `charset_mask` ビットマスクを事前計算し、常用 > 人名用 > JIS水準 > 頻度で SQL ページング |
| 意味検索 | `/api/search/meaning` | なし | 英語意味テーブル（必要時に FTS 併用、エクスポート非依存で再生成可能） |
| 画数・部首・読み+画数検索 | `/api/search/stroke`, `/api/radical/:n`, `/api/radicals/search`, `/api/search/reading-stroke` | なし | `search_characters` の複合インデックスと部首名辞書（日英）で実装 |
| 辞典索引・行政コード検索 | `/api/search/dict`, `/api/search/code` | なし（GJ 図形名のみプレビュー済み） | `search_dict_refs` / `search_admin_codes` / `search_ivs_admin_codes` を `charset=` フィルタ対応で提供 |
| IDS・MJ/CNS 部品逆引き | `/api/search/ids`, `/api/components/*`, `/components` | なし | D1 では `search_ids` / `search_components`（AND 集合検索）、グラフ探索・複合条件は Relate でも提供 |
| 異体字クラスタ・経路・別字制約 | `/api/variants/:query`, `/api/cluster-edges/:query`, `variant-graph.ts` | [`crates/moji-clusters`](../crates/moji-clusters)（`variants-1`、別字の間接結合検出） | 正本台帳の採否・別字判断から再生成。根拠付き最短経路・探索は Relate 射影と連携 |
| IVD / IVS 検索 | `/api/ivd/collections`, `/api/ivd/search` | [`preview/src/lib.rs`](../preview/src/lib.rs)（基底と IVS の分離保持） | 基底文字と IVS を暗黙に統合せず、コレクション・図形名・縮退先を個別に表示 |
| 変体仮名検索 | `/api/hentaigana`, `/api/hentaigana/lookup/:cp`, `/hentaigana` | なし（KAGE 変体仮名評価文書は存在） | 音価（複数 `onka` 含む）・字母漢字・MJ/GJ/戸籍/学術識別子・NINJAL リンクを提供 |
| 手書き文字検索 | Vectorize ANN（384次元）+ ブラウザ特徴量 | **`moji-handwriting`（Pure Rust + Browser WASM）で置換済み** | そのまま統合。候補クリックで版付き `/char/:id` へ遷移（[手書き文字検索](handwriting.md)） |
| フォントサブセット・KAGE 描画 | `/api/font/subset`（IPAmj/acgjm/Noto）, `/api/kage/render`（GPL-3.0 `@kurgm/kage-engine`） | **`moji-kage-engine`（Pure Rust）+ Bunsen フォント（CC0 1.0）で置換済み** | 表示・比較は Bunsen / KAGE SVG を第一選択とし、動的 WOFF2 サブセットは R2 キャッシュ付き Rust WASM で提供 |
| 複数漢字比較・バイト表現 | `comparison-view.ts`, `byte-view.ts` | なし | クライアント描画 + バッチ照会で実装。UTF-8 / UTF-16 / JIS 区点・符号列コピーを提供 |
| コードマップ・可視化 | `/codemap`, `/api/codemap/*` | なし | 公開版ビルド時に層別カバレッジ集計 JSON を事前生成して静的配信 |
| 内部テーブル閲覧・読み取り専用 SQL | `/internals`, `/api/internals/*`, `/api/tables`, `/api/query` | なし | 公開ビュー・許可リスト制の読み取り専用 SQLite/D1 照会＋Relate 導入時は読み取り専用 Cypher 探索を提供 |
| MCP サーバー（17 ツール） | `/mcp`, `src/mcp/server.ts`（stdio / Streamable HTTP） | [`site/review-mcp.mjs`](../site/review-mcp.mjs)（KAGE 共同検査用、現在は `/mcp`） | 既存 17 ツール相当＋来歴/差分/経路説明ツールを実装。URL 分離により漢字検索は **`/mcp/search`**、KAGE 共同検査は **`/mcp/reviews`** に配置（§7.4） |
| CLI | `src/cli/` | `cluster-preview`, `handwriting`, `moji-kage-cli` | `moji-search` CLI に統合（ビルド・検索・差分監査・Relate 出力・MCP stdio） |

---

## 3. Neo4j Relate (`relatedb/relate`) の技術評価と採用アーキテクチャ

### 3.1 Relate の技術特性

[Neo4j Labs: Relate](https://neo4j.com/labs/genai-ecosystem/relate/)（リポジトリ: [`relatedb/relate`](https://github.com/relatedb/relate) / 公式サイト: [relatedb.ai](https://relatedb.ai)）の主な仕様は以下の通りです。

- **概要**: Rust 製の組み込みプロパティグラフデータベース（"SQLite for graphs"）。オープンソース（**Apache-2.0**）、Neo4j Labs の実験的プロジェクト。
- **クエリ言語**: openCypher / Cypher 25 / GQL に対応。
- **統合検索**: グラフ探索・ベクトル検索・全文検索を単一の `SEARCH` 句で組み合わせ可能。
- **ストレージ**: 基本はインメモリワーキングセット。永続化は単一ファイル（`.rl`）・ディレクトリ・Markdown 構造等を選択でき、fsync 付き WAL と **Apache Parquet チェックポイント** を利用。
- **実行形態とバインディング**: Rust crate（crates.io）、CLI、Python（`relate-db`）、Node.js / **ブラウザ WASM**（`@relate/relate-wasm` 等）、Java / .NET / Go / Swift / C。単一プロセスの Bolt / HTTP / **MCP** サーバー（`relate serve --mcp stdio`）を内蔵。

### 3.2 `moji` における適合性評価

| 観点 | 評価 | 理由 |
| --- | --- | --- |
| 異体字の多ホップ探索・別字監査 | ◎ | `MATCH p = (a)-[:VARIANT_OF*1..5]-(b)` のように、迂回経路と各辺の `source_key`/`claim_id` を Cypher で直接検査可能 |
| 多層エンティティ関係グラフの体現 | ◎ | [構想と到達点](vision.md) が目指す「Unicode ↔ IVS ↔ MJ/GJ ↔ KAGE ↔ 文選フォント ↔ 出典」の横断グラフを自然に表現可能 |
| 部品・読み・規格の複合検索 | ○ | `(:Character)-[:CONTAINS_ELEMENT]->(:Component)` と読み・規格の同時絞り込みや共通部品クラスタ分析を簡潔に記述可能 |
| AI エージェント / MCP 連携 | ◎ | 内蔵 MCP サーバーや単一 `.rl` ファイルにより、エージェントがローカルで安全にグラフ探索・来歴確認できる |
| 公開オープン資産としての配布 | ◎ | `.rl` および Parquet チェックポイントは、SaaS 非依存の再利用可能な「関係グラフ資産」として配布しやすい |
| Cloudflare Workers での全量実行 | ✕ | インメモリ前提のため、全量データ（297K 文字・1.38M 要素辺・835K コード）は Workers のメモリ制限（128 MiB）と起動時間に収まらない |
| Cloudflare Workers での小規模サブグラフ実行 | 要検証 | Workers のバンドル上限（非圧縮 64 MiB）と isolate メモリ上限（JS ヒープ＋WASM 線形メモリ合計 128 MiB）の範囲内で、異体字サブグラフ（約 4.5 万ノード / 約 4 万辺）等が動作するかを Phase 0 PoC で実測 |
| ブラウザ WASM（Web Worker）実行 | ○ | `@relate/relate-wasm` / `wasm32-unknown-unknown` を Web Worker 内で動かし、UI スレッドを止めずに R2 / Static Assets から取得・キャッシュしたサブグラフ（異体字や近傍 k-hop）を探索 |
| 編集台帳の正本（更新・承認・マルチテナント） | ✕ | 厳密な外部キー・追記履歴・D1 単一バッチによる原子的な公開版切替・組織分離は RDBMS（[データモデル](data-model.md)）が適する |
| 成熟度・長期保守性 | △ | Neo4j Labs の実験的プロジェクトであり、仕様変更や破壊的更新のリスクがある。コア依存にせず派生射影層に隔離すべき |

### 3.3 実行環境別の制約（サーバーレス完結前提）

インフラは常駐コンテナを持たず、**Cloudflare（Workers + D1 + R2 + Static Assets）＋ ブラウザ WASM ＋ ローカル CLI** で完結させます。

- `gjs.db` の実測（SQLite **326 MB**、`characters` 297K / `mj_elements` 1.38M / `admin_codes` 835K / `variant_closures` 171K）に対し、全ノード・全エッジをプロパティグラフとしてメモリ展開すると、数百 MB〜1 GB 超の RSS が見込まれます（Phase 0 PoC で実測）。
- **Cloudflare Workers WASM**: バンドル上限は非圧縮 **64 MiB**、isolate メモリ上限は JS ヒープ＋WASM 線形メモリ合計 **128 MiB** です。全量 Relate DB のロードは不可とし、Phase 0 で **異体字サブグラフ等の小切片に限り Workers 内で安全に起動・照会できるか** を実測します。収まらない場合、オンライン照会は D1 に集約します。
- **ブラウザ WASM（Web Worker）**: Relate のオンライン実行先における第一候補です。`@relate/relate-wasm` を専用 Web Worker に隔離して UI フリーズを防ぎ、対象サブグラフ（例: 異体字グラフ約 4.5 万ノード系、または検索結果周辺の k-hop 切片）のみを R2 / Static Assets から読み込み、Cache API / IndexedDB にキャッシュして利用します。
- **ローカル CLI / エージェント**: 全量グラフ `.rl` / Parquet のフル Cypher 探索はローカル環境（`moji-search` CLI および Relate 内蔵 MCP）で提供します。

### 3.4 採用方式の比較

| 方式 | 構成 | 利点 | 欠点 | 判定 |
| --- | --- | --- | --- | --- |
| 案 A | SQLite / D1 のみ | 既存 `preview/` の延長で最小構成。エッジ配信と相性が良い | 多ホップ経路や横断グラフ探索の SQL が肥大化。エージェント向けグラフ資産が作れない | 保守的代替案（Relate PoC 不合格時のフォールバック） |
| 案 B | Relate 単一構成 | クエリが統一される | 編集台帳の制約・原子公開・Workers メモリ制限・Labs リスクをすべて背負う | **不採用** |
| **案 C（推奨）** | **ハイブリッド構成: 正本台帳（SQLite/D1）＋ 公開検索索引（D1）＋ 派生 Relate グラフ（`.rl` / Parquet）** | RDBMS の整合性と Workers の低遅延・サーバーレス完結を維持しつつ、ブラウザ Web Worker WASM・（可否検証後の）Workers WASM 小切片・ローカル CLI/MCP・配布資産として Relate を活用可能。Labs の変更リスクも隔離できる | ビルドパイプラインに出力ターゲットが 1 つ増える（`export-relate`） | **推奨採用** |

### 3.5 Relate プロパティグラフスキーマ案

正本台帳の特定の公開版（`publication_key`）から決定論的に生成されるプロパティグラフを次のように定義します。

#### ノードラベル

| ラベル | 主キー / 識別子プロパティ | 主なプロパティ |
| --- | --- | --- |
| `Character` | `id` (`"unicode:U+6F22"`) | `codepoint`, `hex`, `char`, `plane`, `block`, `stroke_count`, `freq_score`, `charset_mask` |
| `IVS` | `id` (`"unicode:U+845B U+E0100"`) | `base_hex`, `vs_hex`, `collection`, `identifier` |
| `GlyphFigure` | `id` (`"mj:MJ000583"` / `"gj:GJ000001"`) | `scheme` (`mj`/`gj`), `figure_code`, `pua_hex`, `pua_version`, `has_kage`, `kage_version` |
| `Radical` | `id` (`"radical:85"`) | `number`, `char`, `stroke_count`, `name_ja`, `name_en` |
| `Reading` | `id` (`"reading:on:カン"`) | `reading_type`, `value`, `normalized`, `language` |
| `Meaning` | `id` (`"meaning:<hash>"`) | `text`, `language` |
| `AdminCode` | `id` (`"admin:koseki:123456"`) | `system`, `value` |
| `DictRef` | `id` (`"dict:morohashi:12345"`) | `dict_code`, `ref_value` |
| `Component` | `id` (`"comp:mj:MJ000001"` / `"comp:cns:..."`) | `scheme`, `code`, `char` |
| `Hentaigana` | `id` (`"hentaigana:MJ097631"`) | `mj_code`, `sound_value`, `source_kanji_hex`, `unicode_name` |
| `SourceSnapshot` | `id` (`"source:<key>@<ver>"`) | `source_key`, `version`, `sha256`, `terms`, `license_tier` |
| `SourceClaim` | `id` (`"claim:<id>"`) | `predicate`, `qualifier`, `locator`, `verdict` |
| `Review` | `id` (`"review:<id>"`) | `assessment`, `verdict`, `reason`, `reviewed_at` |
| `Publication` | `id` (`"pub:<key>"`) | `publication_key`, `label`, `rules_version`, `license_profile` |
| `FontRelease` | `id` (`"font:bunsen-v0.6.0:mincho"`) | `family`, `style`, `layer`, `version`, `license` |

#### リレーションシップ種別

| 種別 | 始点 → 終点 | 主なプロパティ |
| --- | --- | --- |
| `HAS_READING` | `Character` → `Reading` | `claim_id`, `source_key`, `license_tier` |
| `HAS_MEANING` | `Character` → `Meaning` | `claim_id`, `source_key` |
| `HAS_RADICAL` | `Character` → `Radical` | `is_primary`, `claim_id` |
| `HAS_ADMIN_CODE` | `Character` / `IVS` → `AdminCode` | `claim_id`, `source_key` |
| `HAS_DICT_REF` | `Character` → `DictRef` | `claim_id`, `source_key` |
| `HAS_IVS` | `Character` → `IVS` | `collection`, `identifier`, `claim_id` |
| `MAPS_TO_FIGURE` | `Character` / `IVS` → `GlyphFigure` | `claim_id`, `source_key`, `mapping_type` |
| `DECOMPOSES_TO` | `Character` → `Component` | `ids_string`, `source_key` |
| `CONTAINS_ELEMENT` | `GlyphFigure` / `Character` → `Component` | `source_key` (`mjdc` / `cns`), `license_tier` |
| `VARIANT_OF` | `Character` → `Character` | `kind`, `directed`, `claim_id`, `source_key`, `license_tier` |
| `SHRINKS_TO` | `GlyphFigure` → `Character` | `kuten`, `remark`, `source_key`, `license_tier` |
| `CONFUSABLE_WITH` | `Character` → `Character` | `source_key` (`uts39`) |
| `HANS_HANT` | `Character` → `Character` | `direction`, `source_key` |
| `SEPARATED_FROM` | `Character` → `Character` | `purpose` (`variant_cluster`), `review_id`, `reason` |
| `SUPPORTED_BY_CLAIM` | `Character` / `GlyphFigure` → `SourceClaim` | `role` |
| `EVIDENCED_BY` | `SourceClaim` → `SourceSnapshot` | `locator` |
| `INCLUDED_IN_FONT` | `Character` / `IVS` / `GlyphFigure` → `FontRelease` | `glyph_name`, `cmap_layer` |

#### 代表 Cypher クエリ例

1. **別字判断を除外した根拠付き異体字経路の探索**

```cypher
MATCH (a:Character {hex: 'U+58F9'}), (b:Character {hex: 'U+58F1'})
MATCH p = (a)-[:VARIANT_OF*1..4]-(b)
WHERE NONE(r IN relationships(p) WHERE r.license_tier = 'restricted')
  AND NOT EXISTS { MATCH (a)-[:SEPARATED_FROM {purpose: 'variant_cluster'}]-(b) }
RETURN [n IN nodes(p) | n.hex] AS path_chars,
       [r IN relationships(p) | {kind: r.kind, source: r.source_key, claim: r.claim_id}] AS evidence
ORDER BY length(p) ASC
LIMIT 10;
```

2. **部品・読み・規格を組み合わせた複合検索**

```cypher
MATCH (c:Character)-[:CONTAINS_ELEMENT]->(:Component {char: '氵'}),
      (c)-[:HAS_READING]->(r:Reading)
WHERE r.normalized = 'かん'
  AND (c.charset_mask & 1) <> 0   // joyo ビット
RETURN c.char, c.hex, c.stroke_count, c.freq_score
ORDER BY c.freq_score DESC
LIMIT 50;
```

3. **文字から IVS・図形名・Bunsen フォント収録・原資料までの来歴トレース**

```cypher
MATCH (c:Character {hex: 'U+36A2'})-[:HAS_IVS]->(i:IVS)-[:MAPS_TO_FIGURE]->(f:GlyphFigure)
OPTIONAL MATCH (f)-[:SHRINKS_TO]->(target:Character)
OPTIONAL MATCH (f)-[:INCLUDED_IN_FONT]->(font:FontRelease)
RETURN i.identifier AS ivs, f.figure_code AS figure,
       target.char AS shrink_target, font.family AS font_family, font.version AS font_version;
```

### 3.6 Phase 0 PoC ベンチマークと Go/No-Go 基準

Relate は Labs 段階のため、本実装に入る前に実施した計測結果（詳細は [Phase 0 PoC・監査レポート](kanji-search-phase0-poc.md)）と採用判定は以下の通りです。

| 評価項目 | 計測対象 | 合格基準（Go） | Phase 0 実測・判定 |
| --- | --- | --- | --- |
| **ブラウザ Web Worker WASM** | `@relate/relate-wasm@1.7.0` のサイズ・ロード・実行・遅延 | 異体字サブグラフで初期ロード < 3 秒、圧縮 WASM < 5 MB | **条件付き Go**: `relate_bg.wasm` は Brotli **4.18〜4.33 MiB**（gzip 5.46 MiB）。Slice B（45,985 字・40,588 辺）gzip 0.78 MiB、投入 1.13 秒、P95 **< 1.5 ms**。`wasm32` は JSON/Markdown チェックポイントのみ対応（Parquet 不可） |
| **Cloudflare Workers WASM** | 異体字サブグラフ（Slice B）のバンドル・メモリ・起動 | 非圧縮 < 64 MiB、isolate メモリ（JS＋WASM）< 128 MiB | **No-Go（本体検索）**: Upload 非圧縮 16.57 MiB・`initSync` 3 ms だが、Slice B は WASM 線形メモリ単体で **151.94 MiB > 128 MiB** のため本番 OOM。オンライン API は D1 に集約 |
| **要素全量スケール** | `mj_elements` 10 万辺（全量の約 7%） | ブラウザ/Workers に展開可能 | **No-Go**: 10 万辺で +85.62 MiB（全量 138 万辺で 1 GiB 超）。`search_components`（D1）を主経路とする |
| クレート安定性 | Apache-2.0、`Cargo.lock` 互換 | feature flag 隔離で共存 | **Go（CLI / npm 分離）**: crates.io 未掲載のため、ブラウザは `@relate/relate-wasm`、ローカルは GitHub / CLI で利用 |

---

## 4. 全体システムアーキテクチャとクレート構成

```mermaid
flowchart TD
  Originals["一次資料・固定原本 (data/sources.json)"] --> Ingest["取り込み器 (moji-search-ingest)"]
  Ingest --> Ledger["正本台帳・編集履歴 (SQLite / D1)"]
  Editorial["編集レビュー・承認 (Access / editorial-preview)"] --> Ledger
  Ledger --> Pipeline["版付き生成パイプライン (Rust Core)"]
  Pipeline --> D1Index["公開検索索引 (D1 SQLite)"]
  Pipeline --> Relate["派生グラフ資産 (Relate .rl / Parquet)"]
  Pipeline --> HW["手書き検索索引 (moji-handwriting .bin)"]
  Pipeline --> Fonts["字形・フォント (KAGE SVG / Bunsen TTF・WOFF2)"]
  D1Index --> Worker["公開検索 Worker (Rust WASM)"]
  Worker --> WebUI["Web UI (/search, /char, /components, /hentaigana)"]
  Worker --> RestAPI["REST API (/api/v1/*)"]
  HW --> WebUI
  Fonts --> WebUI
  Relate --> GraphCLI["ローカル CLI / MCP (moji-search-mcp)"]
  Relate --> Subgraph["ブラウザ Web Worker WASM / 配布サブグラフ"]
  Relate -.->|"Phase 0 合格時のみ: 小切片"| Worker
```

### Rust ワークスペース構成案

既存のクレート（[`moji-clusters`](../crates/moji-clusters)、[`moji-handwriting`](../crates/moji-handwriting)、`moji-kage-*`）および [`preview/`](../preview/src/lib.rs) を土台に、以下の責務分離を想定します。

| クレート / パス | 役割 |
| --- | --- |
| `crates/moji-search-core` | 識別子正規化、入力種別自動判別（`detect.ts` 移植）、読み正規化、ランク付け規則、`charset_mask` 定義、共通 API 型・ライセンス付与ロジック。`std` のみで Workers WASM・CLI 双方から利用 |
| `crates/moji-search-ingest` | `data/sources.json` に固定された一次資料（Unihan, UCD, IVD, MJ XLSX, MJSU/TKSU, mjdc, GJ PDF, IDS, CNS, 変体仮名, 常用/人名用等）のパーサーと `source_records`/`source_claims` 出力 |
| `crates/moji-search-graph` | （`--features relate` で隔離）正本台帳＋公開版から Relate `.rl`/Parquet グラフを生成するエクスポーター、読み取り専用 Cypher バリデータ、経路説明アダプタ。Relate 非依存トレイトで抽象化 |
| `crates/moji-search-cli` | `moji-search` CLI（インデックス構築、D1 エクスポート、Relate 生成、検索、差分監査 `eval-diff`、stdio MCP サーバー） |
| `preview/`（`moji-search-worker` へ発展） | Cloudflare Workers 上の Rust WASM 検索 API・HTML SSR・サイトマップ・編集プレビュー |

---

## 5. データモデル仕様（正本台帳＋公開検索索引）

### 5.1 既存マイグレーションとの互換性

既存の台帳スキーマ（[`0001_character_register.sql`](../db/migrations/0001_character_register.sql) 〜 `0006_editorial_solo_confirmation.sql`）は変更せず維持します。

- `namespaces` / `identifiers`（Unicode・IVS・`mj`・`gj`・版付き私用 `gj-pua-20260818`・組織用 `local`）
- `source_snapshots` / `source_records` / `source_claims`
- `proposals` / `proposal_revisions` / `reviews` / `review_evidence`
- `publications` / `publication_inputs` / `publication_claims` / `publication_pair_reviews`
- `search_versions` / `search_active_version` / `search_cluster_members`

### 5.2 追加する公開検索索引テーブル（すべて版付き・再生成可能）

新規マイグレーション（`0007_search_index.sql` 以降）として、正本台帳から決定論的に再生成できる派生索引を追加します。すべての検索テーブルは `publication_key` を先頭キーに含め、複数版の併存・比較・切り戻しを可能にします。

| テーブル | 主キー / 主な列 | インデックス・設計意図 |
| --- | --- | --- |
| `search_characters` | `(publication_key, identifier_id)` — `codepoint`, `hex`, `char_text`, `plane`, `block_id`, `radical_id`, `stroke_count`, `freq_score`, `charset_mask`, `jis_level` | `charset_mask` ビット: `1=joyo`, `2=jinmei`, `4=jisx0213`, `8=mj`, `16=gj`。D1 の読み取り行数を抑えるため非正規化 |
| `search_readings` | `(publication_key, identifier_id, reading_type, reading_value)` — `normalized_value`, `language`, `match_priority`, `claim_id` | `(publication_key, normalized_value, reading_type)` および `(publication_key, identifier_id)` |
| `search_meanings` | `(publication_key, id)` — `identifier_id`, `meaning_text`, `language`, `claim_id` | 英語意味検索用（必要時に FTS5 索引を別マイグレーションで再構築可能に分離） |
| `search_admin_codes` | `(publication_key, system, value, identifier_id)` — `claim_id` | `koseki` / `juki` / `x0213` / `mj` / `gj` / `cangjie` 等の完全一致・前方一致 |
| `search_ivs_admin_codes` | `(publication_key, ivs_identifier_id, system, value)` — `claim_id` | MJ/IVS 単位の規格・住基コード |
| `search_dict_refs` | `(publication_key, dict_code, ref_value, identifier_id)` — `claim_id` | 大漢和・康熙・Nelson 等の高速逆引き |
| `search_ids` | `(publication_key, identifier_id, ids_string)` — `claim_id` | IDS `exact` / `contains` 検索 |
| `search_components` | `(publication_key, parent_id, element_id, scheme)` — `claim_id` | `scheme` は `mjdc` / `cns`。`(publication_key, element_id, scheme, parent_id)` で逆引き |
| `search_ivd_collections` | `(publication_key, name)` — `version`, `source_url` | IVD コレクションメタデータ |
| `search_ivd_sequences` | `(publication_key, base_cp, vs_cp, collection)` — `identifier_id`, `figure_code`, `claim_id` | 基底符号別および図形名/CID 別索引 |
| `search_shrinkmaps` | `(publication_key, figure_code)` — `scheme` (`mj`/`tk`), `jisx0213_kuten`, `ucs_codepoint`, `remark`, `claim_id` | `ucs_codepoint` からの逆引きインデックス付き |
| `search_hentaigana` | `(publication_key, mj_code)` — `identifier_id`, `sound_value`, `source_kanji_id`, `unicode_name`, `koseki_code`, `gakujutsu_code`, `ninjal_url` | 音価・字母漢字索引 |
| `search_hentaigana_onka` | `(publication_key, mj_code, sound_value)` | 複数音価検索用 |
| `search_variant_edges` | `(publication_key, from_id, to_id, kind, claim_id)` — `directed`, `source_key`, `license_tier` | グラフ可視化と根拠表示用 |
| `search_variant_closures` | `(publication_key, source_id, target_id)` — `hop_count` | 事前計算済み推移閉包 |
| `search_cluster_members` | （既存流用）`(publication_key, member_value)` — `representative_value` | クラスタ所属・代表字 |
| `search_confusables` | `(publication_key, source_id, target_id)` — `claim_id` | UTS #39 混同字 |
| `search_hans_hant` | `(publication_key, from_id, to_id, direction)` — `claim_id` | 繁簡対応 |
| `search_unicode_blocks` | `(publication_key, block_id)` — `block_name`, `start_cp`, `end_cp`, `plane`, `char_count` | コードマップ用 |
| `search_radicals` | `(publication_key, radical_id)` — `radical_char`, `stroke_count`, `name_ja`, `name_en` | 部首名検索用 |
| `search_stroke_sequences` | `(publication_key, identifier_id)` — `sequence` | CNS 筆順 |

### 5.3 D1 運用上の制約への配慮

- **FTS5 の分離**: D1 の SQL ダンプには仮想テーブルのエクスポート制約があるため（[データモデル](data-model.md)）、FTS5 を採用する場合でも正本台帳とは独立して再構築できる派生索引に限定します。
- **容量管理**: `mj_elements`（138 万行）を複数版同時保持すると D1 容量（Free 500 MB / Paid 10 GB）を圧迫するため、公開 D1 に保持する履歴版数を制限するか、大容量の古い版は R2 上の論理エクスポート（JSONL / Parquet）および Relate `.rl` へアーカイブします。
- **読み取り行数最適化**: 読み検索＋`charset`＋ページングは `search_characters.charset_mask` と `search_readings.normalized_value` の複合インデックスで 1 クエリ（＋必要に応じて件数 1 クエリ）で完結させます。

---

## 6. 機能仕様（検索・詳細・可視化・補助ビュー）

### 6.1 入力種別の自動判別（`moji-search-core`）

`gjs` の `src/app/search/detect.ts` を以下の優先順で Rust へ移植します。

1. **IVS 付き符号列**: `U+XXXX U+EXXXX`（`FE00..FE0F` / `E0100..E01EF`）
2. **単一符号位置**: `U+XXXX` / `U+XXXXXX`（私用面 `U+100000..U+10FFFD` は版付き名前空間 `gj-pua-20260818` としても照合）
3. **MJ / GJ 図形名**: `MJ\d{6}` / `GJ\d{6}`
4. **6 桁数字**: 戸籍統一文字番号（`koseki`）
5. **8 桁数字**: 登記統一文字番号（`toki`）
6. **辞典接頭辞**: `大漢和` / `morohashi`, `康熙` / `kangxi`, `nelson`, `hanyu` / `漢語`, `matthews`, `karlgren`, `sbgy`
7. **倉頡コード**: `cangjie:` / `倉頡:` / `仓颉:` / `cj:`
8. **注音符号**: `bopomofo:` / `注音:` / `zhuyin:` / `bpmf:`
9. **行政コード接頭辞**: `koseki:` / `戸籍:`, `juki:` / `住基:`, `jis:` / `x0213:`, `gj_name:` / `gj:`
10. **読み＋画数**: `<ひらがな・カタカナ> <1〜2桁数字>`（例: `かん 12`）
11. **UTF-8 バイト列**: `E6 BC A2` / `E6-BC-A2` / `0xE6 0xBC 0xA2`
12. **1〜2 桁数字**: 画数検索（1〜64）
13. **ひらがな・カタカナのみ**: 読み検索＋部首名検索の併用
14. **IVS 付き単一文字**: 貼り付けられた `葛󠄀` 等（基底とセレクタを分離保持）
15. **複数漢字**: 2 文字以上の CJK 連続入力 → 比較ビュー
16. **単一文字**: Unicode 直接照会
17. **IDS 記号を含む入力**: `⿰`〜`⿿` 等を含む場合 → IDS 検索
18. **ASCII 英字のみ**: 英語意味検索
19. **その他**: 自動フォールバック（直接照会 → 読み/意味検索）

### 6.2 読み検索のランク付けと規格フィルタ

- **ひらがな/カタカナ正規化**: カタカナ→ひらがな、長音・空白除去した `normalized_value` で照合。
- **優先順位**: 完全一致 > 前方一致 > 部分一致。同一一致区分内は `常用 > 人名用 > JIS 第1/2 水準 > JIS 第3/4 水準 > その他`、さらに `freq_score` 降順、符号位置昇順。
- **`charset` フィルタ**: `joyo`, `jinmei`, `jisx0213`, `mj`, `gj` をカンマ区切りまたは複数パラメータの和集合として SQL 内で適用し、`total`・`offset`・`limit` はフィルタ後件数を返す。未知の値は `400 Bad Request`。

### 6.3 異体字クラスタ・別字制約・版間差分

- [`moji-clusters`](../crates/moji-clusters) の規則でクラスタを生成し、別字判断（`separate`）された組は直接辺を除いたうえで **迂回経路がないこと** を公開前に検査する。
- 文字詳細・API では、クラスタ所属・ホップ距離・根拠資料（`source_key`, `version`, `locator`, `sha256`, `terms`）を表示する。
- `version=` 指定時、および比較画面では、現行版と指定版の差分（追加・除外された記載、クラスタ結合/分割）を提示する。

### 6.4 部品・IDS 逆引き（`/components`）

- **IDS 検索**: `match=contains`（既定）および `exact`。
- **要素逆引き**: MJ 要素情報（`mjdc`、CC BY 4.0）および CNS 部品による複数部品 AND 検索。要素 MJ が Unicode に対応する場合は文字表示を併記し、応答にライセンス帰属を含める。

### 6.5 IVS / MJ / GJ / 暫定符号の扱い

- 基底文字（例: `U+36A2`）と IVS（`U+36A2 U+E0100`, `U+36A2 U+E0101`）を正規化や名称で暗黙に結合しない。
- 暫定私用コード（例: `U+100000`）は、文字セット名と版（`gj-pua-20260818`）を明示して表示し、共有・URL には GJ 図形名（`GJ000001`）を使う。
- 縮退マップ（MJSU / TKSU）は向きと適用文字集合を保ち、出典と CC BY-SA 2.1 JP の帰属を明示する。

### 6.6 変体仮名検索（`/hentaigana`）

- 音価（ひらがな、複数 `onka` 対応）と字母漢字による一覧・絞り込みを提供。
- 各エントリに MJ 図形名・符号位置・Unicode 名・戸籍/学術識別子・NINJAL 参照リンク・Bunsen / KAGE 字形表示を付与する。

### 6.7 手書き検索の統合（`/handwriting`・`/search`）

- 既存の [`moji-handwriting`](../crates/moji-handwriting)（Pure Rust WASM）をそのまま統合し、`gjs` の Vectorize ANN を不要とする。
- 範囲切替（KanjiVG 6,703 / 全字形 MJ・GJ 68,581 / Unicode 漢字 102,999+）と、候補からの `/char/:id` 遷移（選択中の `version` 引き継ぎ）を維持する。

### 6.8 文字詳細・複数字比較・コードマップ・内部閲覧

- **文字詳細 (`/char/:id`)**: 字形プレビュー（Bunsen / KAGE SVG / 参照フォント）、符号・バイト列コピー、読み・意味・部首・画数、行政コード・辞典索引、IVS 一覧、縮退情報、異体字クラスタと根拠一覧、編集プレビューへの提案導線。
- **比較ビュー**: 複数漢字入力時に属性・異体字・字形を横並び比較。
- **コードマップ (`/codemap`)**: Unicode ブロック × 文字規格（JIS/常用/人名用/MJ/GJ/IVD/住基/PUP）の収録率マップ。公開版ビルド時の事前集計 JSON を使用。
- **内部閲覧・探索 (`/internals`)**: 公開許可リスト内のテーブル統計・読み取り専用 SQL（`LIMIT`・タイムアウト付き）および Relate サブグラフ / 任意のグラフエンドポイント向け読み取り専用 Cypher 探索。

---

## 7. インターフェース仕様（URL・REST API・MCP・CLI）

### 7.1 URL 設計

旧 `gjs`（`/c/:id`, `/?q=`, `/?view=` 等）との URL 後方互換性・リダイレクトは **提供しません**。`moji` 独自のクリーンな URL 体系に統一します。

| パス | 用途 | インデックス制御（SEO） |
| --- | --- | --- |
| `/search` | 統合検索（自動判別・複数字比較・手書きタブ・`?q=`・`?charset=`・`?version=`・リアルタイムサジェスト） | `noindex` |
| `/char/:id` | 文字・IVS・MJ/GJ 図形名の正規詳細 URL（属性・IDS/構成部品・順引き/逆引き縮退・異体字グラフ・出典） | 現在版は `canonical` を付与、明示 `version=` 指定時は `noindex` |
| `/radicals` | 康熙 214 部首インタラクティブ一覧（画数別・和名/英名フィルタ・規格絞り込み） | `index`（クエリ付きは `noindex`） |
| `/check` | 文字列一括チェック（最大 200 トークン・IVS 対応）・JIS X 0213 縮退プレビュー | `noindex` |
| `/components` | 部品・IDS 逆引き（実字形＋文選フォント表示対応） | `index`（クエリ付きは `noindex`） |
| `/handwriting` | 手書き検索画面 | `index` |
| `/hentaigana` | 変体仮名検索画面 | `index` |
| `/codemap` | コードマップ・収録率可視化＆ブロック別文字ブラウザ（`?block=`） | `index`（クエリ付きは `noindex`） |
| `/internals` | 統計・スキーマ・読み取り専用 SQL / ブラウザ Relate Cypher 探索 | `noindex` |
| `/sitemap.xml` | 現在の公開版の文字・MJ/GJ 図形サイトマップ | — |

### 7.2 REST API 仕様（`/api/v1/*`）

公開 API は `/api/v1/*` のみを提供し、旧 `gjs` の `/api/*` 互換エイリアスは設けません（下表の `gjs` 列は機能移植元の対応参照用です）。すべての応答 JSON は共通メタデータ（`publication_key`, `license_layer`, および該当データが含まれる場合の `attribution` 配列）を付与し、任意の `version=<publication_key>` パラメータを受け付けます。

| `moji` `/api/v1/*` | 対応する `gjs` `/api/*` | 主なパラメータ・備考 |
| --- | --- | --- |
| `GET /api/v1/search` | `/api/lookup`, 自動判別検索 | `q`, `auto=1`（自動判別統一 JSON）, `charset`, `layer`, `version`, `limit`, `offset`（`auto` 省略時は単一識別子互換） |
| `GET /api/v1/characters/:id` | `/api/lookup/:query` | `layer`, `version`（属性・読み・意味・IDS/部品・順/逆縮退・異体字・混同字・繁簡・来歴） |
| `GET /api/v1/check` | 新規 | `text`（最大 200 トークン・IVS 対応）, `layer`, `version`（JIS X 0213 判定・縮退プレビュー） |
| `GET /api/v1/suggest` | 新規 | `q`, `limit`（1..20）, `version`（リアルタイム検索候補） |
| `GET /api/v1/search/reading` | `/api/search/reading` | `q`, `type`, `charset`, `limit`, `offset`（完全 > 前方 > 部分一致ランク・`total` 返却） |
| `GET /api/v1/search/meaning` | `/api/search/meaning` | `q`, `charset`, `limit`, `offset` |
| `GET /api/v1/search/stroke` | `/api/search/stroke` | `count` (1..64) または `min`・`max` レンジ, `charset`, `limit`, `offset` |
| `GET /api/v1/search/reading-stroke` | `/api/search/reading-stroke` | `reading`, `stroke`, `type`, `charset`, `limit`, `offset` |
| `GET /api/v1/search/dict` | `/api/search/dict` | `dict`, `ref`, `charset`, `limit`, `offset` |
| `GET /api/v1/search/code` | `/api/search/code` | `system`, `value`, `charset`, `limit`, `offset` |
| `GET /api/v1/search/ids` | `/api/search/ids` | `q`, `match` (`contains`/`exact`), `limit` |
| `GET /api/v1/radicals` | 新規 | `stroke` (1..17), `charset`（康熙 214 部首＋収録字数一覧） |
| `GET /api/v1/radicals/:number` | `/api/radical/:number` | `stroke`, `residual=1`, `charset`, `limit`, `offset` |
| `GET /api/v1/radicals/search` | `/api/radicals/search` | `q` |
| `GET /api/v1/components/search` | `/api/components/search` | `q`, `scheme` (`mjdc`/`cns`), `limit` |
| `GET /api/v1/components/:id/characters` | `/api/components/:cp/characters` | 漢字/`U+`/MJ 図形 ID の複数部品 AND 対応（実字形・Unicode 符号を解決返却） |
| `GET /api/v1/variants/:id` | `/api/variants/:query` | `version`（クラスタ・代表字・根拠） |
| `GET /api/v1/variants/:id/edges` | `/api/cluster-edges/:query` | `version`（ノード・辺・別字制約） |
| `GET /api/v1/graph/variants` | 新規 | `id`, `hops` (1..3), `layer`, `version`（異体字サブグラフ） |
| `GET /api/v1/graph/path` | 新規 | `from`, `to`, `hops` (1..4), `layer`, `version`（根拠付き最短経路・別字分離判定） |
| `GET /api/v1/shrinkmaps/:id` | 新規 | `layer`, `limit`（順引き・逆引き縮退マップ＋総件数） |
| `GET /api/v1/diff` | 新規 | `q`, `from`, `to`（2 公開版間の関係・クラスタ差分） |
| `GET /api/v1/ivd/collections` | `/api/ivd/collections` | — |
| `GET /api/v1/ivd/search` | `/api/ivd/search` | `q`（図形名・CID・符号列） |
| `GET /api/v1/hentaigana` | `/api/hentaigana` | `sound`, `source_kanji` |
| `GET /api/v1/hentaigana/:codepoint` | `/api/hentaigana/lookup/:cp` | — |
| `GET /api/v1/codemap/coverage` | `/api/codemap/*` | Unicode ブロック別収録集計 |
| `GET /api/v1/codemap/blocks/:id` | 新規 | `charset`, `limit`, `offset`（ブロック内文字一覧） |
| `GET /api/v1/stats` | `/api/stats` | `version` |
| `GET /api/v1/tables`, `GET /api/v1/query` | 同左 | 許可リスト制・読み取り専用・最大 1,000 行 |
| `GET /api/v1/font/subset` | `/api/font/subset` | `text`, `style=mincho\|gothic`（文選フォント、`X-Font-License: SIL-OFL-1.1` ヘッダ付与） |
| `GET /api/v1/versions` | 新規 | 公開版一覧と現在の `active` 版 |
| `GET /api/v1/claims/:id` | 新規 | 記載の原文・原本ハッシュ・位置・採否履歴 |

### 7.3 フォント描画・サブセット方針

- UI 表示および文字詳細・比較では **Bunsen Mincho / Gothic / Ext / PUP（SIL OFL 1.1）** を第一選択とする。
- 個別字形プレビューはビルド済み KAGE SVG または Pure Rust `moji-kage-engine` WASM を利用し、GPL-3.0 の `@kurgm/kage-engine` をサーバー側に抱え込まない。
- 動的サブセットが必要な場合は Rust WASM サブセッタ＋R2 キャッシュ（版付きキー、`bunsen-v0.9.0` → `bunsen-v0.7.0` 自動フォールバック）で WOFF2 を配信し、`X-Font-Id` / `X-Font-Version` / `X-Font-License: SIL-OFL-1.1` ヘッダを必ず返す。

### 7.4 MCP サーバー仕様（URL 分離）＆ WebMCP

`gjs` が提供していた 17 ツールをすべてカバーしたうえで、`moji` の台帳・縮退チェック・版間差分ツールを追加しています。

- **エンドポイント配置（確定）**: [`site/worker.mjs`](../site/worker.mjs) で用途別に URL を分離します。
  - **`/mcp/search`**: 漢字検索 MCP（Streamable HTTP、全 **21 ツール**）
  - **`/mcp/reviews`**: 既存の KAGE 共同検査 MCP（[`site/review-mcp.mjs`](../site/review-mcp.mjs)）
- **`gjs` 相当ツール（17）**: `lookup_kanji`, `search_kanji`（自動判別対応）, `get_variants`, `list_by_radical`（画数・残画対応）, `search_by_stroke`（単一・レンジ対応）, `search_reading_stroke`, `search_by_dict`, `search_by_code`, `search_by_ids`, `search_radical_name`, `get_cluster_edges`, `search_hentaigana`, `database_stats`, `query_database`, `lookup_ivs`, `search_ivs`, `list_ivd_collections`
- **`moji` 追加ツール（4）**:
  - `explain_variant_path`: 2 文字間の異体字経路と各辺の根拠・別字制約を説明
  - `get_claim_provenance`: 指定 `claim_id` の原資料・ハッシュ・位置・レビュー履歴を取得
  - `check_text`: 文字列一括チェック（最大 200 トークン・IVS 対応）と JIS X 0213 縮退プレビュー
  - `compare_publications`: 2 つの公開版間での関係・クラスタ差分を取得
- **WebMCP（[`site/public/search/webmcp.mjs`](../site/public/search/webmcp.mjs)）**: 公開検索ページ上で読み取り専用 **11 ツール**（`lookup_character`, `search_characters`（`mode=auto` 含む 9 モード）, `get_variant_graph`, `explain_variant_path`, `search_components`, `search_hentaigana`, `search_ivs`, `get_claim_provenance`, `get_database_stats`, `check_text`, `compare_publications`）およびフォーム宣言ツール 4 種を登録。

### 7.5 CLI 仕様（`moji-search`）

```text
moji-search build         --originals <dir> --out <register.sqlite> --version <key> [--layer base|all]
moji-search export-d1     <register.sqlite> --version <key> --out <seed.sql> [--layer base|mj-cc-by-sa|all]
moji-search export-relate <register.sqlite> --version <key> --out <graph.rl> [--slice full|variants|core] [--layer base|mj-cc-by-sa|all]
moji-search lookup        <db-or-rl> <query> [--version <key>] [--json]
moji-search search        <db-or-rl> <query> [--charset joyo,jinmei] [--limit 50]
moji-search variants      <db-or-rl> <char>
moji-search path          <graph.rl> <from> <to>
moji-search cypher        <graph.rl> "<READ-ONLY CYPHER>"
moji-search eval-diff     --baseline-db <gjs.db> --baseline-clusters <clusters.csv> --candidate <register.sqlite> --version <key>
```

---

## 8. データソースとライセンス分離仕様

- すべての取り込みは [`data/sources.json`](../data/sources.json) に SHA-256 を固定した一次資料のみを入力とし、`~/repo/gjs` の派生 DB や手動修正ファイルを実行入力にしない（回帰比較 `eval-diff` のみに使用）。
- **レイヤー分離モデル（確定）**: コード・設定・文書は **MIT または Apache-2.0**（[`LICENSE`](../LICENSE)）とし、データは **SA 非継承の基本レイヤー（`base`）** と **MJ 由来の CC BY-SA 2.1 JP レイヤー（`mj-cc-by-sa`）** を明確に分離して保持・配布します。

| レイヤー / 区分 | ライセンス | 主な対象 | 公開・配布上の扱い |
| --- | --- | --- | --- |
| コード・設定・文書 | MIT OR Apache-2.0 | `moji` リポジトリのコード・スキーマ・文書（Relate は Apache-2.0） | デュアルライセンスで自由利用可 |
| `base`（基本データ層、SA なし） | Unicode License V3 / CC0 1.0 / CC BY 4.0 / 各告示・OSS 条件 | Unicode / Unihan / IVD、常用・人名用漢字告示、Mozc、OpenCC、国文研異体字リスト、Bunsen フォント（CC0 1.0）、MJ 要素情報 `mjdc`（CC BY 4.0 ※XML 本体の条件は Phase 0 で再確認） | SA 条件を引き継がず単独で再配布・利用可能 |
| `mj-cc-by-sa`（MJ 派生層） | **CC BY-SA 2.1 JP** | MJ 文字情報一覧表（006.02）、MJ 変体仮名編（002.01）、MJ 縮退マップ（MJSU 1.2.0）、登記統一文字縮退マップ（TKSU） | 正本・CSV・Relate `.rl` 配布物で別レイヤーとして出力。公開サイト表示・API 応答では CC BY-SA 2.1 JP の帰属を明示し、利用者が `base` のみを選択可能にする |
| 手書き検索索引（別資産） | CC BY-SA 3.0 | KanjiVG r20260714（[手書き文字検索](handwriting.md)） | 手書き索引アセットに隔離し、本体検索データ層とは混在させない |
| 非公開・再配布不可 | 再配布不可（`permits_public_index = 0`） | 東文研、東大史料編纂所、ほふり、法務省戸籍統一文字情報 | 公開検索索引・配布 CSV・公開 Relate `.rl` から完全除外 |

- **帰属表示の伝播**: 画面フッター・API JSON の `attribution` 配列・HTTP ヘッダ・Relate の `SourceSnapshot` ノード・CSV 配布時の `NOTICE.md` / ライセンスファイルに同一の帰属情報を出力する。

---

## 9. 非機能要件・セキュリティ・運用

### 9.1 性能目標

| 経路 | 目標値 |
| --- | --- |
| Workers 検索 API（直接照会・読み検索） | P95 < 100 ms、Worker メモリ < 128 MiB |
| ブラウザ手書き検索 WASM（ロード後） | 中央値 < 5 ms、P95 < 20 ms |
| ローカル CLI Relate（2-hop 探索） | P95 < 10 ms（全量グラフロード後） |
| サイトマップ配信 | `Cache-Control: public, max-age=300`（Workers エッジキャッシュ） |

### 9.2 セキュリティ

- **CSP**: [`preview/src/lib.rs`](../preview/src/lib.rs) の厳格な CSP（`default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; ...; frame-ancestors 'none'`）を踏襲。
- **CORS / レート制限**: 公開読み取りは `*`、重いクエリ（`/api/v1/query`, 動的フォントサブセット, Cypher）は `ALLOWED_ORIGINS` 制限と IP 単位の Rate Limiting を適用。
- **読み取り専用クエリ防御**: SQL は単一 `SELECT`/`WITH`・公開許可テーブルのみ・最大 1,000 行・タイムアウト付き。Cypher は `CREATE`/`MERGE`/`DELETE`/`SET`/`REMOVE`/`DROP`/`CALL` 等の書き込み・管理句を拒否し、最大ホップ数・行数・タイムアウトを強制。
- **組織データ分離**: 公開検索索引・公開 Relate グラフには `is_public = 1` の識別子と `permits_public_index = 1` の資料のみを収録する。

### 9.3 公開切替・ロールバック・回帰検証

- 新規版の構築 → `eval-diff`（`gjs.db` / `dict20261129d/full` との意図しない差分チェック、別字の間接結合チェック）→ 索引テーブル投入 → 最後に `search_active_version` を単一トランザクション/バッチで切り替える。
- 問題発生時は `search_active_version` の更新のみで即座に旧版へロールバック可能とする（[版付き検索プレビュー](search-preview.md#現在の版を切り替える)）。

---

## 10. 段階的実装フェーズと設計方針

### 10.1 実装フェーズ

| フェーズ | 主な成果物 | 完了条件・状態 |
| --- | --- | --- |
| **Phase 0: 検証・準備** | Relate PoC ベンチマーク（§3.6）、未固定一次資料の `data/sources.json` 監査、`0007_search_index.sql` | **完了**（[Phase 0 レポート](kanji-search-phase0-poc.md)） |
| **Phase 1: コア検索 MVP** | `moji-search-core`、`moji-search-ingest`、D1 公開検索索引、Rust Worker `/api/v1/*` コア検索・`/search`・`/char/:id` | **完了**（単体・統合テスト・Clippy・WASM・スモーク検証済み） |
| **Phase 2: 部品・グラフ・Relate 統合** | `/components`（IDS / `mjdc`）、`export-relate`、`eval-diff`、`/mcp/search` と `/mcp/reviews` 分離、ブラウザ Web Worker WASM クライアント | **完了**（`relate-worker.test.mjs`・MCP・CLI 検証済み） |
| **Phase 3: 補助機能・切替完了** | `/handwriting`、`/hentaigana`、`/codemap`、`/internals`＋読み取り専用 SQL バリデータ、MCP 19 ツール、[`site/public/index.html`](../site/public/index.html)・[`site/worker.mjs`](../site/worker.mjs)・[`README.md`](../README.md) の `gjs-9w9.pages.dev` 参照撤去 | **完了・全量監査済み**（[全量ビルド・差分監査レポート](kanji-search-full-build-audit.md)） |
| **Phase 4: 検索体験・高度照会・運用強化（Waves 1–4）** | `/char/:id` 充実（IDS/部品逆引き・順/逆縮退・文選KAGE明朝/文選KAGEゴシック切替・KAGE Studio/Fit-Gap 導線）、`/check` 文字列一括チェック、`/radicals` 214 部首チャート、`/codemap?block=` ブロック探索、`/api/v1/suggest` サジェスト、`/api/v1/search?auto=1` 統一自動判別、`/api/v1/diff`、部首＋画数・画数レンジ・符号範囲検索、MCP 21 / WebMCP 11 ツール、Ingest 品質強化（`kJapanese`・複合頻度・Mozc 分離・混同字） | **完了**（PR #134〜#137） |

### 10.2 確定した設計方針と Phase 0 検証事項

#### 確定事項

| # | 論点 | 決定内容 |
| --- | --- | --- |
| 1 | `gjs` 旧 URL / `/api/*` 互換性 | **互換性は不要**。`moji` 独自の `/search`, `/char/:id`, `/api/v1/*` のみ提供する（旧 URL リダイレクトや旧 API エイリアスは設けない）。 |
| 2 | Relate の実行インフラ | 常駐コンテナは置かず、**ブラウザ Web Worker WASM または Cloudflare Workers WASM**（＋ローカル CLI / `.rl` 配布）で動作する範囲に限定する。 |
| 3 | MCP エンドポイント配置 | **URL 分離**を採用。漢字検索 MCP は **`/mcp/search`**、既存 KAGE 共同検査 MCP は **`/mcp/reviews`** とする。 |
| 4 | ライセンス構成 | コード・設定・文書は **MIT / Apache-2.0**、基本データ層（`base`）は SA 非継承とし、**CC BY-SA 2.1 JP は MJ 関連データ（`mj-cc-by-sa` レイヤー）のみに分離・限定**する（KanjiVG の CC BY-SA 3.0 は手書き索引に隔離）。 |

#### Phase 0 PoC で確定した技術結果（[詳細レポート](kanji-search-phase0-poc.md)）

- **Relate WASM のブラウザ Web Worker 動作**: 条件付き Go（Brotli 配信 4.18〜4.33 MiB、Slice B 投入 1.13 秒、P95 < 1.5 ms、JSON チェックポイント `.rl`＋OPFS キャッシュ前提）。
- **Relate WASM の Cloudflare Workers 動作**: No-Go（異体字全量 Slice B が WASM 線形メモリ単体で 151.94 MiB に達し 128 MiB 上限を超過）。オンライン API は D1（[`0007_search_index.sql`](../db/migrations/0007_search_index.sql)）に集約する。
- **ライセンス監査**: `mjdc.comp.xsd` に CC BY 4.0 明記を確認（XML 本体ヘッダーには記載なし）。一方 `cjkvi-ids` の `ids.txt` は CHISE 由来（他ファイルは GPLv2）のため、Phase 1 取り込み前に分離要否を確認する。
- **スキーマドラフト**: [`db/migrations/0007_search_index.sql`](../db/migrations/0007_search_index.sql) を作成し、`0001`〜`0007` の適用・FK・`license_layer` CHECK・カバリングインデックス実行計画を検証済み。
