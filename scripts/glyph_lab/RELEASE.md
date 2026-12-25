# 文選 v0.10.0 を使う

> この記事の書体名とファイル名は検査当時のものです。v0.13.0ではDuoを「文選明朝」、Pan-CJKの2書体を「文選KAGE明朝」「文選KAGEゴシック」と呼びます。[新旧名称の対応と技術記事](FAMILIES.md)

二面版に[可変OTCを72.31 MBにした v0.11.0](COMPACT.md) が加わりました。以下にv0.10.0の手順を残します。

[GitHub Release](https://github.com/sorane-dev/moji/releases/tag/bunsen-v0.10.0) には二つの構成があります。IPAmj明朝に近い字形と行政事務標準文字を使う場合は「文選明朝 二面版」を、拡張漢字やゴシック体も必要な場合は「Pan-CJK版」を選びます。

## 文選明朝 二面版

[**二面を一度に入れる OTC版（260 MiB）**](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.10.0/BunsenMincho-Duo-OTC-v0.10.0.zip)　[面ごとに選べる OTF版（260 MiB）](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.10.0/BunsenMincho-Duo-v0.10.0.zip)

どちらもMJ 61,349字形とGJ 9,420字形の組み合わせで、字形と太さは同じです。EXは含みません。

1. ZIPを展開し、`specimen.html` をブラウザで開くと、本文・異体字・GJの見本を5段階の太さで比較できます。通信もインストールも不要です。
2. **OTC版**は `BunsenMincho-Duo-VF.otc`（可変、300〜700）か `BunsenMincho-Duo.otc`（通常、400）のどちらか1本をインストールします。**OTF版**は `MJ/` と `GJ/` から1本ずつ選びます。すでに文選明朝 Pan-CJK v0.10.0 のGJを入れている場合は、OTF版のMJだけを追加できます。同じ面を複数の形式で入れると、書体名が重複します。
3. アプリを再起動し、本文に「文選明朝 二面版 MJ」、代替フォントに「文選明朝 GJ」を選びます。OTCは1ファイルから2書体を登録します。自動で切り替わらないアプリでは、GJ文字の箇所に「文選明朝 GJ」を指定してください。GJの私用符号を含む文書を交換する場合は、相手と対応表をそろえてください。

![可変版OTCだけをPangoに読み込ませ、本文、MJ異体字、GJを1行に組んだ5段階の見本](samples/bunsen-mincho-duo-otc.png)

[標準ウェイトの字形を拡大した見本](samples/bunsen-mincho-duo.png)

| 面 | 指定名 | 表示字形 | 字母と配布条件 |
| --- | --- | ---: | --- |
| MJ | Bunsen Mincho Duo MJ | 61,349 | [IPAmj明朝 006.01](https://moji.or.jp/mojikiban/font/) の派生フォント。IPAフォントライセンスv1.0 |
| GJ | Bunsen Mincho GJ | 9,420 | [追加文字行政事務標準明朝](https://www.digital.go.jp/policies/local_governments/character-specification) の派生フォント。SIL Open Font License 1.1 |

OTC内の両面はテーブルを共有しません。輪郭・文字対応・組版・ライセンス情報を面ごとに保持し、それぞれの利用条件と出典を同梱しています。MJの原版は `MJ/Original/ipamjm00601.zip` に、置き換え方は `MJ/REPLACE.txt` にあります。MJの派生ファイルを再配布する際は、同梱のライセンス第3条を確認してください。[二面版の編集用データ（959 MiB）](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.10.0/BunsenMincho-Duo-Sources-v0.10.0.zip) には追加の開発ファイルも収録しています。

MJは元のグリフ順、字幅、縦組みの原点と文字の対応を維持し、ヒンティングを外して三次曲線で再構成しました。もとの66,055通りの符号列に加え、[IVD 2026-08-03](https://www.unicode.org/ivd/data/2026-08-03/) の Moji_Joho に登録され、元のフォントに対応する字形がある8件を指定できるようにしました。`MJ/Moji_Joho.tsv` の `added` 列で確認できます。これで同コレクション全11,392件を収録します。

### インストールした二面版で試し組みする

[試し組み用HTML](samples/bunsen-mincho-duo-local.html) を保存し、OTCをインストールした端末でブラウザを再起動してから開きます。GitHubではファイル画面右上の「Download raw file」を使ってください。配布ZIP内の `specimen.html` はインストール前に見られる画像見本です。試し組み用HTMLはインストール済みのフォントを使って本文を編集できます。

- 字形を押すと、異体字セレクタを含む文字列を本文に挿入します。可変版は太さを300から700まで1刻みで選べます。
- 「MJ・GJ番号から挿入」で、ZIP内の `MJ/sources.tsv`、`GJ/sources.tsv` を必要に応じて読み込みます。たとえば `GJ009420` は `U+10EF26` です。`MJ059400` のように符号列が複数ある場合は候補を選べます。端末内で処理し、通信は行いません。
- 番号による検索の対象は、対応表で `MJ` または `GJ` と6桁の数字が付いた行です。GJ全9,420件と、符号列を持つMJ 59,129件を挿入できます。符号列のないMJ 32件は番号を指定しても本文には挿入できません。対象外の文字はブラウザの代替書体で表示されることがあります。

LinuxのChromeでは、MJだけを指定した場合、GJの私用符号でGJ面に切り替わりませんでした。ページからインストール済みの両面を使う場合は、CSSに両方のファミリーを明記します。

```css
.bunsen-duo {
  font-family: "Bunsen Mincho Duo MJ", "Bunsen Mincho GJ", serif;
  font-synthesis: none;
  font-weight: 400;
}
```

この指定で通常版と可変版の5段階すべてで、GJの私用符号9,420件をGJ面が担当することを確認しました。可変版のMJ面は約191 MiBあり、検査したChromeのWebフォント読み込み上限（128 MiB）を超えています。この例は端末にインストールしたフォントを利用します。

## Pan-CJK版

各書体にMJ・GJ・EXの3面があります。通常版はRegular 400、可変版の `wght` は300〜700で既定値が400です。メニューにLight、Regular、Medium、SemiBold、Boldを登録しています。デスクトップ版は展開したOTCをインストールし、目的の面を選んでください。

| 書体 | 通常版 | 可変版 | Web用（両方） | 編集用ソース |
| --- | ---: | ---: | ---: | ---: |
| 文選明朝 | [145 MiB](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.10.0/BunsenMincho-PanCJK-OTC-v0.10.0.zip) | [319 MiB](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.10.0/BunsenMincho-PanCJK-VF-OTC-v0.10.0.zip) | [411 MiB](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.10.0/BunsenMincho-PanCJK-WOFF2-v0.10.0.zip) | [709 MiB](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.10.0/BunsenMincho-PanCJK-Sources-v0.10.0.zip) |
| 文選ゴシック | [100 MiB](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.10.0/BunsenGothic-PanCJK-OTC-v0.10.0.zip) | [251 MiB](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.10.0/BunsenGothic-PanCJK-VF-OTC-v0.10.0.zip) | [318 MiB](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.10.0/BunsenGothic-PanCJK-WOFF2-v0.10.0.zip) | [533 MiB](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.10.0/BunsenGothic-PanCJK-Sources-v0.10.0.zip) |

Web用はCSSと分割したWOFF2一式です。各書体とも1ウェイト構成につきMJ 19ファイル、GJ 1ファイル、EX 19ファイルを使用します。通常版と可変版で合計78ファイルです。展開したディレクトリで次を実行して [見本を開きます](http://127.0.0.1:8080/specimen.html)。本文を書き換えたり、縦書きや太さを試したりできます。

```sh
python -m http.server 8080 --bind 127.0.0.1
```

明朝の組み込み例です。ゴシックの場合は `mincho` を `gothic` に置き換えます。

```html
<link rel="stylesheet" href="./bunsen-mincho-pancjk.css">
<p class="bunsen-mincho-pancjk">通常版の本文</p>
<p class="bunsen-mincho-pancjk-vf" style="font-weight:550">可変版の本文</p>
```

各書体で125,895枠のうち、表示字形は125,888、空白は4、欠字表示用の `.notdef` は3です。数には異体字と縦組みの字形を含みます。二面版の表示字形70,769も同じ数え方です。両版とも、GJの私用符号は文書の交換先で同じ対応表が必要です。

| 面 | 文選明朝 | 文選ゴシック |
| --- | --- | --- |
| MJ | v0.9.0のKAGE由来65,466字形。MJ059401はGlyphWikiから再描画 | v0.9.0の38,249字形。MJ059401を再描画し、Noto Sans CJK JPから27,217字形 |
| GJ | 追加文字行政事務標準明朝の9,420字形。先行検証した2,709字を含む | 旧版5,837字形と、明朝からゴシックに変換した3,583字形。このうち5字のにすい・さんずいを同じGJ面の部品で補正 |
| EX | 旧版46,169字形とNoto Serif CJK JPの4,832字形 | 旧版45,718字形とNoto Sans CJK JPの5,283字形 |

Pan-CJK版のフォントはすべて [SIL OFL 1.1](../../OFL.txt) です。IPAmj明朝の輪郭は含みません。個別の出典は `sources.tsv`、上流の著作権表示と予約名は `NOTICE.txt` と `LICENSES/` を参照してください。いずれも独自の改変版です。

## 確認したことと残る課題

- 通常版と可変版の収録内容をHarfBuzzで全符号列について横組みと縦組みで照合し、OpenType SanitizerとFreeTypeでも検査しました。Pan-CJK版で照合した基準はv0.9.0、二面版のMJはIPAmj明朝です。
- 可変版は全表示字形について300〜700の整数401点で、FreeTypeが読んだ輪郭の交差や向きの異常を検査しました。各書体50,481,088点、二面版はGJの共通分を含めて28,378,369点です。登録した5段階で輪郭の黒い面積が増え、24px・128pxで空にならないことも確認しました。整数間の全ての位置や、全アプリでの表示は未検証です。
- 二面版MJの標準ウェイトは、元の字形とのグレースケールIoUの平均が24pxで0.9858、128pxで0.9942でした。128pxで同じに見える異体字の組は元から4組あり、再構成後に新たに同じになった組は0でした。
- GJ明朝9,420字形と追加文字行政事務標準明朝の比較では、24pxの平均IoUが旧版0.6111から0.9893、128pxは0.5756から0.9977になりました。いずれもFreeTypeでヒントなし、同じ原点で比較した値です。字形の忠実度を表す測定で、可読性や公的な適合性は評価しません。
- 400字形のサンプルに基づく別の品質指標 `intrinsic-audit` は、明朝GJで93.45から87.90に下がりました。小さい文字や複雑な文字の読みやすさは引き続き確認が必要です。ゴシック変換3,583字形は、全件照合できる正解のゴシック字母がありません。
- Pan-CJKのMJは同じ親文字に属する16,962組を比較しました。128pxで同じに見える組は明朝49組、ゴシック13組です。`QA/MJ-variants.json` に記録しています。人名の字形が重要な場合は、必要な文字を原資料と照合してください。
- 1刻みで見ると、黒い面積がわずかに減る箇所や、太くしても小サイズで差が出にくい字形があります。`QA/*-weights.json` の `flags` と `review` が該当箇所です。`QA/` には抜き取り検査と比較結果も収録しています。

## 配布物を検証する

二面版のOTCは初回公開後に追加したため、[専用のSHA-256](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.10.0/BunsenMincho-Duo-OTC-v0.10.0.zip.sha256) とZIPを同じディレクトリに保存して検証します。

```sh
sha256sum -c BunsenMincho-Duo-OTC-v0.10.0.zip.sha256
```

初回公開の11個のZIPについては、ZIPと同じ場所に [SHA256SUMS.txt](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.10.0/SHA256SUMS.txt) を置き、ダウンロードしたファイルを検証します。展開後は各ディレクトリ内の `SHA256SUMS.txt` で中身も検証できます。

```sh
sha256sum --ignore-missing -c SHA256SUMS.txt
```

[release-manifest.json](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.10.0/release-manifest.json) はスキーマ2です。`archives` が初回公開の11個のZIP、`fonts` が配布用フォントの一覧、`editions` が書体と面ごとの来歴・検査結果です。`coverage` はPan-CJK版を集計しています。GitHubが自動生成するソースアーカイブには編集用の字母と学習済みモデルは含まれません。

## 二面版のOTCを分離・再生成する

OTCのZIPを展開した場所で実行します。`duo_otc.py` はPython 3.10以降の標準ライブラリだけで動きます。

```sh
python3 duo_otc.py check BunsenMincho-Duo-VF.otc
python3 duo_otc.py split BunsenMincho-Duo.otc --out components
python3 duo_otc.py split BunsenMincho-Duo-VF.otc --out components
python3 duo_otc.py pack components --out rebuilt
cmp BunsenMincho-Duo.otc rebuilt/BunsenMincho-Duo.otc
cmp BunsenMincho-Duo-VF.otc rebuilt/BunsenMincho-Duo-VF.otc
```

通常版だけ欲しい場合は通常版の `split` の後に `pack components --variant regular --out rebuilt` とします。`components/MJ/` と `components/GJ/` に復元されるOTFは個別配布版とバイト単位で一致します。個別OTF版の展開先を `components` の代わりに指定しても生成できます。配布時の4本のOTFのSHA-256を検証するため、編集済みの版や別の字母は取り込みません。

[OpenType Collection仕様](https://learn.microsoft.com/en-us/typography/opentype/spec/otff) に沿って、インデックス0にMJ、1にGJを配置しています。テーブルの位置を示すオフセットだけを変更し、各テーブルの中身を保持します。OTCでは無視される `head.checkSumAdjustment` も元のOTFと同じ値です。ZIP内の `manifest.json` に各面の位置、バイト数、OTFのハッシュと適用ライセンスを記載しています。

## 編集用ソースからフォントを再生成する

ファイル名に `Sources` の付いたZIPを展開してその中で実行します。Python 3.12とfontTools 4.69.1を使います。学習と再ビルドは独立しており、ここではGPUや外部の原資料を用意する必要はありません。

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
```

二面版のOTFを4本生成する場合

```sh
python rebuild.py Duo/MJ --out build
python rebuild.py Mincho/GJ --out build
```

次に、OTC版のZIPに同梱の `duo_otc.py` を使うと、生成した4本のOTFから二面版の通常・可変OTCを作れます。

```sh
python /path/to/BunsenMincho-Duo-OTC-v0.10.0/duo_otc.py pack build --out collections
```

Pan-CJK版の通常・可変OTFとOTCを生成する場合。ゴシックは `Mincho` を `Gothic` に変更します。

```sh
python rebuild_collection.py Mincho --out build
```

`recipe.json` にあるハッシュと一致しない場合は停止します。輪郭を変更した場合は `rebuild.py` または `rebuild_collection.py` の `--edited` を使います。表示名、上流の予約名とライセンスは別途確認してください。通常版と可変版を全3構成で再生成して配布用バイナリとSHA-256が一致することを確認しています。

## 開発・評価用の資産

[学習済みモデル（18 MiB）](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.10.0/Bunsen-Models-v0.10.0.zip) にはBurnのチェックポイント10本、学習パラメータ、損失の履歴と用途を収録しています。探索用の比較モデルも含みます。各実験の入力コーパスは含みません。[実験の概要](README.md) と [MJの試作・学習手順](PAN_MJ.md) を参照してください。

```sh
cargo build --release --locked -p moji-kage-cli --bin moji-kage
cargo build --release --locked -p moji-kage-ai-cli --features moji-kage-ai/wgpu --example glyph_motion
```

### 配布した二面版MJのモデルで推論を確かめる

この節の検査用スクリプトと依存関係はリリース後の補足です。`bunsen-v0.10.0` タグから実行する場合は [リリースブランチ](https://github.com/sorane-dev/moji/tree/release/bunsen-v0.10.0) のコードを使ってください。配布フォントを再ビルドするだけなら前節で完了します。

二面版の `Sources` と `Bunsen-Models` を展開し、次の2つのパスを展開先に合わせます。以下の検査は別の出力を生成して保存済みの推論値と照合し、配布データには書き込みません。Pythonは3.12を使います。

```sh
srcdir=/path/to/BunsenMincho-Duo-Sources-v0.10.0
models=/path/to/Bunsen-Models-v0.10.0
python -m pip install -r scripts/glyph_lab/requirements-replay.txt

# CPU（Burn Flex）
cargo build --release --locked -p moji-kage-ai-cli --example glyph_motion
python scripts/glyph_lab/check_duo_model.py "$srcdir" "$models" --device flex

# GPU（Burn WGPU）。使用可能なディスクリートGPUが必要です。
cargo build --release --locked -p moji-kage-ai-cli --features moji-kage-ai/wgpu --example glyph_motion
python scripts/glyph_lab/check_duo_model.py "$srcdir" "$models" --device wgpu
```

GPU実行時は `--features moji-kage-ai/wgpu` を指定します。`CARGO_TARGET_DIR` を変更している場合は実際の実行ファイルを `--binary` で渡してください。既定では先頭・中央・末尾の3ブロックで492字形、99,910点を照合します。`--all` で全320ブロック、`--starts 0 192` のように192の倍数を指定して一部のブロックを検査できます。検査対象は変位モデルの出力で、その後の輪郭補正は含みません。

入力輪郭、学習済み重み、記録した変位が一致することを検査し、字形IDと頂点の対応を保ったまま、300・500・700の変位の成分ごとに絶対誤差を測ります。座標は推論時の1 emあたり1,000単位で、既定の許容差は0.001です。別の環境で差が大きい場合はFreeTypeの版や計算バックエンドを確認してください。

v0.10.0の公開URLから二面版のフォント、編集用ソース、学習済みモデルを取得し、再ビルドしたOTF 4本のSHA-256を照合しました。さらにRadeon VIIで全320ブロック（61,349字形、15,213,688点）を再計算し、3ウェイトの縦横の変位91,282,128個が保存値と一致しました。CPUでの3ブロックの照合は最大絶対誤差0.000031未満でした。計算環境によって丸めが変わることがあります。[照合記録と使用したファイルのSHA-256](samples/duo-validation.json)

### 公開した二面版から異体字を照合する

同じ環境で、二面版のフォントZIPを展開したフォルダーを渡すと、同梱の原版と可変版を比較できます。学習済みモデルやGPUは不要です。

```sh
python scripts/glyph_lab/check_duo_variants.py /path/to/BunsenMincho-Duo-v0.10.0 \
  --output duo-variants.json
```

同じ親文字を共有する異体字の5,060グループ、11,391字形を対象に、24pxと128pxで5ウェイトを比較します。FreeTypeでの描画結果を原点ごと照合し、可変版で初めて完全に一致した組があれば終了ステータスを失敗にします。印刷物や他の描画系で人が見分けられるかどうかは、この検査では分かりません。

v0.10.0の検証環境では新たに一致した組は0件でした。両サイズ、5ウェイトで原版と同様に同じ表示になった組は次の4組です。文字図形名とIVSは別に維持しています。

| 親文字 | U+E0100 | U+E0101 |
| --- | --- | --- |
| U+43D9 | MJ003782 | MJ003783 |
| U+43E2 | MJ003791 | MJ003792 |
| U+2314D | MJ037624 | MJ037625 |
| U+28119 | MJ050234 | MJ050235 |

### 二面版OTCの全件検査と追加ZIPの生成

[リリースブランチ](https://github.com/sorane-dev/moji/tree/release/bunsen-v0.10.0) で、初回公開の二面版OTFのZIPを展開してから実行します。以下はLinuxでの手順です。Python 3.12の仮想環境に `scripts/glyph_lab/requirements-replay.txt` を導入し、`ots-sanitize` をPATHに置きます。描画見本には別途、システムPythonの `python3-gi`、`python3-cairo`、`python3-gi-cairo`、`gir1.2-pango-1.0` を使用します。

```sh
lab=scripts/glyph_lab
original=/path/to/BunsenMincho-Duo-v0.10.0
work=duo-otc
python "$lab/duo_otc.py" pack "$original" --out "$work/collections"
for variant in regular variable
do
  file=BunsenMincho-Duo.otc
  if [ "$variant" = variable ]; then file=BunsenMincho-Duo-VF.otc; fi
  python "$lab/check_duo_otc.py" "$original" "$work/collections" "$variant" \
    --output "$work/$variant.json"
  /usr/bin/python3 "$lab/duo_otc_specimen.py" "$work/collections/$file" \
    "$work/preview/$variant" --sources "$original/GJ/sources.tsv"
done
python "$lab/package_duo_otc.py" "$original" "$work" "$work/out"
```

`check_duo_otc.py` は両面をOpenType Sanitizerで検証します。通常版と可変版の5ウェイトで、元のOTFとOTCの横組み・縦組みをHarfBuzzで905,820件、全グリフの24px・128px描画をFreeTypeで849,384件照合しました。グリフ番号、送り、配置、描画の差は0件でした。これらは形式を変えても結果を保てたかの比較です。参照書体への近さは前述の評価で確認できます。

`duo_otc_specimen.py` は指定したOTCだけをFontconfigで読み込みます。LinuxのPango 1.57.0で、本文の「明」と「明」の間にGJ全9,420文字を1文字ずつ挟み、欠字なしでMJ→GJ→MJと切り替わることを確認しました。`--system-fonts` で既存のシステムフォントも有効にした環境でも同じ結果でした。別のアプリやOSの自動切り替えは未確認です。

OTCを作るだけなら `pack` で完了します。配布用ZIPの作成は、公開した見本画像とのハッシュ一致を要求します。Pango・Cairo・FreeTypeや描画設定の違いによって画像に差が出ることがあります。

### Linux版Chromeで両面の選択と試し組みを確認する

[試し組み用HTML](samples/bunsen-mincho-duo-local.html) と `check_duo_browser.py` はリリースブランチにあります。展開した二面版OTCのフォルダーを渡します。PlaywrightからシステムのChromeを起動し、そのプロセスだけに一時的なFontconfig設定を渡します。OSにフォントを登録する必要はありません。

```sh
python -m pip install playwright==1.66.1
python scripts/glyph_lab/check_duo_browser.py /path/to/BunsenMincho-Duo-OTC-v0.10.0 \
  browser-proof --executable /usr/bin/google-chrome
```

両面の `sources.tsv` と画面上の候補が一致することを各番号について検査します。`browser-proof/chromium.json` に、MJだけを指定した場合と両面を指定した場合の使用フォントとグリフ数を保存します。可変版のMJ・GJそれぞれで、見本字形の5段階の描画が異なることと、400の描画が通常版に一致することも検査します。

### 原資料を用いた作業

以下は原資料から作業した開発者向けの流れです。実験用の原資料、作業ディレクトリと照合記録が別途必要です。配布済みソースからの再生成は前節のみで完結します。

1. 明朝・ゴシックの採用候補は `pan_master.py` で由来とダイジェストを照合し、各面を `pan_publish.py` でコンパイルします。ゴシックの補正は `pan_gothic_direct.py` と `pan_gj_radicals.py` です。通常版と可変版ごとに `moji-kage pack-otc` でMJ・GJ・EXの順にまとめます。
2. 独立した二面版MJは `duo_master.py` の `setup`、`trace`、`weights` から開始します。ウェイト推定には `lab2/motion/projected/epoch-026.bpk` を使い、`pan_axis.py` と `pan_repair.py` で変位を検査・調整します。`duo_compile.py` の `layout` が異体字指定と組版情報を準備し、`compile` がOTFを生成します。
3. `pan_certify.py` で各面の通常版と可変版を検査します。二面版MJは初回の検査を `initial-check/Duo/MJ` に保存し、`duo_fix.py` で交差が検出された29字を補正しました。再コンパイル後に `checked/Duo/MJ` へ全件再検査し、`duo_regression.py` で差分の範囲を検証します。
4. `pan_release_qa.py` が従来版・参照書体との比較、書体名、ライセンス表記、組版、OTS検査と抜き取り評価を実行します。`pan_webfonts.py` で分割配信し、`pan_browser.py` でCSSとWOFF2の全組を確認します。二面版のオフライン見本は `duo_specimen.py` から生成します。
5. `pan_sources.py`、`pan_bundle.py` と `pan_models.py` が配布物を作成し、`pan_release_manifest.py` が全ZIPを再度読み、ハッシュ、面の組み合わせ、出典ファイル、コンパイラ、モデルと配布物の対応を検査します。

最終段階の実行例です。`src` には作業済みの `switch-book`、`stage` には `masters`、`compiled`、`checked` などがあるリリース作業場所を指定します。`cli`、`ots`、`oldvf` はビルド済みの `moji-kage`、`ots-sanitize`、旧版明朝の可変OTCです。GJの照合に先立って明朝を検査します。

```sh
lab=scripts/glyph_lab
for style in Mincho Gothic Duo
do
  python "$lab/pan_release_qa.py" "$src" "$stage" "$cli" "$ots" "$style" --baseline "$oldvf"
done
for style in Mincho Gothic
do
  python "$lab/pan_webfonts.py" "$stage/compiled" "$stage/web" "$cli" "$style"
done
python "$lab/pan_browser.py" "$stage/web"
mkdir -p "$stage/web/Duo"
python "$lab/duo_specimen.py" "$stage" "$stage/web/Duo/specimen.html"
for style in Mincho Gothic Duo
do
  python "$lab/pan_sources.py" "$src" "$stage" "$style"
  python "$lab/pan_bundle.py" "$src" "$stage" "$style"
done
python "$lab/pan_models.py" "$src" "$stage"
python "$lab/pan_release_manifest.py" "$stage/out" \
  --previous "$src/source/release-manifest.json" --commit "$(git rev-parse HEAD)"
```

GitHubの公開物全15件を照合する場合、`$stage/out` に初回公開の11個のZIPと `release-manifest.json`、`SHA256SUMS.txt` を置きます。`$work/out` には上記の二面版OTCのZIPと専用の `.zip.sha256` を置きます。OTCから復元したOTFのSHA-256を初回公開の記録とも照合します。

```sh
gh api repos/sorane-dev/moji/releases/tags/bunsen-v0.10.0 > "$stage/github-release.json"
python "$lab/pan_release_manifest.py" "$stage/out" --supplement "$work/out" --remote "$stage/github-release.json"
```
