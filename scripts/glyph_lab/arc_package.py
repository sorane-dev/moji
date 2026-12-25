"""Package the two OFL collections, proofs, QA evidence and editable masters."""

import argparse
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from arc_build import GROUPS, LIMIT, SOURCE, VERSION, extract_layout
from arc_pango import PINS
from arc_recipe import fingerprints
from arc_review import SIZES, STEPS, VISIBLE
from arc_weight_study import verify as verify_weight
from compact_collection import inspect
from compact_package import sha, write
from fit_roster import require
from pan_plan import digest, read

LAB = Path(__file__).resolve().parent
RELEASE = "https://github.com/sorane-dev/moji/releases/tag/"
SOURCE_BUNDLE = f"Bunsen-PanCJK-Compact-Sources-v{VERSION}"
NOTICE_DIGEST = {
    "Mincho": "7151f18e43d4afa0182df05628ab70fc700f90059d6e14946223e3d755837f11",
    "Gothic": "ffafb3292500d996a8f2972037ccc82b62f520c25fb78dc3e6dcbb8af91d830e",
}
COPYRIGHTS = ("LICENSE", "LICENSE-APACHE", "LICENSE-MIT")
SUPPORT = (
    "arc_gj.tsv",
    "pan_plan.py",
    "duo_otc.py",
    "check_duo_otc.py",
    "duo_otc_specimen.py",
    "fit_compact.py",
    "fit_roster.py",
    "compact_package.py",
    "compact_history.py",
    "compact_specimen.py",
    "compact_collection.py",
    "compact_choose.py",
    "compact_layout.py",
    "compact_report.py",
    "compact_build.py",
    "compact_geometry.h",
    "compact_health.h",
    "compact_codec.h",
    "compact_stream.h",
    "compact_sfnt.cc",
    "compact_audit.cc",
    "compact_eval.cc",
    "pan_curve_check.h",
    "fit_measures.h",
    "fit_raster.h",
    "fit_raster.c",
    "build_fit_raster.sh",
    "test_arc.py",
    "check_arc_browser.py",
    "PAN_COMPACT.md",
    "HINTING.md",
    "PRINTING.md",
)


def stem(style):
    return f"Bunsen{style}-PanCJK-Compact-v{VERSION}"


def program():
    return {k: LAB.parents[1] / k for k in COPYRIGHTS}


def viewer_notices(freetype, wasi):
    def header(name):
        raw = (freetype / name).read_bytes()
        require(raw.startswith(b"/*") and b"*/" in raw, "missing license header")
        return raw.split(b"*/", 1)[0] + b"*/\n"

    return {
        "FreeType-FTL.txt": freetype / "docs/FTL.TXT",
        "FreeType-LICENSE.txt": freetype / "LICENSE.TXT",
        "FreeType-zlib.txt": header("src/gzip/zlib.h"),
        "FreeType-ft-hb-c.txt": header("src/autofit/ft-hb.c"),
        "FreeType-ft-hb-h.txt": header("src/autofit/ft-hb.h"),
        "WASI-libc.txt": wasi / "share/doc/wasi-libc/copyright",
        "compiler-rt.txt": wasi / "share/doc/libclang-rt-21-dev-wasm32/copyright",
        "NOTICE.txt": b"""The specimen embeds a WebAssembly build of FreeType 2.13.2.
Portions of this software are copyright \xc2\xa9 2023 The FreeType Project
(www.freetype.org). All rights reserved.
This build selects the TrueType, CFF, grayscale and automatic hinting
modules. It uses host-backed font streams and enables scalar 64-bit
quadratic subdivision on wasm32 to match the reference rasterizer.
See the FreeType Project License and accompanying notices in this folder.
FreeType and the viewer are separate from the OFL font software.
""",
    }


def font_files(style, reference):
    root = reference / style
    paths = sorted(
        [root / "OFL.txt", root / "NOTICE.txt", root / "sources.tsv", *(root / "LICENSES").glob("*.txt")]
    )
    text = "".join(f"{digest(p)}  {p.relative_to(root)}\n" for p in paths)
    require(sha(text.encode()) == NOTICE_DIGEST[style], "unexpected upstream attribution")
    files = {str(p.relative_to(root)): p for p in paths}
    prior = files["NOTICE.txt"].read_bytes()
    files["NOTICE.txt"] = (
        f"""Bunsen {style} Pan Compact v{VERSION}
Copyright (c) 2026 moji contributors. {RELEASE}bunsen-v{VERSION}
Modified under SIL Open Font License, Version 1.1. See OFL.txt.
No new Reserved Font Name is declared.

The three members MJ, GJ and EX are new unhinted variable TrueType fits to
Bunsen {style} v0.10.0 Pan-CJK. The original glyph indices and source
ledger are retained. No IPAmj Mincho outline is an input to this edition.
The accompanying scripts and specimen are separate software. See CODE/
for program licenses and CODE/viewer/ for the embedded renderer.

Upstream v0.10.0 notice follows verbatim.

""".encode()
        + prior
    )
    return files


def instructions(style, file, info):
    family = "文選明朝" if style == "Mincho" else "文選ゴシック"
    return f"""{family} 広域軽量版 v{VERSION}

1. ダウンロードしたZIP全体を展開して、specimen.html をブラウザで開きます。
   「OTCを選ぶ」から {file.name} を指定します。
   インストールせずに書体、太さ、縦組み、GJ番号、異体字を試せます。
   見本のプログラムはフォントを外部に送信しません。
   2書体を切り替えるにはもう一方の軽量版OTCも選びます。
   comparison.png は旧版と差が大きかった字の比較図です。
   v0.10.0 の同じ書体の可変OTCも読み込むと新旧の字形を比較できます。
   ファイルが大きいため、同時に何本も開く場合はメモリに余裕のあるPCを推奨します。

2. 実際のアプリで使用する場合はOTCをインストールします。
   1ファイルに MJ、GJ、EX の3書体を収録しました。
   文書でまず Bunsen {style} Pan Compact MJ を選び、GJ 私用符号や拡張漢字には
   同じファミリーの GJ、EX を指定してください。GJ の対応は sources.tsv にあります。
   アプリによっては縦書き、字形選択、代替フォント、可変OTCの動作が異なります。
   Python 3 で個別の可変TTFへ分けるには、展開したフォルダで次を実行します。

   python compact_collection.py {file.name} --split faces

3. 実ファイルは {info["bytes"]:,} バイトです。収録数と wght 300–700（標準400）を維持しました。
   旧版は {info["source_bytes"]:,} バイトです。輪郭を再近似したため、画素には差があります。
   小さな文字が読みづらいときは「自動ヒントを比較」で実寸と拡大を確認できます。
   この設定は見本の比較図だけに作用します。アプリ本体やOSの設定は変わりません。

4. フォントの著作権とライセンスは NOTICE.txt、OFL.txt、LICENSES/ をご覧ください。
   検査結果は QA/ に、解説は PAN_COMPACT.md と HINTING.md にあります。
   編集可能なデータとビルド手順は同じリリースの {SOURCE_BUNDLE}.zip にあります。
   {RELEASE}bunsen-v{VERSION}
""".encode()


def source_instructions():
    lines = []
    for style in SOURCE:
        lines.append(
            f"python scripts/glyph_lab/arc_recipe.py {style} {style}/layout build/{style} --masters {style}/masters"
        )
    return f"""文選明朝・文選ゴシック 広域軽量版 v{VERSION} 編集用ソース

ZIP全体を展開したディレクトリで次を実行します。必要なツールや検査手順、
入出力の仕様は scripts/glyph_lab/PAN_COMPACT.md を参照してください。

{chr(10).join(lines)}

各書体の layout/ は組版用のテーブルのみを収録した再構築用データです。
インストール対象は生成された build/書体名/fonts/ 内の可変OTCです。
masters/ には各グリフの点列、3組の差分、スプラインの接続、補間方式を収録しました。
masters/build.json にファイルの照合値があります。

旧版との画素比較や曲線探索を再実行するときは、別途 v0.10.0 Pan-CJK の
同じ書体の可変OTCが必要です。版を照合してから読み込みます。
{RELEASE}bunsen-v0.10.0

フォントとその編集用データには、各書体に添付した OFL.txt、NOTICE.txt、
LICENSES/ が適用されます。制作プログラムはルートの LICENSE をご覧ください。
""".encode()


def gate(folder, style, old, web):
    qa = folder / "qa"
    file = folder / "fonts" / f"Bunsen{style}-PanCJK-Compact-VF.otc"
    tag = digest(file)
    require(
        digest(old) == SOURCE[style] and file.stat().st_size <= LIMIT and len(inspect(file)) == 3,
        "unexpected collection",
    )
    require(
        web["styles"][style]["font"] == tag and web["styles"][style]["matching_masks"] >= 180,
        "browser mismatch",
    )
    for kind in [
        "quality",
        "decoded",
        "screen",
        "counters",
        "fractional",
        "examples",
        "layout",
        "pango",
        "variants",
        "gj",
    ]:
        entry = read(qa / (kind + ".json"))
        require(entry.get("sha256", entry.get("font")) == tag, "stale " + kind)
    variants = read(qa / "variants.json")
    require(
        variants["source"] == SOURCE[style]
        and variants["pairs"] == 16962
        and len(variants["weights"]) == 6
        and len(variants["sizes"]) == 12
        and all(row["became_equal"] == 0 for row in variants["weights"].values()),
        "incomplete or lost high-resolution variant distinction",
    )
    import arc_gj

    gj = read(qa / "gj.json")
    require(
        gj["source"] == SOURCE[style]
        and gj["roster"] == arc_gj.PIN
        and digest(arc_gj.PRIORITY) == arc_gj.PIN,
        "GJ roster drift",
    )
    for px in arc_gj.SIZES:
        scan = gj["sizes"][str(px)]
        require(
            scan["table"] == digest(qa / f"GJ-axis-{px}.tsv")
            and [scan[g]["samples"] for g in ("all", "early", "fit_gap")]
            == [x * STEPS for x in (9420, 2709, 2706)],
            "GJ full-axis comparison",
        )
    pango = read(qa / "pango.json")
    require(pango["sources"] == PINS[style] and pango["gj_per_weight"] == VISIBLE[1], "Pango fallback")
    info = read(qa / "quality.json")
    require(
        info["source_sha256"] == SOURCE[style]
        and info["geometry_weights"] == STEPS
        and info["raster_samples"] == sum(VISIBLE) * len(SIZES) * len(info["weights"]),
        "wrong test set",
    )
    from arc_holdout import SIZES as held_sizes
    from arc_holdout import WEIGHTS as held_weights

    fractional = read(qa / "fractional.json")
    require(
        fractional["source"] == SOURCE[style]
        and fractional["samples"] == sum(VISIBLE) * len(held_sizes) * len(held_weights),
        "incomplete fractional coverage",
    )
    screen = read(qa / "counters.json")
    require(screen["all"]["128"]["visible"] == sum(VISIBLE), "counter population")
    masters = folder / "masters"
    build = read(masters / "build.json")
    plan = read(masters / "assembly.json")
    require(build["sha256"] == tag, "stale master manifest")
    rounds = plan["preflight"]
    require(
        rounds[-1]["sha256"] == tag
        and rounds[-1]["bytes"] == file.stat().st_size
        and list(rounds[0]["scanned"][g] for g in GROUPS) == [65471, 9422, 51002]
        and all(not rounds[-1]["failures"][g] for g in GROUPS),
        "incomplete preflight",
    )
    decoded = read(qa / "decoded.json")
    for idx, g in enumerate(GROUPS):
        points = decoded["faces"][g]
        require(
            points["table"] == digest(qa / f"{g}-decode.tsv")
            and points["points"] == info["faces"][g]["after"]["points"]
            and points["samples"] == (4 + STEPS + len(held_weights)) * points["points"]
            and points["different_at_knots"] == 0
            and points["max_point_error_funits"] <= info["margin_funits"],
            "variation data did not round-trip",
        )
        d = masters / g
        entry = plan["groups"][g]
        require(fingerprints(d) == build["files"][g] == entry["final_hashes"], "stale masters")
        require(entry["unordered_hashes"]["choice.tsv"] == digest(d / "choice.tsv"), "stale selection")
        record = read(qa / (g + "-checks.json"))
        require(record["sha256"] == tag and record["face"] == idx, "stale audit")
        require(all(digest(qa / k) == v for k, v in record["files"].items()), "changed audit")
        require(
            read(qa / "examples.json")["tables"][g]["sha256"] == digest(qa / f"{g}-overlap.tsv"),
            "changed pixel table",
        )
        measures = info["faces"][g]["geometry"]
        require(
            measures["visible"] == VISIBLE[idx]
            and not any(
                measures[k]
                for k in (
                    "default_contacts",
                    "additional_contacts",
                    "winding_changes",
                    "metric_changes",
                    "area_reversals",
                    "named_weight_stalls",
                    "uncertain_intervals",
                )
            ),
            "geometry regression",
        )
    return file, info


def proof_guide():
    return f"""文選 書体見本 v{VERSION}

このZIPには見本と測定方法が入っています。フォント本体は含まれていません。
ZIPを展開して specimen.html を開き、手元の可変OTCを選択してください。
同じ見本が広域軽量版の各フォントZIPにも入っています。

・文選明朝または文選ゴシック 広域軽量版
  {RELEASE}bunsen-v{VERSION}
  Mincho-comparison.png と Gothic-comparison.png には新旧の比較図があります。
  同じ書体の旧版（v0.10.0 Pan-CJK可変OTC）を追加すると新旧の比較もできます。

・文選明朝 二面版 Duo
  {RELEASE}bunsen-v0.11.0
  軽量版と画面版を両方開くと、ブラウザの通常の描画で差があるかを調べられます。

印字の例を選び、太さと文字サイズを調整します。漢字の違いを調べるときは
「異体字を見分けられるか試す」を開きます。行政事務標準文字はGJ番号から挿入できます。
自動ヒントの比較には見本に内蔵したFreeTypeを使います。
測定の考え方と動作環境は HINTING.md、再生成の方法は PAN_COMPACT.md を参照してください。
制作コードと描画ライブラリに関するライセンス表示は CODE/ にあります。
""".encode()


def package(
    root,
    original,
    reference,
    proof,
    browser,
    freetype,
    wasi,
    out,
    duo_report=None,
    duo_variants=None,
    weights=None,
    duo_browser=None,
    extra_browser=None,
    duo_app=None,
    rates=None,
    printing=None,
):
    out.mkdir(parents=True, exist_ok=True)
    specimen = proof / "specimen.html"
    web = read(browser / "browser.json")
    require(
        web["html"] == digest(specimen)
        and web["loopback"]
        and [v["ppem"] for v in web["pixel_density"]] == [21, 32, 48],
        "untested viewer",
    )
    text = specimen.read_text(encoding="utf8")
    require("127.0.0.1" not in text and "__WASM__" not in text, "local proof in public archive")
    notices = viewer_notices(freetype, wasi)
    support = {f"CODE/{k}": p for k, p in program().items()}
    support.update({f"CODE/viewer/{k}": p for k, p in notices.items()})
    source = {**program(), "README.txt": source_instructions()}
    for path in duo_browser or ():
        from arc_duo_study import DUO

        data = read(path)
        engine = data["engine"]
        require(engine in ("chromium", "firefox", "webkit") and data["channels"] == "RGB", "invalid engine")
        require(data["sha256"] == DUO and not data["limit"], "not a complete browser study")
        for g, count in [("MJ", 52504), ("GJ", 9420)]:
            rows = data["faces"][g]
            require(
                len(rows) == 16
                and {(r["weight"], r["px"]) for r in rows}
                == {(w, px) for w in (300, 400, 473, 700) for px in (16, 24, 32, 48)}
                and all(r["compared"] == count and r["total"] == count for r in rows),
                "missing canvas samples",
            )
            require(
                [r["dpr"] for r in data["css"][g]] == [1, 1.5, 2, 3]
                and all(r["different_from_fallback"] for r in data["css"][g]),
                "browser fallback",
            )
        key = f"QA/duo-{engine}.json"
        require(key not in source, "duplicate engine")
        source[key] = path
    if duo_app:
        from arc_app_text import verify as verify_app

        verify_app(read(duo_app))
        source["QA/duo-pango.json"] = duo_app
    if printing:
        from arc_print import validate as verify_print

        scans = read(printing)
        verify_print(scans)
        source["QA/printing.json"] = printing
    additional = {}
    for path in extra_browser or ():
        record = read(path)
        engine = record["engine"]
        require(engine in ("firefox", "webkit") and engine not in additional, "unexpected proof engine")
        require(
            record["html"] == web["html"]
            and record["loopback"]
            and record["pixel_density"] == web["pixel_density"]
            and record["styles"] == web["styles"]
            and all(record["duo"][k] == web["duo"][k] for k in ("screen", "compact", "matching_masks")),
            "inconsistent proof",
        )
        additional[engine] = path
    if weights:
        from arc_duo_study import DUO
        from arc_specimen import score_json

        require(
            "const guideData=" + score_json(weights, root) + ";" in text,
            "unverified GJ hinting recommendations",
        )
        measurement, tables = verify_weight(weights, "Duo", DUO["Screen"])
        source["QA/duo-weight.json"] = measurement
        for g, path in tables.items():
            source[f"QA/Duo-{g}.tsv"] = path
    if duo_report:
        from arc_duo_study import DUO

        data = read(duo_report)
        require({k: rec["sha256"] for k, rec in data.items()} == DUO, "unexpected Duo comparison")
        source["QA/duo-counters.json"] = duo_report
    if duo_variants:
        from arc_duo_study import DUO

        data = read(duo_variants)
        require(data["sha256"] == DUO["Screen"] and data["pairs"] == 8267, "unexpected Duo variants")
        require(
            web["duo"]["screen"] == DUO["Screen"]
            and web["duo"]["compact"] == DUO["Compact"]
            and web["duo"]["matching_masks"] >= 192,
            "untested Duo viewer",
        )
        source["QA/duo-variants.json"] = duo_variants
    for name in (
        *SUPPORT,
        *(p.name for p in LAB.glob("arc_*") if p.suffix in (".py", ".h", ".cc", ".c", ".html", ".js")),
    ):
        source["scripts/glyph_lab/" + name] = LAB / name
    source.update({f"CODE/viewer/{k}": p for k, p in notices.items()})
    from arc_fidelity import sheet

    figures = {}
    outputs = []
    with TemporaryDirectory() as td:
        for style in SOURCE:
            ref = original / style / f"Bunsen{style}-PanCJK-VF.otc"
            folder = root / style
            font, info = gate(folder, style, ref, web)
            if printing:
                require(scans["sha256"][style] == info["sha256"], "stale PDF proof")
            require(info["sha256"] in text and SOURCE[style] in text, "incomplete specimen catalog")
            table = Path(td) / style
            extract_layout(ref, style, table)
            for name, path in font_files(style, reference).items():
                source[style + "/" + name] = path
            for g in GROUPS:
                source[f"{style}/layout/{g}.layout"] = table / (g + ".layout")
                for name in ("source.bgv", "mid.keep", "choice.tsv"):
                    source[f"{style}/masters/{g}/{name}"] = folder / "masters" / g / name
                for key in (
                    "axis.tsv",
                    "axis.tsv.pairs",
                    "sweep.tsv",
                    "order.tsv",
                    "guard.tsv",
                    "checks.json",
                    "overlap.tsv",
                    "decode.tsv",
                ):
                    name = g + "-" + key
                    source[f"{style}/QA/{name}"] = folder / "qa" / name
            for px in (24, 128):
                name = f"GJ-axis-{px}.tsv"
                source[f"{style}/QA/{name}"] = folder / "qa" / name
            for name in ("assembly.json", "build.json"):
                source[f"{style}/masters/{name}"] = folder / "masters" / name
            shared = {
                "QA/" + name: folder / "qa" / name
                for name in (
                    "quality.json",
                    "decoded.json",
                    "screen.json",
                    "counters.json",
                    "fractional.json",
                    "examples.json",
                    "layout.json",
                    "pango.json",
                    "variants.json",
                    "gj.json",
                )
            }
            if rates:
                from arc_rates import verify as verify_rates

                selection = rates / (style + ".json")
                verify_rates(folder / "masters", read(selection))
                shared["QA/rates.json"] = selection
            if weights:
                measurement, tables = verify_weight(weights, style, info["sha256"])
                shared["QA/weight.json"] = measurement
                for g, path in tables.items():
                    source[f"{style}/QA/{style}-{g}.tsv"] = path
            shared["QA/browser.json"] = browser / "browser.json"
            for engine, path in additional.items():
                shared[f"QA/browser-{engine}.json"] = path
            shared["QA/collection.json"] = font.with_suffix(".json")
            source.update({style + "/" + k: p for k, p in shared.items()})
            png = folder / "qa/specimen.png"
            source[style + "/specimen.png"] = png
            image = sheet(style, ref, font, folder / "qa", reference / style / "sources.tsv")
            figures[style + "-comparison.png"] = image
            source[style + "/comparison.png"] = image
            bundle = {
                **font_files(style, reference),
                **support,
                **shared,
                font.name: font,
                "README.txt": instructions(style, font, info),
                "specimen.html": specimen,
                "specimen.png": png,
                "comparison.png": image,
                "PAN_COMPACT.md": LAB / "PAN_COMPACT.md",
                "HINTING.md": LAB / "HINTING.md",
                "compact_collection.py": LAB / "compact_collection.py",
                "duo_otc.py": LAB / "duo_otc.py",
            }
            archives = out / (stem(style) + ".zip")
            write(archives, bundle)
            thumb = out / (stem(style) + ".png")
            require(not thumb.exists(), "output already exists")
            shutil.copyfile(png, thumb)
            outputs.extend([archives, thumb])
        reader = out / f"Bunsen-Specimen-v{VERSION}.zip"
        write(
            reader,
            {
                **support,
                **figures,
                "specimen.html": specimen,
                "specimen.png": root / "Mincho/qa/specimen.png",
                "README.txt": proof_guide(),
                "PAN_COMPACT.md": LAB / "PAN_COMPACT.md",
                "HINTING.md": LAB / "HINTING.md",
            },
        )
        outputs.append(reader)
        path = out / (SOURCE_BUNDLE + ".zip")
        write(path, source)
        outputs.append(path)
    totals = out / "SHA256SUMS.txt"
    with totals.open("x", encoding="utf8") as f:
        f.writelines(f"{digest(p)}  {p.name}\n" for p in sorted(outputs))
    require(set(out.iterdir()) == set(outputs + [totals]), "unrelated file in release directory")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "original", "reference", "proof", "browser", "freetype", "wasi", "out"):
        p.add_argument(name, type=Path)
    p.add_argument("--duo-variants", type=Path, help="Optional Duo Screen arc_variants.py aggregate")
    p.add_argument(
        "--duo-report", type=Path, help="Optional arc_duo_study.py aggregate for the source archive"
    )
    p.add_argument("--weights", type=Path, help="Folder of the three optional weight studies")
    p.add_argument("--duo-browser", action="append", type=Path, help="Optional arc_browser_text.py report")
    p.add_argument("--duo-app", type=Path, help="Optional arc_app_text.py report")
    p.add_argument("--printing", type=Path, help="Optional arc_print.py report")
    p.add_argument("--rates", type=Path, help="Folder with both arc_rates.py reports")
    p.add_argument(
        "--extra-browser", action="append", type=Path, help="Additional check_arc_browser.py report"
    )
    package(**vars(p.parse_args()))
