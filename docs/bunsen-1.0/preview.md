# 文選ゴシック・文選明朝 校正版 v0.25.0-preview.1

[配布ページ](https://github.com/sorane-dev/moji/releases/tag/bunsen-v0.25.0-preview.1) ・ [安定版 v0.24.0](https://github.com/sorane-dev/moji/releases/tag/bunsen-v0.24.0) ・ [1.0 の計画と残課題](../bunsen-1.0.md)

本文中の太さと白抜きを比べるための校正版。ゴシックは IPAexゴシックの基本ウェイトに合わせた **Regular 400** に絞り、全 70,984 グリフを残した。明朝通常版は **300〜700、既定 400** の可変のまま、9 字形の線の動きを直した。公開サイトの監査画面は引き続き v0.24.0 用。

## 試し方

1. [字形確認表の ZIP](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.25.0-preview.1/BunsenReview-v0.25.0-preview.1.zip) を展開し、`review.html` をブラウザーで開く。フォントのインストールは不要。画像のクリックで拡大できる。判定やメモは端末内に残るので、ファイルを移動する前に「JSON を保存」で書き出す。
2. 手元の文書で組む場合は [ゴシック](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.25.0-preview.1/BunsenGothicPreview-v0.25.0-preview.1.zip) または [明朝](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.25.0-preview.1/BunsenMinchoPreview-v0.25.0-preview.1.zip) の ZIP を展開し、中の OTC をインストールする。安定版を残し、文書の複製で「文選ゴシック 校正版」または「文選明朝 校正版」を指定する。行政事務標準文字の私用符号には「校正版 GJ面」を指定する。
3. 人名の書き分け、小さい字の白抜き、縦書きの「ㇷ゚」、本文と GJ 面を交ぜたときの濃さを比べる。ゴシックはアプリの擬似太字を切る。太さ 300 や 700 を使う文書には v0.24.0 のゴシックを使う。

確認表は v0.24.0 と個別の試作を画像で比較する。表中の SHA-256 は画像の元になったファイルのもの。以下の OTC は試作の変更を統合し、安定版との名前の衝突を避けるために `name` と `head` を更新した。英語名は `Bunsen Gothic Preview` と `Bunsen Mincho Preview`。GJ 面には ` GJ Face` が付く。

| 校正版 OTC | バイト数 | SHA-256 |
| --- | ---: | --- |
| BunsenGothicPreview-Regular.otc | 33,874,984 | `97b87e5204aef6f8ec586c3373abd9b64bb585aba1bb33413dd74ebaa738143b` |
| BunsenMinchoPreview-VF.otc | 72,383,556 | `b4683bcd62a5ad9b038cd7cda5f0573c539a01cdcfe1be3795c9f1dc80031013` |

ゴシックの本体は v0.24.0 比 57.1% 減。各 ZIP には原版、差し替え手順、出典表、各面の通知とライセンス、分割用の Python コード、検査記録を収録した。MJ 面は IPA フォントライセンス v1.0、GJ 面は SIL OFL 1.1。監査用 WOFF2 にも各面の条件が適用される。ゴシックの旧版までの編集データは [v0.24.0 のソース ZIP](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.24.0/BunsenGothic-Sources-v0.24.0.zip) を参照。

## 変更と検証

- **ゴシック**　既定値 400 の輪郭と送りを保って可変表を除去。MJ 面で [8 件の IVS](../../scripts/glyph_lab/duo_ivs.py) を既存のグリフに対応させた。MJ 61,360、GJ 9,624 グリフ。画の修正は次の校正から。[最初の 15 字形](../bunsen-1.0.md) を優先する。
- **両書体**　MJ 面で 76,474 入力列の対応が一致。結合文字 202 組を私用符号と横・縦とも照合した。`U+31F7 U+309A` と `U+100242` は縦書きでいずれも GID 1908 を選び、1 字分進む。標準の太さで従来の入力を比較し、予定した縦組み以外の組版差はなかった。
- **明朝**　MJ 61,360、GJ 9,422 グリフ。MJ の [9 字形の移動量](mincho-motion-trial.tsv) を補正。400 の輪郭を維持した。FreeType で全グリフを整数 401 段階、補正 9 字形を正規化座標 131,073 段階で再検査し、新しい接触と輪郭の向きの変化は 0。整数検査の記録が安定版から変わったのは対象 9 字形だけ。小数ウェイトの残り 101 字形は未判定の候補で、[白抜き 18 字形](mincho-counters.tsv) と合わせて確認する。
- **Linux**　Pango で両書体の行政事務標準文字 9,420 字の面選択を照合。Chrome で 4 本の WOFF2 の読み込み、IVS、縦組み、GJ 面選択を確認した。明朝 MJ の WOFF2 は展開後 62,205,200 バイト。手元の OTS 8.2.1 と libwoff2 の既定上限 30 MiB で展開に失敗し、上限 70 MiB で展開した SFNT は OTS に合格した。[検査条件](baseline.md) も参照。
- **Windows・macOS**　[GitHub Actions の検査記録](https://github.com/sorane-dev/moji/actions/runs/52390389993)。各環境で上表と同じハッシュの OTC を再構築し、安定版と校正版の 8 面を同時に読み込む。英語名と日本語名、横書きと縦書き、固定 400 または可変 6 段階の組み合わせで各環境 812 件を検査する。アプリ固有の書体選択や実際の紙への出力は引き続き校正が必要。

## 再現する

タグ `bunsen-v0.25.0-preview.1` のリポジトリ直下で、Bash、GitHub CLI、Python 3.12 を使う。以下のコマンドは安定版 ZIP 2 本だけから、校正版のフォント ZIP 2 本を再作成する。ビルドでは入力 ZIP と OTC、統合した試作の SHA-256 を照合する。

```bash
set -euo pipefail
mkdir -p work
p="$(mktemp -d "$PWD/work/bunsen-preview.XXXXXX")"
gh release download bunsen-v0.24.0 -R sorane-dev/moji -D "$p" \
  -p BunsenGothic-v0.24.0.zip -p BunsenMincho-v0.24.0.zip
python3.12 -m venv "$p/venv"
py="$p/venv/bin/python"
lab=scripts/glyph_lab
"$py" -m pip install -r "$lab/requirements-replay.txt"
"$py" "$lab/bunsen_preview.py" "$p" "$p/desktop"
(cd "$p/desktop" && sha256sum -c SHA256SUMS.txt)
```

Web 用の 4 面と確認表を含む配布一式を再梱包する場合は、上のシェルで続けて実行する。確認表は公開した画像入り HTML のハッシュを照合して使う。画像の再生成はこの手順に含まない。ZIP の圧縮結果は zlib の版に依存し得るため、展開した OTC のハッシュも上表と照合する。

```bash
tag=bunsen-v0.25.0-preview.1
review=BunsenReview-v0.25.0-preview.1
gh release download "$tag" -R sorane-dev/moji -D "$p" \
  -p "$review.zip" -p SHA256SUMS.txt
(cd "$p" && grep "  $review.zip$" SHA256SUMS.txt | sha256sum -c -)
unzip -p "$p/$review.zip" "$review/review.html" > "$p/review.html"
"$py" "$lab/bunsen_preview.py" "$p" "$p/full" --web --review "$p/review.html"
(cd "$p/full" && sha256sum -c ../SHA256SUMS.txt)
```

[元データと小数ウェイトの検査](baseline.md) と [校正版の生成コード](../../scripts/glyph_lab/bunsen_preview.py) を参照。Windows と macOS は [ネイティブ検査](../../.github/workflows/bunsen-native.yml) の `preview_025` を有効にすると、安定版と校正版を同時に読み込んで確認できる。
