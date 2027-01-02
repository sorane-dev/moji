# 文選明朝 OFL 試作 007

Regular 400 の静的な書体です。自治体の帳票照合、システム間の表示試験、文字図形名を指定した校正を想定しています。通常版の文選明朝とは異なる名前で検証できます。**公開前の試作**です。

[自治体試作の作り方と分担校正](mincho-civic.md) ・ [部品の認識、抽出と組み立て](mincho-components.md) ・ [保守スキル](../../skills/bunsen-font-maintenance/SKILL.md)

## 書体の選び方

| 用途 | ファイル | 収録内容 |
| --- | --- | --- |
| 試作の基準 | `BunsenMinchoOFL-Regular.otc` | 面 0 が MJ、面 1 が追加明朝に基づく GJ |
| IPAmj の既定字形との照合 | `BunsenMinchoOFL-Compat-Regular.ttf` | MJ 面のみ。単独入力の既定字形を 122 件切り替える |
| 1 書体名で MJ と GJ を表示 | `BunsenMinchoOFL-Civic-OFF5-Regular.ttf` | OFF 第 5 版の 1 フェイス。GJ の 1,175 件を Noto の部品で構成 |
| 従来形式で統合前の字形を確認 | `BunsenMinchoOFL-Civic-Regular.otc` | 統合版と同じ字形・送り幅の 2 面 |
| 対象文書に限って従来の TTF を使う | `BunsenMinchoOFL-Civic-Document-Regular.ttf` | 指定した入力列・図形名から生成するサブセット |

2 面版で GJ を入力するには GJ 面を指定するかフォールバックを設定します。OFF5 の動作には 16 ビットを超えるグリフ番号と拡張テーブルに対応した実装が必要です。従来のアプリケーションとの互換性は実機で確認してください。ハングルの網羅、可変ウェイト、EX はこの試作の対象外です。

## 収録と字形の確認

| 行政事務標準文字の区分 | 入力と収録先を確認した文字図形名 |
| --- | ---: |
| MJ 漢字等 | 58,843 / 58,843 |
| MJ 変体仮名等 | 286 / 286 |
| GJ | 9,420 / 9,420 |
| 合計 | **68,549 / 68,549** |

基準版と自治体試作に共通する集計です。単独符号位置は私用符号・空白を含む 77,826 件、IVS・SVS は合わせて 11,498 列です。図形の別名や縦書き専用形もあるので、文字図形名、入力列、グリフは別々に数えます。

- 基準版の MJ 面で符号から引けるグリフは 64,408、うち可視字形は 64,373 です。試作 004 から引き継いだ KAGE 由来の可視字形 36,593 件をすべて置き換えました。006 の Text と Proof を分けた手順は廃止しました。
- Noto Serif CJK の JP・KR・SC・TC・HK の面と登録異体、旧版を照合し、部品または字全体を選びました。CID はフォントの版と組にして扱います。複数部品で組み直した MJ 面の字形は 26,354 件です。最大 6 部品で、線幅や接筆を補正したものもあります。
- 基準版の検査は 12,600 図形の指定箇所で 18,512 項目を照合します。これとは別に全行政文字を画像で走査し、孤立点・囲み・局所の縦横画・交差などの差に優先順位を付けます。候補数は誤字数ではありません。字形の正誤には個別の確認が必要です。

### IPAmj 明朝 006.01 との差

IPAmj の単独符号 54,581 件と異体字列 11,474 件について入力経路を照合しました。符号から直接引ける 60,791 グリフにはすべて OFL 側の対応があります。一方、セレクターを付けないときの既定字形は 122 件で異なります。例えば U+4E42 の単独入力は IPAmj では MJ006372、基準版では MJ006373 です。**字形を比べるときは同じ MJ 番号に揃えます。** Compat 版の切り替えは `DATA/compatibility.tsv` で追えます。

| IPAmj の全 61,360 グリフの内訳 | 件数 | 比較方法 |
| --- | ---: | --- |
| 単独入力または異体字列 | 60,791 | 同じ入力に対応あり。既定字形の差を別記 |
| 置換専用 | 533 | 490 件は同じ機能で照合、40 件は OFL の既定全角形で扱う。残る 3 件は直接指定できない置換元を使う濁点合成形で、旧番号の経路に同じ字形あり |
| 内部用など | 36 | 通常の文字入力と分けて列挙 |

字形への到達と、合字・ルビ・文字幅・縦組みなど個別の機能の一致も別に確認します。置換経路全体の互換性や全図形の目視校了を保証するものではありません。

### 変体仮名の統合と濁点

[変体仮名の情報一覧表 MJIH 002.01](https://moji.or.jp/wp-content/mojikiban/oscdl/MJIH00201-xlsx.zip) で統合された番号のうち、5 件では IPAmj の通常入力から統合前のグリフ名が選ばれます。IPAmj 内で 5 組の輪郭と横縦メトリクスが一致します。うち 3 件では濁点を付けた合成形も重複し、直接入力できない置換元が残ります。GID の棚卸しではこの 3 件を独立に数え、対応する通常入力は収録済みと判定します。

| 現行の文字図形名 | 入力 | IPAmj の通常入力で選ばれる旧番号 | 濁点付きの重複 GID（現行名・旧名） |
| --- | --- | --- | --- |
| MJ090028 | U+1B022 | MJ090053 | 61184・61209 |
| MJ090061 | U+1B03B | MJ090039 | 61217・61195 |
| MJ090110 | U+1B06D | MJ090125 | 61266・61281 |
| MJ090146 | U+1B08E | MJ090121 | なし |
| MJ090151 | U+1B098 | MJ090059 | なし |

変体仮名等 286 件で単独、U+3099 付き、U+309A 付きの横組みと縦組みを試験しました。計 1,716 ケースで欠字はなく、IPAmj と OFL で出力グリフ数が一致します。1 グリフに合成されたのは各方向で濁点 141 件、半濁点 36 件です。OFL 基準版・自治体 2 面版・OFF5 の間では GID、入力位置、送り、オフセットも一致しました。IPAmj と OFL の輪郭の一致を求める試験ではありません。

基準版の校正画面と[自治体試作](mincho-civic.md)の生成後に、同じ Python 環境で再検査できます。`aliases.tsv` は番号と GID、`routes.tsv` は方向別の出力 GID 列です。

```bash
python scripts/glyph_lab/check_mincho_kana.py "$work/references" \
  "$run/dist/BunsenMinchoOFL-v0.007" \
  "$run/civic/dist/BunsenMinchoOFL-Civic-v0.007" "$run/kana"
```

## 再現手順

Linux、Bash、Python 3.12、`uv` または `venv`、`curl`、`unzip`、`tar`、`dpkg-deb`、`sha256sum` を使用します。初回取得にはネットワーク接続が必要です。照合に `pdftotext` を使います。リポジトリのルートから実行し、各回の出力は別ディレクトリにします。

```bash
work=work/bunsen-mincho-ofl
mkdir -p "$work"
run=$(mktemp -d "$work/candidate.XXXXXXXX")
bash scripts/build_bunsen_mincho_ofl.sh "$work/inputs" "$run/dist"
(cd "$run/dist/BunsenMinchoOFL-v0.007" && sha256sum --check --quiet SHA256SUMS.txt)
bash scripts/build_bunsen_mincho_inspection.sh --jobs 4 \
  "$work/inputs" "$run/dist" "$work/references" "$run/proof"
```

- 依存ライブラリは [requirements-replay.txt](../../scripts/glyph_lab/requirements-replay.txt) に固定しています。準備済みの場合は `BUNSEN_PYTHON` に Python のパスを指定できます。フォントの入力だけを揃えるには最初のスクリプトに `--fetch-only` を付けます。
- `$run/proof/index.html` はローカルで開けます。MJ は IPAmj・文選 KAGE・文選 OFL、GJ は追加明朝・文選 KAGE・文選 OFL を同じ図形名で比較します。非漢字や置換専用形には入力と置換経路の索引があります。EX は `ex.html` の KAGE 単独一覧です。比較資料、生成した画像や個人の校正票を公開サイトや配布用 ZIP に入れません。
- `--scan-only` で画面の生成を省き、`--fresh` で測定キャッシュを再作成できます。前回の OTC を `--previous` で渡すと輪郭・縦横メトリクスの差を追えます。旧試作の来歴を照合する場合は `--study` に展開済みの試作 004 ディレクトリを渡します。
- ビルドの `QA.json` に入力と成果物の SHA-256 があります。007 基準版 OTC の SHA-256 は `7bbd39c41a0776e11633c0e82ae8603fd4db58185888997552c6be6c1704150e` です。同じ版名でもハッシュが異なれば改めて照合します。

| 確認したいこと | 手掛かり |
| --- | --- |
| 入力・出典・文字図形名 | `proof/registry.tsv`、`proof/coverage.json`、配布物の `DATA/Serif.tsv` |
| 地域・輪郭と補正の由来 | `DATA/regional.tsv`、`drawings.tsv`、`parts*.tsv`、`*-400.tsv` |
| IPAmj の到達経路と既定形 | `proof/data/IPAmj-inputs.tsv`、`IPAmj-glyphs.tsv`、`IPAmj-defaults.tsv` |
| 差の検出と再確認 | `proof/data/structure.tsv`、`parts.tsv`、`round.tsv`、`screen-info.json` |

## 材料と目的

輪郭の供給元は Noto Serif CJK 2.003 と 1.001、Noto Serif、Noto Serif Hentaigana、追加明朝 2026-08-18 です。IPAmj 明朝、KAGE の輪郭は含めません。候補選択に用いた文字情報と輪郭の由来は [NOTICE.txt](../../scripts/glyph_lab/noto_bunsen/mincho/NOTICE.txt) に区別して記載しています。各フォントの ZIP に OFL 1.1 の本文、著作権表示、予約名、参照データの告知を同梱します。

[デジタル庁の行政事務標準文字](https://www.digital.go.jp/policies/local_governments/character-specification)と[テクニカルレポート第 4 章](https://www.digital.go.jp/assets/contents/node/basic_page/field_ref_resources/f3a1de20-1f15-44fd-ade8-4e0e9eb52e8b/6d41781f/20260807_policies_local_govarnments_outline_01.pdf#page=5)を参照し、試験する業務、相手先、対応表の版を決めて検証します。GJ の私用符号は暫定的です。図形名を保存し、対応表を共有していない相手に私用符号だけの文字列を渡さないようにします。これは運用上の注意です。書体の [SIL Open Font License 1.1](https://openfontlicense.org/open-font-license-official-text/) に追加の条件は設けません。
