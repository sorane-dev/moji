# 文選ゴシック Regular の字形差分

[校正版1](https://github.com/sorane-dev/moji/releases/tag/bunsen-v0.25.0-preview.1) の固定版から [校正版2](../../../docs/bunsen-1.0/candidates.md) を組み立てるための編集データです。両面はそれぞれ独立したフォントです。

- MJ.tsv と MJ.json は IPA フォントライセンス v1.0 の対象です。[原版と差し替え手順](https://github.com/sorane-dev/moji/releases/download/bunsen-v0.25.0-preview.1/BunsenGothicPreview-v0.25.0-preview.1.zip) は入力 ZIP の MJ/Original/、MJ/REPLACE.txt にあります。出典は IPAmj明朝 006.01 と IPAexゴシック 004.01 です。
- GJ.tsv と GJ.json は [SIL Open Font License 1.1](../../../OFL.txt) の対象です。Copyright (c) 2026 moji contributors. 上流の著作権表示と予約名は入力 ZIP の GJ/NOTICE.txt と GJ/LICENSES/ を参照してください。acgjm はデジタル庁の 2026-08-18 版です。GlyphWiki の筆画資料は Copyright 2009 GlyphWiki Project. です。両資料の通知をこのフォルダーにも収録しています。

## 読み方

TSV の round は編集工程、gid は元の面内の番号、id は元の出典表にある識別子、donor は参照元、note は変更の記録です。GJ 番号と gid は別々に照合します。

JSON の各キーは id です。配列内の整数は元の輪郭の番号（0 始まり）、文字列は置換する閉じた輪郭です。空白で点を区切り、x,y をフォント単位で記録します。先頭に ~ が付く点は二次曲線の制御点です。複数の制御点が連続する場合は TrueType の規則に従います。

- self は同一字形を元にした編集です。MJ の aj 番号は IPAexゴシックの参照先です。
- GJ の acgjm-20260818 は同じ行政事務標準文字の曲線を元にした調整です。jgj- は GlyphWiki、gj-catalog/ は[リポジトリの GJ カタログ](../../../crates/moji-kage-editor/public/gj-catalog.json)で対応する字の筆画を参照したものです。カタログには自動推定した筆画が含まれます。この校正はカタログ側の承認状態を変更しません。
- GJ の置換輪郭はこの台帳に保存しました。再構築時の GlyphWiki の取得、再推定や MJ 面からの流用はありません。

[適用処理](../static_proof.py) は文字の対応、出典、輪郭、メトリクスを照合します。入力 ZIP の SHA-256 と両面の変更件数は [ビルダー](../../bunsen_candidates.py) に固定しています。
