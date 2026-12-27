# 文選ゴシックの品質検査

## 配布ファイルからの回帰検査

`regressions.tsv` は v0.20.0 で、予測から TrueType への変換中に 256px 換算で面積 20px² 以上の輪郭を落としたことを再現できた 465 字。GID、MJ のグリフ名、最終フォントでの入力列を固定した。内訳は外周 420 字、白抜き 47 字、うち両方 2 字。学習用データに加えない。

リポジトリのルートで実行する。フォントの準備は実物の検査にのみ必要。

```bash
python -m pip install -r scripts/glyph_lab/requirements-replay.txt
python -m unittest discover -s scripts/glyph_lab/bunsen_gothic
python scripts/glyph_lab/bunsen_gothic/audit_gothic.py \
  work/BunsenGothic-v0.22.0/BunsenGothic-VF.otc \
  --report work/gothic-audit.json --report-only
```

IPAmj 明朝は展開した配布ディレクトリの `MJ/Original/ipamjm00601.zip` から読む。別の場所では `--ipamj path/to/ipamjm.ttf` を指定できる。通常は要確認字があれば終了コード 1 となる。`--report-only` は旧版の計測用で、入力不備や GID 順の不一致はエラーになる。

HarfBuzz で MJ 面の入力列と GID を照合し、FreeType で太さ 400 を 256px、ヒンティングなしで再描画する。黒い 8 連結成分のうち 20px 以上、白い 4 連結成分のうち外部につながらず 25px 以上のものを検査する。対応する成分と重なる面積が元の 19% 未満の黒、18% 未満の白を警告する。別のグリフが出るケースと空の字形も検知する。

v0.22.0 の配布版は 465 字中 417 字で原字と構造の差があり、入力列の不一致は 0 件。原字との書風の違いでも警告は出る。数が減っても全字の正しさは保証されない。輪郭化の段階では同じ予測に対する再描画の一致度と、両方向の成分の欠落を別途検査する。

## 教師ペアと再学習

リポジトリのルートで、既存の `classify_ipamj.py` の出力と原字、基礎モデル、部首表、基礎モデルの訓練用マニフェストを指定する。出力先には新しいディレクトリを使う。実行に必要なモデルや教師フォント、生成したマスクはコミットしない。

```bash
lab=scripts/glyph_lab/bunsen_gothic
run=work/gothic-adapter
src=work/issue-133
cargo build --release -p moji-kage-ai-cli --example glyph_transfer
python "$lab/gothic_data.py" --out "$run/data" \
  --radicals "$src/inverse/radicals.tsv" \
  --base-manifest "$src/lab2/train/manifest.json" \
  --noto "$src/switch/libre/pan/sources/serif/NotoSerifCJKjp-VF.otf" \
         "$src/switch/pan/sources/sans/NotoSansCJKjp-VF.otf"
python "$lab/gothic_train.py" --device wgpu --data "$run/data" --out "$run/ipa"
python "$lab/gothic_train.py" --device wgpu --data "$run/data" --out "$run/noto" --noto --epochs 2
python "$lab/gothic_train.py" --device wgpu --data "$run/data" --out "$run/transfer" \
  --initial "$run/noto/epoch-002.bpk"
python "$lab/gothic_train.py" --device wgpu --data "$run/data" --out "$run/focus" \
  --initial "$run/transfer/epoch-004.bpk" --epochs 2 --lr 0.00021 --boost 1.5
```

- IPAex明朝→IPAexゴシックと Noto Serif CJK JP→Noto Sans CJK JP を別々に生成する。Noto は日本語面の太さ400、共通のベースライン226pxで描く。Noto を使わない場合はデータ作成時の `--noto` を外す。CPU では `--device flex`。従来の1,024字での再現用スクリプトは `train_ipaex_adapter.py`。
- 部首番号を10で割った余りが1なら検証用、0なら最終評価用。他の部首から学習する。既存の1,024字と基礎モデルの訓練記録に現れる文字は互換正規化も含め評価側から除いた。Noto の追加教師は Tier 2 の単一符号位置に限り、Tier 1 や回帰対象に対応する文字は採らない。各画像の完全一致も照合する。
- 再現時の IPAex は学習7,777、検証539、評価1,506字。Noto は学習7,777、検証512、評価512字。検証用で方式を選び、最終評価は選定後に行う。画像の形状・ダイジェスト・部首区分を学習前に再検査する。
- 基礎モデルからの追加学習は256px、バッチ16、4エポック、初期学習率0.0005。縮小画像と局所の極値にも損失をかける。`--boost` は教師の細い画と狭い空白の画素に追加の重みを与える比較条件。重みを変えた実験間では訓練損失の数字を直接比較しない。

## かな

`gothic_kana.py` は同音の大小・清濁・ひらがな・カタカナをまとめて分割する。今回の標準かな176字では学習139字、検証18字、評価19字となる。IPAmjの字形にIPAexゴシックを対にし、同じアフィン変換で1,024組に増やす。はみ出す変換は採らない。オプションの `--noto SERIF SANS` は訓練の4組に1組を同音の Noto のペアに替える。かな用の重みは漢字用と別々に評価する。

```bash
python "$lab/gothic_kana.py" --out "$run/kana-data"
python "$lab/gothic_train.py" --device wgpu --data "$run/kana-data" \
  --initial "$run/transfer/epoch-004.bpk" --out "$run/kana" --lr 0.00032
```
