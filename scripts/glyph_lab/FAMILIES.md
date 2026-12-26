# 文選の3書体と太さの作り方

文選明朝、文選KAGE明朝、文選KAGEゴシックは、標準の太さ400を中心に300から700まで調節できる日本語の可変フォントです。v0.13.0では、ファイルを選ぶときとアプリの書体メニューで同じ名前を使えるようにしました。公開済みの旧版から字形や太さを引き継いでいます。

[書体見本の入口](../../site/public/bunsen/index.html) をローカルのブラウザで開くと、次の3本を実際の字で試せます。リポジトリを取得した場合は `site/public/bunsen/index.html`、記事のZIPでは展開先の `index.html` です。フォント本体のインストールは不要です。

1. [「口」の横画と縦画は、どれだけ太るか](../../site/public/bunsen/weights/index.html)　「口」「永」「葛」「齋」を1ずつ太くする。400と重ねてみる。学習時の予測値と配布フォントの座標を追う。
2. [「齋」を626点から145点へ](../../site/public/bunsen/compact/index.html)　明朝の線の縁に残る差を4サイズ、6ウェイトで比較する。採用を見送った軽量化の条件も調べる。
3. [12ピクセルで「博」の違いは残るか](../../site/public/bunsen/hints/index.html)　小さな字の見分けやすさを、太さ、ヒント、白黒のしきい値から考える。

## どの書体を使うか

| 本文用のファミリー名 | 英語名 | 以前の構成 | グリフ数 | OTCのバイト数 |
| --- | --- | --- | ---: | ---: |
| 文選明朝 | Bunsen Mincho | Duo 軽量版 | 70,782 | 72,308,264 |
| 文選明朝 画面版 | Bunsen Mincho Screen | Duo 画面版 | 70,782 | 93,212,680 |
| 文選KAGE明朝 | Bunsen KAGE Mincho | Pan-CJK 明朝 | 125,895 | 123,668,864 |
| 文選KAGEゴシック | Bunsen KAGE Gothic | Pan-CJK ゴシック | 125,895 | 118,042,884 |

グリフ数は面ごとの `maxp.numGlyphs` の合計で、空白、欠字記号、異体字を含みます。1本のOTCはそれぞれ128,000,000バイト以下です。ZIPのサイズには、権利表示や見本、文選明朝の原版なども含まれます。

### 文選明朝

![文選明朝の本文、MJの異体字とGJを5ウェイトで組んだ見本](samples/BunsenMincho-v0.13.0.png)

標準400でIPAmj明朝の字形を保ちたいときに使います。MJ面は61,360グリフ、GJ面は9,422グリフです。MJ面の原字はIPAmj明朝 006.01、GJ面の原字は追加文字行政事務標準明朝です。通常版はヒント命令を省き、画面版は原版の命令を残しています。選ぶ目安は[小さい文字の表示と原版の命令](HINTING.md)にあります。

- MJ面には[IPAフォントライセンスv1.0](https://moji.or.jp/ipafont/license/)を適用しています。各ZIPに `MJ/Original/ipamjm00601.zip` と `MJ/REPLACE.txt` を同梱しています。
- GJ面には[SIL Open Font License 1.1](https://openfontlicense.org/open-font-license-official-text/)を適用しています。配布する際は面ごとのライセンスと通知を確認してください。

### 文選KAGE明朝・文選KAGEゴシック

![文選KAGE明朝の本文、MJ・GJ・EXの5ウェイト](samples/BunsenKAGEMincho-v0.13.0.png)
![文選KAGEゴシックの本文、MJ・GJ・EXの5ウェイト](samples/BunsenKAGEGothic-v0.13.0.png)

拡張漢字を含む資料を明朝とゴシックで組み分けられます。どちらもMJ面65,471、GJ面9,422、EX面51,002グリフです。全3面にSIL OFL 1.1を適用しています。各ZIPの `OFL.txt`、`NOTICE.txt`、`LICENSES/` を確認してください。

KAGEは書体の系統を表します。明朝のMJ面は主にGlyphWikiのKAGEデータを使ったv0.9.0を継承し、GJ面には追加文字行政事務標準明朝を使いました。両書体のEX面には従来の字形とNoto CJK JP由来の字形があります。ゴシックのGJ面には、明朝の原字からゴシックを推定した3,583字形が含まれます。個別の出典は `sources.tsv`、生成と検査の経緯は[収録内容と設計値](PAN_COMPACT.md)にあります。

## 文書と見本での名前

- 本文は表の名前で選ぶとMJ面を使えます。文選明朝なら `文選明朝` と `文選明朝 GJ面`、文選KAGE明朝なら `文選KAGE明朝`、`文選KAGE明朝 GJ面`、`文選KAGE明朝 EX面` の組み合わせです。英語の補助面の末尾は ` GJ Face` と ` EX Face` です。
- 1つのファイルでも面は独立しています。各面を代替書体に指定できないアプリでは、該当部分ごとに書体を選んでください。GJは9,420字に私用符号を使います。文書を交換するときは対応表を共有してください。Windows・Linux・Web などで1つの書体名として扱う設定や手元専用の当用版作成手順は[1つの書体名で使う設定とローカル当用版](FALLBACK.md)を参照してください。
- 旧名の文書は自動では切り替わりません。使用している各面の指定を変更し、異体字、縦組み、PDF出力を確認します。検索画面の旧版の固定ウェイトと、過去の[フィットギャップ](FIT_GAP.md)で使う版も区別しています。
- インストールせずに試すには、各ZIPの展開先で `specimen.html` を開き、同梱のOTCを選びます。続けて別の書体を追加できます。文選明朝では `MJ/sources.tsv` を読み込めばMJ番号から挿入できます。たとえば `MJ059399` には `U+535A U+E010A` と `U+2B9E4 U+E0100` があり、選んだ符号列を保って組めます。

## 「口」の内側の点を追う

文選明朝の「口」を400から700に変えると、上の横画は1 emを1,000として約24.9から26.1へ、左の縦画は64.0から106.7へ変化します。黒い部分を一律に膨らませて同じ黒みを得ようとすると、横画は約50.8になります。細い横画を残しながら太い縦画を増やすには、場所ごとに輪郭の動かし方を変える必要があります。

### 制作時の機械学習

明朝では主にNoto Serif CJK JP、ゴシックではNoto Sans CJK JPの可変フォントを教師にしました。教師の標準形と複数の太さの対応から、各点がどこへ移るかを学びます。輪郭を取り直すと点の数と配置が変わるため、近さ、線の向き、線に垂直なずれを手掛かりに移動量を移します。

[文選明朝のMJの実例](../../site/public/bunsen/weights/index.html)では、v0.10.0の制作途中の「口」に38点あります。各点から3種類の縮尺で16×16画素ずつを切り出し、位置や線の向きなどの16個の値と合わせて784個の入力にします。モデルは300・500・700のそれぞれについて横と縦の移動量を返します。たとえば右の縦画の内側にある点の一つは、700で左に33.41、下に3.12動くという予測でした。単位は1 emの1,000分の1です。

- [入力の作成](motion_data.py)・[教師の変位の転写](motion_project.py)・[RustとBurnによる学習と推論](../../crates/moji-kage-ai-cli/examples/glyph_motion.rs)
- [配布したモデルでの再現](RELEASE.md)・[記事用に1字を取り出す処理](family_probes.py)

### 表示時の補間

軽量化した文選明朝では、予測を補正した後の動きを原版の二次曲線に移しています。ここからは配布用の「口」の20点を使います。原版の座標が入る `glyf` と、太さごとの移動量が入る `gvar` を読むだけで、モデルを持っていないアプリでも太さを変えられます。

たとえば内側の右下の点は先頭を0として18番です。今回は1 emが2,048単位で、上が正の座標です。

| 値 | x | y |
| --- | ---: | ---: |
| 標準400の座標 | 1,563 | 198 |
| 700での変位 | −60 | −7 |
| 473の座標、整数への丸め前 | 1,550.34 | 196.52 |
| 473の座標、FreeTypeの整数出力 | 1,550 | 197 |

`fvar` の太い側で473の位置は (473 − 400) ÷ (700 − 400) です。`avar` の折れ線で変換すると約0.21098です。「口」では700の変位にこの値を掛け、標準の座標に足します。「葛」には500での変位もあり、400〜500と500〜700の区間に分けます。記事の計算は[この点の整数座標を400から700まで検査](family_plates.py)しています。[正規化](https://learn.microsoft.com/en-us/typography/opentype/spec/otvaroverview)・[軸の変換](https://learn.microsoft.com/en-us/typography/opentype/spec/avar)・[グリフの変位](https://learn.microsoft.com/en-us/typography/opentype/spec/gvar)

## 改名時の検査

[検査記録と全OTC・各面のSHA-256](samples/families-v0.13.0.json) を収録しました。配布用のZIPには該当する書体の検査結果とPangoでの組版結果を入れています。

- 旧版のSHA-256を検証し、`name` のファミリー名、識別子、フルネーム、バージョン、PostScript名と接頭辞、各インスタンスのPostScript名を更新します。`head` で変わるのは版番号とチェックサム調整値です。各テーブルのバイト列を照合し、`name` にある著作権・使用条件の文字列も照合します。
- 全4本、計10面でOpenType SanitizerとFontconfigを通し、IVSを含む各面の全符号列をHarfBuzzで旧版と照合します。横書き・縦書き、太さ300・400・473・500・600・700で合計5,302,920件です。これは同じ符号列を方向・太さ・面ごとに測った件数です。
- 旧版4本と改名後の4本を同じFontconfig環境で読み込みます。改名後の10面を日本語名・英語名と5つのスタイル名で指定し、100通りの選択で期待したファイル、面とスタイルが返ることを検査します。
- 各OTCだけを登録したPangoで6ウェイトを検査します。GJは全9,420字、EXは漢字50,021字を対象に、本文と交互に置いた際の切り替えを調べます。互換漢字530字は正規化した符号でMJ面に移り得ます。EX面を直接指定した検査も行っています。

## OSでの書体選択と印刷

Windows（FontLink）・Linux（fontconfig）・Web（`@font-face`）・macOS（`CTFontCascadeListAttribute`）で複数の面を1つの書体名から参照する手順と、ローカル専用の単一ファイル当用版スクリプトについては[1つの書体名で使う設定とローカル当用版](FALLBACK.md)にまとめました。

旧版と一緒にインストールする場合も、文書のコピーで書体を選び直し、字形と改行を確認してください。Core Text を使うプログラムでは、メニューに表示する日本語名と、API に渡すファミリー名を区別します。たとえば標準の「文選明朝」は `Bunsen Mincho` です。macOS 15で日本語名の文字列をそのまま渡したときに[別の書体に切り替わる例](https://github.com/sorane-dev/moji/actions/runs/51841122562)がありました。

[Windows Server 2025 と macOS 15 の試験](https://github.com/sorane-dev/moji/actions/runs/51842987340)では、改名前4本と改名後4本をプロセス内で同時に読み込みました。Windowsでは DirectWrite に日本語名と英語名を渡し、macOSでは Core Text の一覧と日本語の表示名を照合して、選んだ項目のファミリー名を使いました。ファイル、面、字形番号、実際の軸の値を調べ、両環境とも1,536件が一致しました。

- 新旧20面で延べ64例を、日本語名と英語名、横書きと縦書き、6ウェイトで照合しました。MJでは「永」「葛」「葛󠄂」「博󠄃」「、」を使い、異体字指定と句読点の縦書き置換も確認しました。GJとEXでは各面2例を使いました。
- 各面の代表1字では、Windowsで輪郭の面積、macOSで描画の濃度が太さとともに増えることを確認しました。検査範囲はOSのAPIです。Wordなど個別アプリの画面や紙への出力は含みません。
- macOS 15.8.3では、各面の代表字を1ページに6ウェイトで組み、QuartzでPDFに書き出して読み直しました。全20面で濃度の合計が段階ごとに増え、新旧の対応する面で一致しました。[OS別の測定記録](samples/native-v0.13.0.json)に結果を残しました。
- Linuxで Pango と Cairo を使い、複数の太さを同じPDFに出す場合は、書体選択の太さと可変軸を併用してください。[測定値と設定例](PRINTING.md)を用意しました。

[手動の検査ワークフロー](../../.github/workflows/bunsen-native.yml)で再実行できます。手元では Python 3.12 に `fonttools==4.69.1` と `uharfbuzz==0.57.0` を入れ、以下を実行します。既に入力ZIPがある場合は `--download` を外します。

```sh
python scripts/glyph_lab/native_families.py work/native-input work/native --download
```

旧版のZIP、展開したOTC、作り直したOTCのハッシュを検査し、HarfBuzzで期待値を計算して `work/native/cases.tsv` に保存します。ワークフローと同じコマンドで [Windows](native/direct_write.cpp) または [macOS](native/core_text.mm) のプログラムをコンパイルし、作業ディレクトリを `work/native` に変更して実行します。macOSでは引数に `-AppleLanguages '(ja,en)'` を指定します。

## 同じファイルを作る

作業ディレクトリはリポジトリのルートとします。改名だけならPython 3.12とfontTools 4.69.1で再現できます。モデルの再学習は不要です。使う入力は次の4本です。各ZIPと内部OTCのSHA-256は [bunsen_families.py](bunsen_families.py) に固定しました。

| 公開済みの入力ZIP | v0.13.0での出力 |
| --- | --- |
| [Duo 軽量版 v0.11.0](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.11.0/BunsenMincho-Duo-Compact-v0.11.0.zip) | `BunsenMincho-VF.otc` |
| [Duo 画面版 v0.11.0](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.11.0/BunsenMincho-Duo-Screen-v0.11.0.zip) | `BunsenMinchoScreen-VF.otc` |
| [Pan-CJK 明朝 v0.12.0](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.12.0/BunsenMincho-PanCJK-Compact-v0.12.0.zip) | `BunsenKAGEMincho-VF.otc` |
| [Pan-CJK ゴシック v0.12.0](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.12.0/BunsenGothic-PanCJK-Compact-v0.12.0.zip) | `BunsenKAGEGothic-VF.otc` |

### 1本だけ作る

ダウンロードした旧版のZIPを展開します。第1引数は元のOTCのパス、第2引数は新しいファイルを置くフォルダーです。同名の異なるファイルは上書きしません。

```sh
python -m pip install fonttools==4.69.1
python scripts/glyph_lab/bunsen_families.py \
  BunsenMincho-Duo-Compact-v0.11.0/BunsenMincho-Duo-Compact-VF.otc work/named/fonts
```

これはローカルでの再構成用です。配布用にはライセンス、原版、対応表、差し替え手順などを含む次のZIPを作ります。

### 4本を検査して梱包する

上表のZIPをそのまま `work/named/zips` に入れます。Linuxで `fc-scan`、`fc-match`、`ots-sanitize`、システムのPythonから使えるPango・Cairo・GI（`python3-gi`、`python3-cairo`、`python3-gi-cairo`、`gir1.2-pango-1.0`）を用意します。`--system-python` でPythonの場所を変更できます。

```sh
lab=scripts/glyph_lab
work=work/named
python -m pip install -r "$lab/requirements-replay.txt"
python "$lab/family_package.py" "$work/zips" "$work" --prepare
python "$lab/check_families.py" "$work/before" "$work/fonts" "$work/verification.json"
python "$lab/family_package.py" "$work/zips" "$work" --package "$work/dist"
(cd "$work/dist" && sha256sum -c SHA256SUMS.txt)
```

`dist` には4つのフォントZIPと `Bunsen-Articles-v0.13.0.zip` ができます。インストール用のOTC、分割・改名用スクリプト、ライセンス、通知、対応表、検査結果と見本を収録します。見本は旧版ZIP内のFreeType WebAssembly、GJ対応表、検査値を再利用します。バイト列の一致を確認したテーブルに基づく旧版の測定値です。閲覧と梱包に外部サービスは使いません。

Playwrightを使うと、公開サイトでも `python scripts/glyph_lab/check_family_pages.py --site https://moji.sorane.dev` で組見本と3本の記事を操作して検査できます。この指定では手元のフォントや見本ファイルは使いません。トップページのリンクはJavaScriptを実行せずに調べ、見本と記事では外部への通信、読み込みエラー、操作後の表示を検査します。

見本と記事のHTMLに限り、サイトの [`_headers`](../../site/public/_headers) で `Cache-Control: no-transform` を指定します。配布するHTMLと同じ内容を届け、`script-src 'self'` で拒否される[計測用スクリプトの自動挿入](https://developers.cloudflare.com/web-analytics/get-started/)を防ぐためです。

ローカルでは記事の切り替えやZIPの新旧読み込みも検査できます。次は `BunsenMincho-v0.13.0.zip` を `work/named/expanded` の下に展開し、PlaywrightとChromiumを用意した場合です。FirefoxとWebKitは `--browser firefox` または `--browser webkit` で切り替えます。

```sh
sample="$work/expanded/BunsenMincho-v0.13.0"
python "$lab/check_family_pages.py" --articles site/public/bunsen \
  --specimen "$sample/specimen.html" --work "$work" --sources "$sample/MJ/sources.tsv"
node --test site/bunsen-ui.test.mjs
```

### 記事の見本と数値を作り直す

記事には既に見本を収録しています。以下の操作は制作過程を検証する場合だけ必要です。v0.10.0の [Duoの編集用データ](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.10.0/BunsenMincho-Duo-Sources-v0.10.0.zip)、[学習済みモデル](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.10.0/Bunsen-Models-v0.10.0.zip)、[軽量化前のPan-CJK明朝](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.10.0/BunsenMincho-PanCJK-VF-OTC-v0.10.0.zip) を展開します。旧版のOTCの場所は展開先に合わせます。

```sh
plates="$work/plates"
old=/path/to/BunsenMincho-PanCJK-VF.otc
srcdir=/path/to/BunsenMincho-Duo-Sources-v0.10.0
models=/path/to/Bunsen-Models-v0.10.0
python "$lab/family_plates.py" "$work/fonts" "$plates"
python "$lab/family_probes.py" "$srcdir" "$models" "$old" "$work/fonts" "$plates"
python "$lab/family_hints.py" "$work/fonts" "$sample/MJ/sources.tsv" "$plates"
diff -qr site/public/bunsen/plates "$plates"
```

画像や数値の完全な比較には同一の描画ライブラリ、画像エンコーダーを使います。ここではFreeType 2.13.2です。予測を実際に再計算するには [モデルの推論手順](RELEASE.md) で `glyph_motion` をビルドし、`family_probes.py` の引数に `--binary target/release/examples/glyph_motion --device flex` を追加します。WGPU対応ビルドでは `--device wgpu` も使えます。

以前の版を再現するときは、[v0.11.0の原版輪郭の対応付け](COMPACT.md) と [v0.12.0の曲線の削減](PAN_COMPACT.md) に記録された版のツールと名称を使います。

## v0.14.0: JIS X 0213:2004 既定字形・`GSUB jp90`・後方互換PUP

v0.13.0 の4本の OTC（上記の SHA-256 を固定）と手順はそのまま維持し、追加の後処理 [bunsen_jis2013_pup.py](bunsen_jis2013_pup.py) で v0.14.0 を生成します。上流 Rust ビルダー（`moji-kage build-font` / `scripts/build_bunsen_fonts.sh`）にも同じデータ表と `GSUB jp90` 出力を組み込み済みです。

- **JIS X 0213:2004 既定字形**（[jisx0213-default-overrides.json](../../data/jisx0213-default-overrides.json)）: `euc_jis_2004`、IPAmj明朝 006.01、IPAex明朝 004.01、Noto Serif CJK JP、BIZ UD Mincho、GlyphWiki、Unicode IVD 2026-08-03 を用いて全 10,050 漢字を監査し、**122 件**の既定字形差し替えを収録しました（`mji.00602.xlsx` は不使用）。`cmap` Format 14 を全セレクタで再分類するため、旧既定字形を含め全 IVS シーケンスは 100% 維持されます。
- **OpenType `GSUB jp90`**: **160 組**の `SingleSubst` を ASCII 昇順の位置に挿入し、全スクリプト（`DFLT`, `cyrl`, `grek`, `hani`, `kana`, `latn`）に配線します。CSS の `font-variant-east-asian: jis90` 等で JIS X 0208:1990 字形へ切り替えられます。
- **後方互換 PUP**（[backward-compat-pup.json](../../data/backward-compat-pup.json)）:
  - GJ 暫定私用コード **9,420 字**（2026年3月24日告示の追加登記統一文字 245 字 `GJ009176..GJ009420` を含む）は v0.13.0 から引き続き全件 GJ 面に収録済みです。
  - MJ 後方互換 PUP **10,209 字**（`U+101000..U+104295`）を MJ 面に既存 GID 共有（新規グリフ 0）でマッピングしました。
  - 結合文字後方互換 PUP **202 字**（`U+10022A..U+1002F3`）は、Duo では MJ 面の既存 `GSUB ccmp` 合字 GID（新規グリフ 0）へ、KAGE では MJ 面（65,471 グリフ）の空きスロット制約のため GJ 面（9,422 → 9,624 グリフ）へ、KAGE MJ 面自身の OFL `glyf`+`gvar` から IUP 展開・`wght=700` 実座標離隔保証付きでネイティブ合成しました。
  - なお当用フォント Ver.1.001 追加実装対象（298 字中 IVS 付き 68 字）と予備文字の後方互換 PUP は公開資料上では未確認（`mji.00602.csv` にも PUP 列はなし）のため未割当とし、引き続き IVS で利用できます。

```sh
PYTHONPATH=scripts/glyph_lab python scripts/glyph_lab/bunsen_jis2013_pup.py \
  work/issue-133/family/fonts work/jis2013-pup/fonts
PYTHONPATH=scripts/glyph_lab python scripts/glyph_lab/check_jis2013_pup.py \
  work/issue-133/family/fonts work/jis2013-pup/fonts \
  scripts/glyph_lab/samples/jis2013-pup-v0.14.0.json \
  --ots /path/to/ots-sanitize
```
