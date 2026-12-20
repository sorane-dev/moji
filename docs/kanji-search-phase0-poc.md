# 漢字検索再構築 Phase 0 PoC・監査レポート

実施日: 2026-12-20
親仕様書: [漢字検索再構築仕様書](kanji-search-spec.md)

この文書は、[漢字検索再構築仕様書](kanji-search-spec.md) の Phase 0 として実施した以下 3 件の実測・検証・監査の結果を記録します。

1. **`@relate/relate-wasm@1.7.0` の PoC ベンチマーク**（ブラウザ相当 Node.js WASM ＋ Cloudflare Workers `workerd`）
2. **`data/sources.json` 全 24 件の一次資料・ライセンスレイヤー監査**（`mjdc`・`cjkvi-ids` 含む）
3. **`db/migrations/0007_search_index.sql` の作成と SQLite 検証**

---

## 1. 検証環境

- OS / CPU: macOS arm64
- Rust: `rustc 1.100.1` / `cargo 1.100.1`（`wasm32-unknown-unknown` 導入済み）
- Node.js / npm: `v26.15.0` / `11.21.3`
- Bun: `1.4.4`
- SQLite: `3.54.0`
- Wrangler: `4.136.2`（`workerd` 最大 `compatibility_date`: `2026-09-28`）
- 対象パッケージ: `@relate/relate-wasm@1.7.0`（`relatedb/relate`、Apache-2.0、npm `dist.unpackedSize`: 17,405,763 bytes）
- 入力データ基準: `/Users/masanork/repo/gjs/data/output/gjs.db`（326 MB SQLite、PoC 抽出のみに使用）

> [!NOTE]
> `relatedb/relate` は crates.io ではなく GitHub リポジトリ（`github.com/relatedb/relate`）と npm（`@relate/relate-wasm`）で配布されており、現在の `main` は `v1.7.1`（`rust-version = "1.99"`, `edition = "2021"`, `Apache-2.0`）、npm 最新リリースは `1.7.0` です。

---

## 2. `@relate/relate-wasm@1.7.0` API 調査結果

`relate.d.ts` および `README.md` から確認した主要 API と制約は以下の通りです。

| 機能 / API | 確認結果 | `moji` での含意 |
| --- | --- | --- |
| `init()` / `initSync({ module })` | 両方提供。`initSync` は `{ memory, ... }` を返す | Workers の `.wasm` 静的インポートと相性が良い |
| `new RelateDb(readOnly?, preview?, options?)` | インメモリ DB を生成。`options` で `maxTraversalDepth`, `expressionMemoryLimit`, `expressionMemoBudget`, `safeMode` 等を指定可能 | ブラウザ / Workers での防御上限を設定できる |
| `RelateDb.openBundle(bytes)` | `.rl` 単一ファイルのバイト列から **インメモリ読み取り専用** で直接開く（OPFS 不要） | **重要制約**: `wasm32` ビルドは **JSON / Markdown チェックポイントのみ対応** し、ネイティブ既定の **Parquet チェックポイントは非対応**（`relate clone --to-snapshot-format json` が必須） |
| `RelateDb.open("opfs://name")` / `cloneBundle` | Dedicated Web Worker 内で OPFS（`FileSystemSyncAccessHandle`）永続化 | ブラウザでのリピート訪問高速化に有効 |
| `begin()` / `commit()` / `rollback()` | 明示トランザクション API（Cypher `BEGIN` 句は構文エラー） | バッチ投入を高速化可能 |
| `execute(query, paramsJson, { readOnly: true })` | 読み取り専用モードをステートメント単位で強制可能 | `/internals` や MCP の防御に有用 |
| `setStatementTimeout(ms)` / `setCancelSignal(signal)` | タイムアウトおよび `SharedArrayBuffer` 経由のキャンセルを内蔵 | UI からの強制中断にそのまま使える |
| エラートラップ | Rust panic / スタック枯渇時は `WebAssembly.RuntimeError`。`isWasmTrap` (`trap.js`) で検知し Worker を破棄・再作成 | 専用 Web Worker 隔離が必須 |

### WASM バイナリサイズ

| 形式 | バイト数 | MiB | 備考 |
| --- | ---: | ---: | --- |
| 非圧縮 (`relate_bg.wasm`) | 17,328,168 | **16.53 MiB** | Workers 非圧縮上限 64 MiB の約 26% |
| `gzip -9` | 5,729,808 | **5.46 MiB** | 仕様 §3.6 の暫定基準 5 MB をわずかに超過 |
| `brotli q6` | 4,535,580 | **4.33 MiB** | Brotli 配信（Cloudflare 既定）なら 5 MiB 未満 |
| `brotli q9` | 4,383,108 | **4.18 MiB** | 同上 |

---

## 3. 実測ベンチマーク結果

`gjs.db` から抽出した 3 つの実データスライスを、プロセス分離環境（Node.js で `wasm.memory` と RSS を正確に分離計測）および Cloudflare Workers ローカル環境（`wrangler dev --local` / `workerd`）で計測しました。

### 3.1 テストスライス定義

| スライス | 内容 | JSON 非圧縮 | JSON `gzip-9` |
| --- | --- | ---: | ---: |
| **Slice A** (`core-joyo-jinmei`) | 常用＋人名用 2,942 字、読み 5,907、辺 `HAS_READING` 21,913・`VARIANT_OF` 428 | 1.38 MiB | **0.18 MiB** |
| **Slice B** (`variants-full`) | 全異体字クラスタ 45,985 字（端点の不足 170 字含む）、辺 `VARIANT_OF` 40,588 | 6.11 MiB | **0.78 MiB** |
| **Slice C** (`mj_elements-100k`) | `mj_elements` 先頭 100,000 辺（MJ ノード 7,421）※全量 138 万辺の約 7.2% | 3.52 MiB | **0.33 MiB** |

### 3.2 ブラウザ相当 WASM 計測（Node.js v26.15.0、スライス別プロセス分離）

| 計測項目 | Slice A (`core-joyo-jinmei`) | Slice B (`variants-full`) | Slice C (`mj_elements-100k`) |
| --- | ---: | ---: | ---: |
| WASM 初期化時間 | 28.8 ms | 28.2 ms | 29.3 ms |
| 初期 `wasm.memory` | 18.13 MiB | 18.13 MiB | 18.13 MiB |
| 投入時間（バッチ `UNWIND`） | **466 ms** | **1,133 ms** | **1,046 ms** |
| 投入後 `wasm.memory` | **53.25 MiB** (+35.06) | **151.94 MiB** (+133.75) | **103.81 MiB** (+85.62) |
| プロセス RSS（JS ヒープ込み） | 69.00 → 283.44 MiB | 69.33 → 382.15 MiB | 69.08 → 342.68 MiB |

#### クエリ遅延（各 50 回計測）

| スライス | クエリ | 返却行数 | P50 | P95 | Max |
| --- | --- | ---: | ---: | ---: | ---: |
| A | 読み `'ショウ'` + `charset_mask` フィルタ | 50 | 0.49 ms | **1.39 ms** | 2.24 ms |
| A | 1..3 hop 近傍（`4E9C`） | 1 | 0.03 ms | **0.04 ms** | 0.07 ms |
| B | `58F9` 根拠付き 1..2 hop | 30 | 0.30 ms | **0.34 ms** | 0.39 ms |
| B | 最大クラスタ（98 字）1..3 hop | 50 | 0.45 ms | **1.10 ms** | 1.51 ms |
| B | 最大クラスタ 1..4 hop 経路 | 1 | 0.20 ms | **0.23 ms** | 0.26 ms |
| C | `MJ006368`（親 3,866 件）要素逆引き LIMIT 50 | 50 | 0.14 ms | **0.38 ms** | 0.47 ms |

### 3.3 Cloudflare Workers (`workerd`) 計測

- `wrangler deploy --dry-run --outdir dist` の結果: **成功**
  - **Total Upload**: `16,966.65 KiB` (**16.57 MiB**) / gzip `5,623.08 KiB` (**5.49 MiB**)
  - `opfs.js` の静的スニペットインポートによるバンドルエラーは発生せず。
- `wrangler dev --local`（`compatibility_date: "2026-09-28"`）での実行結果:

| エンドポイント | HTTP | `initMs` | `loadMs` | `queryMs` | 備考 |
| --- | ---: | ---: | ---: | ---: | --- |
| `GET /health` | 200 | **3 ms** | — | — | `workerd` のモジュール事前コンパイルにより高速起動 |
| `POST /ingest?mode=A` | 200 | 3 ms | 528 ms | 14 ms | 10 行返却 |
| `POST /ingest?mode=B` | 200 | 3 ms | 915 ms | 37 ms | **注意**: ローカル `workerd` は本番の 128 MiB 上限強制終了を行わないため 200 を返したが、実メモリ（`wasm.memory` 単体 **151.94 MiB**）は本番上限を超過 |

> [!WARNING]
> **重要なメモリ制約**:
> - `Slice B`（異体字全量 45,985 字・40,588 辺）は **WASM 線形メモリ単体で 151.94 MiB** に達し、Cloudflare Workers 本番の isolate 上限（JS ヒープ＋WASM 合計 **128 MiB**）を超過します。
> - `Slice C`（`mj_elements` 10 万辺）で +85.62 MiB 消費したため、全量 138 万辺を単純展開すると **1 GiB 超** になります。

---

## 4. Go / No-Go 判定

| 実行先 | 判定 | 根拠・採用範囲 |
| --- | --- | --- |
| **ブラウザ Web Worker WASM** | **条件付き Go** | Brotli 圧縮で約 **4.18〜4.33 MiB**（gzip は 5.46 MiB で暫定基準 5 MB を微超過だが、Cloudflare の Brotli 配信前提なら許容範囲）。データ本体も Slice B で gzip **0.78 MiB**、ロード約 1.1 秒、クエリ P95 **< 1.5 ms**。**専用 Web Worker 隔離＋Brotli 配信＋JSON チェックポイント `.rl`（または分割 JSON）＋OPFS キャッシュ** の構成で採用。`mj_elements` 全量は搭載せず、異体字サブグラフ（Slice B）および常用/人名用コア（Slice A）に限定する。 |
| **Cloudflare Workers WASM** | **No-Go（本体検索）/ 限定可（小切片のみ）** | 異体字全量（Slice B）が `wasm.memory` だけで **151.94 MiB > 128 MiB** のため、本番 Workers でのオンライン Relate 実行は **見送り**。Slice A 規模（53.25 MiB）は理論上収まるが、JS ヒープ・リクエストごとの投入コスト（~500 ms）を考慮するとメリットがなく、**オンライン API（`/api/v1/*`）は D1 索引に集約** する方が高速・安全。 |
| **ローカル CLI / 配布用 `.rl`** | **Go** | `moji-search` CLI およびエージェント向け MCP での全量グラフ探索・来歴確認・配布資産に適合。ただしブラウザへ配布する `.rl` バンドルは **JSON チェックポイント形式** で出力すること。 |

---

## 5. `data/sources.json` 一次資料・ライセンスレイヤー監査

[`data/sources.json`](../data/sources.json) の全 24 エントリを、確定方針（コード: MIT/Apache-2.0、`base`: SA 非継承、`mj-cc-by-sa`: MJ 関連 CC BY-SA 2.1 JP のみ分離）に照らして分類しました。

### 5.1 登録済み 24 エントリの分類

| `license_layer` | エントリ ID | 版 | 条件・監査注記 |
| --- | --- | --- | --- |
| **`base`** (SA なし) | `unicode-ucd` | `18.0.0` | Unicode License V3 |
| **`base`** (SA なし) | `unicode-unihan` | `18.0.0` | Unicode License V3 |
| **`base`** (SA なし) | `unicode-ivd` | `2026-08-03` | Unicode License V3 |
| **`base`** (SA なし) | `unicode-license` | 2026 年表記 | Unicode License V3 本文 |
| **`base`** (SA なし) | `joyo` | 平成 22 年内閣告示第 2 号 | 内閣告示本文 |
| **`base`** (SA なし) | `jinmei` | 2026-06-26 施行版 | 法令本文 |
| **`base`** (SA なし) | `mozc-variants` | `6ae94251...` | BSD-3-Clause |
| **`base`** (SA なし) | `opencc-variants` | `6aa8c54e...` | Apache-2.0 |
| **`base`** (SA なし) | `nijl-variants` | `0fe0da90...` | MIT |
| **`base`** (SA なし) | `gj-notice` | 令和 8 年告示第 12 号 | 告示本文 |
| **`base`** (SA なし) | `gj-technical-report` | 2026-08-07 | 参照資料 |
| **`base`** (SA なし) | `gj-reference-font` | 2026-08-18 | SIL OFL 1.1 または独自条件 |
| **`base`** (SA なし) | `ipamj-reference-font` | `006.01` | IPA Font License v1.0（SA なし） |
| **`base`** (SA なし) | `noto-sans-cjk-jp` | `Sans2.004` | SIL OFL 1.1（参照評価用） |
| **`base`** (SA なし) | `mj-components` (`mjdc.zip`) | `005.01` (2017-02-08) | **確認結果**: 同梱 `mjdc.comp.xsd` に `CC BY 4.0` を明記（`dct:license` / `cc:license`）。`mjdc.comp.xml` 本体ヘッダーにはライセンス属性記載なし。モジラボ公開ページ上にも個別の SA 注記はなかったが、最終的な配布文書で「同梱 XSD 記載の CC BY 4.0」の根拠と出典を明記する。 |
| **`base`**（要個別確認） | `glyphwiki` | `2026-12-11` | ダンプ内 `LICENSE.txt` 準拠（日次 URL のため原本 SHA-256 固定必須） |
| **`mj-cc-by-sa`** | `mj-list` | `006.02` | **CC BY-SA 2.1 JP** |
| **`mj-cc-by-sa`** | `mj-hentaigana` | `002.01` | **CC BY-SA 2.1 JP** |
| **`mj-cc-by-sa`** | `mj-shrink` (`MJSU.1.2.0.json`) | `1.2.0` | **CC BY-SA 2.1 JP** |
| **`mj-cc-by-sa`** | `toki-shrink` (`TKSU0930.json`) | `2015-09-30` | **CC BY-SA 2.1 JP** |
| **`mj-cc-by-sa`**（列別分離） | `gj-repertoire` | `2026-03-24` | MJ 由来の記載に CC BY-SA 2.1 JP 注記あり。図形名・告示由来のみなら `base` 候補だが、安全側として MJ 由来列は `mj-cc-by-sa` に分離 |
| **別資産（要隔離）** | `cjkvi-ids` (`ids.txt`) | `86b4d161...` | **重要発見**: 上流 README で `ids.txt` は CHISE 由来で上流条件を継承、`ids-ext-cde.txt` 以外の他ファイルは **GPLv2** と明記。`base` レイヤーに無条件混入させず、CHISE のファイル単位ライセンス確認（または別配布層分離）を Phase 1 までに実施する。 |
| **手書き索引（別資産）** | `kanjivg` | `r20260714` | CC BY-SA 3.0（手書き検索索引 `.bin` に隔離） |
| **旧基準（比較用）** | `gjs-variant-full` | `dict20261129d/full` | CC BY-SA 2.1 JP 等。`moji` 側で再生成完了後に廃止（`eval-diff` 比較専用） |

### 5.2 Phase 1〜3 で追加登録すべき未固定一次資料

| 資料 | 対象機能 | 想定レイヤー / 注意 |
| --- | --- | --- |
| Unicode UTS #39 `confusables.txt` | 混同字検索 | `base`（Unicode License V3） |
| CNS 11643（部品・筆順・出典） | 部品分解・筆順 | `base`（政府オープンデータ条件の版固定確認） |
| ICU `gb18030-2022.ucm` | GB18030 符号対応 | `base`（Unicode License V3 / ICU 条件） |
| 韓国大法院 人名用漢字 | 韓国人名用漢字コード | `base`（原典確認） |
| `scriptin/kanji-frequency`（または Wikipedia/青空文庫集計） | 読み検索の頻度スコア | 要ライセンス確認 |
| JIS X 0213 / 2004 例示字形変更 | コードマップ・JIS 水準 | 原規格参照と Unihan `kJIS0213` の切り分け |

---

## 6. `db/migrations/0007_search_index.sql` 検証結果

[`db/migrations/0007_search_index.sql`](../db/migrations/0007_search_index.sql) を新規作成し、`0001`〜`0007` を空の SQLite DB（`PRAGMA foreign_keys = ON`）に順次適用して検証しました。

- **テーブル数**: 21 テーブル（すべて `STRICT`、すべて `publication_key` を先頭キーに保持、FTS5 仮想テーブル不使用）
- **ライセンス分離**: 混在可能なテーブルには `license_layer CHECK (license_layer IN ('base', 'mj-cc-by-sa'))` を付与し、`search_publication_attributions` テーブルで API 応答用の帰属表示を引ける設計
- **整合性チェック**:
  - `PRAGMA integrity_check` → `ok`
  - `PRAGMA foreign_key_check` → `[]`（合成 `base` / `mj-cc-by-sa` データ投入後も空）
  - 不正な `license_layer` 値の挿入 → `CHECK constraint failed` で拒否確認
- **実行計画確認（`EXPLAIN QUERY PLAN`）**:
  - 読み検索＋`charset_mask` フィルタ: `SEARCH r USING COVERING INDEX search_readings_lookup` → `SEARCH c USING INDEX sqlite_autoindex_search_characters_1`
  - 部品逆引き（`mjdc`）: `SEARCH search_components USING COVERING INDEX search_components_reverse`
- **既存テスト回帰確認**: `cargo test --locked -p moji-clusters` → 通過（1 passed, 0 failed）

---

## 7. Phase 1 への引き継ぎ事項

1. **オンライン検索（`/api/v1/*`）**: D1（`0007_search_index.sql`）＋ Rust Worker に集約し、Relate は Workers 本番へ搭載しない。
2. **ブラウザグラフ探索（Phase 2）**: `@relate/relate-wasm@1.7.0` を専用 Web Worker に載せ、Brotli 配信＋JSON チェックポイント `.rl`（Slice B 異体字グラフ / Slice A コア）＋ OPFS キャッシュで利用する。
3. **`cjkvi-ids` のライセンス確認**: `ids.txt` を `base` に含めるか別層にするかを Phase 1 取り込み実装前に最終確認する。
4. **`mj_elements` 逆引き**: 全量 138 万辺は Relate WASM メモリ上限に収まらないため、D1 の `search_components`（カバリングインデックス `search_components_reverse`）を主経路とする。
