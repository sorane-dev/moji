# KAGE 校正室　原稿を直すか、描画で補うか

**最初に取り込む価値が高いのは、生成した定義を複数の書体と実際のフォントで再検査する工程です。** 同じ字のどこに問題が残ったかまで比べると、描画側で直せる問題を原稿に書き込まずに済みます。明朝の太さを選択できる実装に加え、[新たに原稿を起こす作字台](ink-lab-read.md)と[一画を修正する試し刷り](ink-lab-frame.md)を用意しました。

[校正室をダウンロード](https://raw.githubusercontent.com/sorane-dev/moji/feat/ink-lab/presets/ink-lab/kage.html) ・ [CLI の差分と手順](../presets/ink-lab/kage-build.zip) ・ [コード](../scripts/inklab/kage_bench/) ・ [全検査の数値](../presets/ink-lab/kage-checks.json) ・ [追試手順](#手元で試す)

HTML は保存してブラウザで開くとオフラインで動きます。以下は研究用の試し刷りです。[基準版 dbb601c](https://github.com/sorane-dev/moji/tree/dbb601cd843e9dcc08800463b0e840be700bcc55) のカタログや承認状態、公開フォントは変えていません。

![GJ006562 の校正。左は下の横画に触れていた縦画、右は終点をわずかに戻した変更案。](../presets/ink-lab/kage-review.png)

[3ウェイトの独立した実装と追試手順](https://github.com/sorane-dev/moji/blob/feat/mincho-static-weights/docs/static-weights.md)を [#62](https://github.com/sorane-dev/moji/issues/62) の検討用に用意しました。下表の初期試作から丸めの処理を更新し、70,203字についてヒントを切った24・192・512pxの各サイズで、同じ字の墨量が細字から中太へ増えることを確認しました。元の標準フォントと無指定出力はTTF・CFFの全巻で同じです。

![現行のTTFで同じKAGEを3ウェイトで描いた実例。右は「一」の鱗と「丁」のはね](../presets/ink-lab/frame/weights.png)

## まず、この三つの字を比べる

校正室の「定義」でボタンを選びます。表示は書き出した TTF または CFF の輪郭で、左下のわずかな空きも拡大できます。

| 字形名 | 実際に起きたこと | 次の判断 |
| --- | --- | --- |
| GJ006562 | 14番目の縦画の終点を全角200の座標で 150 から 148.5 に上げると、左下で余計に閉じていた白が開く | 原資料と照合する最初の候補。原稿への反映は人が判断 |
| GJ008902 | 太さを画ごとに調整すると対象の警告が消える | 定義を維持 |
| GJ002903 | 元の原稿で解消。変更案では逆に太字の128pxで新しい警告が出る。両形式で再現 | この変更案を棄却し、回帰テストに使う |

GJ006562 の変更は `1:12:13:49.5:112:49.5:150` → `1:12:13:49.5:112:49.5:148.5`。標準で現行の比較用スコアは 0.84419 → 0.85679、重なりの IoU は 0.82600 → 0.82700。IoU の差は小さくても、閉じていた白が一つ開きます。変更前後とも `needs_review` です。**正しい字形と判定した件数はゼロ**です。

## 四つの issue への提案

**追試した版**　[#63](https://github.com/sorane-dev/moji/issues/63) の置換、[#64](https://github.com/sorane-dev/moji/issues/64) の CFF、[#65](https://github.com/sorane-dev/moji/issues/65) の小サイズの評価と [TTF](https://github.com/sorane-dev/moji/pull/69)・[CFF](https://github.com/sorane-dev/moji/pull/70) のヒントは本流に入っています。下記の差分 ZIP と表にある CFF は2,048単位の初期試作です。現在の1,000単位 CFF を使う場合は[一画の校正の実ファイル比較](ink-lab-frame.md)を参照してください。

**現在の実装**　[外字の校正台と全巻の検査結果](ink-lab-proof.md) と [エンジン・Studio の追試手順](https://github.com/sorane-dev/moji/blob/feat/kage-proof/docs/terminal-review.md) を公開しました。[#64](https://github.com/sorane-dev/moji/issues/64) は [#68](https://github.com/sorane-dev/moji/pull/68) で本流に入り、以後の検査は `--format ttf` と `--format otf` を使っています。

追記　[筆端の試し刷り](ink-lab-finish.md) では3ウェイトの上に学習した曲線を生成し、67件を再検査しました。下の表は基準版での提案です。部品置換の [#63](https://github.com/sorane-dev/moji/issues/63) はその後 [#67](https://github.com/sorane-dev/moji/pull/67) で main に入りました。新規の作業には合流済みの部品解決と [#66 の検査](https://github.com/sorane-dev/moji/pull/66) を使います。

| 課題 | 使える成果 | 採用を分ける条件 |
| --- | --- | --- |
| [#62　同じ定義から3ウェイト](https://github.com/sorane-dev/moji/issues/62) | 画の役割と周囲の空きから、線幅・鱗・はね・払いの変化を Rust で選ぶ。300・400・500の実ファイルを出力 | 標準を維持して試験提供。細字の内白と異体字に新しい警告が残る |
| [#63　部品と版の選択](https://github.com/sorane-dev/moji/issues/63) | 置換前後の版、経由した部品、影響する親を追える。プレビューとビルドの展開を比較 | まず影響範囲を提示。共有部品への一括反映は行わない |
| [#64　3次曲線を CFF に出力](https://github.com/sorane-dev/moji/issues/64) | 同じ輪郭から TTF とヒントなしの OTF を書き、再読込して比較 | 任意出力として独立に導入可能。TTF を既定に維持 |
| [#65　小さな漢字のヒント](https://github.com/sorane-dev/moji/issues/65) | 9〜18 ppem の実画素で白、点、分断、異体字と容量を比較 | 既定採用を見送り。明朝の独立点とブラウザの実効性が課題 |

ZIP の対象は #62 と #64 です。#63 と #65 は別々に評価できる実験コードです。

## 定義生成に追加する検査

[現行のカタログ](https://github.com/sorane-dev/moji/blob/dbb601cd843e9dcc08800463b0e840be700bcc55/crates/moji-kage-editor/public/gj-catalog.json) 2,709件中、既存定義を優先した3件を除く2,706件を検査しました。GJ-2026-12-13.3 から GJ-2026-12-15.1 に変わった405件を、同じエンジンと参照資料で描き直すと、標準の警告は286字から28字に減りました。警告の数が減った262字のうち、51字はむしろ IoU が下がっています。字の黒い重なりだけで候補を順位付けすると、こうした修正を見落とします。

実装する場所は、`moji-kage-ai` が候補を出してから、人に渡す直前です。画種、始筆・終筆の指定、部品参照と版を保ち、複数画が共有する点を固定します。個別の原稿で直せる可能性のある箇所だけを次の順で調べました。

1. **警告を位置まで保存。** 見本と比べた独立点の消失、閉じた空間の開き、余計に閉じた空間を別々に検出。標準での警告54字が、輪郭を直接描くと66字、TTF では75字、CFF では72字になります。出力形式が原因の箇所もあります。
2. **候補を限定。** 線幅など8項目を 0.84・1・1.16 倍に振り、標準だけでは見えない問題も探します。これは負荷試験です。明朝のいずれかで警告の出た768字で、始点か終点を1か所、距離1.5以内で動かす95,076案を比較。軸に沿った接線は保持します。
3. **同じ箇所で改善したか確認。** 128pxの判定から直接選んだ509案のうち、独立の再検査で安定したのは41案、新たな警告が出たのは25案。そこで2,804案に対し、曲線を分割する許容誤差を0.003と0.0005に変え、輪郭を±0.12動かして白のつながりを再検査。75案をファイルに書き出し、67案で同じ場所の改善が残りました。
4. **新しい描画で再評価。** その67案を学習した細字・太字、既存の標準・ゴシックで再検査。32件は対象箇所を描画だけで解消、27件は条件依存、1件は新規警告、7件で改善を再現。既存の `accepts_cross_style_edit` にも通ったのは GJ006562 だけです。残り6件は太字で有効でも、既存の比較を通らないので保留します。

同じ箇所とは、警告の種類が一致し、二つの外接矩形の重なりが小さい方の面積の半分以上あることです。件数だけが同じ場合も追加と消失を一対一で照合します。対象書体で改善が全条件にわたり、全4書体で新しい警告がないことを確認します。4書体すべてで同じ問題が起きていたという意味ではありません。

検査条件はプロジェクトの128px、FreeType 2.14.2 の256、512、512（½画素移動）、384（¼）、768、1024（¾）px。各条件で TTF と CFF を比較しました。67件を入れた検査専用のカタログでは、GJ 9,422グリフ（.notdef 込み）のうち67件だけが変化しました。

[候補の1行差分と元のハッシュ](../presets/ink-lab/kage-review.json) ・ [エンジン更新後の判定](../presets/ink-lab/kage-routing.json) ・ [局所の輪郭検査](../scripts/inklab/kage_bench/clearance.py) ・ [再検査](../scripts/inklab/kage_bench/weight/gates.py)

## 太さをどう学習したか

![「永」を同じ KAGE 原稿から細字、標準、太字にした試し刷り](../presets/ink-lab/kage.png)

たとえば「三」と「川」。手本の Noto Serif JP で、400から500にしたときに黒い面積がそれぞれ **3.46% と22.15%** 増えます。試作は **5.04% と21.90%** です。横画と縦画の扱いを変える理由が見えてきます。この2字は比較見本で、評価の母集団は別に集計しました。

* 手本は Noto Serif JP の同じ字を300・400・500で描いたときの**黒みの変化**。1字全体と3×3、6×6の区画で学習。全体は `100 × (対象の黒み − 標準の黒み) / 標準の黒み`。部分では空白による発散を避けるため分母に0.09を足します。
* KAGE の各画で5種類の設計値を少しずつ変え、全画を重ねた後にどこがどれだけ変わるかを測定。学習ではその局所近似を使い、評価は実際の Rust レンダラで全画を描き直します。文字コードや見本の画像は推論に使いません。
* 画種・端の指定・方向・長さ・近くの空きなど54個の入力から、40・24ユニットの隠れ層を通して、細字と太字の各5値を推定します。学習係数は3,444個。縦画や点、横画、鱗の幅と高さ、はねの長さ、払いの細まり方と足を調整します。標準はモデルを通しません。
* 200pxで標準の白のつながりを調べ、細字で接続が外れたり太字で間が閉じたりする場所を元に近づけます。これで失った黒みをほかの箇所に戻し、予測した総量に近づく場合だけ使います。2048分割の座標に丸めて変化が消える横線も検査します。

学習4,980字、検証663字。学習・検証から外した633字と追加3,694字で評価。ほかに見本用の字を含めて合計10,049字、147,586画。元の骨格を得られない「葼」は除外しました。部品は字間で共有されます。新しい部品や未知の書体への汎化を測る試験ではありません。

| 描画 | 黒みの変化の平均絶対誤差（4,327字、ポイント） | 同じく6×6の局所 | 細字の警告（TTF） | 太字の警告（TTF） |
| --- | ---: | ---: | ---: | ---: |
| 一律に線幅等を変更 | 3.495 | 2.928 | 263 | 561 |
| 全字共通の係数を学習 | 1.117 | 1.589 | 185 | 521 |
| 各画で学習 | 0.412 | 1.119 | 175 | 407 |
| ＋内白を保護 | 0.501 | 1.175 | 137 | 204 |
| ＋黒みを配分し直す | 0.435 | 1.199 | 123 | 157 |

警告の列は別の試験で、AIによる GJ 2,706字を対象に128pxで見ています。条件を選ぶためにも参照した集団です。全字共通の係数を学習した場合と比べ、最後の方式は4,327字のうち3,347字で全体の誤差が減り、980字で増えました。局所の誤差は内白の保護と引き換えに悪化します。これらは美しさを採点した数値ではありません。

太さの順序は MJ 60,786字、GJ 9,421字の全出力を FreeType で192pxに描いて検査しました。空白4字を除く70,203字で TTF・CFF とも細字 < 標準 < 太字。`--weight` 省略時は元の標準の TTF と完全一致。処理時間はこの環境の一回の測定で両巻合計、標準約24秒、補正付きの細字と太字は各約67秒です。

### 悪化も数える

* 一律変更を基準に TTF の細字は171字で警告が消えて31字で発生、太字は414字で消えて10字で発生。特に細字の「本来開いている空間が閉じる」は69字から86字に増えています。CFF では全警告が細字261→121字、太字563→155字です。
* 別に FreeType で256、384、512pxに描きました。TTF の細字で424→280、498→334、556→393字、太字で475→269、458→319、465→348字。解像度によって警告の位置も数も変わります。
* 5,057親字の異体字8,261組について、HarfBuzz 12.3.2 でユニークな11,385通りの入力が意図したグリフを選ぶことを確認しました。形の区別は別に、IPAmj明朝の IoU が0.92未満で出力が0.96以上の組を要確認としました。細字で TTF は48→47組、CFF は46→48組。太字で TTF は74→60組、CFF は75→55組。
* 校正室の「異体字」では変化した30組を実際の TTF で表示します。「嗅」もその一つです。2字形の差を符号付きで比較すると、注意が消えた細字9組のうち2組、太字15組のうち3組で位置の対応が0.01を超えて悪化しました。見分けやすくなったと即断できません。

[ウェイトごとの集計と生成記録](../presets/ink-lab/kage-weights.json) ・ [警告のある字と異体字の一覧](../presets/ink-lab/kage-exceptions.json) ・ [学習済みモデル](../presets/ink-lab/kage-weights/)


## 共通部品の修正を広げる前に

[置換の実装](../scripts/inklab/kage_bench/parts/resolver.rs)では、まず元のストアで `99:` の参照を解決します。最新版と明示版を分け、版範囲、解決した直親、期待する元定義が一致する場合に置換先を選びます。版が見つからず最新版に戻った参照は、指定版の一致に数えません。置き換えるのは参照名だけです。伸縮・参照枠・入れ子の処理は従来の展開器に任せます。置換先欠落や循環を診断し、同じストアから作る別のプロファイルに結果を持ち越しません。

公開済みパッチのうち複数字に効く3件を元の定義に戻した場合と、現在の状態を比較しました。試験用の置換先 `@1` はパッチ記録から作成した仮の名前です。GlyphWiki の履歴第1版を意味しません。

* 延べ961回の参照の内訳は `u7a74-03` が464、`u5b80-03@8` が434、`u7a74-03@11` が63。影響した親は MJ 920字と GJ 37字です。[親ごとの経路](../presets/ink-lab/kage-parents.json)で確認できます。プレビューとビルドで同じ展開になり、対象に関係する異体字124組で注意の有無は変わりませんでした。
* ゴシックでは現行パッチで、接続するはずの位置に隙間を検出した数が6から0へ、余計に閉じた内白の数が457から460へ。問題の3件を含む経路 `u53dc-02@5` に絞って戻すと20字だけが変わります。高解像度では3件の悪化が安定して再現しないので、パッチを戻す根拠にはしません。
* 次の候補生成時には「この字だけ」「この親の中だけ」「指定した版の全部」の影響先を画面に出し、代表字を確認してから適用範囲を選べます。ここで実装済みなのは検査・一覧化までです。

## どの出力なら細部が残るか

[CFF1 試作](../scripts/inklab/kage_bench/font/cff.rs)は元の3次曲線を直接 Type 2 の命令に変換します。標準、線幅を振った細字・太字、ゴシックの計280,828グリフで、17,263,230本の3次曲線を再読込。調べた全ての制御点と端点について、整数版では各座標の誤差が0.5フォント単位以内、1/64刻み版で0.0078125以内でした。cmap、異体字、縦横のメトリクスを TTF と照合し、長大なプログラムだけをサブルーチンに分けています。

| 標準・MJ巻 | 容量（10進 MB） | 出力処理の実測 | 128px のレンダラとの平均 soft IoU |
| --- | ---: | ---: | ---: |
| TTF | 48.04 | 1.69秒 | 0.99080 |
| CFF・整数 | 49.43 | 追加0.67秒 | 0.99178 |
| CFF・1/64刻み | 166.00 | 追加0.92秒 | 0.98875 |

TTF と共用した表の生成時間は先頭行に含めました。単独ビルドの速度比較には使えません。1/64刻みは読み手の座標処理によって結果が変わり、ここで使った読み戻し経路でも粗くなりました。CLI の `--otf` は整数版だけを選びます。対象は立体、2048 UPM、非 CID の2巻構成。ヒントや汎用の縦組み機能の追加、任意の既存書体の変換は扱いません。

[画素合わせの試作](../scripts/inklab/kage_bench/font/grid.rs)では、同じ輪郭・送りを使い、命令なし、横画を画素の中心へ移動、移動量を制限、簡略版の4方式を比較しました。表は633字を9〜18 ppemで FreeType v40 に描かせた簡略版の結果です。小さい独立成分には点以外のものも入ります。

| 書体 | 囲まれた白を失う割合 | 小さな独立成分を失う割合 | 黒い成分が分断される割合 | MJ の追加容量 | 命令生成 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 明朝 | 70.26→67.55% | 76.28→76.43% | 25.86→25.29% | 5.07 MB | 0.21秒 |
| ゴシック | 46.69→41.80% | 79.32→78.53% | 6.10→5.72% | 5.85 MB | 0.20秒 |

明朝の内白だけを見れば最も強く寄せる方式で62.89%まで下がりますが、独立成分の消失率は76.62%、追加命令は25.43 MBです。簡略版は異体字とその親を対象外としました。見本で差が大きい6,631組で新たに見分けがつかなくなる例はゼロでしたが、対象外にした効果を含みます。

Linux 上の Cairo の full 設定では各書体で16字×10サイズのうち70例で簡略版の画素が変わりました。同じマシンのヘッドレス Chrome 161 では DOM と Canvas とも各0例。別書体に替えた対照は全160例で変化しました。表示環境の違いが大きく、現時点でサイトの既定に入れる利点は確認できません。

## 手元で試す

### 1字を取り出す

Python 3.11以降と Git で、`feat/ink-lab` のルートから実行します。基準版のオブジェクトがない浅いクローンでは、まず `git fetch origin main` で対象コミットを取得します。

```bash
export PYTHONPATH=scripts/inklab
python -m unittest kage_bench.test_release kage_bench.test_draft
python -m kage_bench.draft --pinned --gj GJ006562
```

`--pinned` は検査時のカタログを Git から読みます。手元の原稿との比較には `--catalog PATH` を使います。カタログ全体と定義のハッシュ、1点だけの変更、7条件×2形式、現行エンジンの比較を確認した後、未承認のプレビューを標準出力に返します。`--out PATH` は新規ファイル限定です。検査用の全67件の差分は校正室で閲覧できます。

### CLI で3ウェイトの試し刷りを作る

作業ツリーを分け、差分だけを適用します。実行例は検査と同じ版で、履歴取得のため `dump_newest_only.txt` の隣に `dump.tar.gz` も置きます。単巻や字名リストの場合は、各出力に別の `--out ファイル名.ttf` を指定します。

```bash
pin=dbb601cd843e9dcc08800463b0e840be700bcc55
mkdir -p work/inklab
git worktree add --detach work/inklab-kage "$pin"
git worktree add --detach work/inklab-kage-try "$pin"
kit=$(mktemp -d)
unzip -q presets/ink-lab/kage-build.zip -d "$kit"
(
  cd work/inklab-kage-try
  git apply --check "$kit/cargo-1.98.patch" "$kit/build-font.patch"
  git apply "$kit/cargo-1.98.patch" "$kit/build-font.patch"
  cargo test --locked --release -p moji-kage-cli --bin moji-kage
  cargo test --locked --release -p moji-kage-font --features verify-raster --lib
  cargo build --locked --release -p moji-kage-cli --bin moji-kage
)
```

初回だけ必要な資料を取得します。既存の同じ資料がある場合はそのまま使います。GlyphWiki は日々変わるため、厳密な追試では [provenance に記録した SHA-256](../presets/ink-lab/kage-checks.json) を確認してください。

```bash
p=work/inklab-kage/scripts/fetch_sources.py
python "$p" --out work/inklab/sources ipamj-reference-font gj-reference-font
python "$p" --out work/type-lab/sources --allow-rolling glyphwiki
gw=work/type-lab/sources/glyphwiki
tar -xzf "$gw/dump.tar.gz" -C "$gw" dump_newest_only.txt LICENSE.txt
```

```bash
try=work/inklab-kage-try
for w in light regular medium; do
  "$try/target/release/moji-kage" build-font --set all \
    --dump work/type-lab/sources/glyphwiki/dump_newest_only.txt \
    --ipamj work/inklab/sources/ipamj-reference-font/ipamjm00601.zip \
    --acgjm work/inklab/sources/gj-reference-font/acgjm-20260818.zip \
    --ai-catalog "$try/crates/moji-kage-editor/public/gj-catalog.json" \
    --overlay-kage "$try/data/public-kage-patches.json" \
    --params "$try/presets/mincho-v6.json" --style mincho \
    --weight "$w" --otf --verify true --out work/inklab/three
done
```

* `build-font.patch` には学習済みの係数、Rust の推論、保護処理、CFF 出力とテストが入ります。追加のモデルサーバーや Python は使いません。`--weight` を省くと標準、`--otf` を省くと TTF のみです。`--response global|stroke|guarded|balanced` で表の学習4方式を選べます。細字・太字を指定したときの既定は `balanced`。
* `cargo-1.98.patch` は基準版が Cargo 1.98.1 で読み込めない依存設定だけを切り分けた差分です。ワークスペースで既定機能を一旦オフにし、必要なクレート側で明示して従来の意図を維持します。この問題が解消済みなら省きます。検査にはロックファイルを変えずに実際の全ワークスペースから CLI と font クレートを選んで使用しました。
* 配布用の差分は、従来の4スタイルに限定されるアプリ向けに細字・太字を名前 ID 1 で区別し、ID 2 は Regular、ID 16・17 では同じファミリーの Light・Medium とします。標準は既存の ID 1・2 を維持します。OS/2 は300・400・500。実験中の比較用ファミリー名を外した後も、全出力で輪郭、メトリクス、文字対応を照合しました。各 OS でのインストール挙動は未検証です。

### 全試験を再現する

[段階別スクリプト](../scripts/inklab/kage_bench/replay.sh)は本番の作業ツリーを変更しません。上の `work/inklab-kage` は基準版のまま使います。[検証環境](../scripts/inklab/requirements-tested.txt)と PyTorch、Rust 1.98.1、Google Chrome か Chromium、Cairo を使います。事前に Cargo の依存を取得しておきます。測定にはシステムの FreeType 2.14.2 を使いました。freetype-py 同梱の版が異なる場合は、システム版を利用する設定でバインディングを用意してください。

```bash
python scripts/inklab/sources.py --ofl-only
python -c 'import freetype as f; print(f.version()); assert f.version()==(2,14,2)'
bash scripts/inklab/kage_bench/replay.sh
```

出力先は `work/inklab/kage-replay`。元資料と Cargo キャッシュのほかに約15 GiB を使います。引数に `base stock copies compare trials parts screen fit render guard release` を順に指定して分割実行できます。既定では学習済み係数を CPU で検算します。再学習する場合は `TRAIN=1 DEVICE=cuda` を付けて `fit` から実行します（ROCm 版 PyTorch）。比較用の参照フォント本体、マスクと承認前の検査用カタログは配布しません。

### 資料

骨格は GlyphWiki Project © 2009 と moji の生成案です。字の正しさの保証はありません。出典と各ファイルの条件は[プロジェクトの資料台帳](https://github.com/sorane-dev/moji/blob/dbb601cd843e9dcc08800463b0e840be700bcc55/data/sources.json)、学習に使った Noto Serif JP の版は[書体一覧](../scripts/inklab/faces.json)、配布物のハッシュは[ファイル一覧](../presets/ink-lab/kage-files.json)に記録しました。

名前と太さは [OpenType name](https://learn.microsoft.com/en-us/typography/opentype/spec/name) と [OS/2](https://learn.microsoft.com/en-us/typography/opentype/spec/os2)、出力形式は [OpenType CFF](https://learn.microsoft.com/en-us/typography/opentype/spec/cff)、[Adobe 5176](https://adobe-type-tools.github.io/font-tech-notes/pdfs/5176.CFF.pdf)・[5177](https://adobe-type-tools.github.io/font-tech-notes/pdfs/5177.Type2.pdf)、小サイズの比較は [TrueType 命令](https://learn.microsoft.com/en-us/typography/opentype/spec/tt_instructions) と [FreeType の描画条件](https://freetype.org/freetype2/docs/reference/ft2-glyph_retrieval.html)を参照しました。

[鱗・払い・はねの輪郭自体を学ぶ試作](ink-lab-nibs.md) ・ [漢字・かな・崩し字の研究](ink-lab.md) ・ [関連文献](ink-lab-research.md)
