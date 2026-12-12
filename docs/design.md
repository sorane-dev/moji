# moji の構想と設計方針

## 利用者ができること

公開サイトの中心は、文字の検索、字形の詳細、字形比較です。文字や IVS、符号位置、MJ/GJ 文字図形名、読みから検索し、どの字形を見ているか、対応関係にはどんな意味があるか、どの識別子や文字列をコピーできるかが分かるようにします。

編集者は詳細画面から、出典、用例、過去の判断を確認して修正案を作れます。レビューを経た判断は、検索、異体字辞書、外部への提出案に再利用します。組織の担当者は同じ考え方で、自組織の外字を同定し、承認した対応表を業務システムに持ち帰れます。

## 文字・字形・対応関係

| 扱うもの | 記録する内容 |
| --- | --- |
| 識別子と文字列 | Unicode の符号位置・文字列・IVS と、MJ/GJ 文字図形名などの識別子を対応づけます。GJ の URL と共有には図形名を使い、暫定私用コードは版付きで検索に使えるようにします。 |
| 字形の版 | KAGE 定義、部品の参照先と版、字形の由来、確認状態、利用条件を記録します。公式資料の図形名と、moji で描画する版との対応をたどれるようにします。 |
| 出典 | 資料名、版、URL や資料内の位置、利用条件を持ち、出典が述べている対応と向きを保持します。一つの組に対し複数の出典を残します。 |
| 編集上の判断 | 異体字、文脈上の通用、分化、字形類似、方向付きの縮退、別字、保留などを判断の根拠とともに記録します。適用する言語・時代・用途を必要に応じて指定します。 |
| 用途ごとの採用 | 検索候補への追加、異体字クラスタへの採用、変換表での使用を個別に決めます。代表字は用途と公開版に応じて選びます。 |

gjs の v2n は調査時点で2,703行あり、1,774行に複数の出典、417行に注記がありました。公開用 DB への従来の取り込みでは出典一覧の先頭だけを保持していたので、移行は元の注釈付き CSV と判断ファイルから行います。Unicode 18.0 の `kJapaneseNewVariant` 364組を同じ向きで比較すると、v2n と362組が一致しました。常用漢字表または人名用漢字を出典に挙げた v2n の285行のうち、18行は一致せず、原典を確認する初回レビューの候補になります。 [Unicode 18.0のデータ](https://www.unicode.org/Public/18.0.0/ucd/Unihan.zip) · [日本語新旧字体の定義](https://www.unicode.org/reports/tr38/#kJapaneseNewVariant) · [行政事務標準文字テクニカルレポート](https://www.digital.go.jp/assets/contents/node/basic_page/field_ref_resources/f3a1de20-1f15-44fd-ade8-4e0e9eb52e8b/6d41781f/20260807_policies_local_govarnments_outline_01.pdf)

## 提案から公開まで

1. **提案する。** 出典を登録し、判断や字形の変更案を保存します。取り込みや AI で作った候補にも、参照した資料、実行情報、提案内容を付けます。
2. **レビューする。** 左右の字形、原典、既存の判断、採用した場合のクラスタ差分を一緒に見ます。人が採用・差し戻し・保留を判断し、変更理由と対象の版を記録します。先に反映された編集があれば、差分を確認してレビューし直します。
3. **公開する。** 承認済みの判断から版付きの検索索引、CSV、配布用辞書を作ります。クラスタの結合・分割、代表字の変更、除外した組の間接的な結合を検査し、結果がそろってから公開版を切り替えます。公開された経緯には参照用 URL を付けます。

クラスタは用途ごとの規則から再生成します。たとえば別字と判断した組は、間に第三の字があっても同じクラスタに入っていないことを検査します。検索で似た字を提示する場合には理由を表示します。配布用の完全版では、従来の MJ 縮退マップ由来の収録範囲と条件を引き継ぎます。 [gjsの既存配布版](https://moji.sorane.dev/datasets/variant-clusters/) · [完全版NOTICE](https://moji.sorane.dev/datasets/variant-clusters/dict20261129d/full/NOTICE.md)

## 配信と実装

公開サイトと編集 API は Cloudflare Workers 上の Rust を軸にします。D1 に編集・レビューの記録と公開用の検索索引を持ち、公開版を指定して検索できるようにします。元データの版、公開用の規則、生成物のハッシュを記録し、公開版の再生成と切り戻しを可能にします。サイトの静的ファイルは Workers Static Assets、字形や大きな配布ファイルは必要に応じて R2 に置きます。 [CloudflareのRustサポート](https://developers.cloudflare.com/workers/languages/rust/) · [Workers Static Assets](https://developers.cloudflare.com/workers/static-assets/) · [D1のトランザクション](https://developers.cloudflare.com/d1/worker-api/d1-database/#batch)

検索や字形詳細で表示する対象字形は KAGE から生成します。初期の比較表示はビルド済みの明朝 SVG を軸にし、レビュー用の描画には既存 KAGE エンジンを使います。検索索引の生成、作字バッチ、フォント生成は Worker のリクエスト処理から外し、CLI またはビルド工程で実行します。TypeScript は既存の KAGE ツールと、比較・編集画面の対話処理に使えます。字形がそろうまでは、GJ の図形名、出典、収録状態から公式資料にたどれるようにします。 [KAGEエンジン](https://github.com/kurgm/kage-engine) · [デジタル庁の公式文字図形一覧と参照フォント](https://www.digital.go.jp/policies/local_governments/character-specification)

## 外部プロジェクトへの還元

| 接続先 | 取り込みと還元 |
| --- | --- |
| Unicode / Unihan | Unicode の版ごとに差分を取り込みます。整合が取れた候補から、提案するプロパティ、変更前後、原典、根拠をまとめます。プロパティごとの受付経路で人が提出し、外部での検討や採用結果を記録します。 |
| IVD / IRG | 既存の IVS と符号を照合し、根拠付きの字形・用例を蓄積します。IVD では既存コレクションの登録者と、IRG では提出主体と資料を共有できる形式を整えます。 |
| GlyphWiki / KAGE | 字形名、版、部品参照を保持して取り込みます。レビューと利用条件の確認を通過した作字を KAGE 定義と比較資料として書き出し、投稿後の字形名と版を台帳へ戻します。編集器は `kage-editor`、組織内の字形管理は `hi-glyph` を参照します。 |

初期の外部連携は、版付きインポート、提出案の生成、外部での結果の記録から始めます。提出の単位と必要な根拠は接続先の手続きに合わせます。たとえばローカルの類似字の判断を Unihan に提案する場合は、対象プロパティの定義と適用範囲を確認します。 [Unihanの受付方法](https://github.com/unicode-org/unihan-database#readme) · [UTCへの提出](https://www.unicode.org/pending/docsubmit.html) · [IVD](https://www.unicode.org/reports/tr37/) · [IRG](https://www.unicode.org/irg/pp/) · [kage-editor](https://github.com/kurgm/kage-editor) · [hi-glyph](https://lab.hi.u-tokyo.ac.jp/services/hi-glyph/)

## 自治体・組織の外字管理

組織・元システム・文字セット版・ローカルコードを組にして外字を識別し、同定候補、承認済みの MJ/GJ・IVS 対応、保留理由、変換表の版を管理します。初期の入力は字形・ローカル識別子・同定候補表に絞ります。同定結果を一括で取り込み、字形を比較して判定し、承認済みの対応表を再出力できることから始めます。 [デジタル庁の文字同定手順](https://www.digital.go.jp/assets/contents/node/basic_page/field_ref_resources/149a0bf0-80f5-41d2-abad-7f80202b1405/c8572bae/202501015_meeting_local-governments-character_01.pdf#page=6)

組織の編集・レビューは認証付きで運用し、公開サイトとは DB と添付の保存先を分けます。組織が公開を承認した字形・根拠を、公開側の新しい提案として出せるようにします。試行は一組織・一文字セットから始めます。 [個人情報保護委員会の行政機関等向けガイドライン](https://www.ppc.go.jp/personalinfo/legal/guidelines_administrative/)

## ライセンスと来歴

独自のコードと文書は [MIT License](../LICENSE) とします。第三者データは出典ごとの条件を保持し、公開 API やエクスポートごとに版、出典、利用条件を表示します。判断の根拠を公開できる範囲と、資料や画像そのものを再配布できる範囲は個別に記録します。

GlyphWiki の定義と KAGE エンジンにはそれぞれの利用条件があります。追加文字行政事務標準明朝 `acgjm` には SIL OFL 1.1 とデジタル庁の独自ライセンスの選択肢があります。照合、座標の最適化、骨格抽出など、参照の仕方を字形の版に記録し、KAGE 定義、SVG、フォント、GlyphWiki 投稿それぞれで公開条件を確認します。MJ 文字情報一覧表と gjs 完全版の継承条件は配布条件に反映します。 [KAGEエンジンのライセンス](https://github.com/kurgm/kage-engine#license--ライセンス) · [公式参照フォントの利用条件](https://www.digital.go.jp/policies/local_governments/character-specification#mincho-font) · [SIL OFL FAQ](https://openfontlicense.org/ofl-faq/) · [MJ文字情報一覧表](https://moji.or.jp/mojikiban/mjlist/)
