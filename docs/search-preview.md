# 版付き検索プレビュー

文字・Unicode 符号列・MJ/GJ 図形名をブラウザで検索します。Rust Worker と D1 を使います。対象は Unicode 18.0 の日本語新字体364件、公式一覧と暫定符号表の GJ 9,420件、MJ・IVS の代表例です。クラスタは Rust で生成し、原本の版・ハッシュと承認済みの判断を版に固定します。GJ は図形名から公式資料のページへたどれます。符号付き文字の見本は閲覧側のフォントで表示します。

既存のサイト Worker は `SEARCH` を設定した環境で、`/search`、`/api/v1/search`、`/char/` 配下と `/sitemap.xml` を Service Binding 経由で Rust Worker に渡します。`/char/GJ000001` や `/char/U%2B36A2%20U%2BE0100` は字形・符号列の詳細 URL です。現在版の詳細には正規 URL を付け、検索結果・明示的に版を指定した詳細・比較画面・ローカルのページには `noindex` を返します。サイトマップには現在の公開版の文字と MJ・GJ 図形を掲載します。 [Cloudflare の Service Bindings](https://developers.cloudflare.com/workers/runtime-apis/bindings/service-bindings/)

## 初回の公開版を用意する

`build-public` は出典台帳に SHA-256 を固定した公開原本だけを読み込みます。2026-12-12 版は Unihan・IVD・常用漢字表・MJ 縮退マップ・GJ 図形一覧・GJ 暫定符号表から19,215件の関係を収録します。旧 v2n の行と検証用の承認はローカルプレビューで使います。以下は初回の空の公開用 D1 に対応する手順です。

```sh
moji_release=$(mktemp -d)
cargo build --locked -p moji-clusters --features sqlite --bin cluster-preview
python3 -B scripts/preview_register.py build-public "$moji_release/register.sqlite" \
  --originals "$originals" --version 2026-12-12
python3 -B scripts/preview_register.py export "$moji_release/register.sqlite" "$moji_release/seed.sql"
(
  cd preview
  wrangler d1 migrations apply DB --remote -c wrangler.production.jsonc
  wrangler d1 execute DB --remote -c wrangler.production.jsonc --file "$moji_release/seed.sql"
)
```

GitHub の `production` 環境にある `CLOUDFLARE_API_TOKEN` に、`moji-search` と `moji` の両方の Editor 権限を割り当てます。デプロイワークフローは同じトークンで検索 Worker、サイト Worker の順に更新し、検索画面と手書き入力欄の公開を確認します。 [Cloudflare Workers の権限](https://developers.cloudflare.com/workers/authorization/workers/)

公開データの取込と版の切替は Worker コードのデプロイと別に実施します。検索 API とサイトマップの照合には、`python3 -B scripts/check_search_preview.py "$moji_release/register.sqlite" --url https://moji.sorane.dev --sitemap` を使います。 [D1 の SQL インポート](https://developers.cloudflare.com/d1/best-practices/import-export-data/)

## 原本から二つの版を作る

`originals` は [原本取得の手順](sources.md) で用意したディレクトリです。旧注釈の一行は `~/repo/gjs` の固定コミットから取得します。訂正前の版は旧注釈由来の表示を検証用に再現し、訂正後の版では該当する出典づけを除外します。書き出す検証 DB と SQL はローカルで使います。

```sh
cargo build --locked -p moji-clusters --features sqlite --bin cluster-preview
moji_preview=$(mktemp -d)
python3 -B scripts/preview_register.py build "$moji_preview/register.sqlite" --originals "$originals"
python3 -B scripts/preview_register.py approve "$moji_preview/register.sqlite"
python3 -B scripts/preview_register.py audit "$moji_preview/register.sqlite"
python3 -B scripts/preview_register.py export "$moji_preview/register.sqlite" "$moji_preview/seed.sql"
```

## ブラウザで確認する

Wrangler、`worker-build` と Rust の `wasm32-unknown-unknown` ターゲットを使います。次のサブシェルは `preview/` に移ってから Worker をビルドし、同じローカル D1 を使って起動します。 [Cloudflare Workers の Rust サポート](https://developers.cloudflare.com/workers/languages/rust/) · [D1 のローカル開発](https://developers.cloudflare.com/d1/best-practices/local-development/)

```sh
(
  cd preview
  wrangler d1 migrations apply DB --local --persist-to "$moji_preview/d1"
  wrangler d1 execute DB --local --persist-to "$moji_preview/d1" --file "$moji_preview/seed.sql"
  wrangler dev -c site-local.wrangler.jsonc -c wrangler.jsonc \
    --local --ip 127.0.0.1 --port 8874 --persist-to "$moji_preview/d1"
)
```

[ローカルの検索画面](http://127.0.0.1:8874/search) で `壹` を検索し、検索版を「訂正後」に切り替えて「訂正前（検証用）と比較」を開きます。新旧字体の `壹 → 壱` と Unihan の `壹 → 一` の意味上の関係は残り、旧注釈の出典づけだけが差分に出ます。`㚢` と IVS、GJ の図形名と暫定符号も検索できます。手書き検索の候補からは、例えば `/char/GJ000001` で同じ詳細に移動できます。

## ブラウザで訂正し、新しい版を作る

編集用 Worker では Cloudflare Access でログインした利用者が原資料の記載に対して訂正を提案できます。提案は本人が確認・再提出し、審査担当者は他の利用者の提案を審査できます。公開担当者は承認済みの判断を版に反映できます。操作の履歴には Access の利用者 ID を記録します。 [Workers の Access 認証](https://developers.cloudflare.com/workers/configuration/cloudflare-access/#read-authenticated-user-identity-with-ctxaccess)

1. 編集環境の `/char/U%2B58F9` で `壹 → 一` の旧注釈を見つけ、「この記載の訂正を提案」を開きます。
2. 根拠資料で常用漢字表の `page:13:壱` を選び、原表が `壱（壹）` と記載していることを理由に添えます。
3. 審査担当者が提案詳細で原文、根拠、クラスタの差分を確認します。差し戻しを受けた提案者は理由を読み、修正版を提出できます。
4. 審査担当者が承認し、公開担当者が「新しい版として公開」を押します。公開版の差分に旧注釈の一件が表示され、`壹 → 壱` の新旧字体、Unihan の `壹` と `一` の意味上の関係、旧版も参照できます。

提案の対象版が更新された場合は最新の版から再提案します。公開時は対象版と公開権限を確認し、入力・判断・索引・公開者・現在版を D1 の一つのバッチで記録します。 [D1 のバッチ処理](https://developers.cloudflare.com/d1/worker-api/d1-database/#batch)

### ローカルで権限を検証する

新しい作業ディレクトリで `build` と `export` を実行します。`approve` を省き、訂正前の版だけを用意します。以下のコマンドは別のローカル D1 を作り、Wrangler の模擬認証で提案者・審査担当者・公開担当者を切り替えて検証します。 [Access のローカル開発](https://developers.cloudflare.com/workers/configuration/cloudflare-access/#test-ctxaccess-locally)

```sh
python3 -B scripts/check_editorial_access.py "$moji_preview/seed.sql"
```

### 編集の試行環境を構成する

`preview/wrangler.editorial.jsonc` を基に、試行用の D1 と専用のホストで Worker を動かします。対象ホストを保護する Access アプリを設定し、そのアプリの Audience (AUD) タグを `EDITORIAL_ACCESS_AUDIENCE` に渡します。ホストは編集 Worker に直接接続します。 [Access アプリの設定と制約](https://developers.cloudflare.com/workers/configuration/cloudflare-access/#ctxaccess-limitations)

試行ホストは `moji-editorial.sorane.dev`、試行用 D1 は `moji-editorial-pilot` です。初回は先にホスト全体に Access を設定し、招待者のメールアドレスを個別に許可します。`build-public` で固定した公開原本から初期版を作り、試行用の D1 にマイグレーションを適用してから取り込みます。Worker の設定に試行用 D1 と専用ホストを登録し、`workers.dev` とプレビュー URL は無効にします。 [Workers のカスタムドメイン](https://developers.cloudflare.com/workers/configuration/routing/custom-domains/)

招待された利用者には初回ログインで moji の利用者 ID が発行され、提案できるようになります。審査・公開を担当する場合は、運用担当者が `/editorial/account` に表示される利用者 ID を確認し、試行用 D1 の `editorial_roles (user_id, role)` に `reviewer` または `publisher` を登録します。提案者本人は同じ提案を審査できません。試行環境での公開は、試行環境の検索版に反映されます。

単独運用の試行環境では `EDITORIAL_SOLO_PUBLICATION=1` を明示したときに限り、公開権限を持つ提案者が「単独確認で公開」を使えます。現在の版を対象とした審査前の提案に限って、確認理由、確認者、日時、根拠資料を記録し、検索版と提案詳細に「第三者未審査」を表示します。

移行済みの履歴・権限を使うアカウントは、初回ログイン前に運用担当者が旧主体キーの所有と Access 組織を確認し、`editorial_identities` に `urn:cloudflare:access:<account_id>` と `user_uuid` の組を同じ利用者 ID へ登録します。発行元と主体に含まれる Access の ID は小文字にそろえます。

## 現在の版を切り替える

SQLite は `preview_register.py activate`、ローカル D1 は下の SQL で参照先を更新します。版を指定しない検索はその参照先を使います。`version=preview-before` のように版を指定すると、その版を直接検索できます。

```sh
python3 -B scripts/preview_register.py activate "$moji_preview/register.sqlite" preview-corrected
wrangler d1 execute DB --config preview/wrangler.jsonc --local --persist-to "$moji_preview/d1" \
  --command "UPDATE search_active_version SET publication_key = 'preview-corrected' WHERE slot = 1"
python3 -B scripts/check_search_preview.py "$moji_preview/register.sqlite"
```

二つの切替コマンドの `preview-corrected` を `preview-before` に変えると旧版に戻ります。確認スクリプトは文字、IVS、MJ/GJ 図形名、暫定符号の代表ケースで、SQLite と Worker 経由の D1 の結果を照合します。

## 全量検索索引（`moji-search-ingest`）の再ビルドと D1 反映

Unihan `kJapanese`（現代日本語かな読み）・複合頻度スコア・Mozc 誤結合分離（`戝`/`財`, `劵`/`倦`, `偖`/`扠`）・UTS #39 混同字を含む全量検索索引を再生成して公開 D1 へ反映する手順です。`$originals` には `scripts/fetch_sources.py` で取得・検証した固定原本（`unicode-security/confusables.txt` を含む）と、手動配置の `gj-substitute-map` 2 ファイルを用意します。

全量ダンプは単一 SQL ファイルでは D1 のインポート上限を超えるため、`export-d1 --chunk-dir` で逆 FK 順の `000_wipe.sql`、複数行 `INSERT OR REPLACE` に分割した `chunk_*.sql`（`U+0000` は `char(0)` 出力）、および `999_analyze.sql`（`ANALYZE;`）を生成します。

```sh
moji_full=$(mktemp -d)
cargo run --release -p moji-search-ingest -- build \
  --originals "$originals" \
  --out "$moji_full/register.sqlite" \
  --version 2026-12-22 \
  --label "2026-12-22 版" \
  --layer all \
  --include-ids \
  --activate
cargo run --release -p moji-search-ingest -- export-d1 \
  "$moji_full/register.sqlite" \
  --chunk-dir "$moji_full/chunks"
(
  set -euo pipefail
  cd preview
  wrangler d1 time-travel info DB -c wrangler.production.jsonc
  wrangler d1 migrations apply DB --remote -c wrangler.production.jsonc
  wrangler d1 execute DB --remote -c wrangler.production.jsonc --yes --file "$moji_full/chunks/000_wipe.sql"
  for f in "$moji_full/chunks"/chunk_*.sql; do
    wrangler d1 execute DB --remote -c wrangler.production.jsonc --yes --file "$f"
  done
  wrangler d1 execute DB --remote -c wrangler.production.jsonc --yes --file "$moji_full/chunks/999_analyze.sql"
)
python3 -B scripts/check_search_preview.py "$moji_full/register.sqlite" --url https://moji.sorane.dev
```

小規模 DB やローカル検証用に単一ファイルが欲しい場合は `--out "$moji_full/seed.sql"` を使えます（`--out` と `--chunk-dir` は排他指定）。

### 公開検索ルート一覧

- `/search`（自動判別検索・複数字比較・リアルタイムサジェスト・規格フィルタ・ページング）
- `/char/:id`（属性・読み/意味・行政コード・辞典索引・IDS/構成部品・順引き/逆引き縮退・異体字グラフ・出典）
- `/radicals`（康熙 214 部首チャート・画数別ジャンプ・規格絞り込み）
- `/check`（文字列一括チェック・JIS X 0213 縮退シミュレーション）
- `/components`（IDS 検索・MJ/CNS 複数部品 AND 逆引き・実字形表示）
- `/handwriting`（Pure Rust WASM 手書き文字検索）
- `/hentaigana`（変体仮名検索）
- `/codemap`（Unicode ブロック収録率バー＆ `?block=` 文字一覧ドリルダウン）
- `/internals`（公開テーブル統計・読み取り専用 SQL・ブラウザ Relate Cypher 探索）
- `/api/v1/*`（`/api/v1/search?auto=1`, `/api/v1/check`, `/api/v1/suggest`, `/api/v1/diff`, `/api/v1/shrinkmaps/:id`, `/api/v1/radicals`, `/api/v1/codemap/blocks/:id` 等）および `/mcp/search`（MCP 21 ツール）

