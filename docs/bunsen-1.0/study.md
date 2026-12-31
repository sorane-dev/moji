# 原字と文選試作の比較

[比較ページ](https://moji.sorane.dev/bunsen/study/)では、文選試作明朝 0.004 と文選試作ゴシック 0.010 の標準 400 を原字と比較できる。[原字を横に並べる](https://moji.sorane.dev/bunsen/study/#pair)と、任意の 2 字を独立に見比べられる。

- [画の交差や囲みを引き直した 19 字](https://moji.sorane.dev/bunsen/study/#contours&mark=1&size=large)と[交差や切れ目を比べる 6 字](https://moji.sorane.dev/bunsen/study/#crossings&mark=1&size=large)
- [GJ000255 と GJ000407 の横画](https://moji.sorane.dev/bunsen/study/#anchors&mark=1&size=large)と[横画、点、囲みを見直した 33 字](https://moji.sorane.dev/bunsen/study/#strokes&mark=1)
- [画の間隔と線幅を見直した 113 字](https://moji.sorane.dev/bunsen/study/#spacing&mark=1&size=large)と[接触の多かった 20 字](https://moji.sorane.dev/bunsen/study/#dense&mark=1)
- [画の接触を直した 61 字](https://moji.sorane.dev/bunsen/study/#contacts&mark=1)と[優先して調べた 39 字](https://moji.sorane.dev/bunsen/study/#priority&mark=1)
- [GJ000255 と GJ000407 の修正箇所](https://moji.sorane.dev/bunsen/study/#q=GJ000255+GJ000407&joins=1&mark=1&size=large)と[横画と接点を直した 170 字](https://moji.sorane.dev/bunsen/study/#joins)
- [左払いの修正案 0.005](https://moji.sorane.dev/bunsen/study/#harai)と[左払いに印を付けて新旧を重ねる表示](https://moji.sorane.dev/bunsen/study/#group=harai&mark=1&overlay=1)
- [行政原字から引き直した崩し字候補 9 字](https://moji.sorane.dev/bunsen/study/#changes)
- [変体仮名など 286 字](https://moji.sorane.dev/bunsen/study/#kana)と[濁点・半濁点 177 字](https://moji.sorane.dev/bunsen/study/#marks)
- [崩し字候補 161 字](https://moji.sorane.dev/bunsen/study/#cursive)と[要確認の GJ 58 字](https://moji.sorane.dev/bunsen/study/#group=check&overlay=1)
- [Noto の部品を組み直したゴシック 489 字](https://moji.sorane.dev/bunsen/study/#sans)と[明朝 549 字](https://moji.sorane.dev/bunsen/study/#serif)

## 収録と表示

[明朝 RC・ゴシック校正版](candidates.md)と同じ 74,412 符号位置と 11,482 異体字列を検索できる。MJ 面と GJ 面をまたいだ入力もできる。原字は MJ に [IPAmj 明朝 006.01](https://moji.or.jp/mojikiban/font/)、GJ に [追加文字行政事務標準明朝 20260818](https://www.digital.go.jp/policies/local_governments/character-specification#mincho-font)を使う。GJ 番号はフォント内の図形名で解決する。共通する 2 つの空白は MJ 面にまとめた。

IPAmj 明朝を参照するのはこの見本の組版時だけ。試作の生成には文選 KAGE、Noto CJK、Noto Hentaigana、GJ 原字と文選ゴシックの独立した GJ 面を使う。[試作の説明と出典](../../scripts/glyph_lab/noto_bunsen/README.txt)を参照。

- 既定の図形が 122 字で異なる。「乂」を入力すると IPAmj の MJ006372 を表示する。文選が選んだ MJ006373 も切り替えて見られる。図形番号で検索するときはその図形に対応する異体字列を優先する。
- IPAmj に直接割当のない互換用私用符号 10,411 件は `data/backward-compat-pup.json` の図形名を使う。8 件の異体字列も対応図形を表示する。この 8 件と既定形の違いは [references.tsv](../../scripts/glyph_lab/noto_bunsen/references.tsv) に記録した。明朝 RC 1 の cmap と format 14 を GID で同梱の `MJ/sources.tsv` の `original_name` に結び、IPAmj の同じ入力の図形名と比較した表である。
- GJ の崩し字候補は資料に記載のある 7 字と、形を見て選んだ 154 字。試作ゴシック 0.010 で残った 58 字は、256 px で原字と比べたときに囲みの消失や合流が疑われる字。実際に誤字かどうかは原資料との照合が必要。

見本は字送りの中心をそろえた SVG で、48 組ごとにまとめて読む。拡大や重ね表示ができる。縦組み、行の詰め、ヒントの効き方は対象外。一覧での比較条件は URL のフラグメントに保存する。文字や番号を入力すると端末内の索引で検索し、該当する SVG を取得する。「画素で比較」を押したときにだけ、その字の PNG を取得する。

## 輪郭と囲みを比べる

「輪郭と囲み」で GJ 追加明朝、ゴシック 0.009、0.010 を並べる。青い丸は見比べる箇所。「重ねる」では朱が 0.009 だけに、緑が 0.010 だけにある部分。字を押して「画素で比較」を選ぶと、保存した 3 書体の小さいサイズでの見え方も調べられる。

- [交差と切れ目の 6 字](https://moji.sorane.dev/bunsen/study/#crossings&mark=1&size=large)では、GJ001820 の左右の夕、GJ006643 と GJ007850 の右上の又、GJ006628 の糸と心を確認できる。GJ006451 の上部中央の点と払いは拡大した原字でわずかに離れる。試作では Noto Sans CJK JP の「多」と同じようにつないだ。
- [GJ005242 と GJ005243](https://moji.sorane.dev/bunsen/study/#q=GJ005242+GJ005243&contours=1&mark=1&size=large)の上は同じ輪郭。下の縦画を GJ005242 は且のように最下段の横画につなぎ、GJ005243 は日と一に分けた。
- [GJ006155、GJ006643、GJ008798](https://moji.sorane.dev/bunsen/study/#q=GJ006155+GJ006643+GJ008798&contours=1&size=large&mark=1)では、24 px でも左の 6 本、左上の 4 本、最下段の左の点がそれぞれ隣の画と分かれるかを確認できる。

### 0.010 の検査結果

[輪郭の検査](../../scripts/glyph_lab/noto_bunsen/contours/outlines.py)では、保存した GJ 9,420 字の輪郭を原字と共通の 1,000 単位の正方形に置き、重なったパスを整理して黒い部分と囲みに分けた。各領域から直接内側にある領域を引くため、囲みの中に点があれば、その点は独立した黒い部分になる。原字で 256 px 換算の面積が黒 20 画素、囲み 25 画素以上の領域を対象とし、試作のどの領域とも黒 19%、囲み 18% 以上重ならなかったものと、複数の囲みで最も重なる相手が同じものを抽出した。

- 0.009 は 256 px の画像で 58 字、輪郭で 38 字、合わせて重複を除き 77 字に警告が出た。輪郭だけで見つかった 19 字を引き直し、0.010 では画像 58 字、輪郭 19 字、合わせて 58 字になった。[輪郭にも差が残った 19 字](https://moji.sorane.dev/bunsen/study/#q=GJ000407+GJ000409+GJ000503+GJ001694+GJ003803+GJ004139+GJ004457+GJ004476+GJ005647+GJ006154+GJ007288+GJ007289+GJ007299+GJ007349+GJ007422+GJ007602+GJ007760+GJ009015+GJ009267&size=large)はすべて囲み 1 個の差。明朝のうろこが隣の画に触れて囲みになる場合もあり、原資料と照合するまで自動で閉じる処理はしない。
- 今回の 19 字で原字の別々の黒い部分が試作の同じ部分と重なった組は、256 px で 38 組から 0 組に減った。256・384・512 px の各 4 位置で、位置合わせの前後とも同じ部分に重なる組はなかった。
- [縦横の検査線 57 本と部分的な検査線 22 本](../../scripts/glyph_lab/noto_bunsen/contours/checks.py)で黒い区間の数を調べた。原字は 128・256・512 px、試作はさらに 32・36・40・48・64・96 px の各 16 位置で検査した。部分的な検査線は指定した下限以上のサイズで使った。0.009 では 57 本のうち 9 字 15 本で、128・256・512 px の全位置で原字より区間が少なかった。0.010 はすべて一致した。画が移動しても区間の数は変わるので、欠画の有無は字ごとに確認する。
- [全位置の検査](../../scripts/glyph_lab/noto_bunsen/contours/placements.py)では FreeType 2.13.2 で 24〜64 px の各整数サイズに対し、縦横に 1/64 px 刻みでずらした。19 字で計 3,190,784 通りの黒い部分と囲みが、1,000 px の同じ試作と一対一に対応した。点と横画を調べる 23 本の検査線も位置に追従させ、黒い区間の数を確認した。16・20・22 px は各 64 位置で個数のみ調べた。一致は各 1,216 通り中 133・671・1,016 通り。24 px 未満や別の表示環境では画の間がつぶれることがある。

## 横画や点の見え方を比べる

「横画と点」で GJ 追加明朝、ゴシック 0.008、0.009 を並べる。字を押して「画素で比較」を選ぶと、保存した 3 書体を FreeType で描いた画像に切り替わる。16・20・24・25・26・27・28・32・40 px の 9 サイズで、横と縦にそれぞれ 1/4 px 刻みで位置を動かせる。「白黒で確認」は濃さが 128/255 以上の画素を黒で示す。通常の拡大図やその下の小さな見本はブラウザが SVG を描いたものなので、この画像と差が出る。

- [先頭の 2 字](https://moji.sorane.dev/bunsen/study/#anchors&mark=1&size=large)は [0.006 で復元した横画と接点](https://moji.sorane.dev/bunsen/study/#q=GJ000255+GJ000407&joins=1&mark=1)を引き継ぎ、小さいサイズでの間隔を見直した。GJ000255 の月の上と右上の横画、GJ000407 の車の縦画の起点を調べる。
- [黒い部分の位置を調べた 18 字](https://moji.sorane.dev/bunsen/study/#ink&mark=1)は 0.008 で黒い部分の欠落が疑われた全例。GJ006342 の短い横画、GJ005501 の二つの火の点と玉の点を見比べられる。
- [囲みの位置を調べた 13 字](https://moji.sorane.dev/bunsen/study/#counter&mark=1)は、0.008 の囲みの警告が 1,000 px でも残り、原字と位置を合わせると消える字。GJ004967 は中央の小さな囲みと右の阝の内側を広げた。位置の違いだけでも警告は出るため、[抽出](../../scripts/glyph_lab/noto_bunsen/strokes/audit.py)の後に個別に見比べた。

### 0.009 の検査結果

[33 字の検査](../../scripts/glyph_lab/noto_bunsen/strokes/checks.py)では、原字の別々の黒い部分が位置合わせの前後とも試作の同じ部分と重なる組を数えた。256 px の原点で 80 組から 0 組に減り、256・384・512 px の各 4 位置でも 0 組。各字 3 本、計 99 本の検査線と部分的な 16 本で、原字と同じ数の黒い区間が見えることも確認した。99 本のうち 22 字の 34 本では、0.008 で黒い区間が 128・256・512 px の各 16 位置すべてで原字より少なかった。検査線を横切る画の位置が変わっても本数は変わる。

[全位置の検査](../../scripts/glyph_lab/noto_bunsen/strokes/placements.py)では 1/64 px 刻みで縦横にずらした。GJ000255 は 24 px で月側 5 本、右上 3 本の両方が見える位置が 4,096 通り中 2,176 通りから全位置に、GJ000407 は 28 px で車の左右に 7 本ずつ見える位置が 1,152 通りから全位置に増えた。GJ000407 は 28〜64 px、それ以外の 32 字は 24〜64 px の整数サイズ、計 5,525,504 通りで黒い部分と囲みが同じ試作の 1,000 px の見本と一対一に対応した。GJ000407 の 24・25 px は 7 本が分かれる位置がなく、26・27 px も位置によってつながる。

全 GJ 9,420 字の要確認は 88 字から 58 字に減った。黒い部分の欠落候補は 18 字から 0 字。今回の変更分では [GJ000407 と GJ004515](https://moji.sorane.dev/bunsen/study/#q=GJ000407+GJ004515&strokes=1&mark=1)に囲みの警告を残した。GJ000407 は車の上の囲みが右に開く。GJ004515 は原字でも 256・384 px では囲みが 4 個、512・1,024・2,048 px では 3 個になる。0.009 ではどのサイズでも 3 個。

## 画の間隔と小さな表示を比べる

「画の間隔」で GJ 追加明朝、ゴシック 0.007、0.008 を並べる。青い丸は比較箇所。字を押すと拡大図の下に小さいサイズの見本が出る。「重ねる」で右欄の朱が 0.007 だけにある部分、緑が 0.008 だけにある部分になる。

- [GJ007466・GJ000539・GJ007634](https://moji.sorane.dev/bunsen/study/#q=GJ007466+GJ000539+GJ007634&spacing=1&mark=1&size=large)では、下の四点、歯の中の四つの「人」、左の短い横画をそれぞれ見比べられる。
- [横画と縦画の先端を直した 4 字](https://moji.sorane.dev/bunsen/study/#q=GJ000792+GJ008195+GJ002678+GJ004978&spacing=1&mark=1&size=large)では GJ000792 の「正」のすぐ下と GJ008195 の囲みの中の横画を確かめられる。GJ002678 と GJ004978 は横画より上に出るべき縦画を残した。
- [小サイズでの修正 5 字](https://moji.sorane.dev/bunsen/study/#smalltype&mark=1&size=large)では GJ000495 の左下の四点、GJ003537 の「目」とその下の横画、GJ006455 の「母」の二点を見比べられる。24 px で 64 位置を調べると、0.007 の 61 字のうちこの 5 字で計 88 通り、黒い部分や囲みの数が変わった。0.008 は 0 通り。
- 0.007 のほかの 56 字では、[線幅を調整した 37 字](https://moji.sorane.dev/bunsen/study/#weight&mark=1)と、[より細かく位置をずらすと差が出た 16 字](https://moji.sorane.dev/bunsen/study/#fine&mark=1&overlay=1)を見直した。GJ003082、GJ004189、GJ007635 は輪郭をそのまま使った。

[台帳](../../scripts/glyph_lab/noto_bunsen/spacing/spacing.tsv)と[輪郭](../../scripts/glyph_lab/noto_bunsen/spacing/spacing.json)に 113 字の変更を記録した。Noto Sans CJK JP Regular の部品と個別の作図を使用。0.007 の MJ 面、GJ の崩し字候補 161 字、変体仮名、文字の割り当てと字送りは変えていない。GJ007455 の右端を収めたため、GJ 面全体の右端と横組みの集計値も保存後に再計算して照合する。

### 接触の抽出と画の検査

1. [抽出手順](../../scripts/glyph_lab/noto_bunsen/spacing/audit.py)では、崩し字候補を除く GJ 9,259 字を原字と比べる。面積 10 画素以上の黒い部分の減少数と、囲みの増加数を符号付きで足す。256・384・512 px の各 4 位置で和が常に 5 以上だったのは 0.007 で 55 字、0.008 で 0 字。うち 49 字は従来の警告に出ていなかった。和が常に 6 以上の 20 字を優先した。
2. 原字では別の黒い部分が、位置合わせの前後とも試作の同じ部分に重なる組を数えた。数え方は次節の 0.007 と同じ。256 px の原点で 55 字の合計が 414 組から 0 組に、うち優先 20 字は 179 組から 0 組になった。前回の 61 字を加えた 116 字について、0.008 では 12 条件とも接触と黒い部分の消失の検出は 0。
3. [画の検査](../../scripts/glyph_lab/noto_bunsen/spacing/checks.py)では 116 字の検査線 348 本に加え、短い線 25 本で横画や縦画の先、点の間も調べる。前回の検査線は同じ位置に残した。原字の 128・256・512 px 各 16 位置と比べ、0.007 で全 48 条件とも黒い区間が少なかったのは 37 字の 58 本。0.008 は全て一致し、試作だけを調べる 32・36・40・48・64・96 px でも所定の本数を確認した。短い線には個別の最小サイズを設定した。

### 小さいサイズと残る課題

[画と囲みの対応検査](../../scripts/glyph_lab/noto_bunsen/spacing/screen.py)では保存した試作自体を 1,000 px で描き、ヒンティングを使わず縮小表示したときに形の区切りが保たれるかを調べる。白を 0、黒を 255 としたときに 128 以上を黒として、黒は斜めも含む 8 近傍、白は上下左右の 4 近傍でつながりを判定する。部分の個数が同じでも別の点が消えたり合流したりすることがある。そこで、外側の白を含め、双方から見て重なりが最大になる相手が一意に対応することを確かめる。画素の中心だけでは決まらない場合は各画素を縦横 5 分割して調べ直す。GJ003537 は「目」の下の横画の濃さも調べる。

- 通常のビルドは 24〜64 px の各整数サイズで縦横 8 位置ずつを調べる。116 字の 304,384 通りが全て対応した。別途 [1/64 px 刻みの検査](../../scripts/glyph_lab/noto_bunsen/spacing/placements.py)で縦横 64 位置ずつ、合計 19,480,576 通りを再検査できる。
- 24 px 未満ではつぶれが残る。縦横 8 位置ずつで黒い部分と囲みの**個数**が合うのは 7,424 通り中、16 px で 1,152、20 px で 5,353、22 px で 6,765 通り。比較ページの SVG はブラウザーが描くので、FreeType の数値と実際の見え方は異なる。
- [GJ の要確認](https://moji.sorane.dev/bunsen/study/#check)は 256 px の原点で 92 字から 88 字になった。[5 字で警告が解消](https://moji.sorane.dev/bunsen/study/#q=GJ005177+GJ002998+GJ000902+GJ004978+GJ005893&spacing=1&mark=1)し、[GJ007395 に囲みの警告が付き、GJ000539 でも警告が続く](https://moji.sorane.dev/bunsen/study/#q=GJ007395+GJ000539&spacing=1&mark=1)。この 2 字では原字の囲みの数が 256 px と 512 px で異なる。前回の 5 字と合わせて 116 字中 7 字を要確認に残した。別の位置では GJ000792 と GJ005801 にも囲みの警告が出る。検査線の外の画、異体字の違い、文章に組んだときの濃さには引き続き目視確認が必要。

## 画の接触を比べる

「画の接触」で GJ 追加明朝、ゴシック 0.006、0.007 を並べる。青い丸は見比べる位置の目安。「重ねる」で右欄の朱が 0.006 だけに残る部分、緑が 0.007 だけにある部分になる。文字検索と「全分類から選ぶ」のどちらからでも版を切り替えられる。

- [GJ006625 と GJ006623](https://moji.sorane.dev/bunsen/study/#q=GJ006625+GJ006623&contacts=1&mark=1&size=large)の右上では、枠の中の「米」と「夕」をそれぞれ枠から離した。「耳」と右下の「心」は同じ形にそろえた。
- [GJ000355 と GJ000495](https://moji.sorane.dev/bunsen/study/#q=GJ000355+GJ000495&contacts=1&mark=1&size=large)の右上の交差の下に、前者では独立した点があり、後者では斜画につながる。右下の交差で左上に伸びる短い斜画は両方に必要。
- [GJ003201・GJ003202・GJ003206・GJ003207](https://moji.sorane.dev/bunsen/study/#q=GJ003201+GJ003202+GJ003206+GJ003207&contacts=1&mark=1)では、上部の横画のうちどれを縦画で止め、どれを外まで伸ばすかが異なる。

[台帳](../../scripts/glyph_lab/noto_bunsen/contacts/contacts.tsv)の 61 字を、Noto Sans CJK JP Regular の部品と個別の作図で引き直した。点や払いを移すときは原字を見て、接続する位置と離す位置を区別した。確定した[輪郭](../../scripts/glyph_lab/noto_bunsen/contacts/drawings.json)を 4,096 分の 1 em 単位で保存した。ビルド時は 0.006 に適用し、保存した OTC の 2 面を開き直して、変更箇所がこの 61 字に限られることを検査する。文字の対応、字送り、合成字の参照先、MJ 面の字形は 0.006 と同じ。

### 抽出と再検査

1. [抽出手順](../../scripts/glyph_lab/noto_bunsen/contacts/audit.py)では GJ 9,420 字のうち崩し字候補 161 字を除く 9,259 字を対象とする。256 px で面積 10 画素以上の領域を数え、原字より黒い部分が 5 個以上少ないか、囲みが 4 個以上多い字を拾う。0.006 で 60 字、0.007 で 0 字。修正対象には、この条件外で目視で接触を見つけた GJ005190 も含めた。
2. 60 字のうち、従来の警告が付かず、256・384・512 px の各 4 位置で、微小領域を含めても除いても上の条件を満たし、各サイズの原点で接触を検出した 39 字を優先した。
3. 原字の面積 20 画素以上の黒い部分について、面積の 19% 以上と重なる試作側の黒い部分のうち重なりが最大のものを調べる。原字の二つの部分が、位置合わせの前後とも同じ部分に対応する場合に 1 組と数える。256 px の原点で優先 39 字は 475 組から 0 組に、61 字全体では 689 組から 0 組になった。複数の画が一つにつながると多くの組を数えるため、件数は誤った画の本数とは異なる。0.007 の 61 字では上の 12 条件とも 0 組で、黒い部分の消失の警告もなかった。
4. [画の検査](../../scripts/glyph_lab/noto_bunsen/contacts/checks.py)では各字を縦・横に横切る計 183 本の検査線を置いた。128・256・512 px の各 16 位置で原字と黒い区間の数を照合し、試作については 32・36・40・48・64・96 px でも同じ本数を確認した。0.006 で全 48 条件とも区間数が足りなかった線は 46 字の 77 本。0.007 は全て一致した。さらに短い検査線 10 本で斜画の先端、「母」の二点、草冠の内側、「重」の七本の横画、「人」の足を調べた。
5. 保存した試作を FreeType のヒンティングなしで描画し、濃度 128 以上を黒とした。黒は斜めを含む 8 方向、白は上下左右の 4 方向でつなぎ、微小領域も含めて数えた。設計した黒い部分と囲みの個数がそろったのは、27〜64 px の各整数サイズで 1/8 px 刻みの全 64 位置、計 148,352 通り。24 px では 3,904 通りのうち 3,816 通りで一致し、[5 字](https://moji.sorane.dev/bunsen/study/#q=GJ000224+GJ000495+GJ003537+GJ006455+GJ007180&contacts=1&mark=1)で差があった。特に GJ006455 は「母」の二点がつぶれやすい。この検査では、線を通さなかった箇所の画の欠けや実際の組版での読みやすさまでは保証できない。

### 256 px で要確認の字

GJ 全体で黒い部分の警告が 22 字から 19 字、囲みの警告が 70 字から 73 字になり、合計は 92 字のまま。[5 字が対象から外れ](https://moji.sorane.dev/bunsen/study/#q=GJ006625+GJ005190+GJ002507+GJ006386+GJ003537&contacts=1&mark=1)、[別の 5 字に囲みの警告](https://moji.sorane.dev/bunsen/study/#q=GJ008604+GJ006455+GJ003082+GJ003803+GJ007422&contacts=1&mark=1)が付いた。原字の小さな隙間が閉じると、表示サイズによって囲みの数が変わる。GJ007422 では右のウロコが下の横画と接してできた囲みを開け、横画七本を維持した。これらの警告は比較ページにも残している。

| GJ 番号 | 原字 256 px | 原字 512 px | 0.007 の両サイズ | 確認箇所 |
| --- | ---: | ---: | ---: | --- |
| GJ003082 | 6 | 5 | 5 | 左の囲みと横画 |
| GJ003803 | 5 | 4 | 4 | 「口」の上の空き |
| GJ006455 | 4 | 3 | 3 | 「母」の下の点 |
| GJ007422 | 5 | 5 | 4 | 「重」の右下 |
| GJ008604 | 5 | 2 | 2 | 左上の四つの「人」 |

## 横画と接点を比べる

「横画と接点」を選ぶと、GJ 追加明朝、ゴシック 0.005、0.006 が並ぶ。「修正箇所に印」で修正前後の同じ位置に青い丸を付ける。「重ねる」を選ぶと、右の欄で 0.005 だけの部分が朱、0.006 だけの部分が緑になる。文字を検索してから比較する版を切り替えることもできる。

| GJ 番号 | 0.005 までの形 | 0.006 での変更 |
| --- | --- | --- |
| GJ000255 | 左上の「月」の上と右上の折れに横画が 1 本ずつ足りない | 2 本を戻し、下の「皮」の二つの払いも離した |
| GJ000407 | 下の「車」の縦画が最初の横画から上に出る | 横画の上端で止め、横画の間隔を調整し、左上の払いの小さな角も取った |
| GJ002668 | 「酉」の内側の横画 2 本と底が太い帯になる | 3 本を分けて白い間隔を取った |
| GJ007161 | 左の縦画 3 本をつなぐ横画が見えない | 横画を入れ、上の点も隣の画から離した |

最初の 2 字は 0.004 と 0.005 で同じ輪郭だった。[校正版 2 の記録](gothic-openings.tsv)では GJ000255 の右上の開きを「離した」と記載しており、横画の欠落を見落としていた。GJ000407 の上の囲みは右側が開いたままで、下の「車」を直した後も要確認に残す。

[変更台帳](../../scripts/glyph_lab/noto_bunsen/joins/joins.tsv)の先頭 9 字を個別に描き直した。別の 161 字では、直線の途中に出た短い段差 284 か所を元の点番号で指定して平らにした。字形の違いを示す縦画や曲線の端を一律に切る処理は行わない。0.005 と 0.006 の両方で変更した 92 字は、それぞれの版の図形を取り出して比較する。MJ 面の字形、崩し字候補、変体仮名、文字対応、字送り、合成用の参照先は維持した。

### 画の検査

- 9 字には[縦の検査線 17 本](../../scripts/glyph_lab/noto_bunsen/joins/checks.py)を設定した。128・256・512 px で描画位置を縦横それぞれ 1/4 px ずつずらした 16 位置で、黒い区間の数を原字と照合する。例えば GJ000255 は左から 321/1000 em の位置で 4 区間から 5 区間に、784/1000 em では上の曲がりも含めて 2 区間から 3 区間に戻る。GJ000407 は「車」の縦画と両脇の 3 か所で最初の黒の高さも比較する。この 2 字は同じ条件で修正前の 0.005 に対しても検査し、横画の欠落と縦画の突き出しを検出できることを確認する。
- さらに 32・36・40・48・64・96 px の各 16 位置で、ゴシックの同じ検査線を調べる。明朝は小さいサイズで細い画が二値化のしきい値を下回ることがあるため、拡大した原字で確認した本数と照合する。
- 161 字では 16・20・24・28・32・40・48・64・96・128 px の各 16 位置で、0.005 と黒い部分と囲みの数が同じことを確かめた。個数が同じまま画が抜ける例もあるので、この検査だけで採否を決めない。
- 256 px の GJ 全体の警告は黒い部分が 22 字、囲みの消失・合流が 70 字。GJ000255 が後者から外れた。検査線の外の欠落や異体字の同定、本文サイズでの読みやすさは別に調べる必要がある。

## ゴシックの払いを比べる

「払いの修正案」を選ぶと、原字、試作ゴシック 0.004、修正案 0.005 の順に並ぶ。「重ねる」で右欄の朱が 0.004 のみ、緑が 0.005 のみの部分になる。青い丸は左払いの先端付近を示す。試作ゴシックが同じ字形を使う場合は一覧に一度だけ載せ、検索時は対応する全ての原字から引ける。変更は MJ 面 19,930 字形、GJ 面 598 字形。変更のない字も同じ条件で見られる。

- [GJ000089 と MJ021790](https://moji.sorane.dev/bunsen/study/#q=GJ000089+MJ021790&harai=1&mark=1&size=large)では左下の線幅を見比べられる。GJ000089 は上の横画も調整した。
- [にんべんと右側を組み直した 3 字](https://moji.sorane.dev/bunsen/study/#q=GJ000012+GJ000018+GJ001038&harai=1)を含む GJ の 173 字に、Noto Sans CJK JP Regular のにんべんを使った。部品名は取り出し元の字を表す。

補正は 0.004 のうち文選 KAGE 由来の漢字と GJ 校正版由来の字形に限る。変体仮名・崩し字候補や複合字形が参照する部品は除外した。原字比較用の IPAmj 明朝は補正に使わない。払いの先端だけが細い斜めの切り口と、奥まで細る形を区別する。後者に対し、近くの画と距離を取り、元の曲線に接線を合わせて先を引き直す。16・24・32・48・64・128・256 px の固定位置で黒領域と囲みの数を調べ、64 px 以上で数が変わる場合と、それ未満で数が減る場合は採用しない。小さいサイズでの分離や、異なる描画位置・環境での見え方は別に確認する必要がある。

自動補正した 34,872 か所について、保存した新旧のフォントを 512 px で描画し直した。各先端から推定線幅の 0.75 倍と 1.4 倍だけ内側で、画に直交する黒の幅を測った。新しい切り口と黒の区間を一意に追えた 34,207 か所で、前者を後者で割った比の中央値は 0.69 から 0.99 に変化した。線幅の維持を測る指標であり、字形全体の良否や原字との一致を判定するものではない。

## 再生成と検証

Python 3.12、C++20、curl、unzip、Node.js 24 を用意する。次のスクリプトは一時ディレクトリに専用の仮想環境を作り、固定したリリースと原稿を取得する。最初の引数は手書き検索と共用できる原本の置き場。生成先は既定で `site/public/bunsen/study/data/`。原本、OTC、生成物はリポジトリに追加しない。

```sh
bash scripts/build_bunsen_study_site.sh work/moji-originals
TEST_STUDY_DATA=1 node --test site/bunsen-study.test.mjs
python3 -m http.server --bind 127.0.0.1 --directory site/public 8080
```

[ローカルの比較ページ](http://127.0.0.1:8080/bunsen/study/)を開く。原本のライセンスへのリンクは配信環境の手書き検索と共用している。

既に試作と原本がある場合は、以下で配布済みの書体との対応検査と見本の再生成だけを実行できる。各変数は絶対パスを指定する。Python には `scripts/glyph_lab/requirements-replay.txt` の依存が必要。

```sh
cd scripts/glyph_lab
python -m noto_bunsen.compare "$MINCHO_RC_OTC" "$GOTHIC_PREVIEW_OTC" "$STUDY_DIR"
python -m noto_bunsen.plates "$STUDY_DIR" "$IPAMJM_TTF" "$ACGJM_TTF" "$WEB_DATA"
python -m noto_bunsen.harai "$STUDY_DIR" "$KAGE_DIST" "$NOTO_DIR" "$OUT" --jobs 2 --sheets "$WEB_DATA"
cp "$OUT/BunsenStudySans-v0.005/NOTICE.txt" "$WEB_DATA/NOTICE-0.005.txt"
python -m noto_bunsen.joins "$OUT/BunsenStudySans-v0.005" "$ACGJM_TTF" "$OUT" --sheets "$WEB_DATA"
cp "$OUT/BunsenStudySans-v0.006/NOTICE.txt" "$WEB_DATA/NOTICE-0.006.txt"
python -m noto_bunsen.contacts "$OUT/BunsenStudySans-v0.006" "$ACGJM_TTF" "$OUT" --sheets "$WEB_DATA"
cp "$OUT/BunsenStudySans-v0.007/NOTICE.txt" "$WEB_DATA/NOTICE-0.007.txt"
python -m noto_bunsen.spacing "$OUT/BunsenStudySans-v0.007" "$ACGJM_TTF" "$OUT" --sheets "$WEB_DATA"
cp "$OUT/BunsenStudySans-v0.008/NOTICE.txt" "$WEB_DATA/NOTICE-0.008.txt"
python -m noto_bunsen.strokes "$OUT/BunsenStudySans-v0.008" "$ACGJM_TTF" "$OUT" --sheets "$WEB_DATA"
cp "$OUT/BunsenStudySans-v0.009/NOTICE.txt" "$WEB_DATA/NOTICE-0.009.txt"
python -m noto_bunsen.contours "$OUT/BunsenStudySans-v0.009" "$ACGJM_TTF" "$OUT" --sheets "$WEB_DATA"
cp "$OUT/BunsenStudySans-v0.010/NOTICE.txt" "$WEB_DATA/NOTICE-0.010.txt"
python -m noto_bunsen.harai.widths "$STUDY_DIR" "$OUT/BunsenStudySans-v0.005"

# 任意。2 版それぞれの全 GJ の検査表と抽出結果を新しいディレクトリに書く
python -m noto_bunsen.contacts.audit "$ACGJM_TTF" "$OUT/BunsenStudySans-v0.006" "$OUT/BunsenStudySans-v0.007" "$OUT/gj-screening"
python -m noto_bunsen.spacing.audit "$ACGJM_TTF" "$OUT/BunsenStudySans-v0.007" "$OUT/BunsenStudySans-v0.008" "$OUT/gj-spacing"
python -m noto_bunsen.strokes.audit "$ACGJM_TTF" "$OUT/BunsenStudySans-v0.008" "$OUT/BunsenStudySans-v0.009" "$OUT/gj-strokes"
python -m noto_bunsen.contours.audit "$ACGJM_TTF" "$OUT/BunsenStudySans-v0.009" "$OUT/BunsenStudySans-v0.010" "$OUT/gj-contours"

# 任意。0.008〜0.010 を開き直して、各サイズで 4,096 通りの位置を検査する
python -m noto_bunsen.spacing.placements "$OUT/BunsenStudySans-v0.008" --workers 4 > "$OUT/positions.json"
python -m noto_bunsen.strokes.placements "$OUT/BunsenStudySans-v0.009" --workers 4 > "$OUT/positions-009.json"
python -m noto_bunsen.contours.placements "$OUT/BunsenStudySans-v0.010" --workers 4 > "$OUT/positions-010.json"
```

`STUDY_DIR` は展開済みの `BunsenStudy-v0.004`、`KAGE_DIST` は `BunsenKAGEGothic-v0.14.0.zip` のあるディレクトリ、`NOTO_DIR` は `NotoSansCJK-Regular.ttc` のあるディレクトリを指定する。出力先に同じ版がまだない状態で `--sheets "$WEB_DATA"` を省くと、[払いの試作](../../scripts/glyph_lab/noto_bunsen/harai/README.txt)、[横画と接点の試作](../../scripts/glyph_lab/noto_bunsen/joins/README.txt)、[画の接触の試作](../../scripts/glyph_lab/noto_bunsen/contacts/README.txt)、[画の間隔の試作](../../scripts/glyph_lab/noto_bunsen/spacing/README.txt)、[横画と点の試作](../../scripts/glyph_lab/noto_bunsen/strokes/README.txt)、[輪郭と囲みの試作](../../scripts/glyph_lab/noto_bunsen/contours/README.txt)の説明と変更台帳を含む確認用 ZIP を作る。0.004〜0.010 は同じ書体名なので入れ替えて使う。

0.008 の OTC は 30,136,424 バイトで、0.007 より 7,812 バイト小さい。SHA-256 は `39eba66639713ea28b13ba2579a01f3f4a6dfe2848ae9f196b87506b687d8935`。
0.009 の OTC は 30,133,004 バイトで、0.008 より 3,420 バイト小さい。SHA-256 は `14f9ba11085d8c2917c2d4d691873fdba985e99a1d584fc3425dd14e9b796007`。
0.010 の OTC は 30,130,760 バイトで、0.009 より 2,244 バイト小さい。SHA-256 は `6a058cbf4eecee6f8da03c3dbd2c0df2e214992f3170d2b42199065c3d9a20a4`。試作の変更は配布中の文選ゴシック校正版 2 に適用していない。

入力原本と保存済み OTC の SHA-256、文字の対応、GJ の件数を検査してから見本を作る。配信時のテストは全件の検索に加え、全 SVG の行数・原字と試作の有無・空白の識別・別の既定形の有無を検証する。
