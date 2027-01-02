# moji

moji は、外字の受付、同定・作字、組織内での利用、標準化や共同整備への提案までをつなぐ、オープンな文字管理基盤です。`moji.sorane.dev` の刷新を通じて、公開の文字検索、組織向けの外字管理 SaaS、文選明朝・文選ゴシック・文選KAGE明朝・文選KAGEゴシック、Rust 版 KAGE Engine を育てます。

最初の成果は、**利用者が文字の関係を一組提案し、レビューを経た判断を検索・異体字辞書・上流への提出案に反映できること**です。文字・IVS・MJ/GJ 文字図形名・読みから探し、字形と出典を一画面で確認できるようにします。将来は、組織・団体が専用のマイページで外字と対応表を管理し、業務システムへ持ち出せるようにします。

- [文選明朝・文選ゴシック v0.24.0 のダウンロード](https://github.com/sorane-dev/moji/releases/tag/bunsen-v0.24.0) ・ [1.0 に向けた計画案と残課題](docs/bunsen-1.0.md)
- [文選明朝 OFL 試作 007](docs/bunsen-1.0/mincho-ofl.md) ・ [自治体向け OFF5 版の作り方と GJ の分担校正](docs/bunsen-1.0/mincho-civic.md) ・ [部品の認識と作字](docs/bunsen-1.0/mincho-components.md)　Noto Serif 系と追加明朝で行政事務標準文字 68,549 件を収録する Regular 400 の試作です。
- [文選明朝・ゴシック v0.24.0 の統合リリース手順](scripts/glyph_lab/BUNSEN_RELEASE.md) ・ [字形監査ビューア](https://moji.sorane.dev/bunsen/audit/)
- [文選明朝・文選KAGE明朝・文選KAGEゴシックの新旧名称、ウェイトの仕組み、書体見本と再現手順](scripts/glyph_lab/FAMILIES.md)
- [複数の面を1つの書体名で使う設定（FontLink・fontconfig・@font-face・macOS・ローカル当用版）](scripts/glyph_lab/FALLBACK.md)
- [文選KAGE明朝・文選KAGEゴシックの旧版（Pan-CJK）v0.12.0 のダウンロード・品質検査・編集方法](scripts/glyph_lab/PAN_COMPACT.md)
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
- [ISO/IEC 14496-22:2026（OFF 第5版）単一フォント化と KAGE × `VARC` 圧縮実験](docs/off5-beyond64k.md)

Rust 版 KAGE Engine と手書き検索エンジンはローカルで試せます。 [moji の公開サイト](https://moji.sorane.dev/) · [moji の文字検索](https://moji.sorane.dev/search) · [康熙 214 部首一覧](https://moji.sorane.dev/radicals) · [文字列チェック・縮退プレビュー](https://moji.sorane.dev/check) · [フィットギャップ比較ビューア](https://moji.sorane.dev/fit-gap/) · [文選箱（Web 版 KAGE エディター）](https://moji.sorane.dev/kage-editor/)

このリポジトリの独自コード・設定・パッチ・AI カタログ・文書は、[MIT](LICENSE-MIT) または [Apache-2.0](LICENSE-APACHE) を選んで利用できます（適用範囲は [LICENSE](LICENSE) を参照）。文選KAGE明朝・文選KAGEゴシックの各面と文選明朝・文選ゴシックのGJ面は [SIL Open Font License 1.1](OFL.txt) です。文選明朝 OFL 試作の MJ・GJ 両面と統合版も OFL 1.1 です。通常版の文選明朝・文選ゴシックのMJ面には [IPAフォントライセンスv1.0](https://moji.or.jp/ipafont/license/) が適用されます。上流の予約名と著作権表示は各ZIP内の通知を参照してください。原資料は出典ごとの利用条件に従い、KAGE 定義・フォント・データの配布時は成果物ごとの利用条件を表示します。

## 公開サイトのデプロイ

`main` の `site/` や KAGE エディター / Rust KAGE クレート・プリセットを変更すると、[GitHub Actions](.github/workflows/deploy-site.yml) が Leptos WASM 版 文選箱（Web 版 KAGE エディター、`site/public/kage-editor/`）のビルドと、`--ai-catalog crates/moji-kage-editor/public/gj-catalog.json` により全 2,709 字カタログから未登録・空の GJ を補完（`2,706` 字 AI補完 + 既存の有効公式 3 字を保持し `acgjm` 全 9,420 GJ 字種 `unmatched=0` を網羅）した IPAmj・acgjm フィットギャップ静的アーカイブ（`site/public/fit-gap/data/`、既定 `mincho-v10-bunsen`・`gothic-v7-bunsen`、キャッシュ活用）を行い、Cloudflare Worker `moji` を更新します。手動実行も `main` を指定します。GitHub の `production` 環境で `CLOUDFLARE_ACCOUNT_ID` を変数、`CLOUDFLARE_API_TOKEN` を Worker `moji` のデプロイ用シークレットとして設定します。カスタムドメインの関連付けは Cloudflare 側で管理します。

公開ページは `site/public/` に置き、IPAmj・acgjm 全件（公式 + AI補完 `2,706` 字）フィットギャップ監査ビューア（`/fit-gap/`、詳細画面から文選箱へのワンクリック編集遷移対応）・文選箱（Web 版 KAGE エディター、`/kage-editor/`・`/bunsenbako` 転送）・導出精度レポート（`/kage-editor/report.html`）が配信されます。ローカルでも `scripts/build_fit_gap_site.sh` で静的データを生成したうえで `moji-kage serve --static-dir site/public`、`moji-kage serve --audit-dir ... --editor-dist site/public/kage-editor`、または `npx wrangler dev --config site/wrangler.jsonc` で同じページと遷移を確認できます。`/_moji/health` で配信中のコミットを確認できます。

## 文選の書体

### 明朝 RC 1 とゴシック校正版 2

[文選明朝 1.0.0-rc.1](https://github.com/sorane-dev/moji/releases/tag/bunsen-mincho-v1.0.0-rc.1) ・ [文選ゴシック 0.25.0-preview.2](https://github.com/sorane-dev/moji/releases/tag/bunsen-gothic-v0.25.0-preview.2) ・ [検証結果と再現手順](docs/bunsen-1.0/candidates.md)

明朝通常版は可変 300〜700、ゴシックは固定 400 です。ゴシックは 5,697 字形を修正し、OTC 本体は 33.24 MB です。両方とも安定版と同じ名前です。旧版を無効にしてから入れ替えてください。可変ゴシックを使う文書には v0.24.0 をお使いください。

### 校正版 v0.25.0-preview.1

[校正版の配布と注意点](https://github.com/sorane-dev/moji/releases/tag/bunsen-v0.25.0-preview.1) ・ [インストール不要の字形確認表（ZIP）](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.25.0-preview.1/BunsenReview-v0.25.0-preview.1.zip) ・ [検証と再現手順](docs/bunsen-1.0/preview.md)

文選ゴシックを標準の太さ 400 に固定し、文選明朝は可変のまま 9 字形の動きを補正しました。校正用に別名を付けています。既存文書や可変ゴシックには引き続き安定版 v0.24.0 を利用できます。

### 文選明朝・文選ゴシック v0.24.0

[公開版](https://github.com/sorane-dev/moji/releases/tag/bunsen-v0.24.0) ・ [SHA-256 一覧](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.24.0/SHA256SUMS.txt) ・ [配布物の再現と実測結果](docs/bunsen-1.0/baseline.md)

v0.24.0 は明朝通常版とゴシックを同じ版にそろえたリリースです。両書体とも太さは300〜700、標準は400です。以下の書体見本と字形の検査記録は、版情報を更新する前の v0.23.0 のものです。

#### 文選ゴシック

[インストール用ZIP](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.24.0/BunsenGothic-v0.24.0.zip) ・ [編集用データ](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.24.0/BunsenGothic-Sources-v0.24.0.zip) ・ [書体見本](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.23.0/BunsenGothic-Specimen-v0.23.0.png) ・ [検査結果と注意点](scripts/glyph_lab/bunsen_gothic/QUALITY.md) ・ [v0.23.0 の編集・再構築手順](scripts/glyph_lab/bunsen_gothic/RELEASE.md)

ZIPを展開し、`BunsenGothic-VF.otc` をインストールしてください。MJ面の「文選ゴシック」と私用領域に対応する「文選ゴシック GJ面」を収録しています。密集した字や人名の異体字は実際に使うサイズでご確認ください。

#### 文選明朝 通常版

[インストール用ZIP](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.24.0/BunsenMincho-v0.24.0.zip) ・ [書体見本](scripts/glyph_lab/samples/BunsenMincho-v0.23.0.png) ・ [修正前後の拡大見本](scripts/glyph_lab/samples/BunsenMincho-v0.23.0-comparison.png) ・ [検査結果と注意点](scripts/glyph_lab/MINCHO.md)

ZIPを展開し、`BunsenMincho-VF.otc` をインストールしてください。v0.22.0 の標準の太さ400の字形を保ち、太さを変えたときに画が接触・交差していた62字形を修正しました。「文選明朝 画面版」は [v0.22.0](https://github.com/sorane-dev/moji/releases/tag/bunsen-v0.22.0) から入手できます。拡張漢字を含む3面の文選KAGEゴシックは下表を参照してください。

### v0.14.0 の書体と旧名称

[文選 v0.14.0 のダウンロード](https://github.com/sorane-dev/moji/releases/tag/bunsen-v0.14.0) ・ [文選 v0.13.0](https://github.com/sorane-dev/moji/releases/tag/bunsen-v0.13.0) ・ [オンラインの組見本](https://moji.sorane.dev/bunsen/) ・ [WindowsとmacOSでの書体選択](scripts/glyph_lab/FAMILIES.md#osでの書体選択と印刷) ・ [1つの書体名で使う設定とローカル当用版](scripts/glyph_lab/FALLBACK.md)

文選明朝はIPAmj明朝の標準字形を保って太さを選びたいときに、文選KAGE明朝・文選KAGEゴシックは拡張漢字を含む資料を同じ収録範囲で組み分けたいときに使えます。3書体とも標準は400で、300〜700の間を連続して指定できます。

| 書体名（v0.14.0） | 以前の呼び方 | 可変OTCのファイル名 | 収録面 | 展開後 |
| --- | --- | --- | --- | ---: |
| **文選明朝** | Duo 軽量版 | `BunsenMincho-VF.otc` | MJ・GJ | 72.35 MB |
| 文選明朝 画面版 | Duo 画面版 | `BunsenMinchoScreen-VF.otc` | MJ・GJ | 93.26 MB |
| **文選KAGE明朝** | Pan-CJK 明朝 | `BunsenKAGEMincho-VF.otc` | MJ・GJ・EX | 123.92 MB |
| **文選KAGEゴシック** | Pan-CJK ゴシック | `BunsenKAGEGothic-VF.otc` | MJ・GJ・EX | 118.31 MB |

文書の本文に指定するのは表の書体名です。補助フォントには末尾に ` GJ面`、` EX面` が付く名前を使います。KAGEは書体の系統を示します。字形ごとの出典は各ZIP内の `sources.tsv` で確認できます。[旧名との対応とライセンス、実測値、検証方法](scripts/glyph_lab/FAMILIES.md) をまとめました。

### v0.14.0（JIS X 0213:2004 既定字形・`jp90`・後方互換PUP対応）

v0.14.0 の後処理（[bunsen_jis2013_pup.py](scripts/glyph_lab/bunsen_jis2013_pup.py)）および上流 Rust ビルダー（`--jisx0213-overrides` / `--backward-compat-pup`）で、全4書体に対して以下に対応しています。

- **JIS X 0213:2004 既定字形**: 全 10,050 漢字を対象に検証した **122 件**の既定字形差し替えを適用し、旧既定字形は既存 IVS で保持します（`mji.00602.xlsx` はビルド入力に不使用）。
- **OpenType `GSUB jp90`**: JIS X 0208:1990 字形への切り替え（**160 組**、`font-variant-east-asian: jis90` 等）を全 6 スクリプトに収録しました。
- **後方互換 PUP**: 公式定義が確認済みの GJ 暫定私用コード **9,420 字**（2026年3月24日追加 245 字を含む）に加え、MJ 後方互換 PUP **10,209 字**（`U+101000..U+104295`、MJ 面・0 新規グリフ）および結合文字後方互換 PUP **202 字**（`U+10022A..U+1002F3`、Duo は MJ 面の既存 `ccmp` 合字、KAGE は GJ 面に KAGE MJ 自身の OFL 輪郭＋可変デルタからネイティブ合成）を収録しました。

| v0.14.0 可変OTC | グリフ数（MJ / GJ / EX） | バイト数 |
| --- | --- | ---: |
| `BunsenMincho-VF.otc` | 61,360 / 9,422 | 72,354,664 |
| `BunsenMinchoScreen-VF.otc` | 61,360 / 9,422 | 93,259,080 |
| `BunsenKAGEMincho-VF.otc` | 65,471 / 9,624 / 51,002 | 123,916,460 |
| `BunsenKAGEGothic-VF.otc` | 65,471 / 9,624 / 51,002 | 118,311,616 |

### 実験版: 文選KAGE OFF 第5版（Beyond 64K / `VARC`）

全 3 面が SIL OFL 1.1 の文選KAGE明朝・文選KAGEゴシックを、ISO/IEC 14496-22:2026（OFF 第5版）の 24-bit GID・`VARC`・3 次 `GLYF` により **1 ファイル 126,094 グリフ**へ統合した実験版 Pre-release を公開しています（安定版 `Latest` は未変更）。

- **Pre-release（NativePanCJK Step 3・OTC テンプレート不使用 / 100% 純 KAGE）**: [`bunsen-kage-off5-v0.14.0-preview.3`](https://github.com/sorane-dev/moji/releases/tag/bunsen-kage-off5-v0.14.0-preview.3)（明朝 ZIP 32.55 MB / ゴシック ZIP 29.90 MB、本体 49.44 MB / 46.25 MB）
- **Pre-release（Hybrid `VARC` + 3 次 `GLYF`）**: [`bunsen-kage-off5-v0.14.0-preview.2`](https://github.com/sorane-dev/moji/releases/tag/bunsen-kage-off5-v0.14.0-preview.2)（明朝 ZIP 41.81 MB / ゴシック ZIP 59.41 MB）
- **Pre-release（平文 2 次 `GLYF`）**: [`bunsen-kage-off5-v0.14.0-preview.1`](https://github.com/sorane-dev/moji/releases/tag/bunsen-kage-off5-v0.14.0-preview.1)（明朝 ZIP 124.69 MB / ゴシック ZIP 118.91 MB）
- **単一ソース最新実測（Step 3・部分 `VARC` 残差 + Plane-16 PUP + 狭小軸畳み込み）**: 明朝 **49.44 MB**（WOFF2 26.04 MB） / ゴシック **46.25 MB**（WOFF2 23.69 MB）
- **関連ツール・文書**: [技術詳細と全実測値](docs/off5-beyond64k.md) · [16-bit 降格 / WOFF2 CLI](scripts/glyph_lab/bunsen_off5_lower.py) · [再現ビルドスクリプト](scripts/build_off5_hybrid.sh)

※ 対象は全 3 面 SIL OFL 1.1 の文選KAGE明朝・ゴシックのみです（文選明朝 Duo はライセンス分離のため非対象）。Windows / macOS 標準・ブラウザは未対応のため、一般利用は上記の従来 `.otc` をご使用ください。

### 書体見本と技術記事

チェックアウトした [site/public/bunsen/index.html](site/public/bunsen/index.html) をブラウザで開きます。記事は同じフォルダー内の画像と数値を使い、フォントのインストールやサーバーの起動は不要です。

1. [「口」の横画と縦画は、どれだけ太るか](site/public/bunsen/weights/index.html)　「口・永・葛・齋」の太さを1ずつ変え、モデルが予測した点の動きと可変フォントの補間を追います。
2. [「齋」を626点から145点へ](site/public/bunsen/compact/index.html)　曲線を減らした場所と残った描画差を、6ウェイト、4サイズで見比べます。
3. [12ピクセルで「博」の違いは残るか](site/public/bunsen/hints/index.html)　補正で2字形が一致する4組の異体字を選び、画面の大きさと太さを変えて調べます。

### 公開済みの旧名のファイル

以下のリンクは各版の公開時の名称です。ZIPを展開し、同梱の `specimen.html` を開いて同じ版のOTCを選択します。小さい文字の検査には[ヒントと実寸の比較](scripts/glyph_lab/HINTING.md)も利用できます。

| 用途 | パッケージ | 内容 |
| --- | --- | --- |
| 拡張漢字まで1本の可変フォントで使いたい | [文選明朝 123.67 MB](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.12.0/BunsenMincho-PanCJK-Compact-v0.12.0.zip)・[文選ゴシック 118.04 MB](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.12.0/BunsenGothic-PanCJK-Compact-v0.12.0.zip) | [広域軽量版 v0.12.0](https://github.com/sorane-dev/moji/releases/tag/bunsen-v0.12.0)。各OTCにMJ・GJ・EXの3面、計125,895グリフを収録。SIL OFL 1.1。[見本・測定値](scripts/glyph_lab/PAN_COMPACT.md) |
| IPAmj明朝の標準字形に可変ウェイトを加えたい | [文選明朝 二面版 v0.11.0](https://github.com/sorane-dev/moji/releases/tag/bunsen-v0.11.0) | 2面の可変OTC。軽量版72.31 MBと原版の命令を残した画面版93.21 MB。MJはIPAフォントライセンスv1.0、GJはSIL OFL 1.1。[違いと導入方法](scripts/glyph_lab/COMPACT.md) |
| 手持ちのDuoで表示方法を比較したい | [見本だけのZIP](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.12.0/Bunsen-Specimen-v0.12.0.zip) | フォントを含みません。Duo v0.11.0の軽量版と画面版を選択すると、実寸でのヒントの効果や異体字の差を確認できます。 |
| 旧版のDuoのOTC・OTFを使いたい | 文選明朝 二面版 v0.10.0 [一括OTC](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.10.0/BunsenMincho-Duo-OTC-v0.10.0.zip)・[個別OTF](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.10.0/BunsenMincho-Duo-v0.10.0.zip) | MJとGJの2面のみです。OTCは1ファイルで2書体を登録できます。MJはIPAフォントライセンスv1.0、GJはSIL OFL 1.1です。[5ウェイトの見本](scripts/glyph_lab/samples/bunsen-mincho-duo-otc.png) |
| 固定ウェイトやWeb用を使いたい | [v0.10.0 Pan-CJK版の明朝・ゴシック](https://github.com/sorane-dev/moji/releases/tag/bunsen-v0.10.0) | 各書体ともMJ・GJ・EXの3面。デスクトップ用OTCとWeb用WOFF2をSIL OFL 1.1で提供します。 |

文選KAGEの2書体（旧Pan-CJK）はUnicode 18.0.0の漢字102,999字、補助ブロック787字、SVS 1,002件、IVDの全6コレクション29,642件に対応します。GJ面の私用符号は利用先と対応表を合わせてください。文選明朝（旧Duo）はIPAmj明朝006.01の収録範囲を基にし、Moji_JohoのIVSを8件補いました。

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
