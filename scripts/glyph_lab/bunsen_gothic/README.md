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
