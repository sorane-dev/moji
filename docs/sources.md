# データソースと原本からの再現

フォントはDuoを文選明朝、Pan-CJKを文選KAGE明朝・文選KAGEゴシックに改称しました。各面の字母と利用条件、配布物からの再構成は[書体別の資料](../scripts/glyph_lab/FAMILIES.md)を参照してください。

moji では、発行元が配布した資料を基に取り込みを作る。gjs と mjq のデータや処理は、出典の探索、取り込み仕様の理解、生成結果の比較に使う。同じ名称の資料でも、版と配布ファイルまで確認してから出典として登録する。

## 取得を確認した原本

機械可読の [ソース台帳](../data/sources.json) に、発行・保守元、版、配布ページ、利用条件、直接の取得 URL、バイト数、SHA-256 を記録した。検索やフォントでの再配布条件は、原本の取得可否と別に判断する。

| 用途 | 初期の原本と確認箇所 |
| --- | --- |
| Unicode の符号、漢字属性、異体字 | Unicode 18.0.0 の `UnicodeData.txt`・`Blocks.txt`・`StandardizedVariants.txt`・`CJKRadicals.txt` と `Unihan.zip`。Unicode License V3 の本文も取得する。正規化・SVS・康熙部首・個々の Unihan プロパティは別々に取り込む。 [Unicode 18.0](https://www.unicode.org/versions/Unicode18.0.0/) · [Unihan](https://www.unicode.org/reports/tr38/) · [利用条件](https://www.unicode.org/license.txt) |
| IVS とコレクション | Unicode IVD 2026-08-03 の `IVD_Sequences.txt` と `IVD_Collections.txt`。Adobe-Japan1、Moji_Joho、KRName などは登録元の区分と識別子を保つ。 [IVD版別ディレクトリ](https://www.unicode.org/ivd/data/2026-08-03/) |
| MJ 文字と変体仮名 | IPA が整備し、文字情報技術促進協議会が公開する MJ 文字情報一覧表 006.02 と変体仮名編 002.01 の XLSX。元シートとセル位置を記録する。CC BY-SA 2.1 JP と IPA の帰属表示を保持する。 [MJ文字情報一覧表と変体仮名編](https://moji.or.jp/mojikiban/mjlist/) |
| 行政事務標準文字の収録範囲 | 令和8年デジタル庁・総務省告示第12号と、2026年3月24日公開の文字図形一覧表・変更履歴。収録と図形名の根拠にする。MJ 由来の記載には、配布ページに CC BY-SA 2.1 JP の注記がある。 [告示本文](https://www.digital.go.jp/assets/contents/node/basic_page/field_ref_resources/d12bde7e-a950-493b-987c-0f8d4bbd1b6b/66117898/20260324_laws_notice_text_02.pdf) · [文字図形一覧表の配布ページ](https://www.digital.go.jp/policies/local_governments/character-specification) |
| GJ の暫定符号と作字参照 | 2026年8月18日版の追加文字行政事務標準明朝 ZIP。同梱の `characters-map.pdf` を暫定私用コードとの照合に使い、`acgjm.ttf` は KAGE 作字の参照にも使う。文選 v0.10.0 の明朝 GJ とゴシック GJ の変換対象には OFL 1.1 を選択した。OFL 1.1 または同梱の独自ライセンスを選べる。KAGE 定義や派生フォントの公開可否は作り方と出力ごとに確認する。 [公式の配布とテクニカルレポート](https://www.digital.go.jp/policies/local_governments/character-specification#mincho-font) |
| MJ の参照フォント | IPAmj明朝 Ver.006.01 ZIP（`ipamjm.ttf`）。`post` テーブルに MJ 文字図形名を持ち、KAGE 描画系の fit/gap 評価・比較と、手書き検索の参照字形に使う。文選 v0.10.0 では独立配布する明朝二面版 MJ の字母にも使う。Pan-CJK 版にこの字母は入らない。IPA フォントライセンス v1.0。 [IPAmj明朝フォント](https://moji.or.jp/mojikiban/font/) |
| ゴシック体の参照フォント | Noto Sans CJK JP Regular（`Sans2.004` / `523d033d6cb47f4a80c58a35753646f5c3608a78`、`NotoSansCJKjp-Regular.otf` と `LICENSE`）。KAGE 角ゴシック体（`gothic-v1` / `gothic-v2` / `gothic-v3`）の評価・最適化・全件監査の参照字形に使う。SIL OFL 1.1。 [Noto CJK Sans2.004](https://github.com/notofonts/noto-cjk/releases/tag/Sans2.004) |
| 縮退と部品 | IPA の MJ 縮退マップ一意な変換表 1.2.0、登記統一文字縮退マップ一意な変換表、MJ 要素情報 005.01（2017-02-08）。前二者は CC BY-SA 2.1 JP。要素情報の同梱 XSD には CC BY 4.0 が明記されており、XML 本体の配布条件も確認する。縮退先・方向・備考と、元の図形名を保持する。 [縮退マップ](https://moji.or.jp/mojikiban/map/) · [モジラボ](https://moji.or.jp/wp-content/mojikiban/lab/) |
| 常用・人名用漢字 | 文化庁掲載の平成22年内閣告示第2号と、e-Gov 法令 API で版を指定した戸籍法施行規則の第60条・別表第二。今回の人名用漢字の入力は2026年6月26日施行版。文書・表の欄と、その用途を記録する。 [常用漢字表](https://www.bunka.go.jp/kokugo_nihongo/sisaku/joho/joho/kijun/naikaku/kanji/) · [戸籍法施行規則](https://laws.e-gov.go.jp/law/322M40000010094/20260626_508M60000010043) |
| 異体字の補完 | Mozc の `variant_rule.txt`、OpenCC の `JPShinjitaiCharacters.txt`、国文学研究資料館の国書データベース異体字リスト。元のコミットとライセンスを固定する。漢字の置換、通用、古典籍検索向け同定には、それぞれの資料での用途・区分を持たせる。 [Mozc](https://github.com/google/mozc) · [OpenCC](https://github.com/BYVoid/OpenCC) · [国文学研究資料館](https://github.com/kokubunken/kokusho-itaiji-search) |
| IDS と MJ 部品 | gjs は CJKVI の `ids.txt`、mjq は CHISE 系の `IDS-UCS-*` を使う。CJKVI の配布版は固定できた。mjq の既存文書にある IDS の CC BY 4.0 表記は、CHISE の該当版と上流が示すファイルごとの利用条件に照らして見直す。 [CJKVIの出典と条件](https://github.com/cjkvi/cjkvi-ids#licenses) · [CHISEによる配布ミラー](https://github.com/chise/ids) |
| KAGE 定義と部品 | GlyphWiki の `dump.tar.gz`。2026年12月11日 17:01:45 UTC の配布スナップショットを実際に取得し、ダンプ本体と同梱 `LICENSE.txt` を確認した。URL は日次更新なので、同じ版の生成にはハッシュが一致する保存済み原本を使う。 [GlyphWikiのダンプ配布](https://glyphwiki.org/dump.tar.gz) |
| 手書き検索の参照筆跡 | KanjiVG r20260714 の集合 XML。CC BY-SA 3.0 と Ulrich Apel・KanjiVG コントリビューターの帰属表示を保持する。 [KanjiVG](https://kanjivg.tagaini.net/) · [手書き検索](handwriting.md) |

## 旧データの一次資料を追う

調査した作業ツリーは gjs `fa8d9c9` と mjq `9b3f1e75e`。`gjs/data/sources/custom/` と `mjq/data/` には、一次資料の写し、CSV に変換したデータ、編集上の判断が混在する。たとえば mjq の `v2n_annotated_jp.csv` は Unihan と複数の辞書を照合して注釈を付けた成果物であり、そこに並ぶ出典名だけで各原本の該当行は確定しない。moji には、旧注釈と一次資料から採録した記載をそれぞれ登録する。

| 旧入力 | 確認できた一次資料・残る照合 |
| --- | --- |
| `gj.001.csv`・`gji.001.csv`・`gjnk.001.csv` | デジタル庁の令和6年3月29日付事務連絡と添付資料に由来する範囲を確認する。現行公開の公式一覧 PDF から図形名、2026年8月のフォント同梱表から暫定符号を再現できる。旧 CSV の読み・部首・画数・変体仮名などの各列は、対応する添付原本と版を確認する。 [デジタル庁の配布・参考資料](https://www.digital.go.jp/policies/local_governments/character-specification) · [令和6年事務連絡を参照するFAQ](https://www.digital.go.jp/assets/contents/node/basic_page/field_ref_resources/4748d2a4-45c7-45de-a55f-dfac4cb04a70/75061331/20251031_policies_local_governments_specification_outline_01.pdf#page=11) |
| `substitute_jisx0213_{mj,gj}_1.0.txt` | 令和6年3月29日付け事務連絡のデジタル庁「JIS X 0213への代替マップ 1.0版」。[ソース台帳](../data/sources.json) に `gj-substitute-map`（`acquisition: "manual"`、バイト数・SHA-256 固定）として登録済み。GJ 表全件・庁独自定義分は著作権法13条2号として `base` 層、MJ 表は `MJSU`（CC BY-SA 2.1 JP）採用分を含むため `mj-cc-by-sa` 層に分離して取り込む。 | [デジタル庁のFAQ](https://www.digital.go.jp/assets/contents/node/basic_page/field_ref_resources/4748d2a4-45c7-45de-a55f-dfac4cb04a70/75061331/20251031_policies_local_governments_specification_outline_01.pdf#page=11) · [IPAの一意な変換表](https://moji.or.jp/mojikiban/map/) |
| `t-yobi*.csv`・`pup_to_ivs.csv`・`mj-pup.csv`・`pup-combind.csv` | 当用・予備文字はデジタル庁の配布版と別表を特定する。`mj-pup.csv`（10,209件・`U+101000..U+104295`）と `pup-combind.csv`（202件・`U+10022A..U+1002F3`）は [ソース台帳](../data/sources.json) に `backward-compat-pup`（`acquisition: "manual"`、バイト数・SHA-256 固定）として登録し、[backward-compat-pup.json](../data/backward-compat-pup.json) へ抽出した。行政事務標準文字 2.0版（2026年3月24日）で追加された登記統一文字 245字（`GJ009176..GJ009420`）を含む全 9,420字は公式 `acgjm-20260818.zip` の GJ 暫定私用コードで定義済み。なお `mji.00602.csv` には PUP 列は含まれず、当用フォント Ver.1.001 追加実装対象（IVS 68字）および予備文字の後方互換 PUP は公開情報からは未確認のため未割当（IVS で保持）。[行政事務標準文字テクニカルレポート](https://www.digital.go.jp/assets/contents/node/basic_page/field_ref_resources/f3a1de20-1f15-44fd-ade8-4e0e9eb52e8b/6d41781f/20260807_policies_local_govarnments_outline_01.pdf) · [IVD](https://www.unicode.org/ivd/) |
| `itaiji_moj_goji.csv` と v2n の戸籍関係の注記 | 法務省・法務局の戸籍統一文字情報、告示・通達の別表を同定する。公表資料で確認できるのはその掲載範囲まで。旧表の対応を再採録するときは、原典の別表・行と突き合わせる。 [戸籍統一文字情報](https://houmukyoku.moj.go.jp/KOSEKIMOJIDB/M04.html) · [氏又は名の記録に用いる漢字の字体](https://www.moj.go.jp/content/001423982.pdf) |
| `itaiji_1.8o.*` | デジタル庁の氏名突合支援サービスが配る辞書と、その生成手順を追う。旧ファイルと配布版の同一性、さらに各ペアの元辞書を確認する。コードの MIT 表示と統合辞書の利用条件を個別に見る。 [デジタル庁の配布案内](https://developers.digital.go.jp/documents/name-matching-support/about/) · [辞書の生成手順](https://github.com/digital-go-jp/kanjikana-model/blob/main/dict/README.md) |
| `itaiji_tobunken.csv`・`itaiji_todai.csv`・`ikyouji_hofuri.csv` | 東京文化財研究所の異体字リスト、東大史料編纂所の異体字同定一覧、証券保管振替機構の加入者情報名寄せ基準書を、旧データに対する照合先として登録する。出典と用途、転載・再配布条件を確認してから採用する。 [東文研](https://www.tobunken.go.jp/archives/%E7%95%B0%E4%BD%93%E5%AD%97%E3%83%AA%E3%82%B9%E3%83%88/) · [東大史料編纂所](https://www.hi.u-tokyo.ac.jp/kanji/itaiji.htm) · [証券保管振替機構](https://www.jasdec.com/assets/download/ds/nayose_kijunsyo.pdf) |
| `radicals.csv`・`remarks.csv` | 符号と康熙部首の対応は UCD の `CJKRadicals.txt` と Unihan の `kRSUnicode` を基にする。和名・別名・備考は各項目の参照辞書や編集原稿が判明した範囲で採録する。 [Unicode 18.0](https://www.unicode.org/versions/Unicode18.0.0/) · [Unihanの部首・画数](https://www.unicode.org/reports/tr38/#kRSUnicode) |
| `cjk.csv`・`cjk_compat_*.csv`・`mjdc-ucs.csv` | 互換漢字の正規分解は Unicode の原本から生成し、IVD や SVS、MJ 情報との照合結果を明示する。MJ 要素情報の UCS 対応は、IPA の要素図形と MJ 文字情報一覧表の対応から再構築する。 [Unicodeの正規化](https://www.unicode.org/reports/tr15/) · [MJ要素情報](https://moji.or.jp/wp-content/mojikiban/lab/) |

旧版との比較に使う Unicode の版も記録する。gjs の取り込みコードは Unicode 17.0.0 と IVD 2022-09-13 を指定していた。旧版の比較と moji の現行版の取り込みを区別すると、Unicode の更新による差と moji の判断による差が説明できる。既存の完全版は互換性の比較対象にする。 [Unicode 17.0](https://www.unicode.org/versions/Unicode17.0.0/) · [IVD 2022-09-13](https://www.unicode.org/ivd/data/2022-09-13/) · [gjs完全版の出典](https://gjs-9w9.pages.dev/datasets/variant-clusters/dict20261129d/full/NOTICE.md)

### 公表されていない参考文献

必要な場合は、利用できる非公表の資料も確認や判断の根拠に使う。発行元・資料名・版や日付・参照箇所・閲覧条件・公開可能な範囲は権限付きの資料台帳に保持する。公開版は、公開可能な根拠だけで再現できる範囲を明示する。非公表資料でしか確認できない判断は、関係者が検証できる形で扱い、公開版の必須入力から外す。

### 後続の機能で確認する出典

| 機能 | 原資料・旧データとの関係 |
| --- | --- |
| JIS の集合・包摂・2004年の例示字形差 | JISC/JSA の JIS X 0213 原規格と改正資料。Unihan の `kJIS0213`、gjs の例示字形リスト、代替マップの所見は別の出典として扱う。 [JISC](https://www.jisc.go.jp/) |
| CNS 11643 の対応・部品 | 台湾の CNS 11643 全字庫の公開資産。マップ、筆順、フォントごとに版と授権条款を確認する。 [全字庫の配布](https://www.cns11643.gov.tw/) · [政府オープンデータの資料ページ](https://data.gov.tw/dataset/5961) |
| GB18030・繁簡変換・混同字 | gjs が使う `gb18030-2022.ucm` は ICU の対応実装として扱う。GB 規格の記載、CLDR/ICU の変換規則、Unicode UTS #39 の識別子用混同字をそれぞれ取り込む。 [ICU](https://github.com/unicode-org/icu) · [Unicode CLDR](https://cldr.unicode.org/) · [UTS #39](https://www.unicode.org/reports/tr39/) |
| 韓国の人名用・教育用漢字 | 人名用漢字は韓国大法院規則と大法院の一覧を原典にする。gjs の GitHub 上の CSV は照合用候補にし、教育用・検定級データは採用する体系の発行元と版を個別に確認する。 [国家法令情報センターの大法院規則](https://www.law.go.kr/LSW/lumLsLinkPop.do?chrClsCd=010202&lspttninfSeq=104326) |
| 字の出現頻度 | 日本語版 Wikipedia のダンプと青空文庫の対象コーパス・抽出規則を固定する。gjs の `scriptin/kanji-frequency` は版固定できる集計済みの資料として扱う。 [Wikimedia Dumps](https://dumps.wikimedia.org/jawiki/) · [青空文庫](https://www.aozora.gr.jp/) · [既存の頻度集計](https://github.com/scriptin/kanji-frequency) |
| 比較用フォント・字形コレクション | IPAmj は MJ の参照比較、Jigmo は KAGE 由来フォントとの比較、Noto は UI 用の書体候補。Adobe-Japan1 の資料はコレクション固有の根拠として使う。Bunsen、手書き検索ベクトル、動的サブセットは生成物の来歴を記録する。 [IPAmj](https://moji.or.jp/mojikiban/font/) · [Jigmo](https://kamichikoichi.github.io/jigmo/) · [Noto CJK](https://github.com/notofonts/noto-cjk) · [Adobe-Japan1](https://github.com/adobe-type-tools/Adobe-Japan1) |

## 空の作業ディレクトリから試す

Python 3 で固定取得先の原本を取得し、サイズと SHA-256 を照合する。既定では約128 MB を取得する（`ipamjm00601.zip` と KanjiVG を含む）。`--check` は既存の原本だけを検証する。ダウンロード先はリポジトリ外のパスを使う。

```sh
originals=$(mktemp -d)
python3 scripts/fetch_sources.py --out "$originals"
python3 scripts/fetch_sources.py --check --out "$originals"
```

GJ の図形名と暫定符号は、`pdftotext`（Poppler）を使い、文字図形一覧表とフォント同梱表から突き合わせて生成できる。出力には両方の PDF の先頭から数えたページ番号を付ける。Poppler 26.12.0 で **9,420件**の図形名・符号対応を再現できた。mjq と gjs の旧 `gji.001.csv` にある9,175件は、暫定符号まで全件一致した。

```sh
python3 scripts/extract_gj_codes.py "$originals" > "$originals/gj-codes.csv"
```

GlyphWiki の日次スナップショットは明示的に指定する。配布元が次の版に更新されていた場合は、台帳にある SHA-256 と一致する保存済み `dump.tar.gz` を `glyphwiki/` に置いて検証する。当日版を採用する作業は、台帳の版・ハッシュと取り込み結果を登録する別の更新として扱う。

```sh
python3 scripts/fetch_sources.py --out "$originals" glyphwiki
python3 scripts/fetch_sources.py --check --out "$originals" glyphwiki
```

ここで再現できるのは固定原本の取得・検証と GJ の図形名・暫定符号の抽出まで。検索 DB と完全版辞書は、Unicode・MJ 等の取り込み器、資料別の採用判断、生成規則も版管理して再現する。 [データモデル](data-model.md) · [実装ロードマップ](roadmap.md)
