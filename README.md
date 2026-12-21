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

Rust 版 KAGE Engine と手書き検索エンジンはローカルで試せます。 [moji の公開サイト](https://moji.sorane.dev/) · [moji の文字検索](https://moji.sorane.dev/search) · [フィットギャップ比較ビューア](https://moji.sorane.dev/fit-gap/) · [文選箱（Web 版 KAGE エディター）](https://moji.sorane.dev/kage-editor/)

このリポジトリの独自コード・設定・パッチ・AI カタログ・文書は、[MIT](LICENSE-MIT) または [Apache-2.0](LICENSE-APACHE) を選んで利用できます（適用範囲は [LICENSE](LICENSE) を参照）。配布する文選明朝・文選ゴシックのフォントバイナリ（`.otc` / `.otf` / `.ttf` / `.woff2`）は **SIL Open Font License 1.1（Reserved Font Name なし）** で提供します（[OFL.txt](OFL.txt)）。原資料は出典ごとの利用条件に従い、KAGE 定義・フォント・データの配布時は成果物ごとの利用条件を表示します。

## 公開サイトのデプロイ

`main` の `site/` や KAGE エディター / Rust KAGE クレート・プリセットを変更すると、[GitHub Actions](.github/workflows/deploy-site.yml) が Leptos WASM 版 文選箱（Web 版 KAGE エディター、`site/public/kage-editor/`）のビルドと、`--ai-catalog crates/moji-kage-editor/public/gj-catalog.json` により全 2,709 字カタログから未登録・空の GJ を補完（`2,706` 字 AI補完 + 既存の有効公式 3 字を保持し `acgjm` 全 9,420 GJ 字種 `unmatched=0` を網羅）した IPAmj・acgjm フィットギャップ静的アーカイブ（`site/public/fit-gap/data/`、既定 `mincho-v10-bunsen`・`gothic-v7-bunsen`、キャッシュ活用）を行い、Cloudflare Worker `moji` を更新します。手動実行も `main` を指定します。GitHub の `production` 環境で `CLOUDFLARE_ACCOUNT_ID` を変数、`CLOUDFLARE_API_TOKEN` を Worker `moji` のデプロイ用シークレットとして設定します。カスタムドメインの関連付けは Cloudflare 側で管理します。

公開ページは `site/public/` に置き、IPAmj・acgjm 全件（公式 + AI補完 `2,706` 字）フィットギャップ監査ビューア（`/fit-gap/`、詳細画面から文選箱へのワンクリック編集遷移対応）・文選箱（Web 版 KAGE エディター、`/kage-editor/`・`/bunsenbako` 転送）・導出精度レポート（`/kage-editor/report.html`）が配信されます。ローカルでも `scripts/build_fit_gap_site.sh` で静的データを生成したうえで `moji-kage serve --static-dir site/public`、`moji-kage serve --audit-dir ... --editor-dist site/public/kage-editor`、または `npx wrangler dev --config site/wrangler.jsonc` で同じページと遷移を確認できます。`/_moji/health` で配信中のコミットを確認できます。

## フォント配布（文選明朝・文選ゴシック Pan-CJK）

[GitHub Releases](https://github.com/sorane-dev/moji/releases) から、Unicode 18.0.0 全漢字（Ext A〜J `102,999` 字）・CJK 補助ブロック（`787` 字）・互換異体字 SVS（`1,002` 件）・IVD 全 6 コレクション（`29,642` 件）・行政事務標準文字 Plane-16 PUP（`9,421` 字）を 3 フェイス構成（`MJ` + `GJ` + `EX`、計 `125,902` グリフ）に収録した Static Regular OTC・Variable `CFF2` (`wght` 300–700) OTC・WOFF 2.0 + CSS バンドルを **SIL Open Font License 1.1（Reserved Font Name なし / [OFL.txt](OFL.txt)）** で配布しています。`v0.8.0` では 4 本柱（`D → A → B → C`）による総合品質向上（Pillar D: フィットギャップ `mincho-v10-bunsen` + `bunsen-aesthetic` 47 部首刷新・自然さ欠陥トリアージ／Pillar A: 純粋 KAGE 塗り `0:96:*`・中抜き `0:94:*` と非漢字 187 パッチで `BoxDrawing` IoU `0.1313 -> 0.9644`・`NegCircled` `0.0798 -> 0.7820`・`SolidSymbols` P0 `1,036 -> 6`／Pillar B: `gothic-v7-bunsen` `kana_ornament_scale=0.0` でゴシック仮名ヒゲ根絶・半角カタカナ端飾除去・仮名 7 パッチで平仮名カウンター保持率 `0.9642 -> 0.9921`／Pillar C: GlyphWiki 誤字修正 `jmj-046795` [`U+26E28` 𦸨]・共有漢字部品 13 件の枠内鱗除去 `-262` P0・`Aln < 0.30` 外れ値 9 件の計 23 パッチ）を実施し、公開パッチ累計 **274 件**・70,204 字フル監査 P0 **`6,342 -> 4,995 (-1,347)`** を達成しました。`v0.7.0` の AI 補完 GJ カタログ（`GJ-2026-12-20.3` / `HighConfidence 98.0%`・`P0 0.2%`）・`v0.6.0` の `mincho-v10-bunsen`・CFF1/CFF2 VF 圧縮・GPOS・7 軸品質ゲートを標準継承しています。再現ビルドとリリースパッケージの生成手順は次の通りです。

```sh
scripts/build_bunsen_fonts.sh --style mincho --set pancjk --format otf --pack-otc --woff2 --finish book --finish-feet --finish-crossbar --version-str "Version 0.8.0" --out /tmp/stage24
scripts/build_bunsen_fonts.sh --style gothic --set pancjk --format otf --pack-otc --woff2 --version-str "Version 0.8.0" --out /tmp/stage24
python3 scripts/package_bunsen_release.py --version bunsen-v0.8.0 --stage-dir /tmp/stage24 --out /tmp/release
```

## 設計書の書式

設計書は soraneDocs で開ける Markdown にします。表には GFM のパイプ表、図には soraneDocs が描画できる `mermaid` ブロックを使えます。字形を特定するときは、表示用の文字に加えて、Unicode 符号列や MJ/GJ 文字図形名を明記します。より細かな字形指定や文字の組版記法が必要になったときは、現在の書き方、期待する表示と読み書き、最小の再現例を添えて soraneDocs に issue を起票します。 [soraneDocsのMarkdownリファレンス](https://github.com/sorane-dev/docs/blob/sorane/docs/markdown-reference-ja.md) · [soraneDocsのissue](https://github.com/sorane-dev/docs/issues)
