# 一画の修正を、フォントにして選び直す

**7字11案のうち、最初に手で確かめたいのは GJ006562 の第14行、終点を 150 から 149 に移す案。** 148.5 も拡大すると同じように白が開く。ところが中太の活字を12pxで見ると、後者では字の上半分まで濃さが大きく変わる。輪郭の拡大だけでは選びにくい。

![縦画の左足を縮める前後のTTF。両案で白が開く。Chromeで中太を12pxにすると右の案は上半分まで変わる。](trial-catalog/gj006562.svg)

[拡大して見る](trial-catalog/gj006562.svg) ・ [11件の原稿差分](trial-catalog/one-stroke.json) ・ [全巻照合とFreeTypeの測定](trial-catalog/table.json) ・ [Chrome](trial-catalog/chromium.json) ・ [Firefox](trial-catalog/firefox.json) ・ [WebKit](trial-catalog/webkit.json)

図の上は実際の標準ウェイトTTFの拡大。下はChromeが描いた中太TTFの12×12画素を濃度のまま表示した。どちらもTTFのヒント命令を付けていない。上6行の各画素について元原稿との濃度差の絶対値を足すと **8 と 1,581**。これは変化の大きさで、可読性の点数ではない。下の先端を動かしても、周辺に応じた太さの補正や、フォント出力時の点列、表示時の画素への配置も変わり得る。Chromeで起きた変化をすべて特定の処理に帰すことはできない。

## まず試す

このブランチのルートで実行する。記録の読み直しと一画の下書きには Python 3.12 の標準ライブラリだけを使う。学習済みモデルや参照フォントの取得は不要。

```sh
python3 scripts/trial_review.py
python3 scripts/trial_review.py --draft GJ006562-3cb48eb5 --out work/terminal/first.json
```

出力の `before` と `studio.kage` が比較する二つの原稿。`url` は同じサーバーの KAGE Studio で開くための相対URLで、原稿はフラグメントに入る。ID は `proof-GJ006562-3cb48eb510`。カタログ、公開パッチ、承認情報は変わらない。`inspect first` は人が先に見る候補。上の「羽」の造形や囲みの足の鋭さは、原図・実寸・前後の文字を見て判断する。

## 消えた箇所がある表示条件の数

| 外字・案の先頭 | 大きな印字で改善した点 | FreeType /200 | Chrome /160 | Firefox /160 | WebKit /160 |
|---|---|---:|---:|---:|---:|
| GJ006562 3cb48eb5 | 明朝3ウェイトで足が離れる | **0** | **0** | **0** | **0** |
| GJ006562 6cd14d81 | 同じ足をさらに0.5短く | 5 | 6 | 4 | 4 |
| GJ006632 23ddbc7b | ゴシックの口、端だけを伸ばす | 11 | 12 | 12 | 12 |
| GJ006632 eee39b9a | 同じ口、画の長さと両端を変える | 23 | 37 | 28 | 28 |
| GJ006127 73e72185 | ゴシックの横画を接続 | 6 | 1 | 5 | 5 |
| GJ006127 f57ad924 | 同じ横画をさらに0.5伸ばす | 8 | 11 | 19 | 19 |
| GJ003737 9f67f7d3 | ゴシックで縦画の付け根が離れる | 5 | 13 | 3 | 3 |
| GJ006613 acd4744e | ゴシックの横画を接続 | 46 | 14 | 12 | 12 |
| GJ006644 02ce4e2b | ゴシックで縦画の両端を変更 | 7 | 16 | 8 | 8 |
| GJ006644 a673e662 | 同じ縦画を移動し両端も変更 | 9 | 16 | 11 | 11 |
| GJ008371 f9cef09b | ゴシックで囲みを閉じる | 10 | 12 | 10 | 10 |

各セルは**元では判別できた参照領域が一つ以上判別できなくなった条件数**。一つの条件は書体・出力設定・サイズの組。複数の濃度や複数の場所で起きても表では1とし、別の場所で戻った点や白は引かない。例えば GJ006562 の 148.5 案では Chrome の消失警告8件が6条件、Firefoxの4件が4条件。各記録では増減を別々に残した。隣の画とつながった場合、点の独立性も失われ得る。

* 明朝の細字・標準・中太とゴシック標準。TTF（ヒントなし、stem-grid）、CFF（auto、none）を9〜18ppemの10サイズで比較した。FreeTypeは各形式のネイティブ描画のほか、命令なしTTFで自動ヒントを許す描画を追加した。
* 参照明朝の256pxの印影から、墨は8近傍、白は4近傍で領域を分ける。白は外につながっていないものだけ。小さくした面積が半画素以上の領域を取り、各画素に0.1画素分以上かかる場所を調べる。印字を64、102、140の3段階で二値化し、その領域だけに対応する成分があるかを元と案で比べた。位置ずれや書体差でも警告が出る。一方でこの方法では拾えない画の曲がり、線質、判読の差もある。
* Linux、FreeType 2.14.2、Playwright 1.66.0、Chrome 161.0.8217.0、Firefox 162.0、WebKit 27.2。実験用の外字フォント全巻をメモリー上で読み、Canvasで横組み、整数原点、画面倍率1、グレースケールで測った。各巻を読み込むたびに256pxで7字の印影も照合した。FirefoxとWebKitはこの環境で墨のハッシュまで一致した。これを独立な支持票とは扱わない。Windows、macOS、実機のSafari、縦組みや異なる倍率は別途検証が要る。

## 定義生成とエンジンの受け持ち

[定義生成後の検査](terminal-review.md#定義生成のあとに行う検査)から、端点探索6案と、印字から推定した部品を使った一画の移植8案が残った。重複を除いて11案。2,709件のカタログで見つかった**局所的に検査できる例**で、全体に対する作字成功率の推定には使えない。

1. `record` が元の検査と追加描画を照合する。一時タイル番号は実験間で重複する。GJ006632では同じ57347が別の二案を指す。図形名と原稿全体のSHA-256を組み合わせる。
2. `prepare` が未承認の専用カタログを作る。同じ外字の二案は別々の巻にする。元の品質点を除き、対象は `needs_review` とする。[部品の版管理 #63](https://github.com/sorane-dev/moji/issues/63) に関しては、カタログに固定された子部品を維持するのがここでの要点。親を公開パッチで置き換えると部品の解決経路まで変わり得る。既存の公開パッチ8件は両方に同じものを適用する。
3. [3ウェイト #62](https://github.com/sorane-dev/moji/issues/62) の[独立実装](https://github.com/sorane-dev/moji/blob/feat/mincho-static-weights/docs/static-weights.md)で、対照・第1巻・第2巻を各16条件、計48本生成。仮符号を変更せず、[TTF・CFF #64](https://github.com/sorane-dev/moji/issues/64)の各条件で元と比較した。32組で各9,422グリフを読み、プログラムの差は第1巻の7字と第2巻の4字に限定された。`cmap`、名前、縦横の送り、対象外のベアリング、共有ヒント設定の一致も検査した。24、192、512pxの各サイズで、対象字の明朝3ウェイトの墨量は全案で細字＜標準＜中太。
4. ヒントを切り、256〜1024pxの8種の大きさ・原点で、同じ接合箇所または同じ種類の重なる領域を確かめる。11案とも狙った改善が両形式に残り、調べた範囲で新規の警告はなかった。そこで [9〜18ppem #65](https://github.com/sorane-dev/moji/issues/65) の観点を加えたのが上表。ゴシックにだけ効く修正が明朝でも安全とは限らない。両書体に共通の原稿を変える前に、ゴシック側の接続処理で解けるか試す余地がある。

## 再測定

[出典とファイルの取得](sources.md)、[検証環境と入力の版](terminal-review.md#検証環境と参照データ)を参照。`CLI62` に [d1d4af9](https://github.com/sorane-dev/moji/commit/d1d4af96b7c098d3685fadb15132fcc4fcc29203) の `moji-kage` 実行ファイルの絶対パスを指定する。原稿や検査コードを読む作業ディレクトリはこのブランチに置いたままにする。`DUMP` は GlyphWiki ダンプ、`ACGJM` は参照明朝のZIP。`python -m playwright install chromium firefox webkit` で各エンジンが利用可能な環境を想定する。今回 Chrome は `--executable /usr/bin/google-chrome` で指定した。

```bash
set -eu
root=work/terminal/trial62
folder="$root/alternatives"
mkdir -p "$root"
cp docs/trial-catalog/one-stroke.json "$root/"
edits="$root/one-stroke.json"
python scripts/trial_catalog.py prepare "$edits" "$folder"
cp "$folder/trials.json" "$root/"
python scripts/trial_catalog.py build "$folder" --cli "$CLI62" --dump "$DUMP" --acgjm "$ACGJM"
python scripts/trial_prints.py "$edits" "$folder" "$ACGJM" "$root/all.json"
python scripts/trial_summary.py "$edits" "$folder" "$root/all.json" "$root/table.json"
for browser in chromium firefox webkit
do
  python scripts/trial_browser.py "$edits" "$folder" "$ACGJM" "$root/table.json" \
    "$root/$browser.json" --engine "$browser" --plates "$root/$browser.npz"
done
python scripts/trial_review.py --input "$root"
python scripts/trial_plate.py "$root" "$root/plate.svg" --evidence "$root"
```

ビルドの中断時、同一入力で完了済みの組は照合してスキップする。入力変更時は新しいディレクトリを使う。`trial_plate.py` は今回と同じ候補が上位に残ったことも確認する。環境差があれば測定記録を先に読む。参照フォント、参照画像、外字全巻は同梱しない。図の字形は文選明朝の試験出力。[利用条件と由来](sources.md)を参照。
