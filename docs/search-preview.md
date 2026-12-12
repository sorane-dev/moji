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

GitHub の `production` 環境に `CLOUDFLARE_SEARCH_API_TOKEN` があれば、デプロイワークフローが検索 Worker を先に更新します。このトークンには `moji-search` の Editor 権限を割り当てます。サイト Worker のデプロイには `CLOUDFLARE_API_TOKEN` を使います。検索用トークンの設定前は、検索コードを更新する際に公開対象のコミットから `cd preview` し、`wrangler deploy --config wrangler.production.jsonc --tag "$(git rev-parse HEAD)"` を実行してからサイトをデプロイします。 [Cloudflare Workers の権限](https://developers.cloudflare.com/workers/authorization/workers/)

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

新しい作業ディレクトリで `build` と `export` を実行し、上の手順で `127.0.0.1` に起動します。ここでは `approve` を省き、訂正前の版だけを用意します。編集プレビューはローカル用のビルドとサイト設定で有効になります。提案者と審査担当者はローカル検証用の主体として記録されます。

1. [壹の詳細](http://127.0.0.1:8874/char/U%2B58F9) で `壹 → 一` の旧注釈を見つけ、「この記載の訂正を提案」を開きます。
2. 根拠資料で常用漢字表の `page:13:壱` を選び、原表が `壱（壹）` と記載していることを理由に添えます。
3. 提案詳細で旧注釈の原文、根拠の箇所、採用した場合のクラスタを確認します。差し戻すと理由が表示され、修正版を提出できます。
4. 審査理由を入力して承認し、「新しい版として公開」を押します。公開版の差分には旧注釈の一件が表示されます。`壹 → 壱` の新旧字体、Unihan の `壹` と `一` の意味上の関係、旧版は引き続き参照できます。

提案に対象版を記録し、版が変わった場合は最新の版から再提案します。公開処理は、元の資料と他の判断を新しい版に引き継ぎ、クラスタを再計算してから、D1 のバッチで版の登録と切替を行います。 [D1 のバッチ処理](https://developers.cloudflare.com/d1/worker-api/d1-database/#batch)

## 現在の版を切り替える

SQLite は `preview_register.py activate`、ローカル D1 は下の SQL で参照先を更新します。版を指定しない検索はその参照先を使います。`version=preview-before` のように版を指定すると、その版を直接検索できます。

```sh
python3 -B scripts/preview_register.py activate "$moji_preview/register.sqlite" preview-corrected
wrangler d1 execute DB --config preview/wrangler.jsonc --local --persist-to "$moji_preview/d1" \
  --command "UPDATE search_active_version SET publication_key = 'preview-corrected' WHERE slot = 1"
python3 -B scripts/check_search_preview.py "$moji_preview/register.sqlite"
```

二つの切替コマンドの `preview-corrected` を `preview-before` に変えると旧版に戻ります。確認スクリプトは文字、IVS、MJ/GJ 図形名、暫定符号の代表ケースで、SQLite と Worker 経由の D1 の結果を照合します。
