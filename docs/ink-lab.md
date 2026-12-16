# 作字実験室　漢字・かな・崩し字を別々の単位で学ぶ

**[作字台で「嵐」を読む](ink-lab-read.md)** では、一字の画像から二つの部品を選んで KAGE 原稿を組む。 [一画の校正](ink-lab-frame.md) では、外字16字を例に、同じ位置で原稿の修正案と書体の違いを比べられる。

**[筆端の試し刷り](ink-lab-finish.md)** では KAGE の各画に鱗、左右の払い、はねの曲線を生成。書き出した TTF・CFF と定義の変更案67件で検査した。[「永」の拡大](../presets/ink-lab/finish-hook.png) ・ [試し刷りと16組の見比べ](../presets/ink-lab/finish.html)

**[KAGE 校正室](ink-lab-kage.md)** では学んだ黒みを Rust の描画に戻し、定義の変更が本当に必要な字を絞った。[1行の修正を拡大](../presets/ink-lab/kage-review.png) ・ [3ウェイトと異体字を見比べる校正室](../presets/ink-lab/kage.html) ・ [#62〜65への提案と実装](ink-lab-kage.md#四つの-issue-への提案)

**目的は手本にない字を起こし、設計者が形を選び、線を修正できるようにすること。** 前の[文選 作字室](type-lab.md)で肉付けに使った KAGE を外し、どこまで進めるかを調べた。調査の根拠と採用しなかった方法は[研究地図](ink-lab-research.md)、実装は [scripts/inklab](../scripts/inklab/)、数値と入力ファイルの指紋は[集計記録](../presets/ink-lab/results.json)にある。

## まず自分で見比べる

**骨格が決まった後に、どんな終筆を描くか。** [筆端の実験室](ink-lab-nibs.md)では、手本の活字を読んで一画ずつ太さと位置を決め、鱗・払い・はねを描く。[64字の手本から「心」の上はねまで描く](ink-lab-nibs.md#上はねと画の間を学ぶ) · [明朝で比べる](../presets/ink-lab/nibs-craft.png) · [ゴシックで比べる](../presets/ink-lab/nibs-craft-gothic.png) · [64字×4書体のOTF・SVG・編集記録](../presets/ink-lab/nibs-craft.zip)。[筆順の分からないフォントの輪郭から筆端を見つける](../presets/ink-lab/nibs-prints.png)こともできる。同じ切り口から、白の量や手本の書体に応じて鱗・払い・はねを描く。[「木」と「小」の試し刷り](../presets/ink-lab/nibs.png) · [試し書きで補正した4字](../presets/ink-lab/nibs-practice.png) · [10,049字の単独版](../presets/ink-lab/nibs.html) · [外字を持ち込む](ink-lab-nibs.md#見本にない字で試す) · [先端を手で調整する](ink-lab-nibs.md#画と画の間に収める) · [保留した字での比較](ink-lab-nibs.md#先端をどこまで作れたか)

[研究報告・A4 1枚](../output/pdf/ink-lab-day-one.pdf) · [作例から各道具を開く](http://127.0.0.1:8765/report.html) · [単独版](../presets/ink-lab/report.html)。後者は同じフォルダーのほかのHTMLと一緒に保存すると各試作へ移動できる。

[旧試作と何が変わったかを見比べる](../presets/ink-lab/comparison.html)。GitHub では「Download raw file」で約15 MB の単独版を保存して開く。[組んだ字の復元](ink-lab-research.md#別の漢字の中から押し込まれる前の姿を復元する)で良くなった「申」、逆に一部が消えてしまった「声」を起点に、明朝とゴシック、標準と太字を比べられる。初めに方式を伏せて試すには、保存した HTML のアドレスの末尾に `?study` を加える。手元で起動中なら[直接開く](http://127.0.0.1:8765/comparison.html?study)。

![明朝・ゴシックの8字。復元で申や臣の形が戻る場合と声の下が消える場合](../presets/ink-lab/comparison.png)

**漢字の作字なら [偏と旁を組む](../presets/ink-lab/compose.html)**。GitHub の「Download raw file」で約14 MB の HTML を保存し、現行の Chrome などで開く。1ファイルで動き、学習環境もネット接続も不要。KAGE、目的字の見本画像、画像生成モデルは使わない。位置が決まった二部品の曲線を入力にして、両側の線と空きに合わせて点を動かす。

1. 「杜」を選ぶ。「補正前と重ねる」で、木偏の縦棒と、土の二本の横棒が動く量を比べる。「据え置き」なら学習した部品の代表をそのまま並べる。「蓋」では上下の部品で試せる。
2. 「まとめて」に「杜松桜樺飴蓋」を入れて「加える」。杜の木偏を左へ動かし、「この部品の修正をほかの字にも使う」を開く。同じ位置で同じ用例を使う松・桜・樺に移せる。杜自体は「組版を更新」で変更を反映する。1字だけ違う用例を使いたいときは、左の部品見本で変更し、改めて更新する。
3. 創作字は左右や上下を指定して二つの部品を選ぶか、`⿰木石` のような式を直接入れる。明示的に文字を指定するまでは私用領域に置く。同じ式の登録字があれば、その番号も選べる。「点を直す」で節点や制御点を選び、矢印キーで1単位、Shift と併用で10単位動かす。全角1,000単位。
4. 「一式を保存」で試し刷りの全字を1本の CFF 形式 OTF と字別 SVG にする。出典、ライセンス、組み方、座標も同梱。編集を再開するときは ZIP から `edit.json` を展開して同じ版で開く。試し刷りが空なら作字中の1字を保存する。明朝とゴシックを別々に最大96字ずつ置ける。閉じる前に各々保存する。

部品は明朝7,133、ゴシック7,148通り。最上位が左右か上下で、両部品を引ける式を持つ符号位置は少なくとも一方で58,977、両方で58,733。**試験済みの字数ではない。** J 指定のない式や稀な部品では、地域字形の違い、欠画、衝突に特に注意。手直しは同じ部品に明示的に転記する機能で、重みの再訓練はしない。

**書体を作るなら [一字の直しを全体に](../presets/ink-lab/family.html)**。約6 MB の単独版を保存して開く。書体を通じて同じ設計を使い、文字によって異なる箇所の輪郭を動かす。明朝・ゴシック各874字を用意した。633字は完成字を伏せて組んだ原稿で、ほかに手本・比較用の実物を含む。

1. 「口を表示」を押して、左の縦画と上の横画の太さを別々に変える。「差」にすると「杜」や「桜」のどこに墨が増えたか調べられる。「太さ・位置・大きさだけ」に切り替え、同じ指示がどう伝わるかを見比べる。
2. 「指示を消す」を押し、「UD 太字」を選ぶ。16字の手本を「一三日機」に絞った場合と比べる。「手本を描く・直す」で1字を描き直して「反映」。台紙の PNG にまとめて描き、白いままの字を使わずに読み込むこともできる。
3. 「点を直す」で点をドラッグ。ふつうは全字に及ぶ指示になる。「この字だけ」は、その字の最終調整。指示は目標で、矛盾があったり既存の動きから外れていたりする場合には届かない。修正の履歴は「戻す」「進む」でたどれる。
4. 上の「偏と旁を組む」から書き出した ZIP の **`curves.json`** を「創作字を読み込む」で開く。私用領域の字にも手本の特徴を移せる。「組み見本」で小さめの縦組みや白抜きを確かめ、「一式を保存」で最大256字の OTF、SVG、検査記録、出典を得る。続きを直すには `family.json` を同じ版で開く。

**欠けた画を直すには [明朝の「声」で検字を試す](http://127.0.0.1:8765/family.html?review&char=声)**。単独版なら明朝で「声」を表示し「二つの原稿を見比べる」。

1. 「殸」の中から復元した案では、下半分が消えている。小さく並んだゴシックの案も見比べる。明朝の左の「この原稿を使う」を押すと、部品から作ったほうに入れ替わる。その字を見本に加えて、直ちに手本や太さの指定を引き継げる。ゴシックの原稿はそのまま。
2. 両方の原稿がある各237字について、最初の原稿を優先して調べたい順に並べた。「墨の過不足の予測」で「強い差」か「広く」を選ぶと、墨が足りない可能性を朱で、多い可能性を青で示す。訓練中の別の字を使って学習した推定値で、初めの原稿と別案に対する表示。目標書体の実物を参照した差分ではなく、太さや位置が異なるだけの場所にも色がつく。色がなくても欠画はありうる。[測り方と限界](ink-lab-research.md#検字する順番と見る場所を学べるか)も参照。
3. 入れ替えるときは当該字にだけ出した点の指示を外す。上の「戻す」で指示ごと元へ戻せる。選び直した原稿は持ち込みと合わせて256字まで。保存した `family.json` には選んだ曲線が含まれる。`family.py --edits` で続けられる。

**線の関係を決めるなら [画と余白](../presets/ink-lab/intervals.html)**。約12 MB。ブラウザで解き直せる形で、各字の輪郭に働く条件を収録。UD 明朝・UD ゴシックは各25字、明朝・ゴシック・楷書風は各16字。漢字はそのうち各19字または10字。かなと約物の見本も同時に試せる。

1. UD 明朝の「森」で「つながり」の1を選び、「つなぐ」。上の木と左下の木が寄る。他の組にも変化が起きたら、白のどこが狭くなったか、「印を隠す」と小さい印面で確認する。「離す」と「自動」にも切り替える。
2. 「線の太さ」を選び、区間を指定して太り方を増減する。単位は全角の1/128。選択した区間での**目標値**が動く。接線の連続性や周りの線も考慮するので、出力の幅は目標値からずれることがある。
3. 「試し刷り」でフォントの太さを変える。「可変フォントを保存」で、全収録字の1軸 CFF2、選択中の字の太い側の SVG、出所と `edits.json` をダウンロード。同じ版の画面か[コマンド](#画と余白を自分の書体で試す)に編集記録を読み戻せる。編集画面は完全にオフラインで動作する。

**太さを展開するなら [太さを作る](../presets/ink-lab/weight.html)**。約2.5 MB の HTML を保存して開く。学習済みの移動量が入った208字の単独見本。7通りの変化から一つを選び、太さの途中と端、画の間に残す白を調整できる。

1. 初めの「森」を標準と重ねる。木の縦画と横画で太り方が違う。UD ゴシックに切り替え、「実物と重ねる」で不足した黒と余分な黒を確かめる。「隙間の保護」を下げるとどの場所が動くかを見る。標準側ではこの軸は動かない。
2. 「お」を選び「点を直す」。緑の節点、黄の制御点をドラッグか矢印キーで調整する。キーボードでは字形にフォーカスを合わせ、角括弧 `[` `]` で点を選べる。Shift と矢印キーで10単位。推定した太さの端だけを直し、標準は固定する。
3. 横組み・縦組みで確認し「可変フォントを保存」。今の書体の全208字、太さと隙間の2軸の CFF2、現在の一字の SVG、編集記録、出所が入った ZIP を作る。`wght` は標準400から300、600または700まで。`CNTR` は100で白を保護、0で一部の合流を許す。読み込み直す場合は同じ版で `edit.json` を指定する。

**崩し字の生成を試すなら [ことばを連ねる](../presets/ink-lab/brush.html)**。GitHub のファイル画面で「Download raw file」を押し、約12 MB の HTML を保存してブラウザで開く。この1ファイルに字母を提案するモデル、字の配置を組むモデル、一列の墨を生成するモデルとフォント出力を収めた。Python、GPU、通信は不要。

1. 「山の花の色」の二つの「の」を見る。右の A から左の B へ、最初の「の」だけ `𛂙`（乃、U+1B099）に変えた。表示を「A と B の差」にすると、隣の字にまで届く変化を見られる。
2. 書きたい言葉に「はるのよにはなをみる」を入れ、「本の指定」を替える。「候補の根拠」で二つの「は」を比べ、「B に使う」を押す。表で一つずつ字母を替えてもよい。「二列を描き比べる」を押して確認する。
3. 「輪郭」と「制御点」で確認し、太さを調整する。「試作一式とフォント」を押すと、単字も生成して TrueType、SVG、PNG、文字列、条件、出典を ZIP にまとめる。縦組みで任意の合字 `dlig` を有効にしたとき、収録した列を一つのグリフに置き換える。漢字とかなで組版が分かれる環境には SVG が使える。

対応は2〜12字、漢字・かな等を合わせて翻刻412種。48の仮名については通常の平仮名を含む136種の字形指定ができる。単字版の `𛀬` は列に訓練例がなく対象外。学習した列の長さは2〜8字。9〜12字は範囲外への試行で、筆順・史実・読みの保証はない。

![同じ構成式の明朝とゴシック、形を変えたかな、読みの同じ変体仮名。漢字の末尾は不首尾な例](../presets/ink-lab/specimen.png)

[試し刷りの HTML](../presets/ink-lab/index.html) をダウンロードし、ブラウザで開く。フォント、選択肢、照合結果とクレジットをこの1ファイルに収録した。GPU、Python、ネット接続はいらない。オンラインでの検索や追加学習は行わない。

[輪郭を直す](../presets/ink-lab/forms.html) は、**ダウンロードした HTML 一つで編集と OTF の書き出しまで**試せる。明朝・ゴシック各72字。最初の組で「図」を選び、「同じ字の初期案」に切り替えて、余計な線の有無を確認する。部品を変えるには右欄の用例を押す。「輪郭ごとに移動」を選べば、点の一つを選んで動かせる。編集結果は「一式を保存」で12字のフォント・試し刷り・SVG・調整記録・出典をまとめて取り出せる。最新の Chrome で動作確認した。任意の新しい式で学習モデルを動かす場合は[ローカル版](#部品を取り替え節点に触れる)を使う。

[欠けた線を探す](../presets/ink-lab/recheck.html) は第二試験の全2,048字を収録した単独版。「評」の右側で何が起きたか、「墨の増減」にチェックを入れて確かめてみてほしい。丸のある位置をクリックすると原字と二案を一緒に拡大できる。画面の文字検索には「半」や `U+534A` も使える。

[偏と冠を動かす](../presets/ink-lab/motions.html) は、木偏、さんずい、草冠など10部品、明朝とゴシック各376字の可変フォント実験。1ファイルを保存してブラウザで開き、「杜」を選んで「左右の幅」を動かす。木偏の縦線と払いがどう連動するか、ほかの字の木偏も動かして比べられる。節点の表示、現在の形の SVG、部品を共有する字の CFF2 可変フォント（OFLの告知を含むZIP）を用意した。保存したフォントでは4軸の初期値は0になる。

[変体仮名の使い分け](../presets/ink-lab/spelling.html) も単独で開ける。「はるのよにはなをみる」の二つの「は」を押し、候補、字母、符号位置を見比べる。用例を追加すると、各候補をその本でどのくらい使うかの予測が変わる。ここでは4個の学習済みモデルがブラウザで候補の確率を計算する。文字の印影はあらかじめ生成したもの。

[本による書風](../presets/ink-lab/books.html) には資料の抜粋と生成例の両方を収録した。下の「自分の目で合わせる」では左右を伏せて実資料と生成字を対応付けられる。最初の組は見分けやすい。「源氏物語と竹斎」や「鼎左秘録と雨月物語」も見てほしい。資料の注釈と読みは生成字に対する自動判定と区別する。

冒頭の試し刷りの収録範囲は以下の通り。

* 漢字は完成字を訓練から除いた633字。入力例で「図州壷我逢岩」を選ぶと、別の文字と判定された箇所に朱点が付く。字を押すと両書体の拡大図、構成式、数値が出る。判定器の取り違えと実際の誤字は一致するとは限らない。
* かなは12文字。上段と下段を見比べ、字を押すと別の輪郭を選べる。試作では「ウへせル」を手本にし、`き` と `さ` は初期案も指定した。
* 崩し字は48の読み、137の符号位置、各2案。下の選択欄を使うと、例えば「に」の中で字母「爾」に対応する2種類を選び分けられる。原資料の注釈と MJ での呼称の違いも確かめられる。
* 画像および試し刷りの生成フォントの利用条件は末尾を参照。比較用の IPAex・IPAmj、古典籍の実画像、訓練用の元フォントは同梱していない。

## 最初に何を指定するか

| 作りたい字 | 指定するもの | 学習するもの | 確かめる箇所 |
| --- | --- | --- | --- |
| 漢字 | 部品と位置関係を表す IDS。別の経路では書体の手本も指定 | 単独・偏・旁・脚などの役割による変形、組み合わせたときに残す白、明朝・ゴシックの線 | 合流、欠画、穴のつぶれ、部品の異同 |
| かな | 見本数文字、離すかつなぐかなどの形の選択 | 輪郭の対応、曲がり、太細、字面。濁点、捨て仮名、縦横の送りは別の判断 | ループ、ふところ、濁点の誤接触、組んだときの濃さ |
| 古典籍の崩し字 | 翻刻、必要なら変体仮名の符号位置、本、隣接文字 | 同じ翻刻に属する複数の形、配置から墨への生成過程、続け字の運び | 読み、字母・形の指定、隣の字への食い込み、同じ形ばかりにならないか |
| 古活字 | 翻字列と字母列、活字の縦の長さ | 一つの活字が受け持つ文字のまとまり、反復する印影に共通する線 | 同じ活字か別彫りか、小さく刷っても線が残るか |

いずれも研究用。高い自動照合率から正字、歴史的な妥当性、書体としての美しさは保証できない。資料の状態、対象文字の選び方、訓練と検証の区別を確認した上で試し刷りを校正する。

## 先に結論を読む

* **表現の上限と生成の難しさを分ける。** 正解を見せた変体仮名286字の再構成で、KAGE の段階的な補正は墨の IoU が 0.8515、可変幅まで使うと 0.9337。自由な輪郭の制御点を元の座標点数に合わせた場合は 0.7666、2倍なら 0.9567 だった。同じバイト数の比較ではない。固定した記法と予算の制約はあるが、有限回の探索で KAGE 全体の理論上限は決められない。
* **漢字では同じ役割の実例が効く。** 完成字の正解を訓練から外した633字に、BabelStone IDS、学習済みの部分効果、明朝とゴシックを同時に予測するネットワークを使った。訓練中の別の字に対象の部品が含まれることは許した。構成式だけで通常の分解をたどれるのは626字。近似部品の展開や、対象の文字自体が別の文字の一部として現れる場合の逆推定を含めて633字。両書体での外部字形照合は全体 93.4% に対し、重ね合わせ12字では29.2%だった。出せることと正しいことは区別する。
* **本当に固定の16字だけに絞るとどうなるか。** [書体に共通する作り方を推定する](ink-lab-research.md#16字だけを見て別の書体の全字に共通する作り方を推定する)実験も追加した。通常の構成式がある626字では重なりが改善する一方、文字照合が低下した。[別の字に含まれる部品から単字を復元](ink-lab-research.md#別の漢字の中から押し込まれる前の姿を復元する)する案を加えると、全633字の BIZ UD 4書体で旧試作に対し IoU は0.6308から0.7103、書体照合は64.65%から71.17%。文字照合は96.96%と97.08%と近く、黒い島・白い穴の対応はなお約3分の2で違いがある。手本は同じで、文字側の入力は異なる。「口」の縦横の太さだけをほかの468字に移した試験もある。
* **補字で手本をどう使うか。** 同一の明朝・ゴシック4書体と共通の337字で、以前の KAGE 経路の IoU は 0.6310、固定14字と位置が一致する部品の用例を最大2字使った `pressure` は 0.7842。入力の内容が異なる。対象482字すべてで出せた値でもない。13書体8系統を等しく重み付けすると `pressure` は 0.6187、手本から得た部品の合成 `stock` は 0.6363。全体で上回るとは言えない。黒い島や穴の違う割合は 0.5918 から 0.5442 に減った。手本は一度の補字に最大16字で、337字を作る過程では BIZ UD 各書体で581字に触れている。用例のどこかに同一印影があった「澗」「醤」は該当2書体の比較から除いた。
* **かなは輪郭のつながりを先に選べる。** 40書体で輪郭を対応付けた。対象92字のうち、4書体以上に例のあるつながり方が複数あったのは37字。制御点と接線に分解した三次曲線を動かし、異体は OpenType の `cv01` 以降と `aalt` に収録できる。複数書体の統計を使っても、一書体の良い見本を常に超えるわけではない。
* **崩し字の翻刻には一つの正解画像を置けない。** 29冊で訓練、7冊で検証、8冊で評価。397文字種各16例で、文字ラベルから直接生成した場合の独立判定器の正答率は54.6%。同じ文字の訓練例を群分けし、16×16の平均配置を条件に加えると87.3%、実例は95.2%。同じ文字内での墨のばらつきは実例より狭い。未学習196字への別試験では、一字12例で文字コードに対応する埋め込みを推定し、そのうち近い3例の配置を使うと81.95%だった。
* **一行ではつなぎ目と読みを両方見る。** 学習時に外した隣接文字の組を含む実際の翻刻列を使い、4字1,445列、8字396列を比較した。連なりをまとめて生成し、境界に近づくにつれ配置の拘束を弱くする方式の全字一致率は82.3%と68.4%。実例でも89.1%と80.6%。平均配置に強く引き戻すと墨のかすみが出るため、途中で拘束を弱める別案も用意した。
* **どの異体を使うかは本にも依存する。** 字母付き注釈と列順が対応する4冊で、同じ読みの候補が複数ある場合を比較。約12%のページの注釈を手本にして残り28,563字を予測すると、訓練全体の頻度では68.3%、本ごとの頻度では73.8%、そこに前後の文字も加えると77.2%。別ページの手本を一切使わない場合には、文脈で確率予測が改善しても最多候補の一致率は下がった。『雨月物語』が20,035字を占める。全時代に共通の規則とは解釈しない。

## 持ち込みの字に太さを加える

学習の再実行、素材の一括取得、PyTorch は不要。Python 3.12 の新しい仮想環境に少数のパッケージだけを入れる。コマンドはリポジトリのルートで実行する。

```sh
python3.12 -m venv work/weight-venv
. work/weight-venv/bin/activate
p=scripts/inklab
python -m pip install -r "$p/requirements-weight.txt"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python "$p/verify_weight_local.py" -v
python "$p/weight.py" --profile ud-mincho --text 杜図縄雪書きかた --out work/ud-proof
```

`work/ud-proof/variable.otf` が2軸の可変フォント。併せて `base.otf`、`result.otf`、一字ごとの SVG、検査値と計算条件の `report.json` を作る。`--full` を加えると対照案、全節点と制御点の整数座標も残る。手本にも含まれている字を `seen` に記録する。実行ごとに新しい出力先を指定する。

```sh
# 「偏と旁を組む」の ZIP から展開した OTF や、自分で描いた標準の書体
python "$p/weight.py" --source my-glyphs.otf --profile mincho --text 杜松桜 --out work/my-cuts

# 手持ちの標準・太字の書体を見本に、同じ標準にある別の字を太らせる
python "$p/weight.py" --source Regular.otf --goal Bold.otf --text 和風かな --out work/my-pair

# 太字の手本が画像の場合。対象の書体に手本の字がないときは --guide で標準の見本を指定
python "$p/weight.py" --source my-glyphs.otf --guide Regular.otf --goal samples \
  --kanji 一三山川 --kana '' --text 杜松桜 --out work/my-images
```

- `--profile` は `mincho`、`gothic`、`ud-mincho`、`ud-gothic`、`klee`、`fine-mincho`、`fine-gothic`。前二つと最後の二つは Noto CJK に基づく。プロファイルと入力書体が同族でなくても数値は出るが、太さや設計が合う保証はない。`--weight` は可変フォントで推定の端に付ける座標。字形の変化を強める指定ではない。
- `--goal` の既定は漢字「一三川井口日中土大山青春海朝語機」、かな「あきすねのひへむアイエシツマリヤ」を手本にする。`--kanji` と `--kana` で変更可能。使わない文字種には空文字列を渡す。手本2字でも計算できるが、画の密度や方向に偏りが生じる。出力に使わない字も手本として与えてよい。TTC の書体番号は `--index`、`--guide-index`、`--goal-index` で0から指定する。
- 画像は例えば「一」を `samples/U+4E00.png`、「あ」を `samples/U+3042.png` とする。黒い字を白か透明の背景に、余白を含む正方形の全角枠で渡す。32〜4,096角、計算時128角。標準の見本のベースラインと字面位置に合わせる。字ごとの外接枠への拡大は行わない。
- 作業用の全角フォント。元フォントの仮名詰め、異体字切替、縦専用の字形、縦組み用約物、ヒンティングなどを移植する処理はない。ひらがな・カタカナ以外は漢字の指定に従う。曲線に沿って移動できても、画の描き直しや部品の差し替えは別途必要。持ち込み書体の著作権表示とライセンス情報は入力の name テーブルから記録する。`--notice` で別のテキストを添付できる。再配布時は元の条件と名前の指定も確認する。

### 画と余白を自分の書体で試す

上記と同じ `requirements-weight.txt` で動く。最小の例と、正体と太字が手元にある場合の例を示す。

```sh
python "$p/weight.py" --profile ud-mincho --text 森雪杜林図書語 --method bridge --editor --out work/intervals
python "$p/weight.py" --source Regular.otf --goal Bold.otf --text 道風雪山あい --method bridge --editor --out work/review
```

- それぞれの出力先の `editor.html` を開く。漢字には `bridge` を適用し、かな・約物などは `airref` を採用。先の `--guide`、`--goal samples`、`--kanji`、`--kana` なども併用できる。自分で描いた手本も使用可。安定して対応する断面が一つもない向きでは、手本から測った一律の幅変化を使う。
- 既定で各字の直線だけから幅を推定する。試験と同様に部品間を貫通する白を弱い入力に加えるには `--ids work/inklab/sources/IDS.TXT` を付ける。手本の側の係数は同梱版で既にこの情報を使用。目的字の指定に KAGE は要らない。
- `--editor` は一字ずつ計算式を収録するので、作業する範囲を `--text` で区切るのがおすすめ。出力先にある編集画面には手元の字の曲線と計算用のデータ、出所が含まれる。再配布の前に入力書体の条件を確認する。
- 画面で保存した ZIP から `edits.json` を取り出し、同じオプションに `--edits edits.json` を追加し別の出力先で実行すると、書き直した通常の OTF、可変 OTF、各字の SVG もまとめて生成できる。`--editor` と `--static-only` の併用は不可。2軸版の `edit.json` は別形式。
- `report.json` の `bridge.sections` に各字で選べる区間と接触がある。編集記録の `contacts` は0始まりの組番号に対して −1 で離す、1 で寄せる。`bands` は0始まりの区間番号に対して目標幅の増減（−3〜3）。印刷される位置や線が本当に接したかは1000単位に丸めた後に点検する。`joined` は128角で再測定した接触が1、分離が0、判定外が −1。ブラウザの表示は Canvas での再測定で、FreeType と違う場合がある。

### 手元のフォントや手描きの見本から書体を作る

[太さの展開](#持ち込みの字に太さを加える)と同じ `requirements-weight.txt` の環境で動く。付属の原稿、重み、手本は [family](../presets/ink-lab/family/) にある。出力先には新しい名前を指定する。

```sh
p=scripts/inklab
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
# 収録の全試験字に固定の手本16字を使う
python "$p/family.py" --style mincho --profile bold --query --save-sheet --out work/bold
# ゴシックで「口」の縦・横の太り幅だけを指示
python "$p/family.py" --style gothic --width 32 18 --text 杜桜手石申我 --out work/from-kuchi
# 別の書体一つを手本にする。sheet.png を描き替えてもよい
python "$p/family.py" --source curves.json --goal work/bold/sheet.png --out work/own
# 対応する手本のある2書体と、別ファイルで描いた原稿。TTC なら各書体の番号を0から指定
python "$p/family.py" --style mincho --source draft.otf --text 杜桜 --guide base.otf --goal example.ttf --refs 一三日機 --notice license.txt --out work/new
# ブラウザで修正した字と追加の字を一緒に出力
python "$p/family.py" --edits family.json --text 杜桜飴 --out work/revised
```

- `--source` は出力したい字のあるフォントまたは `curves.json`。`--guide` は手本を描く前の書体で、指定がなければ付属の Noto CJK。`--goal` は手本のある書体または枠線のない正方形の PNG（辺は256〜4,096の4の倍数）。一三川井／口日中土／大山青春／海朝語機の順に4字ずつ、1枠を全角にして白地に黒で描く。空白は除く。コレクションの指定には `--index`、`--guide-index`、`--goal-index` がある。
- `design.otf` と字別の SVG に加えて、先頭96字までの `proof.png`、生成条件と検査値の `report.json`、出典の `Sources` を書き出す。全角1,000単位の試作用で、フォント全体の組版情報のコピーは行わない。持ち込み資料の権利表示は `--notice` で複数添付できる。手本を描き直した `family.json` にはその画像も含めて保存する。
- 手本で作るときは原則 `tangent`。ブラウザと `--edits`、`--width` は対話用の `edit`。共通の係数をその都度解き直し、曲線の接線と点の順序を整える。実験版の全字別の墨量補正を省いている。保存済みの字は座標を読み戻し、追加の字には共有した修正を反映する。学習対象にない書体での極端な変更、新しい画の追加、かなへの流用には注意。

### かなの作字室を使う

[かなの作字室](../presets/ink-lab/syllables.html)を GitHub の「Download raw file」で保存し、Chrome などで開く。約7 MB の一枚で動く。ネット送信もローカルサーバーも不要。実験室を起動中なら[「さ」の筆端から始める](http://127.0.0.1:8765/syllables.html?char=さ&tips)。

![さの横画の右端を選び、手本のきの赤丸と変更前後を比べる](../presets/ink-lab/syllables.png)

1. **「き」から「さ」を作る**。付属の手本に「さ」はない。別形を「線のつながりを優先」から「線の特徴とつながりを両立」に切り替える。初期の太い明朝では、下を離す案とつなぐ案の順位が入れ替わる。自分で「き」の別形を指定して「さ」の重みを見ることもできる。
2. **筆端を選ぶ**。丸を押すと「変更前」「現在」と、参照した手本の上位4箇所が出る。手本を一つ指定して差し替えるか「元のまま」を選ぶ。数字はモデル内部の重み。同じ文字の手本は筆端の候補から外す。手本が漢字だけなら自動で筆端を替えない。
3. **白と輪郭を直す**。「ぬ」「め」などで「この字だけ」を選び「白の広さ」を動かす。「制御点」の緑の節を動かすと両側のハンドルも移る。朱色のハンドルで方向を直す。手直しした輪郭は固定される。意図した太さと空きを同時に満たせないときは変更を抑える。
4. **自分の手本を使う**。「差し替える」から一字ずつ描くか、単体の OTF・TTF・WOFF・WOFF2 を読み込む。対象は漢字16字と清音92字。「手本にない字」の評価を自分でする場合は目的字を手本から外す。入力したフォントに欠字がある場合は、一覧で代替字形の混入を確認する。
5. **組んで保存する**。画面下の「漢字を加える」に [漢字の構成画面](../presets/ink-lab/compose.html) の `curves.json` や[書体の編集画面](../presets/ink-lab/family.html)の `family.json` を入れる。重複するかなは作字室の案を使う。ZIP には OTF、SVG、検字表 `check.tsv`、作業を再開できる `kana.json`、権利表記が入る。**手元の見本を使うと JSON にも画素が入る**。共有範囲に注意する。

OTF には通常の空白を含め234符号位置、縦用・結合用・別形139枠、`.notdef` を収める。`vert`・`vrt2`、`ccmp`、`aalt` と個別の `cv01`〜`cv92` に対応。追加漢字は最大1,500字。付属の「さ」は `cv11` で別形を選べる。表示できる機能は組版アプリによって異なる。全角の試し刷り用で、字間の自動調整は行わない。

#### 細い線やすき間が消える字を探す

[「て」で試し刷りを開く](http://127.0.0.1:8765/syllables.html?char=て&press=book)。手元のファイルでは「て」を選び、上の「試し刷り」を押す。

![ての右上を拡大し、囲まれた白い点を紙へ開く部分を朱で示した](../presets/ink-lab/proof.png)

- **どこまで小さく刷るか**で補正の対象を決める。文字の一辺が128pxなら左、96pxまで使うなら中央、64pxまで使うなら右。下の3つのボタンは、同じ補正を別の大きさで見直すためのもの。実際に使うサイズで確認する。
- **拡大**を選ぶと墨の変化が大きい場所に寄る。図を直接押してもよい。「墨の差」は変化を強調し、墨を増やす場所を緑、減らす場所を朱で示す。「二値」で濃度50%にした印面を見る。
- **全字を検査**は墨のまとまりと囲まれた白の数が変わる箇所や、曲線の交差が疑われる字を列挙する。印面の試算は独自の面積積分で、組版ソフトの描画結果には差がある。字ごとに「この字は補正案を使う」を外せる。固定した字は初期状態で対象から外す。
- **一式を保存**は選択した案で OTF と各字の SVG を作る。`press.tsv` は仮想ボディーの外まで含む検査で、`check.tsv` は従来通り枠内だけを調べる。`kana.json` を「作業を開く」で戻せば原稿を編集でき、試し刷りでは保存時の補正と除外を再現できる。手本の画素も含むので取り扱いに注意する。元画面の「フォントを作る」では補正前を保存する。

#### 「き」から「さ」の横画と折り返しを推定する

[画を編集する単独版](../presets/ink-lab/ribbons.html)を保存して開く。約13.4 MB、Chrome でオフラインでも動く。ローカル版なら[ゴシックの「さ」](http://127.0.0.1:8765/ribbons.html?char=さ)や[明朝の「さ」](http://127.0.0.1:8765/ribbons.html?char=さ&profile=3)から試せる。

![初稿に重ねた5本の線と、傾きの手本を右に表示した「さ」](../presets/ink-lab/ribbon-desk.png)

1. 「初稿を見る」と「仕上がりを見る」で折り返しと横画の変化を見る。番号は**初稿で見つかった線分**を区別する。筆順とは異なる。一筆が複数の線に分かれることもある。「下図を重ねる」を外すと黒だけになる。
2. 1を選び「傾き」を見る。付属のゴシック標準では、手本の「き」の上の横画に42%、下の横画に15%の重みがある。傾きは初稿で −5.3°、直線化の目標が 0°、仕上がりをもう一度解析すると 0° になる。太さに切り替えると手本の重みも替わる。赤線の手本を押すと、その字を差し替えられる。
3. 「補正」を動かすと、その字のその別形の、選んだ画と項目にだけ補正を加える。交差する線にも影響し得る。「この画を使う」を外すと、その画からの修正を止める。関連する画を手で直すと、折り返しの省略もいったん止める。
4. 「画を調整」と「全字に共通する設定」は書体全体に効く。「画を調整」を外して全体を初稿に戻せる。「初稿を見る」は選んだ字の表示だけに効き、保存と組み見本には仕上がりを使う。
5. 「筆端」では画の補正に入る前の曲線を編集し、「制御点」では補正後の曲線を編集してその字を固定する。上の作字室と同じ「試し刷り」、漢字原稿の取り込み、縦用字形付き OTF、SVG、ZIP 出力が使える。旧作字室の編集記録を開くと画の補正がオフになる。新しい記録には読取器の版と項目別の設定を残すので、新しい画面で開く。

[初稿からの変化](../presets/ink-lab/ribbons.png)と[改善・低下が大きい各4字](../presets/ink-lab/ribbon-cases.png)を用意した。32字の手本で線の向き・反り・太さ・位置を一つずつ推定し直した試験。初稿の輪郭と同じ数の制御点を使う。試験13書体×38字で128角のIoUが .54675→.57171、実際に刷って再測定した1,715本の角度誤差は4.10°→3.63°。[研究と失敗例](ink-lab-research.md#交差の向こうの画を別の文字から学ぶ)、[数値](../presets/ink-lab/ribbons.json)、[再現手順](#画の対応と終筆を再学習する)を参照。下記の Python / Rust による実験で、従来のかな作字室の初期設定は変えていない。

#### 手本を隠して設定を選ぶ

「手本を隠して試す」は、いまの書体のかなを4組に分け、1組ずつ手本から外して描き直す。設定11通りで隠した字を描いて一致度を比べる。漢字は手本に残す。清音のかなが2字以上必要。手本の数によって数秒以上かかる。

![手本16字を4組に分けて検証し、標準と配置を半分にした案の「ヤ」を比べる](../presets/ink-lab/ribbon-check.png)

- [明朝標準の例](http://127.0.0.1:8765/ribbons.html?profile=3)を開き、手本欄の「手本を隠して試す」を押す。「ヤ」を選ぶと、同時に「ねむシヤ」を隠していたこと、手本と同じ画素にどれだけ墨があるかを確認できる。
- 各字の下の数値は、標準からの変化をパーセントポイントで示す。設定を替えると下の3枚と各字の差が替わる。差し替えた自前の手本も使える。初稿が交差したときに再計算した字は採点から外す。
- **提案が別の字でも最良とは限らない。** 上の明朝標準では、配置の補正量を半分にすると隠した手本での得点は59.2%から60.2%に上がるが、別の38字での二値 IoU は .5905 から .5834 に下がった。採点と、使いたい字を組んだときの見え方を両方確認する。
- 「この設定を使う」で画の共通設定に反映する。書体の太さなど他の操作、画の個別調整、固定は残る。「閉じる」だけなら変更はない。「戻す」で反映前の状態に戻せる。
- 初稿の曲線が交差したら、同じ別形で、手本から読んだ設計値を学習時の平均に寄せて再計算する。出力の一式に含む `check.tsv` の `RETRY` と `README.txt` で対象字を確認できる。手本の幅や崩し方に合わない場合は別形の選択や制御点の手直しが必要。

## 手元で再現する

Python 3.12を使用。作業ディレクトリはリポジトリのルート。`work/inklab` に資料と実験ごとの出力を置く。比較用の `work/type-lab` とは独立。画像資料や学習途中の状態、個人の手本は Git の対象にしていない。以下の学習手順は大規模で、全実験を同時に保存するには数十GB以上必要になる。

```sh
python3.12 -m venv work/inklab/venv
. work/inklab/venv/bin/activate
python -m pip install -r scripts/inklab/requirements.txt
# CPU で試す場合。GPU には環境に合う PyTorch ビルドを選ぶ
python -m pip install torch
p=scripts/inklab
d=work/inklab
device=cpu
export OMP_NUM_THREADS=3 MKL_NUM_THREADS=3 OPENBLAS_NUM_THREADS=1
```

実測では Linux、Radeon VII と ROCm 対応 PyTorch を使い `device=cuda` とした。[試験時のバージョン](../scripts/inklab/requirements-tested.txt)も参照。PyTorch の HIP デバイス名は `cuda`。長いGPU学習は一つずつ行う。`cool.py` は Linux で取得できる AMD GPU のジャンクション温度を読み、同期と休止で負荷を抑える。この試験機では同時学習時に高温となったため導入した。複数GPUやセンサーのない環境での温度管理は別途必要。デバイスの設定は変更しない。

### 構成式から漢字を生成する

```sh
python "$p/sources.py"
python "$p/tree_data.py"
python "$p/tree_ridge.py"
python "$p/train_tree.py" --device "$device" --batch 22 --steps 57600 --check 960 --resume
python "$p/draft.py" tree '⿱口貝' '⿰口貝' --text 員唄 --style mincho --out "$d/my-mincho"
python "$p/draft.py" tree --text 図逢衛我壷鬱 --mode backoff --style gothic --out "$d/my-gothic"
```

`same` は同じ位置の部品用例、`single` は単独の用例、`peers` は他の位置、`tree` は入れ子の分解も許す。`expand` は近似部品も展開する。`inverse` は他の完成字の一部として現れる対象を復元する経路で、符号位置を入力する。`backoff` は先に分解を試す。後二者には通常の構成式だけの試験と異なる情報がある。採点と表示には `print_data.py`、`score_tree.py --split test` と `--split gallery`、`audit_viewer.py tree` を順に使う。IPAex は照合時の参照専用。

### 既存の完成字から部品の輪郭の動きを学ぶ

上で学習した漢字モデルを版面の予測に使う。`loop_data` 以降の各段階は、同じ段階なら両書体で並列に実行してもよい。評価用の IPAex の画像は `print_data.py` で準備する。`loop_prior.py` の出力は訓練側だけに使う。

```sh
python "$p/print_data.py" --workers 4
for set in val test; do
  python "$p/score_tree.py" --split "$set" --methods backoff --reuse
done
python "$p/loop_prior.py" --mode compose
for stage in loop_data loop_affinity loop_parts loop_templates loop_features train_loops; do
  for style in mincho gothic; do
    python "$p/$stage.py" --style "$style"
  done
done
python "$p/loop_study.py"
for set in val test; do
  for style in mincho gothic; do
    python "$p/score_loops.py" --style "$style" --split "$set" --methods center companion guide blend chosen registered elastic seated
    for method in lend balance; do
      python "$p/loop_lend.py" --style "$style" --split "$set" --method "$method"
    done
  done
done
for style in mincho gothic; do
  python "$p/loop_quality.py" --style "$style"
done
python "$p/loop_report.py"
python "$p/loop_axes.py"
python "$p/motion_viewer.py"
```

`loop-test` と `lend-test` の配下には、構成可能な文字の CFF、訓練中の用例、選んだ群・係数、再印刷の評価を保存する。`balance` は欠けている黒の量にも反応する追加実験。`loop-axes` に頻出10部品の可変フォントと告知を置く。輪郭群は学習で決めたものなので、構成式があるだけではこの経路で描けない。「我」「図」「長」など40字は対象外。共通593字で画像生成の輪郭化と比べ、輪郭の点数は原字に近付き、合流と穴の消失は減るが、独立した黒の欠落は増えた。[変動の分析と失敗例](ink-lab-research.md#部品のどの点を一緒に動かしてよいか)も参照。

### 部品を取り替え、節点に触れる

入れ子の部品も内側から組む `native` では、先ほどの40字のうち33字も構成できた。**輪郭で組めることと、正しい字形になることは別**。例えば「図」は中の二点を作るために「头」の余計な線を借りてしまう。`native.html` で「図」を開き、部品「⺀」の出所を「冬」などに変え、位置を調整する。「杜」では木偏の幅を動かしてから「点を編集」で払いを調整できる。保存は静的 OTF、SVG、再開できる JSON。出典も必要な場合は「一式を保存」を選ぶ。

```sh
python "$p/draft.py" native --text 杜図員唄蓋覚 --style mincho --out "$d/first"
python "$p/draft.py" native '⿰木貝' '⿱艹貝' --engine strict --out "$d/custom"
python "$p/body_data.py"
python "$p/body_model.py" --steps 4800 --inspect
python "$p/body_model.py"
python "$p/loop_totals.py"
python "$p/draft.py" native --text 縄図 --engine optical --style gothic --out "$d/second"
python "$p/draft.py" native --restore "$d/first/edits.json" --out "$d/replay"
python "$p/serve.py" --port 8765
```

[ローカルの作字画面](http://127.0.0.1:8765/native.html?engine=optical&text=杜図縄) と [実験一覧](http://127.0.0.1:8765/index.html) を開ける。`127.0.0.1` でのみ待ち受ける。訓練済みのモデルが必要で、目録の別の実験には独自の準備がある。下の採点は別の端末で行うかサーバーを止めた後に行う。

| `--engine` | 選択肢 |
| --- | --- |
| `outline` | 位置の合う輪郭と他の位置の用例を使い、組めない場合に予測画像から起こす。既定値 |
| `optical` | さらに `body_model` が予測した部品の四辺、重心、黒の量と分布で用例と配置を再検討 |
| `spacing` | `optical` の二部品を印面の予測に基づいて動かす。後述の `counterform` を学習しておく |
| `counts` | `optical` で他の字から借りた部品の点数を、完成字の総点数から別に学んだ予測と照合 |
| `guard` | `counts` に点の配置、繰り返しや囲みの補正を加えた探索用。過剰に整列させる場合もある |
| `strict` | `outline` で予測画像からの輪郭化が必要な場合は停止 |
| `seated` | 末端の通常の式を同じ位置の用例から構成。入れ子を配置する段階では他の用例も参照 |
| `image` | 比較用にすべて予測画像から輪郭化 |

式だけを渡すと U+E000 から順に収録。割り当てる符号を変えても、組めなかった式をその文字で置き換えない。コマンドでは64字、画面では12字まで。上書きしない出力先を指定する。`--restore` は文字・式・書体・輪郭の条件と調整を読み直す。`--edits` は調整部分だけを渡す。位置、拡縮、変動軸、節点の移動は整数で記録し、部品を取り替えるとその部品の調整がリセットされる。再生時に調整対象の輪郭や変動軸が以前と異なれば停止する。ベジェの自己交差や隣の部品との衝突は最後に人が確認する。

```sh
for set in val test; do
  for engine in outline optical counts guard; do
    for style in mincho gothic; do
      python "$p/score_native.py" --engine "$engine" --style "$style" --split "$set"
    done
  done
  python "$p/native_report.py" --split "$set" --engines outline optical counts guard
done
python "$p/form_viewer.py" --draw
# 検査は Playwright と Chrome が必要
python "$p/verify_forms.py"
```

`form_viewer.py` は `presets/ink-lab/forms.html` を書き出す。`--draw` を省くと作字済みの記録を使って HTML だけを更新する。検査コードは14組すべてのファイルと編集後の1組を実際にブラウザで生成し、FontTools の CFF と字形・印字・縦横のメトリクスを照合する。`--chrome` で実行ファイルを指定可能。単独版の `edits.json` も `--restore` で読める。単独版に含まれない字や異なる学習済みの輪郭への編集は持ち込めない。

[版面の予測と全633字の成績](ink-lab-research.md#部品の周囲にいくら白を残すか)を参照。

### 別の2,048字で漢字の評価をやり直す

`tree_data.py` と `print_data.py` までを準備する。元のディレクトリにある入力資料と照合用データはリンクで共有し、重みと学習用の輪郭は別に作る。

```sh
r="$d/reserve"
python "$p/reserve.py"
python "$p/tree_ridge.py" --root "$r"
python "$p/train_tree.py" --root "$r" --device "$device" --batch 22 --steps 57600 --check 960 --resume
python "$p/score_tree.py" --root "$r" --split test --reuse --methods backoff
for m in compose inverse; do
  python "$p/loop_prior.py" --root "$r" --mode "$m"
done
for stage in loop_data loop_affinity loop_parts loop_templates loop_features train_loops; do
  for style in mincho gothic; do
    python "$p/$stage.py" --root "$r" --style "$style"
  done
done
for x in body_data body_model loop_totals; do
  python "$p/$x.py" --root "$r"
done
for style in mincho gothic; do
  python "$p/loop_lend.py" --root "$r" --style "$style" --split test --method balance
  for engine in outline optical counts guard; do
    python "$p/score_native.py" --root "$r" --split test --style "$style" --engine "$engine"
  done
done
python "$p/native_report.py" --root "$r" --engines outline optical counts guard
python "$p/recheck.py" --root "$r"
```

[試験方法と結果](ink-lab-research.md#取り置く文字を替えても穴や合流の傾向は再現するか)を参照。`recheck.py` は採点に使った二値の印面を全件書き出す。

### 二部品の線と余白を学習し、単独版を作る

`loop-model`、`body-model`、`loop-data/compose.npy` と `optical-val`、`optical-test` の生成まで済ませる。`counterform_data` は学習字の完成した三次曲線を他の字の対応点と並べる。`counterform_features` は印面を使う補正、`rays_data` は輪郭だけから作る補正のための前処理。後者はホスト上の `rustc`、HTML の作成にはさらに `wasm32-unknown-unknown` ターゲットが必要。Rust 1.98.1で検証した。

```sh
for style in mincho gothic; do
  for split in val test; do
    python "$p/portions.py" --style "$style" --split "$split"
  done
  python "$p/proof_spacing.py" --style "$style" --split val
  for stage in counterform_data counterform_features rays_data rays_inventory; do
    python "$p/$stage.py" --style "$style"
  done
done
python "$p/train_counterform.py" --device "$device" --resume
python "$p/train_counterform.py" --device "$device" --vector --resume
python "$p/train_counterform.py" --device "$device" --vector --plain --resume
modes="point soft strong contour stem sure"
for style in mincho gothic; do
  python "$p/score_counterform.py" --style "$style" --split val --out "$d/fixed-val"
  python "$p/score_counterform.py" --style "$style" --split val --methods optical $modes --out "$d/motion-val"
  python "$p/score_rays.py" --style "$style" --split val --methods center regress $modes affine --out "$d/rays-sweep"
done
python "$p/report_counterform.py" --select-only
for style in mincho gothic; do
  python "$p/score_native.py" --engine spacing --style "$style" --split test
  python "$p/score_counterform.py" --style "$style" --split test --methods optical separate contour soft
  python "$p/score_rays.py" --style "$style" --split test
done
python "$p/report_counterform.py"
python "$p/portable_pair.py"
python "$p/verify_pair.py" --count 192 --out "$d/compose/numeric.json"
python "$p/verify_pair_ui.py" --out "$d/compose/actions.json"
rustc --edition=2024 --test -O "$p/rays.rs" -o "$d/compose/raystest"
"$d/compose/raystest"
```

`train_counterform.py --vector` は試験字の画像を生成器に渡さない。`--plain` は同じ形のネットワークで断面と面積など64変数を伏せる対照。`report_counterform` はこの実験で選んだ補正の強さと再実行した検証の最良設定が一致するか確認する。乱数やライブラリの違いで選択が変わった場合は、試験結果を開く前に `counterform_edit.py` の `SELECTED` と `rays_inventory.py` の `VECTOR_MODE` を検証結果に合わせ、`affine` と `plain` を同じ強さで再計算する。

`verify_pair` は PyTorch と配布版の点の移動、整数への丸め、Python の CFF とブラウザの CFF の再印刷を照合する。`verify_pair_ui` は実際に字形を編集し、ほかの字に写し、SVG と OTF を照合して編集記録を再読込する。フォントの読み込みには Chrome と HarfBuzz を使う。`spacing` は画像予測を使う経路。単独版と別に、[ローカルの輪郭編集](http://127.0.0.1:8765/native.html?engine=spacing&text=杜図縄)で試せる。

#### 同じ手順で辞書・学習文字を替える

先の2,048字の実験を再現し、元の分割の検証で選んだ方式をそのまま使う。ここでは新しい分割の試験字で方式を選び直さない。配布用ファイルに含めるモデルと辞書も元の分割のままである。

```sh
r="$d/reserve"
for style in mincho gothic; do
  python "$p/portions.py" --root "$r" --style "$style" --split test
  for stage in counterform_data counterform_features rays_data rays_inventory; do
    python "$p/$stage.py" --root "$r" --style "$style"
  done
done
python "$p/train_counterform.py" --root "$r" --device "$device" --resume
python "$p/train_counterform.py" --root "$r" --device "$device" --vector --resume
python "$p/train_counterform.py" --root "$r" --device "$device" --vector --plain --resume
for style in mincho gothic; do
  python "$p/score_counterform.py" --root "$r" --style "$style" --split test --methods optical separate contour soft
  python "$p/score_rays.py" --root "$r" --style "$style" --split test
done
python "$p/report_counterform.py" --reserve
python "$p/wide_data.py"
OPENBLAS_NUM_THREADS=3 python "$p/wide_score.py"
python "$p/checkpoint.py"
```

最後の照合は、両分割の生成済みフォントを検査する。`wide_data.py` は IPAmj に含まれない字のため、[BabelStone Han](https://www.babelstone.co.uk/Fonts/Han.html) と [AR PL UMing](https://packages.ubuntu.com/source/resolute/i386/fonts/fonts-arphic-uming) を取得する。`dpkg-deb` が必要。ハッシュを確認してフォントファイルだけを取り出し、システムにはインストールしない。追加の書体は照合専用で、配布物には含めない。`wide_score.py` は元の書体そのものも照合し、各文字の順位と第一候補を `wide-judge` に残す。照合に使う書体や候補数により数値は変わる。

### 作った漢字に別書体の特徴を移す

先に二部品の生成と `print_data.py` を済ませる。`legacy.py` は旧試作の `work/type-lab/reader` の TTF がある場合だけ使う。無ければ KAGE との比較を省く。`score_press.py` と `score_press_proof.py` は、別書体の完成字を渡した場合の比較用。生成本体の `compose_proof.py` では組み直した字が使われる。

```sh
python "$p/cut_data.py"
python "$p/style_rank.py"
python "$p/train_press.py" --device "$device" --resume
python "$p/ink_budget.py"
if test -d work/type-lab/reader; then python "$p/legacy.py"; fi
biz='BIZUDGothic-Bold BIZUDGothic-Regular BIZUDMincho-Bold BIZUDMincho-Regular'
python "$p/score_press.py" --split test --net-only --skip-kana --faces $biz
python "$p/score_press_proof.py" --split test --names $biz
for split in val test; do
  for src in both soft; do
    python "$p/compose_proof.py" --split "$split" --recipe "$src"
    python "$p/score_composed.py" --split "$split" --recipe "$src"
  done
done
python "$p/compose_strokes.py"
python "$p/score_composed.py" --out "$d/composed-strokes-test" --main bridge --only
python "$p/train_family.py" --device "$device" --resume
python "$p/family_optics.py"
python "$p/verify_family_model.py"
python "$p/family_trial.py" --out "$d/family-set" --limit 663
python "$p/family_trial.py" --split test --methods linear four free mass full tangent guard
python "$p/score_composed.py" --out "$d/family-test" --main tangent
python "$p/family_hints.py"
python "$p/score_composed.py" --out "$d/family-hints-soft" --main width-all --only
```

`family-set/selection.json` で案を選び、`family-test/generated.json` で試験字の生成を確定し、`summary.json` で出力を再印刷して比較する。`family-hints-soft` は独立した一字の実験。`groups.unrelated` が「口」のない字の集計にあたる。対照案を含む[数値記録](../presets/ink-lab/results.json)の `cross_design` も参照。

### 別の漢字に入っていた部品を単字に戻して仕上げる

二部品の手順で両分割の `interactions-test` と共通の `wide-judge` を作り、固定16字の手順で書体のモデルを作っておく。追加分割には `motion-val` の準備が要る。単字を作り直すモデルと選択規則は分割ごとに最初から学習する。全ての試験文字に用例があるわけではない。

```sh
r="$d/reserve"
python "$p/score_tree.py" --root "$r" --split val --methods backoff --prepare --reuse
for style in gothic mincho; do
  python "$p/score_native.py" --root "$r" --style "$style" --engine optical --split val
  python "$p/portions.py" --root "$r" --style "$style" --split val
  python "$p/score_counterform.py" --root "$r" --style "$style" --split val --methods optical soft --out "$r/motion-val"
done

for r in "$d" "$d/reserve"; do
  python "$p/loop_prior.py" --root "$r" --mode inverse
  for split in val test; do
    if ! test -f "$r/tree-$split/inverse.npz"; then
      python "$p/score_tree.py" --root "$r" --split "$split" --methods inverse --reuse --prepare --out "$r/solo-inverse-$split"
    fi
  done
  for style in gothic mincho; do
    python "$p/solo_data.py" --root "$r" --style "$style"
    python "$p/solo_rays.py" --root "$r" --style "$style"
  done
  python "$p/train_solo.py" --root "$r" --device "$device" --resume
  python "$p/train_solo.py" --root "$r" --device "$device" --resume --guard
  python "$p/solo_drift.py" --root "$r"
  python "$p/select_solo.py" --root "$r" --model solo solo-guard --select --test
  python "$p/score_solo.py" --root "$r" --reader "$d/wide-judge"
done

python "$p/compose_proof.py" --split test --recipe named
python "$p/score_composed.py" --split test --recipe named
python "$p/family_trial.py" --split test --recipe named --out "$d/family-named" --methods linear four free full tangent guard
python "$p/score_composed.py" --out "$d/family-named" --main tangent
```

`solo-mix/{gothic,mincho}/manifest.json` の `chosen` が復元を選んだかどうか、`notes` が部品の用例。`summary.json` の `group.all` は変えなかった字を含む。`detail` は用例のある字に限って比較した数字。別書体への転写は最初の633字に実施した。

#### 点の移動制限だけで効果があるか

最初の分割だけを使った要因別の追加試験。ここから採用済みの復元器を選び直さない。

```sh
python "$p/train_solo.py" --device "$device" --resume --out "$d/solo-short" --max-step 10
python "$p/train_solo.py" --device "$device" --resume --out "$d/solo-wide" --guard --max-step 16
python "$p/train_solo.py" --device "$device" --resume --out "$d/solo-no-pressure" --guard --projection 0
for m in solo-short solo-wide solo-no-pressure; do
  python "$p/solo_drift.py" --methods "$m" --out "$d/$m/drift.json"
done
```

#### 検字の順番と場所を決める

上の `solo-mix` を両分割で作った後に実行。共用の検出器は追加分割で訓練用に残した字だけで学習する。文字ごとの採否を決める回帰と、小区画の検出器は各分割の検証字を使う。

```sh
python "$p/witness_data.py"
python "$p/train_witness.py" --device "$device" --resume
for r in "$d" "$d/reserve"; do
  python "$p/witness_probe.py" --root "$r" --prepare --net "$d/witness"
  python "$p/witness_policy.py" --root "$r" --select
  python "$p/witness_policy.py" --root "$r" --test
  python "$p/witness_spots.py" --root "$r" --shapes --alerts
  python "$p/fit_spots.py" --root "$r" --fit --emit
done
for r in "$d" "$d/reserve"; do
  python "$p/score_witness.py" --root "$r"
  python "$p/fit_spots.py" --root "$r" --score
done
```

`witness-mix/summary.json` の `records` は採否による違い、`queue` は元の同じ原稿での検字の順番。`heat/summary.json` には小区画の照合結果を保存する。採点用の結果は配布する検字画面の作成には使わない。

#### 書体の単独版とコマンドの確認

```sh
python "$p/design_kit.py"
python "$p/review_kit.py"
python "$p/family_page.py"
python "$p/verify_review.py"
python "$p/verify_design.py"
python "$p/verify_design_web.py" --out "$d/design/web.json"
python "$p/verify_design_cli.py" --reuse
```

Rust と `wasm32-unknown-unknown`、ブラウザ検査には Chrome と Playwright が要る。`verify_design_cli.py` は PyTorch を読み込まないことも確認する。最初の実行では `--reuse` を省き、途中から再開するときは生成済みの書体をそのまま使える。

#### 濃淡を読む効果と、方式を伏せた比較

周囲の濃淡を入力する枝を外し、残りの訓練・選択・試験を同様に行う。墨の分布を調整する仕上げの学習済みモデルは元と共通。

```sh
python "$p/train_family.py" --device "$device" --resume --blind
python "$p/family_trial.py" --model "$d/family-blind" --optical "$d/family" --out "$d/family-blind-set" --limit 663 --methods linear free full tangent guard
python "$p/family_trial.py" --model "$d/family-blind" --optical "$d/family" --out "$d/family-blind-named" --recipe named --split test --methods free full tangent guard
python "$p/score_composed.py" --out "$d/family-blind-named" --main tangent --only
python "$p/family_impact.py"
```

比較用の単独版には上記の旧試作の採点ファイルも必要。`--prepare` で印刷結果・判定を突き合わせて原稿を作る。`verify_comparison.py` は全画像を復号し、仮の入力で操作とダウンロードを確かめる。人が答えた結果は含めない。

```sh
python "$p/compare_book.py" --prepare
python "$p/compare_plate.py"
python "$p/verify_comparison.py"
```

回答はブラウザで最後まで進め「回答を JSON で保存」。個人名の入力や外部送信はない。手元の回答だけで `python "$p/compare_panel.py" inspection-*.json` とすると、出題番号から順序を検算し、表示サイズと先に見比べる画面を開いたかで分けて集計する。`letter` は入力した文字の一致、`style` は新案を選んだ数 `draw`、相手を選んだ数 `rival`、同程度と不明の数。`possible_repeats` は前のファイルと全く同じ内容だった入力の順番で、集計から自動で除かない。

### 互換性のない静的な書体を使って太さの展開を再訓練する

先に `sources.py` と `print_data.py` を実行する。メインの移動予測は ROCm で各30,000ステップ、隙間の予測は CPU で各14,000ステップ。試験条件や手本の一覧は `cut_design.py` と `cut_style.py` にある。空間検査のうち正解の曲線を開く `cut_audit.py` は学習に使わない。採択した重みと検証の結果を保ち、試験の処理を最後に分ける。

```sh
python "$p/cut_data.py"
python "$p/cut_audit.py"
python "$p/verify_cut.py"
python "$p/gap_data.py"
for arg in '' '--blind'; do
  python "$p/train_gap.py" $arg
  python "$p/train_gap.py" $arg --evaluate val
done
python "$p/train_cut.py" --device "$device" --visible --resume
python "$p/train_cut.py" --device "$device" --visible --resume --plain
python "$p/select_cut.py"
python "$p/train_gap.py" --evaluate test
python "$p/train_gap.py" --evaluate test --blind
for family in BIZUDMincho BIZUDGothic KleeOne; do
  python "$p/score_cut.py" --family "$family"
done
python "$p/report_cut.py"
```

次の処理は学習後に配布物を更新する場合に使う。`cut_profiles.py` は `presets/ink-lab/weight` にモデル、校正値、試し刷り用に変換した標準の抜粋と出所を保存する。`verify_weight.py --make` は各書体につき新しい作業用ディレクトリに出力する。既存の `kit-proof` を検査だけする場合は `--make` を外す。

```sh
python "$p/cut_profiles.py"
python "$p/verify_cut_port.py"
python "$p/verify_weight.py" --make
python "$p/weight_page.py"
python "$p/verify_weight_ui.py"
```

### 線幅・黒の接触を再訓練する

上の太さの展開と `sources/IDS.TXT` の準備後に実行する。試験は、既存の633字と、太さの実験の訓練・検証・試験・見本から分離した追加3,695字。`section_freeze.py` でフォントを確定した後に `section_judge.py` が正解を読む。拡張した照合用辞書は IPAex のみ。`section_reader.py` と採点は学習には不要。

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python "$p/stroke_section.py"
python "$p/stroke_archive.py"
python "$p/stroke_archive.py" --size 128 --split val test
python "$p/report_sections.py"
python "$p/stroke_tasks.py"
python "$p/shore_data.py"
for opt in '' '--blind'; do
  python "$p/train_sections.py" $opt
  python "$p/train_shore.py" $opt
done
python "$p/score_sections.py" --split val
python "$p/score_sections.py"
python "$p/score_sections.py" --size 128
python "$p/select_sections.py"
python "$p/section_holdout.py"
python "$p/section_freeze.py"
python "$p/section_reader.py"
python "$p/section_judge.py"
python "$p/report_intervals.py"
```

`section_profiles.py` は上で作った `presets/ink-lab/weight` に4個の追加モデルと書体ごとの校正値を置く。`section_demo.py` の `--save` は新しい作業用ディレクトリを指定する。2回目以降、入力が変わらず HTML の操作部分だけ作り直す場合は `--reuse` を付ける。

```sh
python "$p/section_profiles.py"
python "$p/verify_sections.py"
python "$p/section_demo.py" --save work/inklab/section-kit
python "$p/verify_section_ui.py"
```

### 漢字とかなの手本から別のかなを作る

`sources.py` と `print_data.py` の出力を使う。下の `kana_data.py` は訓練と別の9書体も取得する。`kana_augment.py` の4組のうち、ここで曲線の学習に使うのは元の印面を測った0番目。文字の読みと書体の評価器は一度用意すれば共通で使える。数値は[研究ノート](ink-lab-research.md#漢字からどこまでかなが分かるか)を参照。

```sh
export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
for name in kana_data kana_rules kana_augment atlas_data; do python "$p/$name.py"; done
python "$p/atlas_match.py" --rounds 2 --minimum 4
python "$p/atlas_style.py"
python "$p/atlas_notice.py"
python "$p/kana_reader.py" --resume
python "$p/style_rank.py" --resume
python "$p/panel_context.py"
python "$p/train_panel.py" --device cpu --resume
python "$p/train_panel.py" --device cpu --shared --resume
python "$p/train_panel.py" --device cpu --pure --resume
python "$p/panel_estimate.py" --split val test extra final --plan --check
python "$p/panel_fonts.py" --split val test final --refs four kanji kana both --generate --score --reuse
```

`panel-test/kana-gentle` などの下に、OTF、書体別の推定値、刷り直した画像と `summary.json` を作る。フルの輪郭を作り直す場合は `--reuse` を外す。`extra` は計画の採点だけ。次の処理は同じ手本を使い、制御点の対応を保つ三次曲線と太さの補正を比較する。実測は Linux と Rust 1.98.1。ネイティブとブラウザ用を同じソースから作る。

```sh
rustup target add wasm32-unknown-unknown
python "$p/kana_master.py"
python "$p/kana_fit.py" --compile --profile
rustc --edition=2024 --test -O "$p/kana_pressure.rs" -o "$d/kana-cubic/rusttest"
"$d/kana-cubic/rusttest"
python "$p/verify_panel.py"
python "$p/kana_compare.py" --split val test final --refs four kanji kana both --generate --score --audit
```

`panel-test/kana-cubic` などに比較用のフォントが並ぶ。`base` は前段の書き出しと同じファイル。`draft` は曲線の生成、`pose` は位置と広がりの調整、`weight` は太さ、`balance` は縦横の抑揚、`taper` は残すべき間隔の局所調整まで進めたもの。`audit.json` で各案が自分で選んだ島と穴の数を保てたか、`summary.json` で実際の書体との隔たりを読める。

#### 印面の26項を曲線上で調整する

上の `panel_fonts.py` と `kana_fit.py` の後で実行する。`kana_lens.py` の `--verify` は検証書体での測定と全145案の数値微分を行う。`kana_planfit.py` は32字を見た場合でも手本にない38字を出力する。

```sh
rustc --edition=2024 -D warnings --test -O "$p/kana_finish.rs" -o "$d/kana-cubic/finish.test"
"$d/kana-cubic/finish.test"
python "$p/kana_lens.py" --compile --verify
python "$p/kana_planfit.py" --split val test final --refs four kanji kana both \
  --methods related cord line steady --generate --score --audit
```

`panel-test/four-optics` の `four-cord-00.otf` は最初の試験書体について4字を見た場合。`audit.json` の `break_128` は128画素で元の案と島・穴の数が異なる割合。4種の手本を平均した指標は `results.json` の `kana_context.panels.test.optics` の中の `average` と `checks` にある。

#### 輪郭の小片から、太さの違う同系列の特徴を調べる

`touch_data.py` は `fields` から漢字の輪郭近くを切り出す。通常・検証・倍率を変えた訓練で計約4.1 GB。この後の `touch_infer.py` は別の仮名で検索を調べる。`--device` は学習時のみ。GPU は1件ずつ使う。

```sh
python "$p/touch_data.py"
python "$p/touch_data.py" --zoom
for key in series cut zoom; do
  python "$p/train_touch.py" --group "$key" --device "$device" --resume
done
python "$p/touch_infer.py" --groups series cut zoom
python "$p/touch_metric.py"
python "$p/touch_book.py" --split val test final --refs four kanji kana both --generate --score --audit
python "$p/touch_counter.py"
```

`touch-series/switch.json` などに検索の成績を保存する。`panel-test/both-touch` で比較できる。`old` は前節の `cord` と同じ指定で作字したもの。`morph` では複数の見本の線の曲がり方の分布と方向の平均も使った。`panel-test/touch-counter.json` は字の大きさと閉じた白の検査結果。

#### かなの別形の選択、閉じた白、接線の精度

`kana_fit.py` と `kana_lens.py` の出力と `touch_metric.py` までの訓練済み重みを使う。上で `--refs` に全4条件を入れて試し刷りを済ませておく。`--split extra` は選択可能な別形の範囲だけを検証する。`kana_joinery.py` は実際に CFF で保存したファイルを開き直して計測する。`--report` は4条件の出力が揃った時に使う。

```bash
python "$p/link_check.py"
python "$p/kana_elect.py" --train --split val test final extra
python "$p/joined_book.py" --split val test final --refs four kanji kana both
python "$p/touch_counter.py" --layout joined
python "$p/counter_rules.py" --build --split val test final
rustc --edition=2024 -D warnings --test -O "$p/kana_space.rs" -o "$d/kana-cubic/spacetest"
"$d/kana-cubic/spacetest"
python "$p/kana_space.py" --compile --verify
python "$p/air_book.py" --split val test final --refs four kanji kana both
python "$p/touch_counter.py" --layout air
python "$p/kana_joinery.py" --split val test final --refs four kanji kana both --report
python "$p/checkpoint.py"
```

[各案の比較と適用範囲](ink-lab-research.md#きの書き方からさのつなぎを選べるか)と `results.json` の `kana_choices` を参照。`panel-test/both-air` の `both-rooms-02.otf` は、明朝の太字32字から推定した38字。`panel-test/both-grid/both-exact-02.otf` は同じ案を接線補正付き・小数16ビットで保存したもの。どちらも元書体と別名で、利用条件は隣の `Training-OFL.txt` に収録した。

#### かなの筆端をほかの字から学ぶ

![手本のきからさの横画を作る](../presets/ink-lab/endings.png)

前節までの書体と手本を使う。下の2つの学習ループは順番に実行する。`device` は `cpu` または ROCm 版 PyTorch の `cuda`。`term_book.py` は既存の制御点を移動する。`cap_book.py` は切り口の間に新しい節点を作る。学習は別々で、お互いの結果には依存しない。

```sh
python "$p/term_data.py"
for variant in arc linear nib patch world; do
  python "$p/train_terms.py" --kind "$variant" --device "$device" --resume
done
python "$p/term_export.py"
python "$p/term_book.py" --split val test final --refs four kanji kana both

python "$p/verify_caps.py"
python "$p/cap_data.py"
for variant in plain single sharp synth; do
  python "$p/train_caps.py" --kind "$variant" --device "$device" --resume
done
python "$p/cap_evaluate.py"
python "$p/cap_book.py" --split val test final --refs four kanji kana both
python "$p/cap_prints.py" --split val test final
python "$p/cap_specimen.py"
python "$p/checkpoint.py"
```

上図に用いた出力は `panel-test/both-caps/both-form-02.otf`。筆端の重みは `tips/specimen.json` にある。`results.json` の `kana_endings` に各書体の端の対応数、未処理との比較、アブレーションの結果を収録した。[局所と文字全体の評価](ink-lab-research.md#形を離したまま別の文字から筆端を起こす)も参照。

#### 単独版のかな作字室を作り直す

清音、26項の調整、別形、白と筆端の学習、小書きの `small_kana.py` を先に済ませる。漢字原稿の読み込みにリポジトリ同梱の `presets/ink-lab/family` の点種別と出典を使う。端末での作り直しには Rust の `wasm32-unknown-unknown` と `rustc`、ブラウザ試験には Playwright と Chrome が必要。Chrome の位置は各検査の `--chrome` で指定できる。

```sh
python "$p/syllables.py" --compile --verify
rustc --edition=2024 -D warnings --test -O "$p/syllables.rs" -o "$d/syllables/unit"
"$d/syllables/unit"
python "$p/syllable_extra.py"
python "$p/syllable_voice.py" --threads 4
python "$p/syllable_page.py" --inspect
python "$p/verify_syllables.py" --all
python "$p/voice_proof.py" --split val test final
python "$p/syllable_proof.py" --split test val final
python "$p/verify_syllable_ui.py"
python "$p/checkpoint.py"
```

出力は `work/inklab/syllables/syllables.html`。最後の4つの検査と集計は同じ HTML を使う。`results.json` の `kana_editor` に感度、数値差、再印刷で注意の必要な文字と GID、使用ファイルのハッシュがある。[濁点の配置と書き出しの検証](ink-lab-research.md#手本にない濁点の置き方を決める)。

#### 印刷補正と別の描画器による再検査

上記の校正済みの画面を基に、独立の Wasm を加える。追加9書体には既存の資料を使う。別枠の12書体は[固定した Google Fonts のファイル](../scripts/inklab/proof-holdout.json)を検査して使う。新たな原字や手本は配布版の HTML に加えない。

```sh
export OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 OMP_NUM_THREADS=1
python "$p/proof_bank.py"
rustc --edition=2024 -D warnings --test -O "$p/proof_press.rs" -o "$d/proof-bank/unit"
"$d/proof-bank/unit"
python "$p/proof_bench.py" --compile
for set in extra fresh; do
  python "$p/proof_bank.py" "--$set"
  python "$p/proof_bench.py" --root "$d/proof-$set" --compile --labels "$set" --variants raw display book fine
done
python "$p/proof_page.py"
for plan in display book fine; do
  python "$p/verify_proof_book.py" --mode "$plan"
done
python "$p/verify_proof_ui.py"
python "$p/checkpoint.py"
```

出力は `work/inklab/proof-bank/syllables.html`。集計は `results.json` の `kana_print`。`total` は字枠の外を含む20条件の不一致件数、`clipped` は同じ条件での枠内の不一致件数、`new` は元の輪郭で不一致がなかったのに生じた件数。`screens` の各行は順に em 当たりの画素数、横と縦の移動量（1/64画素単位）。[方式と結果](ink-lab-research.md#縮小したときにも線と白を残す)。

#### 画の対応と終筆を再学習する

上で作った `kana/ink.npy`、`proof-bank` と `proof-extra/proof-bank`、`proof_press.rs` のネイティブ版が必要。作字室の初稿のうち清音の標準形を使用する。1つの GPU で順に行う。`ribbon_archive.py` が線の探索用の共有ライブラリを作る。重みの選択用の文字・書体は `train_links.py` と `term_data.py` で固定した。

```sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
python "$p/train_ribbons.py" --device "$device" --model compact --width 80 --steps 12000
python "$p/ribbon_archive.py" --model compact
python "$p/ribbon_trials.py" --model compact
python "$p/ribbon_refine.py" --device "$device"
python "$p/ribbon_archive.py" --model mixture
python "$p/ribbon_trials.py" --model mixture
python "$p/ribbon_families.py" --model mixture
python "$p/train_links.py" --device "$device"
python "$p/ribbon_report.py"
python "$p/ribbon_types.py"
rustc --edition=2024 -D warnings -O --crate-type cdylib "$p/ribbon_warp.rs" -o "$d/ribbons/warp.so"
for part in search warp; do
  rustc --edition=2024 -D warnings -O --test "$p/ribbon_$part.rs" -o "$d/ribbons/unit"
  "$d/ribbons/unit"
done
python "$p/ribbon_exam.py"
python "$p/verify_ribbons.py"
python "$p/ribbon_results.py"
python "$p/ribbon_board.py"
python "$p/checkpoint.py"
```

`work/inklab/ribbons/` の `ribbons.png` と `ribbon-cases.png` が試し刷り。`ribbons.json` の `occlusion` が交差の分解、`prediction` が予測、`proof` が印面比較、`readback` が再測定、`drawing` が文字別・書体別のIoU。`press` は印刷補正を加える前の作字室の初稿、`assured` は画の補正まで、`all` は必要に応じて終筆も変更。IPAex のように1系列しかない場合には再抽出区間を解釈しない。

#### ブラウザでの画の計測、保存、試し刷りを追試する

前節までの学習と `proof-bank/syllables.html` とその動作確認結果を使う。初稿を生成する旧ページは固定したまま、追加分を別の単独版にまとめる。Rust の wasm32-unknown-unknown ターゲットと SIMD 対応ブラウザが必要。追加12書体には前節の `proof-fresh` を使う。

```bash
python "$p/ribbon_pack.py" --compile
python "$p/ribbon_port.py"
python "$p/ribbon_page.py"
python "$p/verify_ribbon_ui.py"
for group in base fresh; do
    flags=()
    if [ "$group" = fresh ]; then flags+=(--fresh); fi
    python "$p/verify_ribbon_font.py" "${flags[@]}" --variant old
    python "$p/verify_ribbon_font.py" "${flags[@]}"
    for mode in display book fine; do
        python "$p/verify_ribbon_font.py" "${flags[@]}" --press "$mode"
    done
done

# 軽量版と比較する場合
python "$p/ribbon_student.py" --device "$device"
python "$p/ribbon_pack.py" --reader student
python "$p/ribbon_trials.py" --model student
python "$p/ribbon_port.py" --name student
python "$p/ribbon_page.py" --reader student --basic
python "$p/verify_ribbon_font.py" --reader student --variant trial
python "$p/ribbon_delivery.py"
```

`work/inklab/portable-marks/mixture.html` が[画の個別調整を加えた時点の版](https://github.com/sorane-dev/moji/blob/9a7c326/presets/ink-lab/ribbons.html)。旧作字室の HTML と `ui.json` のハッシュが違うと、組み立てを止める。軽量版を含めて比較すると [delivery.json に相当する結果](../presets/ink-lab/ribbon-delivery.json)ができる。個別の OTF と未丸めの測定値は各方式の下に残す。ハッシュと時間は環境、処理系やビルドによって変わる。

#### 手本の交差検証と未使用書体での試験

上の `mixture.html` をもとに、手本を隠す機能を加えて `coach.html` を組む。これが現在の [ribbons.html](../presets/ink-lab/ribbons.html) に対応する。試験用に追加取得する20書体は [入力リスト](../scripts/inklab/kana-transfer.json) の照合値で固定する。手本16字と評価38字が揃う18書体を使い、学習に用いたしっぽり明朝と手本の一部が一致する2書体は分けて集計する。

```bash
python "$p/ribbon_transfer.py" --folds 4
python "$p/ribbon_transfer.py" --folds 4 --external
python "$p/ribbon_coach.py"
python "$p/verify_ribbon_coach.py" --batch previous
for batch in base extra fresh outside reserve; do
    python "$p/verify_ribbon_coach.py" --batch "$batch"
done
python "$p/verify_ribbon_dialog.py"
python "$p/verify_ribbon_sizes.py"
python "$p/ribbon_adaptation.py"
```

`portable-marks/adapted` に標準と変更した場合の OTF と測定値、`proof64` に追加18書体の64px用出力ができる。`ribbon_adaptation.py` が [集計表](../presets/ink-lab/ribbon-adaptation.json) を作る。手本に使った画像の画素や入力フォントは集計表に含めない。

### 古典籍の単字と変体仮名

```sh
python "$p/historical_data.py"
python "$p/crops.py" --workers 4
python "$p/train_kuzu.py" --device "$device" --resume
python "$p/recognize.py" --device "$device" --resume
python "$p/modes.py"
python "$p/train_kuzu.py" --device "$device" --planned --steps 24000 --check 1000 --lr .00025 --seed 121404 --resume
python "$p/score_kuzu.py" --device "$device" --guide 1.65 1.0 2.4
python "$p/score_kuzu.py" --device "$device" --planned --guide 1.65 1.0 2.4
python "$p/sources.py"
python "$p/jibo_data.py" --fetch --images
python "$p/jibo_records.py"
python "$p/jibo_bank.py"
python "$p/train_jibo_reader.py" --device cpu --resume
python "$p/train_jibo.py" --device "$device" --resume
python "$p/draft.py" jibo はに --all-forms --count 2 --out "$d/forms"
```

`jibo_proofs.py --split test` で判定の前に候補を保存し、`score_jibo.py --split test --neighbors --complete` で採点する。`jibo_viewer.py` は採点に使った全候補と対応する出典を閲覧できる HTML を作る。作字した字形を資料の記載と取り違えないようにする。注釈の由来や採用した符号位置を `recipe.json` に保存する。

### 異なる字から書風を移す

上の `modes` と `kuzu-reader` を作ってから実行する。変体仮名の注釈は使わない。`folio_data.py` が手本と採点用画像を別のファイルに分ける。実験途中に追加で作った候補は別ディレクトリに保存する。

```sh
python "$p/folio_data.py"
python "$p/folio_style.py"
python "$p/folio_episodes.py"
python "$p/folio_eye.py"
python "$p/train_folio.py" --device "$device" --resume
for split in val test; do
  python "$p/folio_proofs.py" --split "$split" --device "$device" --batch 80 --reuse
  python "$p/score_folio.py" --split "$split" --neighbors
  python "$p/folio_scale.py" --split "$split"
  python "$p/folio_shape.py" --split "$split"
done
python "$p/book_viewer.py" --out presets/ink-lab
python "$p/verify_folio.py"
```

`verify_folio.py` には Chrome と Playwright が必要。HTML の全画像をブラウザで開き、画素ごとに照合する。[本による書風](../presets/ink-lab/books.html) は単独でも使える。`serve.py` から開くと、資料のページ番号を押して注釈の位置を引き直し、同じ組を使って新しく作字できる。

```sh
python "$p/draft.py" folio あいの春山人 --book 200021869 --other umgy00000 --between 3 --out "$d/gradations"
python "$p/draft.py" folio あいの春山人 --method invert --book 200014740 --out "$d/reverse"
# 手元の画像を使う場合。4列なら読みは左上から1段4字ずつ
python "$p/draft.py" folio ふにあ --labels けせほれかきつと --sheet my-examples.png --columns 4 --out "$d/my-book"
# 画像を個別に用意してもよい
python "$p/draft.py" folio ふにあ --labels けせ --refs ke.png se.png --out "$d/two-examples"
```

`folio.html` では手本 A に自分の画像も使える。対応する読みは412種。参照画像は1〜16字。白地の上に1升1字、罫線なし、余白は小さめにとる。入力は静止画の PNG、JPEG。研究用の7冊から選ぶなら `--take 1` で「せ」、`--take 4` で「せかとる」。自分で用意した場合は先頭から使う。A と B を比較する際、同じ字を同じ乱数で描く。`--between` は混ぜた中間を0〜3段、`--count` は異なる乱数で何組描くか、`--amount` は手本の影響を表す。配置の選択を追加すると途中でくずし方が変わる場合がある。中間を含め、生成結果は実在した本の推定ではない。

出力 `series.png` は左から文字、上から手本の段階ごと。重複字は1字にまとめる。`InkLabFolio.ttf` は上段が標準で、それ以降を `ss01` から順に収録。`recipe.json` に文字ごとの乱数・配置・組・手本との共通字・正規化した手本のハッシュを記録する。手元の入力画像そのものは ZIP に入らない。古典籍の出典、生成条件と限界は[書風の比較](ink-lab-research.md#手本にない字に書物の差は残るか)にまとめた。

### 翻刻列から仮名を選ぶ

上の単字と変体仮名の処理後、行の対応表を作り文脈モデルを調整する。試験に使った分割を再現するため、列の文字IDをすべて照合できるページに限定する。

```sh
python "$p/columns.py"
python "$p/column_bank.py"
python "$p/spelling_data.py"
python "$p/spelling_count.py"
python "$p/train_spelling.py"
python "$p/train_spelling.py" --prior mixed --out "$d/spelling-mixed"
python "$p/train_spelling.py" --prior global --out "$d/spelling-global"
python "$p/train_spelling.py" --prior book --seed 710114 --out "$d/spelling-second"
python "$p/score_spelling.py"
python "$p/spelling_engine.py"
python "$p/alternation_data.py"
python "$p/fit_alternation.py"
python "$p/score_alternation.py"
python "$p/verify_alternation.py"
python "$p/draft.py" spelling '山の花の色' --volume 200008316 --sequence joint --fix '4=𛂙' --out "$d/locked"
python "$p/draft.py" spelling 'はるのよにはなをみる' --volume 200003967 --fix '1=は' --count 2 --out "$d/chosen"
```

`--volume` は表記の比率、`--book` は印字の生成に伝える本の指定。`--volume` の代わりに `--examples '𛂞𛂞は'` で用例を渡せる。`--fix` は漢字等を含め1から数えた文字の位置。`--sample` で確率から一案を抽選する。`sequence.txt` には本文、`choices.json` には各位置の候補と確率、試作フォントには選ばれたかなだけを収録する。`--text-only` なら表記の選択で止まる。

学習資料にない4点で、手本のある28,563か所を同じ条件で比べたところ、頻度のみで73.84%、前後の頻度表を加えると77.21%、ネットワークによる補正では77.37%が資料の表記と一致。うち20,035か所は『雨月物語』から。補正方法による1位の僅差は明確な優劣を示さない。字形の生成については別に評価した。評価資料に実例が十分ある121分類の各16字で、分類を指定して学習し直したモデルの93.08%が指定通りに自動判定された。両方を掛けて end-to-end の正答率にすることはできない。

[同じ読みが繰り返される場合](ink-lab-research.md#同じ読みが続いたときに前の形を繰り返すか)は `--sequence joint` で組全体の確率が最大になる選び方、`marginal` でその組を考慮した各位置の第1候補、`independent` で従来の独立選択を試せる。初期値は `independent`。同音の組を考慮した場合、「前だけ」「後ろだけ」を固定すると同じ行で相手になる字の確率も変わる。改行はまたがない。`--sample` を加えると条件付きで一組を引く。字形が一致しにくい傾向は一律の禁止ではない。「山の花の色」のボタンで手本と推定方式を呼び出し、「の」を一つずつ指定して試せる。

ブラウザ版を作り直す場合は上のモデルと以下を使う。`--verify` には Playwright と Chrome が必要となる。`--chrome` で実行ファイルを変更できる。

```sh
python "$p/draft.py" jibo あいうえおかきくけこさしすせそたちつてとなにぬねのはひふへほまみむめもやゆよらりるれろわゐゑをん --all-forms --count 2 --engine full --seed 5820714 --steps 18 --out "$d/jibo-demo"
python "$p/spelling_viewer.py" --verify
```

### 変体仮名の指定を保ちながら一列を生成する

上の単字・字母・翻刻列の準備に続けて実行する。`pair` は上下二字、`joining` はその配置を指定する初期モデル。`column` は複数字の連続した墨、`linked` は同じ読みに属する字母の指定も受け付ける。

```sh
python "$p/train_kuzu.py" --device "$device" --two --steps 21000 --check 1000 --lr .00022 --seed 121402 --resume
python "$p/pair_modes.py"
python "$p/train_kuzu.py" --device "$device" --two --planned --steps 16000 --check 1000 --lr .00023 --seed 121405 --resume
python "$p/column_reader.py" --resume
python "$p/column_plan.py" --resume
python "$p/column_clarity.py"
python "$p/train_column.py" --device "$device" --resume
python "$p/read_linked.py" --resume
python "$p/linked_bank.py"
python "$p/column_plan.py" --linked --seed 243366 --steps 7200 --lr .00053 --batch 52 --check 400 --resume
python "$p/train_column.py" --linked --device "$device" --seed 248771 --steps 24000 --lr .000147 --batch 72 --check 800 --resume
python "$p/draft.py" linked '山の花の色' --book 200008316 --compare '2=𛂙' --links '?1?0' --count 1 --out "$d/linked-sample"
python "$p/draft.py" linked 'はるのよにはなをみる' --book 200008316 --policy joint --fix '1=は' --out "$d/linked-choice"
```

`--policy literal` は入力した文字を使う。`joint` は同じ読みの繰り返しも考慮する。`--fix` と `--compare` の位置は先頭を1と数える。`--links` は次の文字へのつながりを `1` で希望、`0` で避け、`?` は自動とする。第1例では最初の「の」だけを別の字形にし、次の「花」との間をつなぎ、最後の「の」と「色」を離す指定にした。結果は毎回確認する。全文字が続く合字と個々の字の印字を比べられる。`serve.py` では[一列を生成](http://127.0.0.1:8765/linked.html)で試せる。

#### ブラウザだけで生成できるファイルを作る

`rustc` と `wasm32-unknown-unknown` ターゲットで `field.rs` をコンパイルする。Rust 1.98.1 を使用。`verify_brush.py` は配布用ファイルだけでも検査できる。`--root "$d"` を付けると字母の提案も Python モデルと比較する。後の二つは数値誤差と制御点の別の検査。

```sh
rustup target add wasm32-unknown-unknown
python "$p/portable_field.py"
python "$p/verify_brush.py" --root "$d"
python "$p/verify_field.py"
python "$p/verify_field.py" --standard --count 5 --out "$d/portable/standard.json"
rustc --edition=2024 --test -O "$p/field.rs" -o "$d/portable/fieldtest"
"$d/portable/fieldtest"
```

単独版は Chrome で検査した。CPU の Wasm SIMD と Web Worker で動き、対応環境では Relaxed SIMD も使う。大きな行列は出力ごとに尺度を持つ符号付き8ビットで保存し、計算前に単精度へ戻す。ブラウザ版は初期値12段、コマンド版は20段。乱数発生器が異なるため、数字だけ合わせて両者の同じ絵を得ることはできない。試した絵を残すには ZIP を保存する。`recipe.json` の再現には同じ版のファイルを使う。

#### 字母の制御と読みの評価

同じ訓練・検証・試験の分割で、手で指定した字母と推定した字母を分けて調べる。検証は4字の先頭160列。`select_linked.py` が選んだ設定は `quiet`。テスト用の各処理は切り分けて繰り返せる。`score_portable.py` は Chrome で全1,841列を3通り描画するため時間がかかる。最初は `--cut 4 --out "$d/portable/quick"` を加えるとよい。

```sh
python "$p/linked_data.py"
pool='calm prefer charts tokens flow clear unweighted gentle extra lucid pressure sharp quiet quiet_extra'
python "$p/linked_proofs.py" --device "$device" --split val --out "$d/linked-compare" --lengths 4 --cut 160 --methods $pool --reuse
python "$p/score_linked.py" --split val --out "$d/linked-compare" --lengths 4 --cut 160 --methods $pool --reuse
python "$p/select_linked.py"
python "$p/linked_proofs.py" --device "$device" --split test --methods calm prefer charts clear quiet --reuse
python "$p/score_linked.py" --split test --methods calm prefer charts clear quiet --reuse
python "$p/linked_proofs.py" --device "$device" --split test --methods quiet --conditions predicted frequent --reuse
python "$p/score_linked.py" --split test --methods quiet --conditions predicted frequent --baselines --name pipeline --reuse
python "$p/score_portable.py" --reuse
```

## 原資料と利用範囲

- このリポジトリで書いたコードと文書には[リポジトリのライセンス](../LICENSE)を適用する。原資料や生成したフォントはそれぞれの条件に従う。
- 漢字・かなは Noto CJK と Google Fonts の OFL 書体を使用。[書体と照合用資料の台帳](../scripts/inklab/faces.json)と[かな用の追加資料](../scripts/inklab/kana-sources.json)で参照ファイルとハッシュを固定した。[BabelStone IDS](https://www.babelstone.co.uk/CJK/IDS.HTML) は構成式の入力。IPAex と IPAmj のフォントは同梱していない。
- 『[日本古典籍くずし字データセット](https://doi.org/10.20676/00000340)』（国文研ほか所蔵／CODH加工）、[COCO 形式](https://huggingface.co/datasets/Kotomiya07/kuzushiji-dataset-coco)から切り抜き・分類・濃淡調整。Michael R. Zeng, Herman Chau, Paul S. Atkins（2026）[Jibo-labeled classical hiragana image dataset](https://doi.org/10.5281/zenodo.18765466) の字母情報と突き合わせた。[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)。
- 『[そあん（soan）データセット](https://codh.rois.ac.jp/soan/dataset/)』（カラーヌワット・タリン／CODH作成）、原資料『徒然草』国立国会図書館蔵。[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。旧版を使った探索であり、後の訂正版の評価と区別する。

## 三つの「木」から「森」を作る実験を再現する

`tree_data` と `loop_parts` の入力が必要。原稿と印刷結果は `work/inklab/nest` の下に置く。指定しなければ学習は ROCm/CUDA。必要なら学習プログラムに `--device cpu` を付ける。ラスター化とその逆伝播は CPU 上で動く。Rust 2024 edition と PyTorch が必要。

```bash
source work/inklab/env
export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
p=scripts/inklab
for style in mincho gothic; do
  for part in divide data features basis; do
    python "$p/nest_$part.py" --style "$style"
  done
done
python "$p/nest_train.py"
python "$p/nest_train.py" --blind --out blind
python "$p/nest_ink.py"
python "$p/nest_ink.py" --rank 0 --out rigid
python "$p/nest_print.py" --split test val gallery
python "$p/nest_score.py" --split val gallery test
python "$p/nest_verify.py"
```

生成時に読み込むのは文字の構成、学習した重み、別の字から取った部品とその特徴。試験の印影を開く前に、各方式の出力を OTF に固定し、座標とハッシュも記録する。検証指標は64角での濃度の重なり、本試験は128角で二値化した墨の面積。全成績は [nesting.json](../presets/ink-lab/nesting.json)。GPU とライブラリの違いで学習結果は変わりうる。

[1枚の報告](../scripts/inklab/day_report.py)はこの例に加え、漢字の新旧比較、かなの `ribbon_board`、`brush.html` を生成後に `python "$p/day_report.py"`。Chrome を `--chrome` で指定可能。PDF の確認に pypdf を使う。日付は実験日。ブラウザの既定設定で生成した「山の花の色」の二例を収録した。
