# 検査と再現

## ビルドと照合を分ける

リポジトリのルートから実行。初回の固定入力の取得にネットワーク、配布物の検証に `sha256sum`・`unzip`、行政文字リストの抽出に `pdftotext` を使う。Python 3.12 の依存関係は `scripts/glyph_lab/requirements-replay.txt` に従う。`BUNSEN_PYTHON` を指定する場合は同じ依存版を使う。既存の正常版を保ち、新しい出力先を作る。

```bash
work=work/bunsen-mincho-ofl
mkdir -p "$work"
run=$(mktemp -d "$work/candidate.XXXXXXXX")
bash scripts/build_bunsen_mincho_ofl.sh "$work/inputs" "$run/dist"
bash scripts/build_bunsen_mincho_inspection.sh --jobs 4 \
  "$work/inputs" "$run/dist" "$work/references" "$run/proof"
```

- フォントだけのビルドと、完成ファイルを開いて行う検証でキャッシュを分ける。検証サイトは `$run/proof/index.html`、行政文字の由来は `registry.tsv`、集計は `coverage.json`。試作004の明朝の再現物があるときだけ、検証コマンドの先頭オプションに `--study "$study004"` を付けると差し替え前の由来も照合できる。
- 部品修正中は検証に `--scan-only` を付け、別の新しい出力先を指定する。サイトの組版を省き、`data/structure.tsv`、`data/quality.js`、`data/screen-info.json` が得られる。同じ参照キャッシュなら変更のある図形だけ描画し直す。`--fresh` で測定結果のキャッシュを読まずに照合できる。新しいフォントや規則で古い結果の貼り替えをしない。
- `structure.tsv` の `class_rank` は区分内の順位、`priority` は最も大きい検査値、`overall_priority` と `local_priority` はそれぞれ全体と局所の最大。`first` は優先確認、`review` は通常確認、`separate` は変体仮名など。優先度1以上を候補、1.5以上を優先とする。閾値周辺では丸め表示より `review` 欄を優先する。`focus_x/y/w/h` は余白付き正規化画像での領域。枠は一つの主要な差を指す。
- 表示条件はヒント・ビットマップなし、160 px/em、インク領域を112角、閾値116、周囲4ピクセル。外接矩形の正規化で位置ずれは消えるので、ベースライン、左右の余白、字面の大きさは実寸の図版も見る。GJは追加明朝、MJはIPAmjを原字とし、KAGEを補助に使う。点とウロコ、部品の接触、崩し字は特に誤検出が起きる。

## 検証

```bash
export PYTHONPATH="$PWD/scripts/glyph_lab"
uv run --no-project --python 3.12 --with-requirements scripts/glyph_lab/requirements-replay.txt \
  python -m unittest scripts/glyph_lab/test_noto_mincho.py \
    scripts/glyph_lab/test_mincho_{inspection,quickproof,components,civic}.py
node --test site/mincho-inspection.test.mjs
```

- 検出法を変えたら、同じ入力で `--fresh` と並列数違いの再実行を行う。`cmp` で構造表と表示用データを比較し、件数、検出理由、再計測件数、時間、環境を記録。全字をただ通すだけでなく、既知の誤りの検出、修正後の解消、別の未調整例、および既知の正例が候補に出ないことを確認する。母集団の誤字率は全件正解データなしには分からない。
- 出力の `SHA256SUMS.txt`、`QA.json`、各面の `ots-sanitize`、HarfBuzzの通常・縦・異体字・結合入力、意図した空白、輪郭の穴・向き・接触・突出、異体字の潰れを確認する。再ビルドでフォントとZIPを照合する。
- 試作004の固定版がある場合は同じPython環境から `python -m noto_bunsen.mincho.screen "$study004" "$font" "$run/pixels" --jobs 4` を実行。`$font` は書き出したOTC。グレースケールの同形化、指定位置の二値化で増えた同形化、その他の位相での残りを分ける。閾値を緩めて通さない。
- 配布するフォント、ローカル検証サイト、校正票は別々に扱う。フォントのアーカイブへ原字フォント、原字図版、個人メモを加えない。サイトはファイル直開きとHTTP、狭い画面でも確認し、GID全列挙とTSVの往復を試す。
