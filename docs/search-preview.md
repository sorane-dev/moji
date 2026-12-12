# 版付き検索プレビュー

文字・Unicode 符号列・MJ/GJ 図形名をブラウザで検索します。読み取り専用の Rust Worker とローカル D1 を使います。対象は Unicode 18.0 の日本語新字体364件、公式一覧と暫定符号表の GJ 9,420件、MJ・IVS の代表例です。クラスタは Rust で生成し、原本の版・ハッシュと承認済みの判断を版に固定します。GJ は図形名から公式資料のページへたどれます。符号付き文字の見本は閲覧側のフォントで表示します。

既存のサイト Worker は `SEARCH` を設定した環境で、`/search`、`/api/v1/search`、`/char/` 配下を Service Binding 経由で Rust Worker に渡します。`/char/GJ000001` や `/char/U%2B36A2%20U%2BE0100` は字形・符号列の詳細 URL です。現在版の詳細には正規 URL を付け、検索結果・明示的に版を指定した詳細・比較画面・ローカルのページには `noindex` を返します。本番で検索を開く際は、公開用の D1 を用意して `SEARCH` を接続し、掲載対象の詳細 URL のサイトマップを追加します。 [Cloudflare の Service Bindings](https://developers.cloudflare.com/workers/runtime-apis/bindings/service-bindings/)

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

## 現在の版を切り替える

SQLite は `preview_register.py activate`、ローカル D1 は下の SQL で参照先を更新します。版を指定しない検索はその参照先を使います。`version=preview-before` のように版を指定すると、その版を直接検索できます。

```sh
python3 -B scripts/preview_register.py activate "$moji_preview/register.sqlite" preview-corrected
wrangler d1 execute DB --config preview/wrangler.jsonc --local --persist-to "$moji_preview/d1" \
  --command "UPDATE search_active_version SET publication_key = 'preview-corrected' WHERE slot = 1"
python3 -B scripts/check_search_preview.py "$moji_preview/register.sqlite"
```

二つの切替コマンドの `preview-corrected` を `preview-before` に変えると旧版に戻ります。確認スクリプトは文字、IVS、MJ/GJ 図形名、暫定符号の代表ケースで、SQLite と Worker 経由の D1 の結果を照合します。
