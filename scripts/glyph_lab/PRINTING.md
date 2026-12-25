# 文選の可変ウェイトとPDF出力

> この記事の書体名とファイル名は検査当時のものです。v0.13.0ではDuoを「文選明朝」、Pan-CJKの2書体を「文選KAGE明朝」「文選KAGEゴシック」と呼びます。[新旧名称の対応と技術記事](FAMILIES.md)

**太さを変えてPDFにする場合、まず同じ文字を300、400、中間値、700で並べ、保存したPDFを開き直してください。** 異体字を扱う場合は、コピーした文字列と元の符号列も比較します。フォント内のヒント、PDFに記録された輪郭、PDFから取り出せる文字列は別々に確認する必要があります。

## v0.13.0での再検査

[改名した4本の検査記録](samples/pdf-v0.13.0.json)には、OTCのハッシュ、10面の書体名、文字列とグリフ番号、PDFの調査結果を収録しています。下表の太さの結果は改名後も同じです。Chrome と書体選択を併用した Pango では、いずれも延べ640字形のすべてで、太さを上げるたびに濃度が増えました。軸だけを指定した Pango では、473と700が640字形すべてで同じ画素列になりました。

Popplerでは30ページすべてで入力どおりの符号列を取り出せました。pypdfでは各方式のMJの4ページずつで、下記の「博」の異体字に変化がありました。印刷に使う文字列はPDFと別に保存してください。[WindowsとmacOSでの検査](FAMILIES.md#osでの書体選択と印刷)も参照してください。

### macOSでのPDFの検査

[Quartzの検査](native/core_text.mm)は、1面につき1字を12ポイントで300、400、473、500、600、700の順に同じページに組み、出力したPDFを576 dpiで描き直します。MJでは「永」、GJで `U+100000`、EXで `U+31350` を使いました。[macOS 15.8.3の結果](samples/native-v0.13.0.json)では新旧20面で濃度の合計が毎段階で増えました。文選明朝の「永」では394,670、437,675、477,537、492,277、560,735、630,166です。以下のLinuxの検査とは対象字も描画方法も異なります。

## 確認した環境

Linuxで文選明朝・文選ゴシック広域軽量版 v0.12.0（MJ・GJ・EX）、文選明朝 Duo v0.11.0の軽量版・画面版（MJ・GJ）を使いました。全10面から各64字形を選び、12ポイントで1面につき1ページ、1行16字、太さごとに4行を配置しました。太さは300、400、473、700の順です。10面に同じ漢字が出ることがあるため、合計は延べ640字形です。

- Chrome Canary 161.0.8217.0では各面を分けた可変TTFを読み込み、CSSの `font-weight` と `font-variation-settings` を指定し、タグ付きPDFを出力しました。
- Pango 1.57.0 と Cairo 1.18.4 ではOTCを直接使いました。試験用のフォントだけを参照する設定で [PangoCairo.show_layout](https://docs.gtk.org/PangoCairo/func.show_layout.html) を使い、ヒントとメトリクスのピクセルへの丸めを無効に指定しました。
- Poppler 26.01.0 の `pdftoppm` で各ページを576dpi、グレースケールで描画し、各字の周囲を含む192×192画素を調べました。1 emが96画素に相当します。すべてのページでフォントの埋め込み、文字への対応表、各字に描画があること、マスの端に触れていないことを確認しました。

## 同じPDF中で太さを混ぜるとき

表は、太さを上げても濃度の合計が増えなかった字数です。最後の列のみ、473と700で全画素が同じになった字数を示します。分母は各列640です。

| 出力方法 | 300→400 | 400→473 | 473→700 | 473と700が同一 |
| --- | ---: | ---: | ---: | ---: |
| Chrome | 0 | 0 | 0 | 0 |
| Pango・軸の指定のみ | 0 | 305 | 640 | 640 |
| Pango・書体選択の太さと軸を併用 | 0 | 0 | 0 | 0 |

例えば広域明朝のMJでは、次のように濃度の合計が変わりました。白を0、黒を255として64字分を合算しています。描画方法によっても値が変わります。

| 出力方法 | 300 | 400 | 473 | 700 |
| --- | ---: | ---: | ---: | ---: |
| Chrome | 38,125,050 | 40,952,714 | 43,633,940 | 53,660,765 |
| Pango・軸の指定のみ | 37,381,300 | 40,218,461 | 40,262,827 | 40,262,827 |
| Pango・書体選択の太さと軸を併用 | 37,381,300 | 40,262,827 | 42,919,771 | 52,880,228 |

Pangoを使うアプリを実装している場合、[書体を選択する太さ](https://docs.gtk.org/Pango/method.FontDescription.set_weight.html)と[可変軸](https://docs.gtk.org/Pango/method.FontDescription.set_variations.html)の両方を指定して比較してください。次は上表で併用した4条件です。中間値473では500のMediumを選択し、軸に473を指定しました。文字としてPDFに記録されます。

```python
from gi.repository import Pango

def for_print(family, weight):
    matched = {300: 300, 400: 400, 473: 500, 700: 700}
    desc = Pango.FontDescription()
    desc.set_family(family)
    desc.set_weight(Pango.Weight(matched[weight]))
    desc.set_variations(f"wght={weight}")
    desc.set_absolute_size(12 * Pango.SCALE)  # Cairo PDF surface with point units
    return desc
```

この結果は上記の環境、出力順、組み方によるものです。別の軸、書体、アプリ、OSで同じ動作になるかは個別の確認が必要です。濃度の増加だけで指定した座標が厳密に再現されたとは判定できません。

## ヒントと異体字

- Duoの軽量版と画面版は、それぞれの出力方法でMJ同士・GJ同士を比較し、対応するページの全画素が一致しました。画面表示の測定結果は [HINTING.md](HINTING.md) にあります。
- 「博」の `U+535A U+E0106` と `U+535A U+E0105` は4つのMJすべてでどの太さでも差がありました。12**ポイント**を576dpiで描くと96実ピクセルです。画面版のヒントで差が消えた12**ピクセル**とは大きさが異なります。
- 文字抽出にはPopplerの `pdftotext -raw` とpypdf 7.4.2の `extract_text()` を使い、間隔や改行用の空白を除外しました。各方式10ページの入力には異体字セレクタが延べ152個あります。Popplerは3方式ともすべての符号列が一致しました。pypdfでは各方式で120個が残り、次の2種類が各16回変わりました。

| 入力 | pypdfでの抽出結果 | 広域版MJの両者のGID | Duo MJの両者のGID |
| --- | --- | ---: | ---: |
| `U+535A U+E0102` | `U+535A` | 9,254 | 9,617 |
| `U+535A U+E010B` | `U+2B9E4` | 59,352 | 59,732 |

どちらも同じグリフを参照する複数の符号列があります。氏名を照合するときは元の文字列を保持し、セレクタを含む符号列も確認してください。今回の比較は紙の印刷品質や人間の判読率を測るものではありません。

## 再現方法

[編集用ソースZIP](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.12.0/Bunsen-PanCJK-Compact-Sources-v0.12.0.zip)の `QA/printing.json` に各面の対象文字、GID、測定値、ページの画素ハッシュ、文字列の差を収録しています。MJでは日本語の例と「博」の異体字を先に選び、残りは符号位置を1つ指定して呼び出せる漢字から、GID順に等間隔に選びました。EXでは同じ漢字範囲、GJでは全9,420字から等間隔に選んでいます。異なるGIDを各面64個ずつ選ぶため、同じ位置の字が別の面で選ばれるとは限りません。

[広域軽量版のビルド環境](PAN_COMPACT.md) に加えて、Chrome、Popplerのコマンド、システムのPython用のPango・Cairoバインディング（[アプリの測定環境](HINTING.md)）が必要です。OTCは [広域版](https://github.com/sorane-dev/moji/releases/tag/bunsen-v0.12.0) と [Duo](https://github.com/sorane-dev/moji/releases/tag/bunsen-v0.11.0) の4本を用います。次の変数には展開したOTCへのパスを指定します。1本だけでも検査できます。

```bash
python -m pip install playwright==1.66.1 pypdf==7.4.2 Pillow==13.0.0
python scripts/glyph_lab/arc_print.py "$MINCHO" "$GOTHIC" "$COMPACT" "$SCREEN" \
    --executable /usr/bin/google-chrome --pango-python /usr/bin/python3 \
    --output printing.json
```

v0.13.0では [4本のOTC](FAMILIES.md#同じファイルを作る) をすべて指定し、`--renamed` を付けます。入力のハッシュ、面と書体名、文字抽出、濃度の変化を検査します。

```sh
python scripts/glyph_lab/arc_print.py work/named/fonts/*.otc --renamed \
    --executable /usr/bin/google-chrome --pango-python /usr/bin/python3 \
    --output pdf-v0.13.0.json
```

プログラムは専用の一時フォルダーでPDFを作り、検査後に削除します。システムのフォント設定は変更しません。`pdf` の下の `chrome` はブラウザ、`axis` は軸のみ、`named` は併用の結果です。`ink` は太さ順の濃度の合計、`nonincreasing` は隣接する太さで濃度が増えなかった字数、`identical` は全画素が一致した字数です。`poppler` と `pypdf` に文字抽出の結果があります。
