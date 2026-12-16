# 囲みの中の鱗を試し刷りする

KAGE の `1:2:0` で止まる中の横画を調べます。右の縦画までつなぐ `1:2:2` を入れると候補から外れます。展開後の画、各行の出所、鱗が向く空間、寸法の推定値、描く前後の白の通り幅、24pxでの印字を返します。エンジン側の実装は [crossbar.rs](../../crates/moji-kage-engine/src/finish/crossbar.rs) です。

## 最小の例

このディレクトリで実行します。外部の辞書や GPU は使いません。

```sh
cargo test --locked
cargo run --quiet --locked --release --bin moji-open-bar <<'JSON' > proof.jsonl
{"weight":0,"kage":"1:12:13:46:32:46:168$1:2:2:46:32:154:32$1:22:23:154:32:154:168$1:2:0:46:98:150:98$1:2:2:46:168:154:168"}
JSON
python3 - <<'PY'
import json
with open("proof.jsonl") as f:
    a = json.loads(next(f))
print(a["rooms"][0]["index"])
for method in a["trials"]:
    t = method[0]["report"]
    print(t["decision"], t["before"]["diameter"], t["after"]["diameter"])
PY
```

1行に1件の JSON を渡します。`weight` は Light が −1、Regular が 0、Medium が 1。部品を参照するときは `deps` に名前と定義を入れます。例えば `"deps":{"u4e00@2":"1:0:0:15:100:185:100"}` と指定した部品は `u4e00@2` として参照します。欠けた版を最新版で補うことはありません。上限は1行128 KiB、辞書192件、展開後96画。循環や不正な座標がある行は `error` を返し、残りを処理してから異常終了します。

- `layers` は展開した画と元の輪郭です。`route` に各段階の部品名と行の番号が入ります。番号は0からです。
- `rooms` は判定した囲みと横画です。`index` は `layers` 内の位置です。長さは全角1,000、画の位置と SVG のパスは KAGE の200座標系を使います。
- `trials` は順にウェイト別中央値と学習案です。各要素は `rooms` と対応し、試せなかった箇所は `null` です。`decision` が `Changed` のときだけ新しいパスが印字に使われます。
- `pixels` は元の描画、中央値、学習案をそれぞれ24×24の濃度で返します。全巻の書き出しと字形の選別は[別の工程](../../docs/terminal-review.md#囲みの中の横画だけを扱う)です。

## ブラウザーで同じ判定をする

```sh
rustup target add wasm32-unknown-unknown
cargo build --locked --release --lib --target wasm32-unknown-unknown
```

`moji_open_bar.wasm` の `prepare(n)` に UTF-8 のバイト長を渡し、戻り値がゼロなら中止します。返された位置に JSON をコピーして `run()` を呼びます。結果のバイト数が返るので、`output()` が返す位置から読みます。メモリーが伸長するため、呼び出し後はビューを作り直してください。次の呼び出しでバッファーは再利用されます。

[作例、計測方法と再現手順](https://github.com/sorane-dev/moji/blob/feat/ink-lab/docs/ink-lab-serif.md) ・ [保存して開ける実験室](https://raw.githubusercontent.com/sorane-dev/moji/feat/ink-lab/presets/ink-lab/serif.html)
