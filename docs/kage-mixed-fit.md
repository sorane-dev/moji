# 明朝体を保つ補正と筆跡補正の全件比較

[公開比較画面](https://moji.sorane.dev/fit-gap/mixed/) の 2026-12-14.1。評価対象は [前回の固定入力](kage-milestone.md) と同じ 70,204 件。うち空白 1 件を平均から除いた。選択版はフォント用の試作。標準 KAGE の文字列と人による判定は維持した。

## 何を選んだか

- 漢字では画の位置や太さを調整し、明朝体の描画に戻す。異体字セレクタ付きも展開済みの画を使う。65 画以上の 12 件にも適用し、11 件で改善、1 件で標準を維持した。
- GJ のうち資料に記載のある変体仮名 7 件と目視で抽出した崩し字候補 154 件、MJ 変体仮名 286 件だけで筆跡補正を試す。GJ の承認済み 9 件では承認された描画を固定した。記号等では位置と等方拡大率を調整した。
- 128px で黒の連結成分数と閉じた白地の数について、それぞれ原字との隔たりが標準以下の案を残す。原字との 256px 二値 IoU が上がるときに採用し、通常の調整で採用案がない場合に部分的な調整を試す。Noto は選択に使わない。

## 結果

主参照は IPAmj 明朝または追加文字行政事務標準明朝。原版が描けなかった GJ 33 件も標準と選択版の比較に含めた。

| 対象 | 件数 | 標準 | 選択版 |
| --- | ---: | ---: | ---: |
| 主参照全体 | 70,203 | 0.51695 | 0.75652 |
| JIS X 0213 全体 | 11,193 | 0.51041 | 0.75339 |
| JIS 漢字 | 10,050 | 0.53680 | 0.78373 |
| 異体字セレクタ付き | 6,236 | 0.51025 | 0.75684 |
| MJ 変体仮名 | 286 | 0.44252 | 0.72785 |
| GJ 全体 | 9,420 | 0.60169 | 0.79368 |
| GJ 変体仮名（記載あり） | 7 | 0.36905 | 0.98298 |
| GJ 崩し字候補 | 154 | 0.69976 | 0.97968 |
| Noto 対応全体（Noto 比） | 26,765 | 0.48660 | 0.51602 |
| JIS X 0213（Noto 比） | 11,036 | 0.48465 | 0.51958 |

5 方式共通の 70,170 件で、原版 0.48201、@kurgm 版 0.48201、標準 0.51679、前回の筆跡補正 0.88391、選択版 0.75645。原字との重なりは筆跡補正が上回る。JIS 漢字の横画 21,844 箇所で、画の中心位置の標準偏差は平均で原字 0.049px、標準 0.074px、前回 0.142px、選択版 0.058px。はね周辺の IoU は標準 0.603、前回 0.831、選択版 0.678。直線の安定性と端部の一致には両立の余地がある。

主参照では選択条件により 65,700 件で改善、4,503 件で同点。構造差が残る件数は 45,285 から 34,148 に減った。異体字が基底文字と同一画像になった 4 組は原字でも同一。異体字での追加・削除画素の符号を含めた IoU は 0.15641 から 0.34847。字形の正しさには個別の確認が必要。

Noto 比は 16,854 件改善、8,286 件低下、1,625 件同点。主参照の縮小時の濃度 IoU は 16px で 0.64367 → 0.80941（110 件低下）、24px で 0.58210 → 0.78513（52 件低下）、48px で 0.53298 → 0.76369（23 件低下）。実際のフォントのヒンティングや組版の評価は別途必要。

## 公開データ

公開ページの原字と標準の画像は公開中の Fit-Gap から名前・文字列・GID・参照名を照合して取得するため、評価時と定義が異なる場合がある。選択版の画像と全方式の採点は固定。ローカル版では全 7 列を同じ時点の入力から再現できる。

GJ カタログの render_snapshot に評価版、render_fit に現行の定義と対応する 2,706 件の採点を記録した。GJ001808、GJ002662、GJ006030 は GlyphWiki の定義が優先されるため applies_to_item を false とした。既存の quality と reviewer_status は標準 KAGE に対するもの。

## 追試

前回の実行先を BEFORE、新しい空の出力先を OUT とする。依存関係、書体、原版と派生版の実行環境は前回と同じ。Python には Pillow も必要。APPROVALS は 9 件の承認を含むローカルの approved.json（SHA-256 5236480a95a84eb73d2c126dc9ca0b819b86eb65947491586aae6f02406309e5）。画像や承認データの公開先への転送は行わない。

```sh
m=scripts/milestone
python "$m/corpus.py" "$BEFORE" "$APPROVALS" "$OUT"
KAGE_ORIGINAL="$KAGE_SRC" node "$m/reference.cjs" "$OUT"
KAGE_ORIGINAL='' node "$m/reference.cjs" "$OUT"
cargo run --release --locked -p moji-kage-ai-cli --bin moji-kage-ai -- render-milestone \
  --mixed --root "$OUT" --ipamj "$FONTS/ipamjm.ttf" --acgjm "$ACGJM" \
  --noto "$FONTS/NotoSerifCJKjp-Regular.otf" --hentaigana "$BEFORE/kana.ttf"
cargo run --release --locked -p moji-kage-ai-cli --example fit_landmarks -- "$OUT"
python "$m/mixed.py" "$OUT" "$BEFORE"
python "$m/details.py" "$OUT"
python "$m/plates.py" "$OUT"
python "$m/variants.py" "$OUT"
python "$m/snapshot.py" "$OUT"
python "$m/catalog.py" "$OUT" crates/moji-kage-editor/public "$OUT/catalog"
python -m unittest discover -s "$m"
```

OUT/site/index.html は 256px の全方式、OUT/public は公開用の 128px プレビュー。OUT/site/comparison.csv に全件、variants.csv に異体字の画素差、summary.json に各集団の共通集合と 2 方式の集計を出力する。
