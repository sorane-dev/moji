# moji

moji は、外字の受付、同定・作字、組織内での利用、標準化や共同整備への提案までをつなぐ、オープンな文字管理基盤です。`moji.sorane.dev` の刷新を通じて、公開の文字検索、組織向けの外字管理 SaaS、文選明朝・文選ゴシック、Rust 版 KAGE Engine を育てます。

最初の成果は、**利用者が文字の関係を一組提案し、レビューを経た判断を検索・異体字辞書・上流への提出案に反映できること**です。文字・IVS・MJ/GJ 文字図形名・読みから探し、字形と出典を一画面で確認できるようにします。将来は、組織・団体が専用のマイページで外字と対応表を管理し、業務システムへ持ち出せるようにします。

- [文選明朝・文選ゴシック 広域軽量版 v0.12.0 のダウンロード・品質検査・編集方法](scripts/glyph_lab/PAN_COMPACT.md)
- [文選明朝 二面版 v0.11.0 のダウンロード・導入方法・原版との比較](scripts/glyph_lab/COMPACT.md)
- [構想の全体像と到達点](docs/vision.md)
- [設計方針](docs/design.md)
- [原資料・編集判断・検索のデータ設計](docs/data-model.md)
- [データソースと原本からの再現](docs/sources.md)
- [版付き検索プレビューの起動と検証](docs/search-preview.md)
- [最初の成果と実装ロードマップ](docs/roadmap.md)
- [Rust 版 KAGE Engine と基準フォント適合ループ](docs/kage-engine.md)
- [手書き検索エンジンの使い方と評価](docs/handwriting.md)
- [Pure Rust KAGE AI エンジンと Web エディター](docs/kage-ai-editor.md)

Rust 版 KAGE Engine と手書き検索エンジンはローカルで試せます。 [moji の公開サイト](https://moji.sorane.dev/) · [moji の文字検索](https://moji.sorane.dev/search) · [康熙 214 部首一覧](https://moji.sorane.dev/radicals) · [文字列チェック・縮退プレビュー](https://moji.sorane.dev/check) · [フィットギャップ比較ビューア](https://moji.sorane.dev/fit-gap/) · [文選箱（Web 版 KAGE エディター）](https://moji.sorane.dev/kage-editor/)

このリポジトリの独自コード・設定・パッチ・AI カタログ・文書は、[MIT](LICENSE-MIT) または [Apache-2.0](LICENSE-APACHE) を選んで利用できます（適用範囲は [LICENSE](LICENSE) を参照）。文選明朝・文選ゴシックのPan-CJK版と二面版のGJは [SIL Open Font License 1.1](OFL.txt) です。文選明朝二面版のMJには [IPAフォントライセンスv1.0](https://moji.or.jp/mojikiban/font/) が適用されます。上流の予約名と著作権表示は各ZIP内の通知を参照してください。原資料は出典ごとの利用条件に従い、KAGE 定義・フォント・データの配布時は成果物ごとの利用条件を表示します。

## 公開サイトのデプロイ

`main` の `site/` や KAGE エディター / Rust KAGE クレート・プリセットを変更すると、[GitHub Actions](.github/workflows/deploy-site.yml) が Leptos WASM 版 文選箱（Web 版 KAGE エディター、`site/public/kage-editor/`）のビルドと、`--ai-catalog crates/moji-kage-editor/public/gj-catalog.json` により全 2,709 字カタログから未登録・空の GJ を補完（`2,706` 字 AI補完 + 既存の有効公式 3 字を保持し `acgjm` 全 9,420 GJ 字種 `unmatched=0` を網羅）した IPAmj・acgjm フィットギャップ静的アーカイブ（`site/public/fit-gap/data/`、既定 `mincho-v10-bunsen`・`gothic-v7-bunsen`、キャッシュ活用）を行い、Cloudflare Worker `moji` を更新します。手動実行も `main` を指定します。GitHub の `production` 環境で `CLOUDFLARE_ACCOUNT_ID` を変数、`CLOUDFLARE_API_TOKEN` を Worker `moji` のデプロイ用シークレットとして設定します。カスタムドメインの関連付けは Cloudflare 側で管理します。

公開ページは `site/public/` に置き、IPAmj・acgjm 全件（公式 + AI補完 `2,706` 字）フィットギャップ監査ビューア（`/fit-gap/`、詳細画面から文選箱へのワンクリック編集遷移対応）・文選箱（Web 版 KAGE エディター、`/kage-editor/`・`/bunsenbako` 転送）・導出精度レポート（`/kage-editor/report.html`）が配信されます。ローカルでも `scripts/build_fit_gap_site.sh` で静的データを生成したうえで `moji-kage serve --static-dir site/public`、`moji-kage serve --audit-dir ... --editor-dist site/public/kage-editor`、または `npx wrangler dev --config site/wrangler.jsonc` で同じページと遷移を確認できます。`/_moji/health` で配信中のコミットを確認できます。

## フォント配布（文選明朝・文選ゴシック）

[広域軽量版 v0.12.0](https://github.com/sorane-dev/moji/releases/tag/bunsen-v0.12.0) は書体ごとに1本の可変OTCです。太さを300〜700で調整できます。試すにはZIPを展開し、同梱の `specimen.html` を開いてOTCを選択します。インストールは不要です。小さい文字で線の濃さや異体字の違いを確かめるには、[ヒントと実寸の比較](scripts/glyph_lab/HINTING.md)もご覧ください。

| 用途 | パッケージ | 内容 |
| --- | --- | --- |
| 拡張漢字まで1本の可変フォントで使いたい | [文選明朝 123.67 MB](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.12.0/BunsenMincho-PanCJK-Compact-v0.12.0.zip)・[文選ゴシック 118.04 MB](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.12.0/BunsenGothic-PanCJK-Compact-v0.12.0.zip) | 広域軽量版 v0.12.0。各OTCにMJ・GJ・EXの3面、計125,895グリフを収録。SIL OFL 1.1。[見本・測定値](scripts/glyph_lab/PAN_COMPACT.md) |
| IPAmj明朝の標準字形に可変ウェイトを加えたい | [文選明朝 二面版 v0.11.0](https://github.com/sorane-dev/moji/releases/tag/bunsen-v0.11.0) | 2面の可変OTC。軽量版72.31 MBと原版の命令を残した画面版93.21 MB。MJはIPAフォントライセンスv1.0、GJはSIL OFL 1.1。[違いと導入方法](scripts/glyph_lab/COMPACT.md) |
| 手持ちのDuoで表示方法を比較したい | [見本だけのZIP](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.12.0/Bunsen-Specimen-v0.12.0.zip) | フォントを含みません。Duo v0.11.0の軽量版と画面版を選択すると、実寸でのヒントの効果や異体字の差を確認できます。 |
| 旧版のDuoのOTC・OTFを使いたい | 文選明朝 二面版 v0.10.0 [一括OTC](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.10.0/BunsenMincho-Duo-OTC-v0.10.0.zip)・[個別OTF](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.10.0/BunsenMincho-Duo-v0.10.0.zip) | MJとGJの2面のみです。OTCは1ファイルで2書体を登録できます。MJはIPAフォントライセンスv1.0、GJはSIL OFL 1.1です。[5ウェイトの見本](scripts/glyph_lab/samples/bunsen-mincho-duo-otc.png) |
| 固定ウェイトやWeb用を使いたい | [v0.10.0 Pan-CJK版の明朝・ゴシック](https://github.com/sorane-dev/moji/releases/tag/bunsen-v0.10.0) | 各書体ともMJ・GJ・EXの3面。デスクトップ用OTCとWeb用WOFF2をSIL OFL 1.1で提供します。 |

Pan-CJK版はUnicode 18.0.0の漢字102,999字、補助ブロック787字、SVS 1,002件、IVDの全6コレクション29,642件に対応します。GJ面の私用符号は利用先と対応表を合わせてください。二面版はIPAmj明朝006.01の収録範囲を基にし、Moji_JohoのIVSを8件補いました。

[v0.10.0の導入手順・評価結果・再ビルド方法](scripts/glyph_lab/RELEASE.md) に、編集用データと学習済みモデルの入手先をまとめました。ソースZIPからのフォント再生成にはGPUは不要です。

### 旧版 v0.9.0 をKAGEからビルドする場合

次のコマンドは旧版の手順です。v0.10.0の再生成にはリリースの `Sources` を使います。

```sh
scripts/build_bunsen_fonts.sh --style mincho --set pancjk --format otf --pack-otc --woff2 --finish book --finish-feet --finish-crossbar --version-str "Version 0.9.0" --out /tmp/stage24
scripts/build_bunsen_fonts.sh --style gothic --set pancjk --format otf --pack-otc --woff2 --version-str "Version 0.9.0" --out /tmp/stage24
python3 scripts/package_bunsen_release.py --version bunsen-v0.9.0 --stage-dir /tmp/stage24 --out /tmp/release
```

## 設計書の書式

設計書は soraneDocs で開ける Markdown にします。表には GFM のパイプ表、図には soraneDocs が描画できる `mermaid` ブロックを使えます。字形を特定するときは、表示用の文字に加えて、Unicode 符号列や MJ/GJ 文字図形名を明記します。より細かな字形指定や文字の組版記法が必要になったときは、現在の書き方、期待する表示と読み書き、最小の再現例を添えて soraneDocs に issue を起票します。 [soraneDocsのMarkdownリファレンス](https://github.com/sorane-dev/docs/blob/sorane/docs/markdown-reference-ja.md) · [soraneDocsのissue](https://github.com/sorane-dev/docs/issues)
