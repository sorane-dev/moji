# 文選 作字室の原資料と生成物

この実験の独自コード、設定、文書はリポジトリの [LICENSE](../../LICENSE) に従う。実験用の重み、採寸値、字形データ、フォントの来歴は次のとおり。実験結果はローカルな校正用で、原版書体の発行元による認定や品質保証はない。

## 骨格

[GlyphWiki の配布データ](https://glyphwiki.org/dump.tar.gz) から KAGE 定義を抜き出し、参照先の部品も収録した。Copyright 2009 GlyphWiki Project. 同梱の [原文](GLYPHWIKI.txt) を参照。`sample.json` は小型の動作確認用。作字室の完全版に使った `dictionary.json` は同じダンプからの抽出物。部品の配置モデルにも、この版の定義を使用した。

- ダンプ内の最新定義ファイルの更新は 2026-12-13 17 時台 UTC。ダンプ本体の SHA-256 は `bcf1240ddd5971528c214f412aceb8ea6e552956f0b317411936a507c40a0b7e`。
- 完全版辞書の SHA-256 は `137f2f2d0a51e98fe56bea5575ca09b861cb11e7f816bdcb6de019c2d520ec24`。配布元の日次更新後も、今回の辞書と実験で使用したダンプの照合に使える。
- 定義の展開と描画、フォントの作成にはこのリポジトリの Rust 実装を使用。標準の描画経路と試作の描画経路は別々に検査した。

## 書体

Noto CJK は [notofonts/noto-cjk の固定版](https://github.com/notofonts/noto-cjk/tree/9b0f1436e455d902de067a2501422e5dc71ad16b) の OTC の日本語面。各フォントの条件は [Sans の LICENSE](https://github.com/notofonts/noto-cjk/blob/9b0f1436e455d902de067a2501422e5dc71ad16b/Sans/LICENSE) と [Serif の LICENSE](https://github.com/notofonts/noto-cjk/blob/9b0f1436e455d902de067a2501422e5dc71ad16b/Serif/LICENSE) にある。他の手本は [google/fonts の固定版](https://github.com/google/fonts/tree/97b86ff6f36da243cc5de16185f9e82eebec2970/ofl) の各ファミリーの静的 TTF。取得時に各ディレクトリの OFL.txt も照合する。該当ファイルと SHA-256 は [手本の台帳](../../scripts/type_lab/fonts.json) と [外部評価の台帳](../../scripts/type_lab/external.json) に収録した。

| 原資料 | 用途 |
| --- | --- |
| Noto Serif CJK JP、Noto Sans CJK JP、Zen Old Mincho、Zen Kaku Gothic New、Shippori Mincho、M PLUS 1p | 採寸、訓練、比較。Noto の Medium は訓練から除外 |
| BIZ UDMincho、BIZ UDGothic | 採寸、未学習ファミリーの比較 |
| Hina Mincho、Kaisei Tokumin、IBM Plex Sans JP、Sawarabi Gothic | 生成器を固定した後の外部評価 |
| [IPAmj 明朝 006.01](https://moji.or.jp/mojikiban/font/) | JIS 外の文字の外部評価。取得元と同梱の IPA フォントライセンス v1.0 は [原資料台帳](../../data/sources.json) の ipamj-reference-font を参照 |

字間モデルを確定後に [IPAex 明朝と IPAex ゴシック 004.01](https://moji.or.jp/ipafont/ipaex00401/) を外部評価に追加した。公式の2書体パックの SHA-256 は `bcf8374ab3f9672c421120430dd19a51c99f5265cf06fc340d9a661ddfd7974b`。IPA フォントライセンス v1.0 は同ページと原版に同梱の文書を参照。IPAex と IPAmj の原版、採寸値や輪郭を含むファイルは校正用 ZIP に入れない。

## 出力

`optics.safetensors` は画、書体の特徴量、採寸に基づく数値目標と画の接続ラベルから学習した。 `layout.safetensors` は二部品の配置から学習した。 `rhythm.safetensors` は既存行の一字を試作に置き換えたときの空きの変化から学習した。 `profiles.json` は各手本16字の測定値と補正量。文字識別と書体照合の評価用モデルは生成器から独立し、実在書体を描いた画像で学習した。識別器本体はブラウザー版に含めていない。実験設定、検証例、集計結果は同じディレクトリの JSON に記録している。

試作 TTF のファミリー名は Moji Draft。GlyphWiki 由来の骨格に、学習で推定した肉付けと配置の補正を施して新しく描いた。手本のフォント本体や手本から切り出した輪郭は ZIP、試作フォント、学習済みモデルに同梱していない。ブラウザーで手本の前後の文字を表示する場合、その輪郭は端末内の表示と、依頼があったときの字間の推定にだけ使う。利用者が追加する定義、見本、文字列には各自の利用条件がある。外部に提供する際には利用した原資料と成果物ごとに利用条件や表記を確認する。
