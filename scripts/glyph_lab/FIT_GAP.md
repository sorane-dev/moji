# 文選明朝の字形とヒントを比較する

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
