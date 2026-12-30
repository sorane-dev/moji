文選試作ゴシック・文選試作明朝    Bunsen Study 0.004
Regular 400    部品と異体字の比較用

specimen.png は漢字の部品、cursive.png は変体仮名と GJ の比較見本です。
どちらもフォントをインストールせずに確認できます。
使う場合は、試す書体の OTC をインストールしてください。
  BunsenStudySans-Regular.otc     文選試作ゴシック  /  Bunsen Study Sans
  BunsenStudySerif-Regular.otc    文選試作明朝      /  Bunsen Study Serif
通常は MJ 面を使い、行政事務標準文字の私用符号には「GJ面」を指定します。
文選明朝 RC、文選ゴシック校正版とは別の試作です。

収録範囲
  明朝は文選明朝 1.0.0-rc.1、ゴシックは文選ゴシック 0.25.0-preview.2 と
  同じ面別の割当を対象にします。2 面の和集合は各書体 74,412 符号位置と
  11,482 異体字列です。空白と互換用の私用符号を含みます。
  MJ 面は単独 64,992 符号と異体字列 11,482 件、結合文字 202 組です。
  GJ 面は 9,420 字と空白 2 符号。ゴシックではさらに結合文字の直接入力用
  202 符号を MJ 面と共有します。GJ 面の合計は明朝 9,422、ゴシック 9,624。
  フォントを切り替えても行長や字形が一致するとは限りません。
  装飾、分数、ルビなど、RC と組版機能が異なります。GID は互換ではありません。

字形の出典
  Noto Sans CJK JP と Noto Serif CJK JP は部品および字形の供給元です。
  Noto に収録のない漢字を、同じ書体の別の字の輪郭から組みました。
  ゴシック 489 字、明朝 549 字。二書体で採用した字の集合は異なります。
  未採用の箇所には文選 KAGE v0.14.0 の既定ウェイトの字形が残っています。
  変体仮名等 286 字は Noto Serif Hentaigana と Noto Sans Hentaigana の
  各 Regular から。Sans は公開原稿 3aa4d30 をローカルでビルドし、未割当の
  archaicYehiragana を U+1B001 に入れました。177 組の濁点・半濁点も両書体で再配置。
  GJ の原字はデジタル庁の追加文字行政事務標準明朝 20260818。明朝には原字を
  直接採用。ゴシックは校正版 2 の独立した OFL の GJ 面を使い、GJ000632 など
  9 字を原字から新たに引き直しました。
  この試作の生成には IPAex・IPAmj・文選明朝 RC のフォントを使いません。
  文選 KAGE の出典と利用条件は UPSTREAM/ にあります。

確認例
  𠮭  U+20BAD   「叫」の口へん、「的」の右側と異体字の横画
  𣳘  U+23CD8   「清」のさんずいと、縦画の間隔を詰めた「丗」
  湮  U+6E6E に U+E0102、U+E0103、U+E0104 を付けた三つの形
  ㇷ゚  U+31F7 U+309A と U+100242 は横書きと縦書きでそれぞれ同じ形

確認の限界
  GJ の変体仮名と明記された 7 字に、目視候補 154 字を加えて比較しています。
  候補は網羅的な抽出や読みの確定を意味しません。ゴシックで原字と比べて
  黒い画の欠落、白い部分の欠落・合流の疑いがある箇所は DATA/Sans-GJ.tsv に
  記録しました。256 px の画像による警告で、誤字の判定ではありません。
  異体字の割当には GlyphWiki 上の同一参照先を手がかりにしたものがあります。
  全字の字体を人手で校正していません。既存の補完字形には「切」を含め、
  異なる GID でも描画結果が同じものがあります。既定の字形の正しさや
  人名の書き分けを保証できません。公用文書や本番での利用は避けてください。

記録
  QA.json に元ファイルの SHA-256、入力件数、描画検査と既存の重複例を記載。
  DATA/Sans.tsv と DATA/Serif.tsv は符号位置から引ける字形別の出典表です。
    base          文選 KAGE から継承。元の版が Noto 由来のものも含む
    body          Noto の漢字をそのまま採用し、二次曲線に変換
    linked        登録異体字と Adobe-Japan1 の対応から選んだ Noto 字形
    parts         Noto の二字から輪郭を抜き出して配置
    parts-manual  個別に調整した「𠮭」「𣳘」
    variant       Noto から個別に選んだ既定・異体字形
    variant-parts 部品の組み直しによる異体字
    terminal      横画の端や間隔を調整した異体字
    kana          Noto の合成済み仮名。横と縦の順で出典を記載
    hentaigana    書体ごとの Noto 変体仮名等
    kana-mark     Noto の本体と濁点・半濁点。各倍率と移動量を併記
    gj-original   追加文字行政事務標準明朝からの明朝
    gj-proof      ゴシック校正版 2 の GJ 面から継承
    gj-cursive    行政原字の曲線から引き直したゴシック
    hint          Apple 日本語変換用の私用符号。空白の仮実装
  DATA/*-repairs.tsv に接点、短い折り返し、輪郭の向きを調整した箇所と、
  256px で調整前後の濃淡を重ねた一致度を記録しました。
  この調整には補完に使った文選 KAGE の字形も含みます。
  DATA/*-GJ.tsv は GJ 番号別の比較結果です。ink_delta と counter_delta は
  10 画素以上の黒と白の領域数の差、ink_lost、counter_lost、counter_merged は
  原字の黒と白の領域を試作に重ねて判定した欠落・合流の数です。
  DATA/source-gj-cursive.json は補正した 9 字の輪郭です。座標は 4,096 em、
  ~ は二次曲線の制御点。GJ 番号はフォント内での GID とは異なります。
  DATA/source-*.tsv は部品と異体字の採用表です。輪郭番号は 0 始まり、
  移動量は元フォントの 1,000 分の 1 em 単位、右・上が正です。

These modified fonts are distributed under the SIL Open Font License, Version 1.1.
See OFL.txt, NOTICE.txt and the original notices and terms in UPSTREAM/.
Independent modifications by moji contributors, 2026. No endorsement is implied.
https://github.com/notofonts/noto-cjk
https://github.com/notofonts/hentaigana/tree/3aa4d30ee04254d3d0a69c500de7fda494e3b302
https://www.digital.go.jp/policies/local_governments/character-specification
https://github.com/sorane-dev/moji/releases/tag/bunsen-gothic-v0.25.0-preview.2
https://github.com/sorane-dev/moji/releases/tag/bunsen-v0.14.0
https://www.unicode.org/ivd/data/2026-08-03/
https://glyphwiki.org/
