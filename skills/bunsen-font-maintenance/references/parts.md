# Noto Serif の字形・部品を選ぶ

## 供給元

- `scripts/build_bunsen_mincho_ofl.sh` と `mincho/sources.py` の固定値・権利表示・フォント面を確認する。対象は Noto Serif CJK、旧CJK、Noto Serif、Noto Serif Hentaigana、追加明朝。追加明朝は配布元でOFLを選択できる版と予約名の条件を確認する。KAGE、IPAmj、MJ表の画像は比較専用。Noto の部品で再構成する GJ では、追加明朝も照合用に使い、採用した輪郭は Noto の CID から復元する。原字維持の GJ は追加明朝に基づく。
- まず同一版のJP、JPの登録異体、SC（大陸）、TC（台湾）、HK（香港）、KRを実際の字形で比較。旧版も別の供給元として確認する。1.001にHK面はない。CIDは版をまたいで流用しない。明朝とゴシックでも番号の一致を仮定しない。置換候補のCIDが変わっても形が同じことがある。
- 地域が合うだけでは採用しない。構成、左右の交わり、画の終わり、内側の点、草冠の中央、しんにょう、示・糸、月・肉を比較する。異体字の兄弟と同形にならないことを確認する。IVS入力で要求される図形と供給側のVSが一致するとは限らない。

## CID と輪郭番号を調べる

```bash
skill=skills/bunsen-font-maintenance
cache=work/bunsen-mincho-ofl/inputs
bash scripts/build_bunsen_mincho_ofl.sh --fetch-only "$cache"
uv run --no-project --with fonttools==4.69.1 python "$skill/scripts/probe.py" \
    "$cache" 㒯 㓱 兪 U+4E42 4E42+E0102 --sheet work/candidates.svg > work/candidates.tsv
```

SVGは各列が版・地域、各行が入力。`-` はその供給元に対象の明示的な割り当てがないことを示す。TSVの輪郭番号は0始まり、座標は1000 emの左下・右上。ひとつの輪郭が複数の画を含む場合がある。閉じた輪郭と内側の穴の向きを両方保つ。例として㒯の2.003 TCはcid02632で、左右の十が分かれる。㓱では兪の一部を再利用できる。

## 生成元を直す

1. `DATA/Serif.tsv` でGID、別名、方法、供給元を特定。`body.txt`、`regional.tsv`、`parts-006.tsv`、`routes.tsv`、`fitted.tsv` 等のうち割り当ての所有者を確認。生成物を直接編集しない。
2. 既存の地域別字形で足りれば `regional.py` の `resolve` と同じ照合を通す。部品構成なら既存の `Drawing`、`part`、`fit`、`ink`、`finish` と `figure_proofs.py` を例にする。部品箱は1000 em、最終配置量は4096 em。両者を取り違えない。変換で横画だけが痩せる、縦画が太りすぎる、ウロコが潰れる場合は部品ごとに再配置する。
3. 同じ入力が二つの規則に属さないことを確認し、既存の別名・GID順・登録形とJISの対応を維持する。JIS既定形の例外は字形番号、異体字列、根拠、テストをそろえる。承認した差分に対応するソース表の固定値だけを更新し、入力フォントの固定値や元の試作版の検査は緩めない。
4. 集合の変化を供給元、部品数、登録図形、Unicode列、旧版からの差し替えに分けて数える。来歴に残る部品名と実際に取り込んだフォントファイルを混同しない。配布時は素材、名称、同梱ライセンス、出典を照合する。
