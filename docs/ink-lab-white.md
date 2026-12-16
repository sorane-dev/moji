# 白の通り道　鱗を丸くしても、隙間は広がるか

[比較画面を保存する](https://raw.githubusercontent.com/sorane-dev/moji/feat/ink-lab/presets/ink-lab/white.html)　・　[Rust で同じ字を測る](https://github.com/sorane-dev/moji/tree/feat/kage-proof/experiments/white-probe)　・　[一画の校正に戻る](ink-lab-frame.md)

比較画面は HTML を保存してブラウザで開きます。71字の輪郭と計測器が入っています。印を動かすと、その場で再計算します。書体ファイルのインストールも通信も必要ありません。

## 「量」と「𧔫」

「量」の下の「里」を見てください。右足と、その下の横画の鱗は、ほとんど触れています。足先を浅くした案では、隙間を通れる円の直径が全角1,000に対して **2.61 から 18.15** に広がりました。全角128pxなら0.33pxから2.32pxに相当します。KAGE 原稿は同じです。

![文選明朝の標準TTF。右足と鱗の間を通る円が大きくなる](../presets/ink-lab/frame/white-gap.png)

一方、虫偏の「𧔫」U+2752B です。右の囲みの中央、横画の先が右の縦画に迫っています。鱗の形を変えると128pxの印字で警告は消えました。しかし円が通れる幅は標準 TTF で **0.49 のまま**、CFF でも **1.00 のまま**です。どちらもそれぞれの輪郭座標で1単位です。

![鱗の角を落としても最も細い部分は前後とも同じ。TTFで全角の0.049％](../presets/ink-lab/frame/white-touch.png)

この字の原稿 `jmj-047991` をたどると `u2752b-j` の部品 `dkw-00305` の中に `u66f0-04` があります。「曰」の中央の横画は `1:2:0:44:140:146:140`。縦画の中心 `156` より10手前で止める指定です。部品を組んで縮めるとその差は約6.77。肉付けをすると、さらに小さくなります。現行試作で17画目の鱗の最も右にある点は、標準では描き替えの前後とも KAGE 座標の約163.065です。

ここでは空きの大きさが意味を持ちます。同じ資料の「日」`u65e5-j` は横画の末端が `2`、縦画の中心まで届く指定です。この接続を開けたらかえって字形を損ないます。KAGE にある画の役割を残す理由の一つです。

## 見る場所を指定する

1. 「量」を開きます。細部の小さい図には、文字全体での位置と、青い始点が出ます。大きな図の円は通れる最大径です。細い線はその大きさを決めた二つの縁を結びます。
2. 「圛」では外枠が閉じているため、内側の白二点を指定しています。右上の小図を押すと全体に戻ります。「中太」にすると標準で開いた通路が閉じます。
3. 「外まで測る」を選ぶと、任意の白から字の外まで測れます。「二点間を測る」では、始点に続いてもう一点を指定します。指で指定しにくければ左上を原点にした座標を入力できます。
4. 始点や終点が墨に近すぎると、円の大きさはその点で決まります。その場合、途中の隙間の幅は分かりません。点を余白の広いところに移します。
5. 各画面の設定はリンクで再現できます。保存版同士では同じファイルを開き、`#u2752b/Regular/ttf/1/micro/on` のように `#` 以降を付けます。

![「圛」の中の二点。標準で通れる円の直径は0から11.74へ](../presets/ink-lab/frame/white-inside.png)

## どのくらい効いたか

[元の71字の取り方](ink-lab-frame.md#量の足と鱗を別々に判断する)は、標準・128pxで従来案と併用案にあった警告が、描き分けを選び直すと TTF と CFF の双方でなくなった MJ の基本字です。したがって**最初から良くなりそうな字を選んだ追試**です。全巻の改善率や、読者の好みを推定する試験には使えません。71字中に複数の印がある字があり、同じ隙間を通る印もあるため、74か所を独立した74字とは数えません。

| 太さ | 両形式で直径が増えた印 | 増加量の中央値 TTF / CFF | 変更後もほぼ閉じた印 TTF / CFF |
| --- | ---: | ---: | ---: |
| 細字 300 | 67 / 74 | 10.70 / 10.74 | 3 / 3 |
| 標準 400 | 73 / 74 | 11.73 / 11.83 | 0 / 0 |
| 中太 500 | 44 / 74 | 9.17 / 9.12 | 16 / 15 |

- 全角1,000。増減は0.02以上で数えました。中央値には変わらなかった印も含めています。閉じているものと、直径が0.006以下で接触と区別しにくいものを右列にまとめました。中太の「𨭾」は TTF で0、CFFで0.329。描き分けの前後では同じです。
- 標準で全ての印が広がったのは70字。全3ウェイト・両形式で全ての印が広がったのは **40字**。一つの原稿から太さを展開する [#62](https://github.com/sorane-dev/moji/issues/62) では、太さごとの出力を検査する必要があります。
- この71字では、印の通り幅が0.02以上狭まった例はありません。別の位置の白、ほかの字の接続、ヒント適用後の見え方は別に検査します。描き分けを見送った字には従来の輪郭を使います。

### 同じ値をどう確かめたか

元の警告に対応する128pxの白領域を探しました。標準 TTF の変更前後で共通する白に限り、その領域の中で境界から遠い画素を512pxで一つ選び、太さ・形式・前後を通じて同じ始点を使いました。外まで通れないままの4か所には、同じ囲みの内側に終点を置きました。「圛」と「𡈕」の3か所は印字の連結から、「𧔫」の1か所は上下の白を目で確かめて指定しました。

円の直径を増やしていくと、両側から近づいてくる墨がどこかで通路をふさぎます。[エンジンの関数](https://github.com/sorane-dev/moji/blob/feat/kage-proof/crates/moji-kage-engine/src/aperture.rs)では輪郭の辺の組が接する順番に調べ、閉じた輪が二点を隔てる最初の直径を求めます。道が二つあれば最後まで残った方を測ります。連結性の扱いは Cabello と Kerber の [Semi-dynamic connectivity in the plane](https://arxiv.org/abs/1502.03690) を参考にしました。

これとは別に、[輪郭を円弧で太らせる方法](../scripts/inklab/kage_bench/frame/aperture.py)で標準を再計測しました。各形式で選んだ始点から外までの計296件は差が最大0.00944未満、囲み内の二点を結ぶ計16件は0.00551未満です。数値は近似で、微小な隙間を厳密に開閉判定する保証はありません。

[全888件の座標・直径・制約・出力巻のハッシュ](../presets/ink-lab/frame/white.json)　・　[外までの照合用296件](../presets/ink-lab/frame/exterior.json)　・　[測定手順](../scripts/inklab/kage_bench/frame/passages.py)

## 組み込むなら

- **定義生成**では、候補が「日」か「曰」か、横画の終端指定が違うかを先に確認します。原資料が十分大きければ画が接するかを領域ごとに照合できます。低解像度の印字で区別できないときは両案を残します。自動承認はしません。
- **エンジン**では、KAGE 全体の座標は固定したまま、ある横画だけが近くの縦画に寄りすぎた理由を探せます。別々の画の輪郭を渡すと接点の画番号を得られます。どの画のどこを直せばよいかの手掛かりになります。
- **出荷前**には、TTFとCFFの実ファイルを再度測ります。座標を丸める前の改善だけでは不十分です。小サイズは[9〜18pxの試し刷り](ink-lab-proof.md)で確認します。

## 追試

保存版を使う最短の方法は [white-probe の手順](https://github.com/sorane-dev/moji/tree/feat/kage-proof/experiments/white-probe#最初の検査) にあります。以下は全巻から測る場合です。`engine` に `feat/kage-proof` 側のリポジトリの絶対パス、`run` に [試し刷り](https://github.com/sorane-dev/moji/blob/feat/kage-proof/docs/terminal-review.md) の作業ディレクトリ、`dump` に GlyphWiki のダンプを指定します。計測対象は `next` と `press` の巻です。FreeType 本体は2.14.2を使用しました。

```sh
export FRHOME="$run/frame"
export PYTHONPATH="$engine/scripts:$PWD/scripts/inklab"
mkdir -p "$run/white" "$FRHOME/export"
(
  cd "$engine/experiments/white-probe"
  export CARGO_TARGET_DIR="$run/target-white"
  export RUSTFLAGS="--remap-path-prefix=$engine=. --remap-path-prefix=$HOME/.cargo=/cargo --remap-path-prefix=$HOME/.rustup=/rustup --remap-path-prefix=$HOME=/local"
  cargo build --locked --release --bin moji-white-probe
  cargo build --locked --release --lib --target wasm32-unknown-unknown
  cp "$CARGO_TARGET_DIR/release/moji-white-probe" "$run/white/pass"
  cp "$CARGO_TARGET_DIR/wasm32-unknown-unknown/release/moji_white_probe.wasm" "$run/white/measure.wasm"
  cargo metadata --locked --filter-platform wasm32-unknown-unknown --format-version 1 > "$run/white/meta.json"
)
python -m kage_bench.frame.plates
python -m kage_bench.frame.aperture "$FRHOME/export/aperture-press.json" --policy press
python -m kage_bench.frame.passages
python -m kage_bench.frame.white "$engine" "$dump"
for b in chromium firefox webkit
do
  python -m kage_bench.frame.test_white --browser "$b" --out "$FRHOME/white/$b"
done
```

保存版とローカルのサイト版を Chrome・Firefox・WebKit で照合しています。画面は文選明朝の試験出力だけを収録し、比較先のフォントと画像は含みません。[原資料と利用条件](https://github.com/sorane-dev/moji/blob/feat/kage-proof/docs/sources.md)
