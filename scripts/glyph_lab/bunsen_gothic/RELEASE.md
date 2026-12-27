# 文選ゴシック v0.23.0 の配布と再構築

この版の対象は文選ゴシックのMJ面・GJ面を収めた2面OTC。`release-duo.yml` は v0.20.0 のゴシックに機能追加を行う手順で、再学習した輪郭は読み込まない。今回の配布では検査した校正版から正式名のOTCを作る。文選明朝は [v0.22.0](https://github.com/sorane-dev/moji/releases/tag/bunsen-v0.22.0) のまま。

## 公開ファイルを再構築する

学習環境やGPUは不要。空の作業ディレクトリで、公開済みの前版と編集用のZIPを展開する。Python 3.12以降を使用する。

```bash
set -euo pipefail
repo=sorane-dev/moji
gh release download bunsen-v0.22.0 -R "$repo" -p BunsenGothic-v0.22.0.zip
gh release download bunsen-v0.23.0 -R "$repo" -p 'BunsenGothic*.zip' -p SHA256SUMS.txt -p '*.png'
sha256sum -c SHA256SUMS.txt
for archive in BunsenGothic*.zip; do unzip -q "$archive"; done
source_dir=BunsenGothic-Sources-v0.23.0
(cd "$source_dir" && sha256sum -c SHA256SUMS.txt)
python -m venv .venv
.venv/bin/python -m pip install fonttools==4.69.1
.venv/bin/python -I "$source_dir/CODE/gothic_release.py" rebuild \
  BunsenGothic-v0.22.0/BunsenGothic-VF.otc "$source_dir/Sources" rebuilt.otc
cmp BunsenGothic-v0.23.0/BunsenGothic-VF.otc rebuilt.otc
```

- `Sources/MJ.jsonl` と `Sources/GJ.jsonl` は1グリフ1行。輪郭の順序と各点の x、y、オンカーブかどうか、縦横のメトリクス、ウェイトの変位を持つ。変位の最後の4点はファントムポイント。`null` は補間を意味し、明示的なゼロと区別する。動きだけを変えたグリフも記録する。
- ソースは最終輪郭から書き出す。公開バイナリの再現に乱数や学習済みモデルの実行結果は影響しない。変更元のハッシュ、GIDとグリフ名、データの順序と件数を検査し、公開版のSHA-256に一致したOTCだけを出力する。
- `MJ/sources.tsv` の `tier_v022` は前版での分類。`regular` と `layers` に再構築方法と補正段階を記す。IPAex由来の部品を移した場合、`mj_donor_gid` は移植元のMJ面のGIDを指す。部品の位置補正値は256px換算の横方向・縦方向の順。縦の正方向は画像の下。
- `GJ/sources.tsv` では、[v0.14.0 の文選KAGEゴシック](https://github.com/sorane-dev/moji/releases/tag/bunsen-v0.14.0) のGJ面と現行のグリフ順・文字対応表を照合し、元の9,422件に同版の結合PUP 202件の由来を加える。

### Pythonでウェイト名を確認する

`freetype-py==2.5.1` では `Face.get_variation_info()` がGJ面のRegularの名前を取得するとき、優先順位に含まれていない日本語と英語を比較して `TypeError` になることがある。v0.22.0でも再現する。`CODE/gothic_names.py` の `LocalizedFace` はフォント内の言語に順位を付けてから名前を取得する。日本語のファミリー名、各インスタンスのID、ウェイト軸は維持している。

```bash
.venv/bin/python -m pip install freetype-py==2.5.1
.venv/bin/python "$source_dir/CODE/gothic_names.py" rebuilt.otc
```

## 検査済みの校正版から配布物を作る

パッケージ作成はリポジトリのルートで行う。入力の準備は [学習と検査](README.md) を参照。下記で `run` は作業ディレクトリ、`proof` は最終校正版、`previous` は展開した v0.22.0 のOTC。`compact_audit` は通常の全ウェイト検査と同じ実行ファイルを使う。フォント生成用Python環境を有効にする。

```bash
lab=scripts/glyph_lab/bunsen_gothic
proof="$run/ultimate"
dist="$run/v023"
previous="$run/BunsenGothic-v0.22.0/BunsenGothic-VF.otc"
font="$dist/BunsenGothic-VF.otc"
python "$lab/gothic_release.py" promote "$previous" \
  "$proof/BunsenGothic-QA-VF.otc" "$proof/checked.json" "$dist"
python "$lab/gothic_release.py" extract "$previous" "$dist" "$dist/Sources"
python "$lab/gothic_release.py" rebuild "$previous" "$dist/Sources" "$dist/rebuilt.otc"
cmp "$font" "$dist/rebuilt.otc"
python "$lab/gothic_specimen.py" "$dist"
```

`promote` は字形や組版を再計算せずに、正式版の名前と版番号を設定する。過去のリリースと同じファミリー名を復元し、Mac・Windowsの内部識別子と名前付きインスタンスを揃える。`--epoch` はUNIX秒。指定しなければ実行時刻を使い、再構築時には `Sources/sources.json` に保存した値を使う。両面の `name` と `head` 以外の全テーブルを校正版とバイト単位で比較する。`head` は版番号、更新時刻、チェックサム調整値だけを変更できる。

OTCから面を取り出すと、全テーブルの位置が各面の開始位置だけ小さくなる。その差を含めて `head.checkSumAdjustment` を設定し、[OpenTypeのチェックサム仕様](https://learn.microsoft.com/en-us/typography/opentype/spec/otff#calculating-checksums) に基づき、分割後の各TTFの総和が `0xB1B0AFBA` になることを検査する。面ごとのサイズとSHA-256は `QA/verification.json` の `collection.faces` にある。リポジトリで `python scripts/glyph_lab/compact_collection.py "$font" --split "$dist/parts"` を実行すると両面を取り出せる。

正式名に変えたファイルで全字の検査を繰り返す。校正版の検査ファイルを流用するとOTCのハッシュ照合で失敗する。

```bash
for mode in axis raster; do
  for face in 0 1; do
    python "$lab/gothic_sweep.py" "$font" --mode "$mode" --index "$face" \
      --binary "$run/compact_audit" --workers 4 --out "$dist/audit" --report-only
  done
done
python "$lab/gothic_screen.py" "$font" --base "$previous" --proto "$proto" \
  --workers 4 --out "$dist/screen"
python "$lab/gothic_gate.py" "$font" --proto "$proto" --base "$previous" \
  --sweep "$dist/audit" --screen "$dist/screen" --variants --report "$dist/checked.json"
BUNSEN_ENH_GOTHIC="$font" python -m unittest \
  scripts.glyph_lab.test_bunsen_enhance.TestGothicEnhancements
```

前版と配布版の書風、線幅、囲み、画の接続を比較する。手順は [追加評価](README.md#元の全分割から独立した追加評価) を含む3集合で共通。書体の違いが大きい場合は比較できる画の割合が下がる。補助資料では `review` にその旨や接続の悪化を残し、校正工程の判定とは分ける。両方のZIPにこの6ファイルを収録する。

```bash
for name in valid test reserve; do
  data="$run/data"
  split="noto-$name"
  if [[ "$name" == reserve ]]; then
    data="$run/reserve"
    split=noto-test
  fi
  python "$lab/gothic_style.py" "$font" --base "$previous" --proto "$proto" \
    --data "$data" --split "$split" --workers 4 --out "$dist/style-$name.json"
  python "$lab/gothic_profiles.py" "$font" --base "$previous" --data "$data" \
    --style "$dist/style-$name.json" --workers 4 --out "$dist/profiles-$name.json"
done
```

最後に、元の2つのZIPと全補正段階を指定する。各ZIPは公開時のSHA-256を照合する。最後の2段は `gothic_unjoin.py --verify` と `gothic_composite.py --verify` による検査を済ませておく。`--layers` の順に補正記録を付け、棄却された候補は含めない。書体見本は描画したOTCとPNGの両方を照合する。

```bash
layers=(mjclean reviewed crisp-edits fine-edits pair-edits paired-edits level-edits
  square-edits secondcells-edits angle-edits guarded-edits finallevel-edits
  fair-edits separate-edits final-edits)
python "$lab/gothic_package.py" --previous "$run/BunsenGothic-v0.22.0.zip" \
  --kage "$run/BunsenKAGEGothic-v0.14.0.zip" --proof "$proof" \
  --release "$dist" --regular "$run/primary" --layers "${layers[@]/#/$run/}" \
  --specimen "$dist/specimen.png" --out "$run/assets"
(cd "$run/assets" && sha256sum -c SHA256SUMS.txt)
```

配布前に、別のディレクトリでZIPを展開し、両方の内部チェックサムと同梱のコードによる再構築を再確認する。GitHub Releaseにはこの2つのZIP、書体見本のPNG、`SHA256SUMS.txt` を添付する。校正用のQAファミリーは正式版に含めない。
