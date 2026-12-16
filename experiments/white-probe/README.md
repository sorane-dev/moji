# 白の通り道を測る

横画の鱗と、そのすぐ上にある縦画の足を考える。隙間を一か所測っても、別の出口から大きな円が通るかもしれない。この実験では、指定の二点を結ぶどの道を選んでも通れない大きさを求める。終点を省くと外までの通り道を測る。

[比較画面を保存する](https://raw.githubusercontent.com/sorane-dev/moji/feat/ink-lab/presets/ink-lab/white.html) ・ [71字の結果と注意点](https://github.com/sorane-dev/moji/blob/feat/ink-lab/docs/ink-lab-white.md) ・ [エンジンの測定関数](../../crates/moji-kage-engine/src/aperture.rs)

## 最初の検査

このディレクトリは独立した Cargo ワークスペース。Rust 1.98.1 と Python 3.12 で検査した。Python には追加のパッケージは要らない。CLI は1行ごとに JSON を読み、同じ順に結果を返す。入力が不正な行には `error` を返し、終了コードも非ゼロにする。

```sh
cd experiments/white-probe
cargo test --locked
cargo build --release --locked --bin moji-white-probe
probe="${CARGO_TARGET_DIR:-target}/release/moji-white-probe"
echo '{"units":1000,"paths":["M0 0H1000V468H900V100H100V900H900V532H1000V1000H0Z"],"start":[500,500],"tolerance":0.003,"maximum":80}' | "$probe"
```

右が開いた四角。返る `diameter` は 64、`limit` は `neck`。四角の中で出発する直径64未満の円は、右の口から出られる。

[保存版](https://raw.githubusercontent.com/sorane-dev/moji/feat/ink-lab/presets/ink-lab/white.html) を `white.html` という名前でここに置くと、フォントの構築なしで同じ比較ができる。`extract.py` は HTML 内のデータを読み、ページのスクリプトを実行しない。抽出した輪郭は従来・描き分け案の順。

```sh
python3 extract.py white.html --char 量 | "$probe"
python3 extract.py white.html --char 圛 --cut Medium | "$probe"
python3 extract.py white.html --char 𧔫 --face otf | "$probe"
python3 extract.py white.html --verify "$probe"
```

最初の組は 2.609 → 18.146。「圛」の中太は囲みの内側で二点とも白だが、二点の間は前後とも閉じている。「𧔫」の標準 CFF は前後とも 1.000。最後のコマンドは全888件の通り幅と制約の種類を照合する。実験で使用したページの SHA-256 は `92f7d196e349e7bf0d196d10b7c44de34588ec11ce99b6b405c1a4dc8ad803d4`。

## 座標と読み方

- `paths` は閉じた輪郭の SVG パス文字列の配列。直線、二次・三次曲線を扱う。完成フォントの白抜きの内周は、外周と**同じ文字列**に入れる。別要素は別の墨の層として重ねる。
- `units` は全角の長さ。フォント座標なら `ascent` も元の単位で指定する。KAGE の上から下へ向かう座標のときは `units` を 200 とし、`ascent` を省く。
- `start`、任意の `end`、曲線分割の許容差 `tolerance`、探索する最大直径 `maximum`、結果の座標・長さはすべて **左上原点、全角1,000**。Rust の `aperture::measure` を直接呼ぶ場合だけ、すべて同じ任意の単位を使う。
- `limit` が `neck` なら `witness` は道をふさぐ両側の接点の一組。`layers` は入力の層番号で、0始まり。ストローク別の墨を渡せば、校正時に手を入れる画を探すのに使える。
- `separated` は半径ゼロでも通れない状態。`ink` は点が墨かその境界上。`start` と `end` は、その場所での円の大きさが先に限界になる状態。`at_least` は探索上限。これらを隙間の確定値として扱わない。
- 曲線を線分に近似する。許容差の2倍以内の隙間では接触と区別しづらく、許容差を下げて再検査する。向きが逆の完全重複や長さのない折り返しは、先に除去する。個々の辺が障害物になるため、重なりの打ち消しで消えた線は測定対象にできない。

## 仕組み

各辺を半径の分だけ太らせると、円の中心が入れない領域になる。辺の組ごとに接触が始まる直径を計算し、小さい順に結ぶ。二点に対する巻き数の差を追跡することで、二点を初めて分ける閉路を見つける。曲線の分割、異なる二点・無限遠の扱い、接触点の記録を含む。考え方は Cabello と Kerber の [Semi-dynamic connectivity in the plane](https://arxiv.org/abs/1502.03690) を参考にした。

人が通すと決めた白の検査に使う。字に必要な接続は原稿・字形資料で確認する。`日` と `曰` のような区別がある以上、通り幅の最大化だけでは作字の目標にならない。

## ブラウザ版

```sh
rustup target add wasm32-unknown-unknown
RUSTFLAGS="--remap-path-prefix=$HOME=/local" cargo build --locked --release --lib --target wasm32-unknown-unknown
```

UTF-8 の JSON 1件につき `prepare(n)` で確保した領域に書き込み、`run()` が返すバイト数を `output()` から読む。バッファは次の計測で再利用される。CLI とブラウザは同じ Rust の関数を使う。
