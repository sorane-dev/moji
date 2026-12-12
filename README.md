# moji

moji は、外字の受付、同定・作字、組織内での利用、標準化や共同整備への提案までをつなぐ、オープンな文字管理基盤です。`moji.sorane.dev` の刷新を通じて、公開の文字検索、組織向けの外字管理 SaaS、文選明朝・文選ゴシック、Rust 版 KAGE Engine を育てます。

最初の成果は、**利用者が文字の関係を一組提案し、レビューを経た判断を検索・異体字辞書・上流への提出案に反映できること**です。文字・IVS・MJ/GJ 文字図形名・読みから探し、字形と出典を一画面で確認できるようにします。将来は、組織・団体が専用のマイページで外字と対応表を管理し、業務システムへ持ち出せるようにします。

- [構想の全体像と到達点](docs/vision.md)
- [設計方針](docs/design.md)
- [原資料・編集判断・検索のデータ設計](docs/data-model.md)
- [データソースと原本からの再現](docs/sources.md)
- [最初の成果と実装ロードマップ](docs/roadmap.md)
- [Rust 版 KAGE Engine と基準フォント適合ループ](docs/kage-engine.md)
- [手書き検索エンジンの使い方と評価](docs/handwriting.md)

Rust 版 KAGE Engine と手書き検索エンジンはローカルで試せます。現行の検索サービスと gjs の辞書は引き続き次のリンクから利用できます。 [現行サイト](https://moji.sorane.dev/) · [gjs の異体字辞書](https://moji.sorane.dev/datasets/variant-clusters/)

このリポジトリの独自コードと文書は [MIT License](LICENSE)、`crates/moji-kage-*` のクレート群は Rust 標準のデュアルライセンス（[MIT](LICENSE-MIT) OR [Apache-2.0](LICENSE-APACHE)）で提供します。取り込む資料、KAGE 定義、派生フォント、配布データには各成果物の利用条件を表示します。

## 設計書の書式

設計書は soraneDocs で開ける Markdown にします。表には GFM のパイプ表、図には soraneDocs が描画できる `mermaid` ブロックを使えます。字形を特定するときは、表示用の文字に加えて、Unicode 符号列や MJ/GJ 文字図形名を明記します。より細かな字形指定や文字の組版記法が必要になったときは、現在の書き方、期待する表示と読み書き、最小の再現例を添えて soraneDocs に issue を起票します。 [soraneDocsのMarkdownリファレンス](https://github.com/sorane-dev/docs/blob/sorane/docs/markdown-reference-ja.md) · [soraneDocsのissue](https://github.com/sorane-dev/docs/issues)
