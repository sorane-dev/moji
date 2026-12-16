# moji

moji は、外字の受付、同定・作字、組織内での利用、標準化や共同整備への提案までをつなぐ、オープンな文字管理基盤です。`moji.sorane.dev` の刷新を通じて、公開の文字検索、組織向けの外字管理 SaaS、文選明朝・文選ゴシック、Rust 版 KAGE Engine を育てます。

最初の成果は、**利用者が文字の関係を一組提案し、レビューを経た判断を検索・異体字辞書・上流への提出案に反映できること**です。文字・IVS・MJ/GJ 文字図形名・読みから探し、字形と出典を一画面で確認できるようにします。将来は、組織・団体が専用のマイページで外字と対応表を管理し、業務システムへ持ち出せるようにします。

- [構想の全体像と到達点](docs/vision.md)
- [設計方針](docs/design.md)
- [原資料・編集判断・検索のデータ設計](docs/data-model.md)
- [データソースと原本からの再現](docs/sources.md)
- [版付き検索プレビューの起動と検証](docs/search-preview.md)
- [最初の成果と実装ロードマップ](docs/roadmap.md)
- [Rust 版 KAGE Engine と基準フォント適合ループ](docs/kage-engine.md)
- [手書き検索エンジンの使い方と評価](docs/handwriting.md)
- [Pure Rust KAGE AI エンジンと Web エディター](docs/kage-ai-editor.md)
- [文選 作字室の試作。手本16字から明朝・ゴシックの肉付けと余白を学ぶ](docs/type-lab.md)
- [作字実験室。KAGE に依存せず漢字・かな・崩し字を学ぶ](docs/ink-lab.md) · [国内外の先行研究と実験の根拠](docs/ink-lab-research.md)
  - [5ページで読む　同じ「永」に、違うはねを。KAGE への応用と課題](output/pdf/kage-proof.pdf) · [計測・試し刷りの記録](docs/ink-lab-frame.md)
  - [文選明朝の3ウェイト。実装と検査結果](https://github.com/sorane-dev/moji/blob/feat/mincho-static-weights/docs/static-weights.md) · [実際のTTFで「十・丁・永・鬱」を比べる](presets/ink-lab/frame/weights.png)
  - [一字の印字から直せるKAGE原稿を作る](docs/ink-lab-read.md) · [「恫」を分け直す](docs/ink-lab-read.md#一度で読めない字を分け直す) · [「訒」の点と部品の版](docs/ink-lab-read.md#部品の形と版を選ぶ) · [「搗」の鳥と島を見分ける](docs/ink-lab-read.md#確認する部品を先に示す) · [作字台を保存](https://raw.githubusercontent.com/sorane-dev/moji/feat/ink-lab/presets/ink-lab/read.html) · [Rustで「嵐」を読む](https://github.com/sorane-dev/moji/tree/feat/kage-proof/experiments/part-reader)
  - [一画の変更を12pxで選び直す　7字11案と48本のフォント](https://github.com/sorane-dev/moji/blob/feat/kage-proof/docs/trial-catalog.md) · [実寸と輪郭を比べる画面を保存](https://raw.githubusercontent.com/sorane-dev/moji/feat/ink-lab/presets/ink-lab/press.html)
  - [鱗をどこに置くか　「𧔫」を開けて「日」を残す](docs/ink-lab-serif.md) · [34字と手元の原稿を比べる](https://raw.githubusercontent.com/sorane-dev/moji/feat/ink-lab/presets/ink-lab/serif.html)
  - [白の通り道　警告が消えた71字を輪郭で測り直す](docs/ink-lab-white.md) · [「量」「輩」「圛」などを自分で測る](https://raw.githubusercontent.com/sorane-dev/moji/feat/ink-lab/presets/ink-lab/white.html)
  - [一画の校正　原稿と書体をどう直し分けるか](docs/ink-lab-frame.md) · [16字54案、囲み721か所を見比べる](https://raw.githubusercontent.com/sorane-dev/moji/feat/ink-lab/presets/ink-lab/workshop.html) · [「恫」の部品を直す](presets/ink-lab/parts/correction.png)
  - [外字の校正台　KAGE の定義と書体を分けて直す](docs/ink-lab-proof.md) · [115字520案を保存](presets/ink-lab/proofs.html) · [エンジンとStudioへの実装](https://github.com/sorane-dev/moji/blob/feat/kage-proof/docs/terminal-review.md)
  - [同じ KAGE 定義から鱗・払い・はねを描き分ける](docs/ink-lab-finish.md) · [「永」のはねの拡大](presets/ink-lab/finish-hook.png) · [筆端の試し刷りを保存](presets/ink-lab/finish.html) · [生成を含む Rust の差分](presets/ink-lab/kage-finish.zip)
  - [KAGE 校正室　原稿を直すか、描画で補うか](docs/ink-lab-kage.md) · [定義1行の拡大比較](presets/ink-lab/kage-review.png) · [3ウェイトの試し刷り](presets/ink-lab/kage.png) · [校正室を保存](presets/ink-lab/kage.html) · [Rust CLI の試作差分](presets/ink-lab/kage-build.zip)
  - [筆端の実験室　同じ骨格から鱗・払い・はねを描く](docs/ink-lab-nibs.md) · [「木・水・永・心」で明朝の仕上げを比べる](presets/ink-lab/nibs-craft.png) · [ゴシック](presets/ink-lab/nibs-craft-gothic.png) · [64字×4書体のOTF・SVG・編集記録](presets/ink-lab/nibs-craft.zip) · [筆端の比較](presets/ink-lab/nibs-edge.png) · [太さを学んだ段階](presets/ink-lab/nibs-pressure.png) · [試し刷り](presets/ink-lab/nibs.png) · [10,049字と自分の外字で試す](presets/ink-lab/nibs.html) · [「幅」のはねを調整](presets/ink-lab/nibs-adjust.png) · [KAGE を通さずに筆端を探す](presets/ink-lab/nibs-prints.png) · [「刊・払」のはねを描き分ける](presets/ink-lab/nibs-exchange.png) · [「洛」の右払いを活字と見比べる](presets/ink-lab/nibs-transfer.png) · [試し書きで補正した4字](presets/ink-lab/nibs-practice.png)
  - [同じ骨格から、自然な活字を描けるか。研究報告を1枚で読む](output/pdf/ink-lab-day-one.pdf) · [試し刷りから作字室を開く](presets/ink-lab/report.html)
  - [旧試作、原稿の復元前後、実物を並べた8字](presets/ink-lab/comparison.png) · [全633字を見比べる。方式を隠した読み比べもできる](presets/ink-lab/comparison.html)
  - 書体の設計　[「口」の直しや手本をほかの字に移す。創作字も読み込み、OTF を保存](presets/ink-lab/family.html) · [自分のフォントで試す](docs/ink-lab.md#手元のフォントや手描きの見本から書体を作る)
  - かなの画　[手本の「き」から「さ」を作り、画ごとの傾き・反り・太さ・配置を編集する](presets/ink-lab/ribbons.html) · [画面を見る](presets/ink-lab/ribbon-desk.png) · [試し方](docs/ink-lab.md#きからさの横画と折り返しを推定する)
  - かなの作字　[別形・白・筆端を設計して、縦組みと結合濁点に対応した OTF を作る](presets/ink-lab/syllables.html) · [操作画面](presets/ink-lab/syllables.png) · [試し刷りと補正](docs/ink-lab.md#細い線やすき間が消える字を探す) · [手書きの手本も使える](docs/ink-lab.md#かなの作字室を使う)
  - 漢字の作字　[偏と旁を組む。新しい組み合わせを編集し、明朝・ゴシックの OTF と SVG を保存](presets/ink-lab/compose.html)（HTML を保存して開く）
  - 画と余白　[どこをつなぐか、どの線を太らせるかを指定して曲線を解き直す](presets/ink-lab/intervals.html) · [手元のフォントの編集画面を作る](docs/ink-lab.md#画と余白を自分の書体で試す)
  - 太さの展開　[標準の字形から太さと隙間を調整し、可変フォントを保存](presets/ink-lab/weight.html) · [自分の字形と手描きの見本を使う](docs/ink-lab.md#持ち込みの字に太さを加える)
  - 漢字とかな　[試し刷り](presets/ink-lab/specimen.png) · [偏と冠を動かす](presets/ink-lab/motions.html) · [輪郭を直してフォントを作る](presets/ink-lab/forms.html) · [2,048字で欠けた線を探す](presets/ink-lab/recheck.html)
  - 崩し字　[古典籍7冊の書風を比べる](presets/ink-lab/books.html) · [変体仮名を選ぶ](presets/ink-lab/spelling.html) · [ことばを連ねる。自分の文を生成して縦組みフォントにする](presets/ink-lab/brush.html)（HTML を保存して開く）

Rust 版 KAGE Engine と手書き検索エンジンはローカルで試せます。 [moji の公開サイト](https://moji.sorane.dev/) · [フィットギャップ比較ビューア](https://moji.sorane.dev/fit-gap/) · [Web 版 KAGE エディター](https://moji.sorane.dev/kage-editor/) · [gjs の文字検索](https://gjs-9w9.pages.dev/) · [gjs の異体字辞書](https://gjs-9w9.pages.dev/datasets/variant-clusters/)

このリポジトリの独自コード・設定・文書は、[MIT](LICENSE-MIT) または [Apache-2.0](LICENSE-APACHE) を選んで利用できます。適用範囲は [LICENSE](LICENSE) に記載しています。原資料は出典ごとの利用条件に従い、KAGE 定義・フォント・データの配布時は成果物ごとの利用条件を表示します。

## 公開サイトのデプロイ

`main` の `site/` や KAGE エディター / Rust KAGE クレート・プリセットを変更すると、[GitHub Actions](.github/workflows/deploy-site.yml) が Leptos WASM 版 Web KAGE エディター（`site/public/kage-editor/`）のビルドと、`--ai-catalog crates/moji-kage-editor/public/gj-catalog.json` により全 2,709 字カタログから未登録・空の GJ を補完（`2,706` 字 AI補完 + 既存の有効公式 3 字を保持し `acgjm` 全 9,420 GJ 字種 `unmatched=0` を網羅）した IPAmj・acgjm フィットギャップ静的アーカイブ（`site/public/fit-gap/data/`、既定 `mincho-v5`・`gothic-v3`、キャッシュ活用）を行い、Cloudflare Worker `moji` を更新します。手動実行も `main` を指定します。GitHub の `production` 環境で `CLOUDFLARE_ACCOUNT_ID` を変数、`CLOUDFLARE_API_TOKEN` を Worker `moji` のデプロイ用シークレットとして設定します。カスタムドメインの関連付けは Cloudflare 側で管理します。

公開ページは `site/public/` に置き、IPAmj・acgjm 全件（公式 + AI補完 `2,706` 字）フィットギャップ監査ビューア（`/fit-gap/`、詳細画面から Web KAGE エディターへのワンクリック編集遷移対応）・Web KAGE エディター（`/kage-editor/`）・導出精度レポート（`/kage-editor/report.html`）が配信されます。ローカルでも `scripts/build_fit_gap_site.sh` で静的データを生成したうえで `moji-kage serve --static-dir site/public`、`moji-kage serve --audit-dir ... --editor-dist site/public/kage-editor`、または `npx wrangler dev --config site/wrangler.jsonc` で同じページと遷移を確認できます。`/_moji/health` で配信中のコミットを確認できます。

## 設計書の書式

設計書は soraneDocs で開ける Markdown にします。表には GFM のパイプ表、図には soraneDocs が描画できる `mermaid` ブロックを使えます。字形を特定するときは、表示用の文字に加えて、Unicode 符号列や MJ/GJ 文字図形名を明記します。より細かな字形指定や文字の組版記法が必要になったときは、現在の書き方、期待する表示と読み書き、最小の再現例を添えて soraneDocs に issue を起票します。 [soraneDocsのMarkdownリファレンス](https://github.com/sorane-dev/docs/blob/sorane/docs/markdown-reference-ja.md) · [soraneDocsのissue](https://github.com/sorane-dev/docs/issues)
