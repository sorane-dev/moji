# 文選明朝 1.0.0-rc.1 と文選ゴシック 0.25.0-preview.2

| 書体 | 入手先 | 形式 | OTC 本体 |
| --- | --- | --- | ---: |
| 文選明朝 通常版 | [RC 1](https://github.com/sorane-dev/moji/releases/tag/bunsen-mincho-v1.0.0-rc.1) | 可変 300〜700、既定 400 | 72,383,272 B |
| 文選ゴシック | [校正版 2](https://github.com/sorane-dev/moji/releases/tag/bunsen-gothic-v0.25.0-preview.2) | 固定 Regular 400 | 33,238,728 B |

どちらもプレリリースです。共通の[校正版 1](preview.md)から再構築し、書体ごとに版を進めました。

**両書体とも [v0.24.0](https://github.com/sorane-dev/moji/releases/tag/bunsen-v0.24.0) と同じ書体名です。** 旧版を残したまま同時に有効にすると、アプリが意図と違う版を使うことがあります。元の文書、比較用 PDF、旧版を保存し、アプリを終了してから、試す書体の旧版だけを無効にします。ZIP を展開して OTC をインストールし、アプリを再起動して版番号を確認してください。戻す場合は逆の順で入れ替えます。

通常は「文選明朝」「文選ゴシック」、行政事務標準文字の私用符号にはそれぞれ「文選明朝 GJ面」「文選ゴシック GJ面」を指定します。**可変ゴシックの細字・太字が必要な文書には v0.24.0 をお使いください。** 固定版で太字を指定すると、アプリによっては擬似太字になります。

## 明朝を RC とした理由

- 校正版 1 とのテーブル差は両面の head と name だけです。既定の輪郭、[9 字形の補正](mincho-motion-trial.tsv)を含む可変データ、文字対応、組版データは同一です。MJ 61,360、GJ 9,422 グリフを整数 401 段階で再検査しました。400 から新たに生じる接触、向きの反転、面積の逆転は検出されませんでした。
- [小数ウェイトの候補 3,046 字形](mincho-rc-sample.txt)を各 131,073 座標で照合しました。[旧版で警告のあった 110 字形](mincho-fractions.tsv)のうち、補正した 9 字形の交差は解消しました。残る 101 字形、計 7,738 座標は FreeType の丸めに伴う警告で、輪郭を直接補間すると再現しません。別の MJ046263 は隣接する曲線の共有端点を有理数で調べ、もう一つの交点がないことを確認しました。
- [白抜きの候補 18 字形](mincho-counters.tsv)は描画位置で結果が変わります。9 位置での警告は 512 px で 107 件、1,024 px で 1 件、1,280 px で 0 件でした。[既定値での接触や従来のメトリクス警告](baseline.md)は継続して区別します。正式版に向けては実際の文書の改行、縦組み、印刷を優先します。

## ゴシックを校正版にとどめた理由

IPAexゴシック 004.01 の基本ウェイトを基準にして、全 70,984 グリフを維持しました。校正版 1 から MJ 面 420、GJ 面 5,277 字形を変更しました。変更外の輪郭、全グリフの送りと縦書きの原点を検査しています。[編集台帳と出典](../../scripts/glyph_lab/bunsen_gothic/proof/README.md)も参照してください。

| 検査 | 校正版 1 | 校正版 2 |
| --- | ---: | ---: |
| JIS 第 1・第 2 水準 6,355 字のうち IPAexゴシックと 8 サイズ全てで描画が一致 | 6,246 | 6,337 |
| [33 字の接続箇所 112 点](gothic-anchors.tsv)を 10 条件で確認したときの不要な接触 | 1,120 | 0 |
| [混植 16 組](gothic-mixed.tsv)での線幅差の最大値（256 px） | 5 px | 0.25 px |
| GJ 9,420 字の黒い画の欠落警告（256 px） | 213 | 22 |
| 同じ 9,420 字の白い部分の欠落・合流警告（256 px） | 436 | 71 |
| 同じ字に黒と白の両方の警告 | 27 | 0 |
| 旧版由来の GJ 5,147 字のうち、位置合わせ前後で同じ部分がつながる字形 | 4,288 | 638 |

JIS はヒントを使わず 12・14・16・20・24・32・64・256 px の画像を照合しました。異体字を保つための差もあります。MJ の異体字 8,267 組と [GJ の類似字 1,735 組](gothic-pairs.tsv)を調べ、通常の比較条件で新しい同形化は検出されませんでした。GJ の組は近い形と過去の試作で問題になった組から選んでいます。全組み合わせではありません。

警告数は誤字数とは異なります。GJ の黒と白の比較には 2026-08-18 版の acgjm を使用しました。256・384・512 px の位置合わせ前後の全 6 条件に残った白の警告は [30 字形](gothic-openings.tsv)です。原字でも外に開く部分があります。旧版由来の 5,147 字では、原字で離れていた黒い部分がつながる組が 14,718 組から 2,702 組に減りました。[対照群 528 字形](gothic-control.tsv)のうち修正に回した 13 字形を除き、515 字形は変更していません。

追記　GJ000255 では右側の開きを意図した離れとして記録し、横画の欠落を見落としていました。GJ000407 は上の囲みとは別に、下の「車」で縦画の突き出しが見つかりました。[文選試作ゴシック 0.006 の比較](study.md#横画と接点を比べる)で修正前後を確認できます。上の数値と配布ファイルは校正版 2 のままです。

今後の重点は、残った接続候補のうち読み分けに影響するもの、小さい文字の二値表示、既存帳票の擬似太字と縦組みです。校正はこの版で一度区切ります。

## 配布物と再現手順

各 ZIP の QA/candidate.json に入力・出力の SHA-256 と検査したテーブルを保存しました。両面の通知・ライセンス、原版と差し替え手順も同梱しています。MJ 面は IPA フォントライセンス v1.0、GJ 面は SIL OFL 1.1 です。WOFF2 は面別の検査用です。明朝 MJ の展開には約 62 MB が必要で、展開上限が 30 MiB のツールでは読み込めません。

| ファイル | SHA-256 |
| --- | --- |
| BunsenMincho-v1.0.0-rc.1.zip | `67925b6cbd82a0d850a91db6302845e2d5f7bed03f361925c813ad12c294ce7f` |
| BunsenMincho-VF.otc | `09a5b2a3504ad04b88c982c9fa02e5aaddc0947a003c2add164a4457220a0607` |
| BunsenGothic-v0.25.0-preview.2.zip | `c601f4d58722ac7440b4e573cafbb717e78a3d22784e9efe82a42578006ea240` |
| BunsenGothic-Regular.otc | `8920f6ad263b7afec1df3034342bccf57f853f7fbffb20a355b1b3b7a702637a` |

どちらのリリースタグでも同じ工程で再現できます。リポジトリ直下で Python 3.12 と GitHub CLI を使います。ビルダーは出力先に新しいディレクトリを必要とします。

```bash
python3.12 -m venv work/candidates-env
source work/candidates-env/bin/activate
python -m pip install -r scripts/glyph_lab/requirements-replay.txt
gh release download bunsen-v0.25.0-preview.1 -R sorane-dev/moji \
  -p 'Bunsen*Preview-v0.25.0-preview.1.zip' -D work/preview-input
python scripts/glyph_lab/bunsen_candidates.py work/preview-input work/candidates --web
(cd work/candidates && sha256sum -c SHA256SUMS.txt)
unzip -q 'work/candidates/Bunsen*.zip' -d work/inspect
```

片方だけ作るときは `--family Mincho` または `--family Gothic` を指定します。独立した字形検査には C++20、OpenMP、pkg-config、FreeType の開発環境と[原字の acgjm.ttf](../sources.md) を用います。acgjm.ttf の SHA-256 は `8e660718fb4480a044f0848a83d718d16cd016b53ada4476e587f328ae39dd85` です。

```bash
python scripts/glyph_lab/check_gothic_proof.py work/preview-input \
  work/inspect/BunsenGothic-*/BunsenGothic-Regular.otc \
  work/acgjm.ttf work/gothic-report --positions sample
python scripts/glyph_lab/check_mincho_fractions.py \
  work/inspect/BunsenMincho-*/BunsenMincho-VF.otc
```

明朝の既知の事例だけを確認するには `--focus` を追加します。ゴシックは `--positions full` で 1 サイズごとの描画位置を 256 から 4,096 に増やせます。Windows と macOS の[書体選択テスト](https://github.com/sorane-dev/moji/actions/runs/52549667149)では旧版と今回の版を別のプロセスに読み込みます。
