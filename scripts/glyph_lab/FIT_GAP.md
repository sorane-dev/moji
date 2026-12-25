# 文選明朝の字形とヒントを比較する

> この記事の書体名とファイル名は検査当時のものです。v0.13.0ではDuoを「文選明朝」、Pan-CJKの2書体を「文選KAGE明朝」「文選KAGEゴシック」と呼びます。[新旧名称の対応と技術記事](FAMILIES.md)

同じ文字、同じ太さ、同じ実ピクセル数で公開版を比較するローカル用の画面。システムフォントの登録は不要。カードは拡大でき、例文は指定した実ピクセル数で読める。太さは 300〜700 の全整数値を指定できる。検索欄には漢字、異体字セレクタ付きの文字、MJ・GJ番号、U+表記を入力できる。

| パス | 収録行数 | 比較対象 | 1 em の実ピクセル数 |
| --- | ---: | --- | --- |
| `fit-gap/compare/` | 75,309 | v0.10.0 Duo、v0.10.0 Pan-CJK、v0.9.0 の旧KAGE版 | 24、128 |
| `fit-gap/compact/` | 70,769 | v0.11.0 軽量版、v0.10.0 Duo、v0.11.0 画面版 | 16、24、32、128 |

原字はIPAmj明朝 006.01、追加文字行政事務標準明朝 20260818。原字のウェイトは固定。MJ・GJを収録し、EXは比較対象外。空白等を除く。異なるGID体系は符号位置とIVS、縦組み置換で照合し、片側にしかないグリフも区別する。現行版同士のGJが一致するのは元データが同じため。旧版との比較で差が出る。

- ヒントの確認には `compact/?id=GJ000557&w=473&px=24&version=old` が使える。原字と軽量版はヒントを切り、画面版は元の命令を有効にして自動ヒントを切る。400も軸を明示する。環境ごとの自動ヒント、液晶サブピクセルやOS固有の処理は再現しない。
- 濃度を使ったIoUは画素ごとの小さい値の総和を大きい値の総和で割る。内白は濃度128未満で外につながらない上下左右の連結領域。画線の間隔や読みやすさを調べる手がかりにする。高得点でも細い線が欠ける場合がある。本文は描画位置を揃えた字形の見本で、複雑な組版の評価には向かない。
- 表の全件集計は各ウェイトの計測値を読み、拡大図と例文は実OTCの必要な範囲だけを読み、FreeType 2.13.2 のWASMで描画する。文字が欠けたときの代替フォントは使わない。

## 再計算

Linux x86-64、Python 3.12、fontTools 4.69.1、numpy 2.5、freetype-py 2.5、G++ と OpenMP、pkg-config、Node 26、Clang 21、WASIのlibcとコンパイラランタイムを使用。ネイティブとPythonで読み込むFreeTypeも2.13.2に揃える。WASM用の `freetype-2.13.2.tar.xz` の SHA-256 は `12991c4e55c506dd7f9b765933e62fd2be2e06d421505d7950a132e4f1bb484d`。スカラー版での二次曲線の分割方式をネイティブ側と揃える変更を `build_fit_raster.sh` に記録した。

`FONTS` に次の7ファイルを置く。ファイル名を合わせるシンボリックリンクも使える。フォントのハッシュは `fit_roster.py` と `fit_compact.py` に固定している。

| 名前 | ファイル |
| --- | --- |
| `ipamjm.ttf`、`acgjm.ttf` | 上記の原字 |
| `prior.otc` | 文選明朝 v0.9.0 Pan-CJK VF |
| `pan.otc`、`duo.otc` | v0.10.0 の明朝 Pan-CJK VF と明朝 Duo VF |
| `compact.otc`、`screen.otc` | [v0.11.0](COMPACT.md) の明朝 Duo Compact VF と Screen VF |

`AUDIT` は既存の明朝フィットギャップの `data` ディレクトリ。`index.tsv` と `meta.json` を参照する。`FREETYPE` は展開したソース。`WORK` は十分な空き容量のある専用の作業ディレクトリで、生成物だけで約6 GiB。コマンドはリポジトリ直下で実行する。

```bash
lab=scripts/glyph_lab
# Ubuntuのwasi-libc, libclang-rt-21-dev-wasm32, lld-21を使う例
export CC=clang-21 WASI_SYSROOT=/usr
export WASI_RUNTIME=/usr/lib/llvm-21/lib/clang/21/lib/wasi
export WASI_LD=/usr/lib/llvm-21/bin/wasm-ld
python "$lab/build_fit_study.py" "$FONTS" "$AUDIT" "$FREETYPE" "$WORK" --jobs 7
```

途中で止めたら同じソース・入力・作業先で再実行できる。フォントと測定プログラムが変わったら新しい作業先を使う。各画面について全サイズ・全整数値のレコード、400での一致条件を検査し、300、400、473、700 で全行のネイティブとWASMの描画結果を照合する。

## 手元で開く

専用の一時ディレクトリに `fit-gap/compare` と `fit-gap/compact` を配置する。計測値とページ分割したフォントを含むためローカル限定で扱う。`WORK/tools` には入力ファイルへのリンクもある。作業先全体を配信しない。

```bash
web=$(mktemp -d)
mkdir -p "$web/fit-gap"
ln -s "$(realpath "$WORK/compare")" "$web/fit-gap/compare"
ln -s "$(realpath "$WORK/compact")" "$web/fit-gap/compact"
python -m http.server 8733 --bind 127.0.0.1 --directory "$web"
```

ブラウザで [比較](http://127.0.0.1:8733/fit-gap/compare/) または [ヒントの確認](http://127.0.0.1:8733/fit-gap/compact/?id=GJ000557&w=473&px=24&version=old) を開く。既存の一覧に戻るには同じサーバーに `fit-gap/index.html` と `fit-gap/data` も置く。両画面の検証後、ローカルの `data/meta.json` に `"fit_compare": {"version": 1, "compact": true}` を加えると一覧と詳細から移動できる。

動作確認には Playwright と Chromium を使う。

```bash
python scripts/glyph_lab/check_fit_browser.py http://127.0.0.1:8733/fit-gap/ --executable /usr/bin/google-chrome
```

## 広域軽量版の画面

[v0.12.0](PAN_COMPACT.md) からはフォントZIPの `specimen.html` でも比較できる。ファイルを直接開き、同梱のOTCを指定するだけでよい。別のフォントは必要になったときに選択する。読み込んだOTCは送信されない。

| やりたいこと | 選ぶファイル | 操作 |
| --- | --- | --- |
| 広域版の差を確認 | 同じ書体の v0.12.0 と v0.10.0 Pan-CJK 可変OTC | 「旧版と比較」。太さを変えると両方が変わる |
| 明朝とゴシックの見比べ | v0.12.0 の2本 | 書体を切り替える。GJは両書体とも番号で選べる |
| 自動ヒントの効果 | v0.12.0 または v0.11.0 の1本 | 「自動ヒントを比較」からNormalまたはLightを選ぶ |
| 原版の命令による変化 | v0.11.0 Duo 画面版 | 「異体字を見分けられるか試す」から「博」の例を選ぶ |

「全字の検査結果から比較する字を選ぶ」では、指定したウェイトと描画サイズで差が大きい字を優先して見られる。GJ全9,420字と先行2,706字は、24と128実ピクセルで太さ300〜700の全整数値を用意した。測定範囲外でも選択した字や本文はその場で描画される。内白や[ヒントの解釈](HINTING.md)も参照。

### 一覧に組み込む

`--serve` はフォントを手元で自動的に選択するためのオプション。元フォントへのシンボリックリンクが作られる。配信用のHTMLには使わない。`BUILD` は2書体の検査済みの出力先で、それぞれの `qa/` に `examples.json` と `specimen.png` が必要。`PUBLIC` には旧OTC、`LEDGER` には元の `sources.tsv` をいずれも `Mincho` と `Gothic` の下に配置する。`DUO` にはv0.11.0の2つのOTCだけを置く。省く場合は `--duo` の指定も省く。

```bash
lab=scripts/glyph_lab
FIT_AUTOFIT=1 bash "$lab/build_fit_raster.sh" "$FREETYPE" "$WORK/extended" \
    "$WORK/proof.wasm" "$(realpath "$lab/arc_raster.c")"
python "$lab/arc_specimen.py" "$BUILD" "$PUBLIC" "$LEDGER" \
    "$web/fit-gap/pan" "$WORK/proof.wasm" --serve --duo "$DUO"
```

「GJ全9,420字の測定値から補正を試す」を使う場合は [HINTING.md](HINTING.md) の `arc_weight_study.py` を3書体とも実行し、`arc_specimen.py` に `--weights weights` を追加する。見本に取り込むのは太さ400での内白のF1。表の数値を押すと選択中のGJ（ほかの字を表示中はGJ005213）と指定の補正方法を比較できる。

`data/meta.json` とゴシック用の `data-gothic/meta.json` に `"pan_proof": {"version": 1}` を加えるとローカルの一覧と詳細から移動できる。GJの番号、本文の文字や異体字セレクタ、太さを引き継ぐ。直接試せるパスは以下のとおり。

- `fit-gap/pan/?style=Mincho&gj=GJ005213&w=473&proof=128&old=1` で明朝の旧版と重ねる。
- `fit-gap/pan/?style=Gothic&gj=GJ000557&w=426&hint=light&px=16&proof=24` でゴシックの自動補正を試す。`px` は本文のCSSピクセル数、`proof` は比較図での実ピクセル数。
- `fit-gap/pan/?style=Duo&example=12` で「博」の例を開く。Duoの軽量版と画面版が必要。
- `fit-gap/pan/?style=Duo&example=12&browser=1` は上記の比較に加えて、ブラウザ自身で描いた「博」の異体字同士と、軽量版と画面版の同じ本文を比較する。ブラウザの画素差とFreeTypeの画素差を別々に確認できる。

以下は公開版とローカル版を同時に検査するコマンド。外部接続の有無、ネイティブ版との画素一致、モバイル幅、表示倍率1.25、2、3の表示と選択位置を確認する。`specimen.html` があるディレクトリに `specimen.png` も置いておく。

```bash
python "$lab/arc_specimen.py" "$BUILD" "$PUBLIC" "$LEDGER" "$WORK/offline" "$WORK/proof.wasm"
cp "$BUILD/Mincho/qa/specimen.png" "$WORK/offline/"
python "$lab/check_arc_browser.py" "$WORK/offline/specimen.html" "$BUILD" "$PUBLIC" \
    "$WORK/browser" --executable /usr/bin/google-chrome --duo "$DUO" \
    --server http://127.0.0.1:8733/fit-gap/pan/
```
