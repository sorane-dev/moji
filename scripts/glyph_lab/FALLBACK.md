# 複数の面を1つの書体名で使う設定とローカル当用版

文選 v0.14.0 の可変 OpenType コレクション（`.otc`）には、MJ面・GJ面・（文選KAGEのみ）EX面が独立した書体として入っています。この文書では、**なぜ1ファイルでも書体名が分かれているのか**を整理したうえで、OS・環境ごとに**1つの書体名で自動的に GJ面 / EX面へ切り替える設定方法**と、手元の環境専用の**単一ファイル当用版**の作り方をまとめます。

関連文書: [書体一覧とライセンス](FAMILIES.md) · [PDF出力とウェイト](PRINTING.md) · [小さな文字とヒント](HINTING.md)

## なぜ OTC の中で書体名が分かれているのか

1. **OpenType 1.x の 1 フェイス上限は 65,535 グリフ（16-bit GID）**
   - 文選明朝は MJ 61,360 + GJ 9,422 = **70,782 グリフ**、文選KAGE は MJ 65,471 + GJ 9,624 + EX 51,002 = **126,097 グリフ**あり、1 つのフォント面に物理的に収まりません。
2. **OTC は「合成フォント」ではなく「テーブル共有コンテナ」**
   - `.otc` に同じファミリー名とスタイル名（`Regular`, `wght 300..700`）の面を複数入れても、Windows（DirectWrite / GDI）や macOS（Core Text）は `cmap` を統合したり自動フォールバックしたりせず、**衝突・隠蔽**が起きます。
3. **文選明朝（Duo）のライセンス分離**
   - 文選明朝の MJ 面は [IPAフォントライセンスv1.0](https://moji.or.jp/ipafont/license/)、GJ 面は [SIL Open Font License 1.1](https://openfontlicense.org/open-font-license-official-text/) です。配布ファイルでは各面を独立したフォントとして分離し、それぞれのライセンスを維持しています。
4. **次世代規格 OpenType「Beyond 64K」（ISO/IEC 14496-22:2026 / 24-bit GID）について**
   - 2026年7月に第5版が発行され、HarfBuzz 15.0+ / FreeType 2.15.0+ / fontTools 4.69.0+ / Fontations (`read-fonts 0.47+` / `skrifa 0.50+`) は対応済みです。一方、Windows / macOS 標準描画、Skia、ブラウザ（OTS / WOFF2）はまだ非対応のため、一般配布は従来の `.otc` を維持します。
   - 文選KAGE明朝・ゴシック（全3面 SIL OFL 1.1）を 1 ファイル化した実験 Pre-release（[`bunsen-kage-off5-v0.14.0-preview.3`](https://github.com/sorane-dev/moji/releases/tag/bunsen-kage-off5-v0.14.0-preview.3)、NativePanCJK 純 KAGE 版）と、文書・Web ページ単位の 16-bit OpenType 1.x / WOFF2 降格 CLI（[bunsen_off5_lower.py](bunsen_off5_lower.py)）、および `VARC` 圧縮実験の詳細は [docs/off5-beyond64k.md](../../docs/off5-beyond64k.md) を参照してください（文選明朝 Duo のライセンス分離制約は別途残ります）。

## v0.14.0 全4書体・10面の書体名と符号範囲

| OTC ファイル名 | 面 | 日本語ファミリー名 | 英語ファミリー名 | PostScript 名 | 主な収録範囲 |
| --- | --- | --- | --- | --- | --- |
| `BunsenMincho-VF.otc` | MJ | `文選明朝` | `Bunsen Mincho` | `BunsenMincho-Regular` | `U+0020-2EBE0`、結合文字PUP `U+10022A-1002F3` (202字)、MJ PUP `U+101000-104295` (10,209字) |
| `BunsenMincho-VF.otc` | GJ | `文選明朝 GJ面` | `Bunsen Mincho GJ Face` | `BunsenMinchoGJFace-Regular` | 空白 `U+0020, U+00A0`、GJ 暫定私用コード `U+100000-100229`, `U+100307-100FFB`, `U+10502B-10FFFD` (9,420字) |
| `BunsenMinchoScreen-VF.otc` | MJ | `文選明朝 画面版` | `Bunsen Mincho Screen` | `BunsenMinchoScreen-Regular` | `U+0020-2EBE0`、結合文字PUP `U+10022A-1002F3` (202字)、MJ PUP `U+101000-104295` (10,209字) |
| `BunsenMinchoScreen-VF.otc` | GJ | `文選明朝 画面版 GJ面` | `Bunsen Mincho Screen GJ Face` | `BunsenMinchoScreenGJFace-Regular` | 空白 `U+0020, U+00A0`、GJ 暫定私用コード `U+100000-100229`, `U+100307-100FFB`, `U+10502B-10FFFD` (9,420字) |
| `BunsenKAGEMincho-VF.otc` | MJ | `文選KAGE明朝` | `Bunsen KAGE Mincho` | `BunsenKAGEMincho-Regular` | `U+0020-2EBE0`、MJ PUP `U+101000-104295` (10,209字) |
| `BunsenKAGEMincho-VF.otc` | GJ | `文選KAGE明朝 GJ面` | `Bunsen KAGE Mincho GJ Face` | `BunsenKAGEMinchoGJFace-Regular` | 空白 `U+0020, U+00A0`、GJ 暫定私用コード `U+100000-100229`, `U+100307-100FFB`, `U+10502B-10FFFD` (9,420字)、結合文字PUP `U+10022A-1002F3` (202字) |
| `BunsenKAGEMincho-VF.otc` | EX | `文選KAGE明朝 EX面` | `Bunsen KAGE Mincho EX Face` | `BunsenKAGEMinchoEXFace-Regular` | 拡張漢字等 `U+2E80-33479` (50,828符号位置) |
| `BunsenKAGEGothic-VF.otc` | MJ | `文選KAGEゴシック` | `Bunsen KAGE Gothic` | `BunsenKAGEGothic-Regular` | `U+0020-2EBE0`、MJ PUP `U+101000-104295` (10,209字) |
| `BunsenKAGEGothic-VF.otc` | GJ | `文選KAGEゴシック GJ面` | `Bunsen KAGE Gothic GJ Face` | `BunsenKAGEGothicGJFace-Regular` | 空白 `U+0020, U+00A0`、GJ 暫定私用コード `U+100000-100229`, `U+100307-100FFB`, `U+10502B-10FFFD` (9,420字)、結合文字PUP `U+10022A-1002F3` (202字) |
| `BunsenKAGEGothic-VF.otc` | EX | `文選KAGEゴシック EX面` | `Bunsen KAGE Gothic EX Face` | `BunsenKAGEGothicEXFace-Regular` | 拡張漢字等 `U+2E80-33479` (50,828符号位置) |

> [!NOTE]
> 結合文字後方互換 PUP（`U+10022A-1002F3`、202字）は、**文選明朝（通常版・画面版）では MJ 面**、**文選KAGE（明朝・ゴシック）では GJ 面**に収録しています。

---

## Windows: FontLink（`SystemLink`）

Windows では、`HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\FontLink\SystemLink` にフォールバック先を登録することで、多くの GDI / DirectWrite アプリから MJ 面の書体名だけで GJ 面・EX 面を表示できます。

### 前提

- 使用する `.otc` を **「すべてのユーザーに対してインストール」** し、`C:\Windows\Fonts\` に配置してください（ユーザー単位インストール先 `%LOCALAPPDATA%\Microsoft\Windows\Fonts` では FontLink が機能しません）。
- **管理者権限の PowerShell** で実行し、変更後は **サインアウトまたは再起動** してください。
- 日本語名キーと英語名キーの両方を登録します（アプリによって参照する名前が異なるため）。各値の書式は `<OTCファイル名>,<英語ファミリー名>` です。

### 登録スクリプト（PowerShell・管理者権限）

```powershell
$key = 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\FontLink\SystemLink'

$links = @{
    # 文選明朝（Duo）
    '文選明朝'                    = @('BunsenMincho-VF.otc,Bunsen Mincho GJ Face')
    'Bunsen Mincho'               = @('BunsenMincho-VF.otc,Bunsen Mincho GJ Face')
    # 文選明朝 画面版（Duo Screen）
    '文選明朝 画面版'             = @('BunsenMinchoScreen-VF.otc,Bunsen Mincho Screen GJ Face')
    'Bunsen Mincho Screen'        = @('BunsenMinchoScreen-VF.otc,Bunsen Mincho Screen GJ Face')
    # 文選KAGE明朝
    '文選KAGE明朝'                = @(
        'BunsenKAGEMincho-VF.otc,Bunsen KAGE Mincho GJ Face',
        'BunsenKAGEMincho-VF.otc,Bunsen KAGE Mincho EX Face'
    )
    'Bunsen KAGE Mincho'          = @(
        'BunsenKAGEMincho-VF.otc,Bunsen KAGE Mincho GJ Face',
        'BunsenKAGEMincho-VF.otc,Bunsen KAGE Mincho EX Face'
    )
    # 文選KAGEゴシック
    '文選KAGEゴシック'            = @(
        'BunsenKAGEGothic-VF.otc,Bunsen KAGE Gothic GJ Face',
        'BunsenKAGEGothic-VF.otc,Bunsen KAGE Gothic EX Face'
    )
    'Bunsen KAGE Gothic'          = @(
        'BunsenKAGEGothic-VF.otc,Bunsen KAGE Gothic GJ Face',
        'BunsenKAGEGothic-VF.otc,Bunsen KAGE Gothic EX Face'
    )
}

foreach ($name in $links.Keys) {
    New-ItemProperty -Path $key -Name $name -PropertyType MultiString -Value $links[$name] -Force | Out-Null
}
Write-Host 'FontLink entries registered. Sign out or reboot to apply.'
```

### 解除スクリプト（PowerShell・管理者権限）

```powershell
$key = 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\FontLink\SystemLink'
$names = @(
    '文選明朝', 'Bunsen Mincho',
    '文選明朝 画面版', 'Bunsen Mincho Screen',
    '文選KAGE明朝', 'Bunsen KAGE Mincho',
    '文選KAGEゴシック', 'Bunsen KAGE Gothic'
)
foreach ($name in $names) {
    Remove-ItemProperty -Path $key -Name $name -ErrorAction SilentlyContinue
}
Write-Host 'FontLink entries removed. Sign out or reboot to apply.'
```

### 制限・注意点

- **独自フォント処理を行うアプリ**（Microsoft Word の一部機能、Adobe Illustrator / InDesign など）では FontLink が効かない場合があります。
- **WPF（.NET）アプリ**を開発している場合は、レジストリを変更せずに `.CompositeFont`（XML）ファイルで MJ / GJ / EX の Unicode 範囲を 1 つのファミリー名へまとめることも可能です。
- 配布用 PDF 等では、受け手側に FontLink 設定がなくても表示できるようフォント埋め込みを確認してください。

---

## Linux: Fontconfig

Linux では、ユーザー設定 `~/.config/fontconfig/fonts.conf` に `<alias><prefer>` を書くだけで、管理者権限なしに Pango / Cairo / ブラウザ等から単一名でフォールバックできます。

```xml
<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<fontconfig>
  <!-- 文選明朝 -->
  <alias>
    <family>文選明朝</family>
    <prefer>
      <family>文選明朝</family>
      <family>文選明朝 GJ面</family>
    </prefer>
  </alias>
  <alias>
    <family>Bunsen Mincho</family>
    <prefer>
      <family>Bunsen Mincho</family>
      <family>Bunsen Mincho GJ Face</family>
    </prefer>
  </alias>

  <!-- 文選明朝 画面版 -->
  <alias>
    <family>文選明朝 画面版</family>
    <prefer>
      <family>文選明朝 画面版</family>
      <family>文選明朝 画面版 GJ面</family>
    </prefer>
  </alias>
  <alias>
    <family>Bunsen Mincho Screen</family>
    <prefer>
      <family>Bunsen Mincho Screen</family>
      <family>Bunsen Mincho Screen GJ Face</family>
    </prefer>
  </alias>

  <!-- 文選KAGE明朝 -->
  <alias>
    <family>文選KAGE明朝</family>
    <prefer>
      <family>文選KAGE明朝</family>
      <family>文選KAGE明朝 GJ面</family>
      <family>文選KAGE明朝 EX面</family>
    </prefer>
  </alias>
  <alias>
    <family>Bunsen KAGE Mincho</family>
    <prefer>
      <family>Bunsen KAGE Mincho</family>
      <family>Bunsen KAGE Mincho GJ Face</family>
      <family>Bunsen KAGE Mincho EX Face</family>
    </prefer>
  </alias>

  <!-- 文選KAGEゴシック -->
  <alias>
    <family>文選KAGEゴシック</family>
    <prefer>
      <family>文選KAGEゴシック</family>
      <family>文選KAGEゴシック GJ面</family>
      <family>文選KAGEゴシック EX面</family>
    </prefer>
  </alias>
  <alias>
    <family>Bunsen KAGE Gothic</family>
    <prefer>
      <family>Bunsen KAGE Gothic</family>
      <family>Bunsen KAGE Gothic GJ Face</family>
      <family>Bunsen KAGE Gothic EX Face</family>
    </prefer>
  </alias>
</fontconfig>
```

設定後にキャッシュを更新し、解決順を確認します。

```sh
fc-cache -f
fc-match -s '文選明朝' | head -n 5
fc-match -s '文選KAGE明朝' | head -n 5
```

Pango / Cairo で複数ウェイトを PDF 出力する場合は、[PDF出力とウェイト](PRINTING.md) のとおり書体選択の太さと可変軸を併用してください。

---

## Web: `@font-face` + `unicode-range`

ブラウザは `.otc` を直接 Web フォントとして読み込めないため、配布 ZIP 同梱の `compact_collection.py` で面ごとに可変 TTF を分割します（配信サイズを抑えたい場合は `woff2_compress` 等で `.woff2` へ変換してください）。

```sh
python3 compact_collection.py BunsenMincho-VF.otc --split faces
python3 compact_collection.py BunsenKAGEMincho-VF.otc --split faces
```

### 文選明朝（Duo 2面）の例

```css
/* GJ 面（空白 U+0020, U+00A0 を含めない） */
@font-face {
  font-family: "Bunsen Mincho";
  src: url("faces/BunsenMincho-VF-GJ.ttf") format("truetype");
  font-weight: 300 700;
  font-style: normal;
  font-display: swap;
  unicode-range: U+100000-100229, U+100307-100FFB, U+10502B-10FFFD;
}

/* MJ 面（結合文字 PUP U+10022A-1002F3 と MJ PUP U+101000-104295 を含む） */
@font-face {
  font-family: "Bunsen Mincho";
  src: url("faces/BunsenMincho-VF-MJ.ttf") format("truetype");
  font-weight: 300 700;
  font-style: normal;
  font-display: swap;
  unicode-range: U+0000-2EBE0, U+10022A-1002F3, U+101000-104295;
}

body {
  font-family: "Bunsen Mincho", serif;
}

.jis90 {
  font-variant-east-asian: jis90;
}
```

### 文選KAGE明朝（3面）の例

CSS Fonts 仕様では、同じ `font-family` で複数 `@font-face` の `unicode-range` が重なった場合、**後から宣言されたルールが優先**されます。そのため **EX → GJ → MJ の順**に宣言してください。

```css
/* 1. EX 面（最後に参照される拡張漢字） */
@font-face {
  font-family: "Bunsen KAGE Mincho";
  src: url("faces/BunsenKAGEMincho-VF-EX.ttf") format("truetype");
  font-weight: 300 700;
  font-style: normal;
  font-display: swap;
  unicode-range: U+2E80-33479;
}

/* 2. GJ 面（KAGE では結合文字 PUP U+10022A-1002F3 も GJ 面に収録） */
@font-face {
  font-family: "Bunsen KAGE Mincho";
  src: url("faces/BunsenKAGEMincho-VF-GJ.ttf") format("truetype");
  font-weight: 300 700;
  font-style: normal;
  font-display: swap;
  unicode-range: U+100000-100FFB, U+10502B-10FFFD;
}

/* 3. MJ 面（最優先：BMP/SIP 共通字・MJ PUP U+101000-104295） */
@font-face {
  font-family: "Bunsen KAGE Mincho";
  src: url("faces/BunsenKAGEMincho-VF-MJ.ttf") format("truetype");
  font-weight: 300 700;
  font-style: normal;
  font-display: swap;
  unicode-range: U+0000-2EBE0, U+101000-104295;
}
```

### `@font-face` の重要ポイント

- **`font-weight: 300 700;` を必ず指定する**: 省略すると 400 固定として扱われ、太字時にブラウザが疑似ボールドを合成して可変軸が効かなくなります。
- **GJ 面の `unicode-range` に `U+0020`・`U+00A0` を含めない**: 含めると本文の空白が GJ 面のメトリクスで描画されます。
- **結合文字 PUP（`U+10022A-1002F3`）の所在に注意**: 文選明朝（Duo）では MJ 面、文選KAGE では GJ 面にあります。
- **宣言順を守る（KAGE 3面）**: `U+2E80-2EBE0` など MJ 面と EX 面で重なる範囲があるため、`EX → GJ → MJ` の順に書いて MJ 面を優先させます。
- **`font-variant-east-asian: jis90;`**: MJ 面に収録した `GSUB jp90`（160組）は、単一名のまま CSS で切り替えられます。

---

## macOS: 制約とアプリ開発者向け `CTFontCascadeListAttribute`

macOS には、ユーザー設定やレジストリ相当の仕組みで **システム全体の一般アプリ（Pages・Word 等）に対して複数フォントを 1 つのファミリー名へ束ねる公開手段がありません**（`DefaultFontFallbacks.plist` は SIP 保護領域です）。一般アプリで使う場合は、該当文字に `文選明朝 GJ面` 等を指定してください。

自前の macOS / iOS アプリ内であれば、`CTFontDescriptor` の `kCTFontCascadeListAttribute` でフォールバック連鎖を 1 つの `CTFont` に組めます。macOS 15 では Core Text API に日本語表示名ではなく**英語ファミリー名**を渡してください（詳細は [FAMILIES.md](FAMILIES.md#osでの書体選択と印刷)）。

```swift
import CoreText

func makeBunsenMinchoFont(size: CGFloat) -> CTFont {
    let gjDesc = CTFontDescriptorCreateWithNameAndSize("Bunsen Mincho GJ Face" as CFString, size)
    let mjAttrs: [CFString: Any] = [
        kCTFontFamilyNameAttribute: "Bunsen Mincho",
        kCTFontCascadeListAttribute: [gjDesc]
    ]
    let mjDesc = CTFontDescriptorCreateWithAttributes(mjAttrs as CFDictionary)
    return CTFontCreateWithFontDescriptor(mjDesc, size, nil)
}
```

---

## ローカル専用・単一ファイル当用版を作る（`bunsen_local_toyo.py`）

フォールバック設定を受け付けないアプリ向けに、MJ 面を間引いて GJ 面を統合した **65,535 グリフ以下の単一可変 TTF** を手元で生成するスクリプト [bunsen_local_toyo.py](bunsen_local_toyo.py) を用意しています。

> [!WARNING]
> **ライセンス上の注意**
> - **文選明朝 / 文選明朝 画面版（Duo）**: MJ 面（IPAフォントライセンスv1.0）と GJ 面（SIL OFL 1.1）を 1 ファイルに結合するため、**個人の手元での利用限定**です。生成した TTF を第三者へ再配布してはいけません。
> - **文選KAGE明朝 / 文選KAGEゴシック**: 全 3 面とも SIL OFL 1.1 のため、この制約はありません。

### 必要な環境

```sh
python3 -m pip install fonttools==4.69.1
```

### 基本の使い方（非 JIS 補助面を自動で間引く）

BMP・JIS X 0213:2004（面2の `𠮟` `U+20B9F` 等を含む）・Plane-16 PUP（MJ 後方互換 PUP・結合文字 PUP）・BMP/JIS 基底の IVS をすべて保護したうえで、非 JIS の補助面（SIP）専用グリフを外して GJ 面を統合します。

```sh
python3 scripts/glyph_lab/bunsen_local_toyo.py \
  BunsenMincho-VF.otc BunsenMincho-LocalToyo.ttf
```

### 予備文字 CSV を指定して間引く場合

デジタル庁の予備文字一覧 CSV（`MJ文字図形名` 列を含む UTF-8 / CP932 の `t-yobi*.csv` 等）と、配布 ZIP の `MJ/sources.tsv` を指定できます。予備文字削除だけでは 65,535 グリフ以下に収まらない場合は `--allow-extra-sip-prune` を併用してください。

```sh
python3 scripts/glyph_lab/bunsen_local_toyo.py \
  BunsenMincho-VF.otc BunsenMincho-LocalToyo.ttf \
  --drop-mj-csv t-yobi240930.csv \
  --sources MJ/sources.tsv \
  --allow-extra-sip-prune
```

### 画面版（`BunsenMinchoScreen-VF.otc`）でのヒント扱い

`BunsenMinchoScreen-VF.otc` を入力すると、MJ 面のヒント命令（`fpgm` / `prep` / `cvt ` / 各グリフ命令）はそのまま保持し、**取り込む GJ グリフ側の TrueType 命令だけ自動で除去**します（異なる `fpgm`/`cvt ` 環境で誤動作するのを防ぐため）。ヒントを完全に外したい場合は `--strip-hints` を指定してください。

カスタム名を指定する場合は `--family-en` と `--family-ja` を使えます（`IPA`、`IPAmj`、`GJMincho`、`GJ明朝`、`追加文字行政事務標準明朝`、`acgjm` を含む予約名は拒否されます）。
