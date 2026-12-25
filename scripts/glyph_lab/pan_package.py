"""Build deterministic local MJ proof archives from a closed input list.

Do not walk a work directory or include any font or metrics from the
IPAmj comparison. Only the two verified KAGE-based editions are accepted.
The archives are candidates for review, not a release process.
"""

import argparse
import json
import subprocess
from collections import Counter
from hashlib import sha256
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

from fontTools.ttLib import TTFont
from motion_teacher import LICENSE_SHA, SOURCE_SHA
from pan_direct import GID, MODEL_SHA, NAME, witness
from pan_font import prefix
from pan_open import CANDIDATE, KAGE, verified
from pan_open_extra import effective
from pan_plan import digest, reach, read, store, vertical
from pan_registry import DUMP_SHA, IVD_SHA
from pan_shapes import WIDTH

RELEASE_SHA = "1a0504f74d516085c1fc42b799c0db5d64ee82c9f5b9cba836f31bbd5e25cd6e"
ORIGINAL = "BunsenMincho-PanCJK-OTC-v0.9.0"
PLANS = {
    KAGE: "b2023ef68e5602fb2bfe875958c341c35e336cec026af34ac5f6c7b05511850c",
    CANDIDATE: "cb5311be517423a1b7f2239eb88b1d35b4265255f14910be2243ef1ff4cc6975",
}
EDITIONS = {KAGE: "Kage", CANDIDATE: "Blend"}
COUNTS = {KAGE: dict(kage=65467), CANDIDATE: dict(kage=39608, serif=25859)}
FAMILY = "Bunsen Mincho {} MJ"


def guard(condition, message):
    if not condition:
        raise ValueError(message)


def check_policy(plan, sha):
    edition = plan.get("edition")
    guard(edition in PLANS and PLANS[edition] == sha, "not a pinned candidate source plan")
    return edition


def check_info(info, edition, sha, variable):
    edits = (["separated"] if edition == CANDIDATE else []) + ["direct"] + (["fixed"] if variable else [])
    guard(
        info["edition"] == edition
        and info["variable"] == variable
        and not info["sample"]
        and info["style"] == "Mincho"
        and info["group"] == "MJ"
        and info["count"] == 65471
        and info["plan"] == PLANS[edition]
        and info["sha"] == sha
        and list(info["edits"]) == edits
        and info["source"] == (COUNTS[edition] | dict(space=3, notdef=1)),
        "unexpected font or edits",
    )


def check_axis(report, sha, regular):
    cfg = report["config"]
    guard(
        cfg["font"] == sha
        and cfg["source"] == regular
        and cfg["step"] == 1
        and cfg["geometry"] == 1
        and report["count"] == 65471
        and report["visible"] == 65467
        and not report["errors"]
        and report["positions"] == 65467 * 401,
        "incomplete weight audit",
    )


def licenses(upstream, terms):
    guard(digest(upstream) == RELEASE_SHA, "unexpected upstream archive")
    names = ("OFL.txt", "LICENSES/GLYPHWIKI-LICENSE.txt", "LICENSES/UNICODE-LICENSE-V3.txt")
    with ZipFile(upstream) as z:
        result = {name: z.read(ORIGINAL + "/" + name) for name in names}
    if terms is not None:
        guard(digest(terms) == LICENSE_SHA, "unexpected Noto license")
        result["LICENSES/NOTO-SERIF-CJK-OFL.txt"] = terms.read_bytes()
    return result


def source_map(entries, vert, direct):
    # One row per CID. No names or text drawn from a comparison font.
    reverse = {v: int(k) for k, v in vert.items()}
    out = StringIO()
    out.write("gid\tunicode_sequences\tvertical_for_gid\tmaster\tmaster_key\n")
    totals = Counter()
    for i, row in enumerate(entries):
        guard(i == row["gid"], "wrong source order")
        if i in direct:
            guard(row["source"] == "release" and i == GID, "incorrect GlyphWiki link")
            src, key = "GlyphWiki", NAME
        elif row["source"] == "space":
            src, key = "space", ""
        elif row["source"] == "release":
            guard(i == row["ref"], "remapped KAGE source")
            src, key = "Bunsen-0.9.0-MJ", i
        elif row["source"] == "serif":
            src, key = "NotoSerifCJKjp-VF-wght400", row["ref"]
        else:
            raise ValueError("unexpected drawing source")
        codes = " | ".join(" ".join(f"U+{n:04X}" for n in seq) for seq in row["codes"])
        if i:
            totals[src] += 1
        out.write(f"{i}\t{codes}\t{reverse.get(i, '')}\t{src}\t{key}\n")
    return out.getvalue().encode("utf-8"), dict(totals)


def compiled(root, font, plan, edition, variable):
    info = read(font.with_suffix(".json"))
    sha = digest(font)
    check_info(info, edition, sha, variable)
    base = root / "pan/Mincho/MJ"
    for name, token in info["edits"].items():
        guard(digest(base / name / "index.json") == token, "changed source adjustments")
    guard(set(witness(root, info["edits"])) == {GID}, "missing direct definition")
    name = FAMILY.format(EDITIONS[edition])
    with TTFont(font, lazy=True) as face:
        names = face["name"]
        guard(
            names.getDebugName(1) == name
            and "GlyphWiki" in names.getDebugName(0)
            and "SIL OPEN FONT LICENSE" in names.getDebugName(13)
            and names.getDebugName(14) == "https://openfontlicense.org/"
            and (edition == KAGE or "Adobe" in names.getDebugName(0)),
            "incomplete font notices",
        )
        guard(
            ("CFF2" if variable else "CFF ") in face
            and ("fvar" in face) == variable
            and len(face.getGlyphOrder()) == 65471
            and face["OS/2"].fsType == 0,
            "invalid full font",
        )
        guard(
            reach(face) == {tuple(q): r["gid"] for r in plan["rows"] for q in r["codes"]}
            and vertical(face) == {int(k): v for k, v in plan["vertical"].items()},
            "changed lookup tables",
        )
    layout = read(font.with_suffix(".layout.json"))
    variants = read(font.with_suffix(".variants.json"))
    guard(
        layout["sha256"] == sha
        and layout["ref"] == plan["files"]["release"][1]
        and not layout["changed"]
        and not layout["unresolved"]
        and layout["vert"] == 178
        and layout["counts"]["scalar"] == 54576
        and layout["counts"]["SVS"] == 990
        and layout["counts"]["IVS"] == 29368,
        "unexpected text layout",
    )
    guard(
        variants["font"] == sha
        and variants["reference"] == layout["ref"]
        and not variants["collapsed"]
        and variants["tested"] == 16962
        and [GID, GID + 1] not in variants["same128"],
        "unverified variants",
    )
    return info, layout, variants


def metadata(root, variable):
    plan_path = root / "pan/plan-MJ.json"
    plan = read(plan_path)
    edition = check_policy(plan, digest(plan_path))
    paths = verified(root, edition)
    base = root / "pan/Mincho"
    regular = base / "fonts" / (prefix("Mincho", "MJ") + ".otf")
    stat, layout, variants = compiled(root, regular, plan, edition, False)
    ivd = read(regular.with_suffix(".ivd.json"))
    fidelity = read(regular.with_suffix(".fidelity.json"))
    guard(
        ivd["font"] == stat["sha"] == fidelity["font"]
        and ivd["ivd"] == IVD_SHA
        and ivd["dump"] == DUMP_SHA
        and ivd["registration"]["mapped"]["Moji_Joho"] == 11392
        and len(ivd["pairs"]) == len(variants["same128"]) == ivd["counts"]["equal_original_ink"]
        and not fidelity["changed_advances"]
        and fidelity["stats"]["all"]["count"] == 65467
        and fidelity["stats"]["direct"]["count"] == 1,
        "incomplete reference tests",
    )
    info = stat
    evidence = dict(
        layout=layout["counts"],
        fidelity=fidelity["stats"]["all"],
        same128=variants["same128"],
        variant_pairs=variants["tested"],
        comparison="Regular 400 against chosen master, soft IoU at 24 and 128 px. Not a design score.",
        registration=ivd["registration"],
    )
    file = regular
    if variable:
        file = regular.with_stem(regular.stem + "-VF")
        info, _, other = compiled(root, file, plan, edition, True)
        guard(other["same128"] == variants["same128"], "unexpected weight 400 divergence")
        web = read(file.with_suffix(".web.json"))
        guard(
            web["source"] == info["sha"] and web["desktop"] == digest(file.with_suffix(".woff2")),
            "missing verified desktop WOFF2",
        )
        v = base / "MJ/passed"
        results = read(v / "report.json")
        check_axis(results, info["sha"], stat["sha"])
        guard(results["config"]["tool"] == digest(root / "pan/pan_verify"), "changed checker")
        guard(
            results["slices"] and all(digest(v / k) == token for k, token in results["slices"].items()),
            "changed axis audit",
        )
        for i in range(0, 65471, WIDTH):
            stem = f"{i:05}"
            batch = read(base / f"MJ/axis/{stem}.json")
            guard(
                batch["model"] == MODEL_SHA
                and batch["sha"] == digest(base / f"MJ/axis/{stem}.npz")
                and batch["input"]["regular"] == digest(base / f"MJ/regular/{stem}.json.gz"),
                "unexpected displacement model or input",
            )
        evidence["weight"] = dict(
            positions=results["positions"], flags=results["flags"], range=[300, 400, 700], model=MODEL_SHA
        )
    table = effective(root, plan, info["edits"])
    mapping, counts = source_map(table, plan["vertical"], {GID})
    guard(
        counts.get("NotoSerifCJKjp-VF-wght400", 0) == info["source"].get("serif", 0)
        and counts["Bunsen-0.9.0-MJ"] + 1 == info["source"]["kage"],
        "source totals disagree",
    )
    report = dict(
        family=FAMILY.format(EDITIONS[edition]),
        edition=edition,
        version="0.902",
        kind="VF" if variable else "Regular",
        plan=info["plan"],
        font=info["sha"],
        regular=stat["sha"],
        edits=info["edits"],
        regular_masters=counts,
        upstream=RELEASE_SHA,
        otc=digest(paths["release"]),
        glyphwiki=DUMP_SHA,
        ivd=IVD_SHA,
        evidence=evidence,
    )
    if variable or edition == CANDIDATE:
        report["noto_serif_cjk_jp_vf"] = SOURCE_SHA
    return file, report, mapping


def notices(report):
    kind = report["kind"]
    blend = report["edition"] == CANDIDATE
    vf = kind == "VF"
    counts = report["regular_masters"]
    registered = report["evidence"]["registration"]
    pairs = len(report["evidence"]["same128"])
    evidence = report["evidence"]["fidelity"]["mean"]
    policy = [
        f"文選明朝 v0.9.0 の MJ 面から {counts['Bunsen-0.9.0-MJ']:,} 字形を復元しました。",
        "MJ059401 は GlyphWiki の jmj-059401 を直接描画し、MJ059402 との違いを復元しました。",
    ]
    if blend:
        policy.append(
            f"Noto Serif CJK JP の標準 400 から {counts['NotoSerifCJKjp-VF-wght400']:,} 字形を復元しました。"
        )
    if vf:
        policy.append(
            "Noto Serif CJK JP の可変フォントで学習した輪郭の移動量を使い、太さを連続的に変えられるようにしました。"
        )
    policy.append("この版の字母には IPAmj 明朝の画像や Unicode コード表 PDF の字形を使っていません。")
    sources = "\n".join(policy)
    weights = (
        "可変版。wght は 300〜700 で標準は 400 です。OTF はデスクトップ用、WOFF2 はウェブ用です。"
        if vf
        else "固定版。標準 400 の OTF です。"
    )
    checks = (
        "全 65,467 字形を 300〜700 の整数 401 段階で検査しました。"
        "面積の微小な逆転など、要確認項目を manifest.json の flags に集計しています。"
        "整数間の全ての形状や他の描画環境を保証するものではありません。"
        if vf
        else "可変版を使う場合は同一ファミリーの固定版との重複登録を避けてください。"
    )
    text = f"""文選明朝 MJ 試作　{report["family"]} {kind}

{weights}
同一の書体名を持つ固定版と可変版はどちらか一方をお使いください。
このアーカイブはローカルでの校正用に作成した候補です。正式リリース前の版です。

収録範囲
MJ 面の 65,471 グリフ。表示字形 65,467、空白 3、.notdef 1 を含みます。
文字単体 54,576、IVS 29,368、SVS 990 に対応し、縦用字形 178 を収録しています。
Moji_Joho の {registered["mapped"]["Moji_Joho"]:,} 登録列を {registered["mj_gids"]:,} グリフに対応付けています。
登録列数とユニークな字体数は一致しません。GJ 面や EX 面は別です。

字母
{sources}
個々の出典は sources.tsv で確認できます。GID は各ファイル内での番号です。
同じコードポイントに異なる字形がある場合は、異体字セレクタを含む列で確認してください。

検査
字母との重なりの平均は標準 400 で 24 px が {evidence[0]:.3%}、128 px が {evidence[1]:.3%} です。
濃淡に対する IoU で、字形を選んだ後の復元の忠実さを測っています。
同じ親字を持つ 16,962 組のうち {pairs} 組は 128 px で描いたときの見え方が同じです。
manifest.json の same128 に対象 GID の組を記載しています。
{checks}
いずれもデザインや自治体実務での字体の適合性を保証する評価ではありません。

利用条件
フォントには SIL Open Font License 1.1 が適用されます。
著作権表示とライセンス全文は NOTICE.txt、OFL.txt、LICENSES 内に収録しています。
検査結果と入力の SHA-256 は manifest.json、収録ファイルの SHA-256 は SHA256SUMS.txt をご覧ください。
"""
    attrib = f"""{report["family"]} {kind}
Copyright (c) 2026 moji contributors (https://github.com/sorane-dev/moji)
Font binaries licensed under SIL Open Font License 1.1. See OFL.txt.
No Reserved Font Name is declared for this study.

Modified from Bunsen Mincho Pan-CJK v0.9.0, MJ face.
https://github.com/sorane-dev/moji/releases/tag/bunsen-v0.9.0
Regular contours were reconstructed, including an independent KAGE render
of GlyphWiki jmj-059401 without the former sibling substitution.

GlyphWiki definitions, Copyright 2009 GlyphWiki Project.
https://glyphwiki.org/wiki/jmj-059401
See LICENSES/GLYPHWIKI-LICENSE.txt.

Unicode character and variation sequence data, including IVD 2026-08-03.
https://www.unicode.org/ivd/data/2026-08-03/IVD_Sequences.txt
See LICENSES/UNICODE-LICENSE-V3.txt.
"""
    if blend or vf:
        attrib += """
Noto Serif CJK JP
© 2017-2024 Adobe (http://www.adobe.com/).
https://github.com/notofonts/noto-cjk
SIL Open Font License 1.1. See LICENSES/NOTO-SERIF-CJK-OFL.txt.
"""
        if blend:
            attrib += (
                "Regular 400 drawings selected by unambiguous Unicode matches as recorded in sources.tsv.\n"
            )
        if vf:
            attrib += "Outline movement was predicted by a model trained with Noto Serif CJK JP.\n"
    return {"README.txt": text.encode(), "NOTICE.txt": attrib.encode()}


def archive(path, entries):
    tokens = {k: sha256(v).hexdigest() for k, v in entries.items()}
    checks = "".join(f"{tokens[name]}  {name}\n" for name in sorted(tokens))
    payload = dict(entries, **{"SHA256SUMS.txt": checks.encode()})
    tmp = path.with_suffix(".part")
    path.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(tmp, "w") as z:
        for name, data in sorted(payload.items()):
            guard(not Path(name).is_absolute() and ".." not in Path(name).parts, "invalid package path")
            info = ZipInfo(name, (2026, 12, 24, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            flat = name.endswith(".woff2")
            z.writestr(
                info,
                data,
                compress_type=ZIP_STORED if flat else ZIP_DEFLATED,
                compresslevel=None if flat else 3,
            )
    with ZipFile(tmp) as z:
        guard(set(z.namelist()) == set(payload), "incomplete package")
        for name, data in payload.items():
            guard(data == z.read(name), "different archived contents")
    tmp.replace(path)
    return tokens


def build(root, upstream, destination, ots, variable=False, terms=None):
    file, report, mapping = metadata(root, variable)
    edition = report["edition"]
    kind = report["kind"]
    if edition == CANDIDATE:
        terms = verified(root, edition)["terms"]
    if variable:
        guard(terms is not None, "include Noto teacher terms")
    elif edition == KAGE:
        terms = None
    entries = licenses(upstream, terms)
    stem = "BunsenMincho" + EDITIONS[edition] + "-MJ-" + kind
    with TemporaryDirectory() as tmp:
        sanitized = Path(tmp) / "checked.otf"
        subprocess.run([ots, file, sanitized], check=True)
        guard(sanitized.stat().st_size > 0, "empty sanitizer output")
    entries[stem + ".otf"] = file.read_bytes()
    guard(sha256(entries[stem + ".otf"]).hexdigest() == report["font"], "changed OTF")
    if variable:
        woff = file.with_suffix(".woff2")
        entries[stem + ".woff2"] = woff.read_bytes()
        guard(
            sha256(entries[stem + ".woff2"]).hexdigest() == read(file.with_suffix(".web.json"))["desktop"],
            "changed WOFF2",
        )
    entries.update(notices(report))
    entries["manifest.json"] = (
        json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    ).encode()
    entries["sources.tsv"] = mapping
    package = destination / (stem + ".zip")
    checks = archive(package, entries)
    index = dict(
        name=package.name,
        sha256=digest(package),
        edition=edition,
        kind=kind,
        font=report["font"],
        bytes=package.stat().st_size,
        files=checks,
    )
    store(package.with_suffix(".package.json"), index)
    print("packed", package, index["sha256"], index["bytes"], flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("upstream", type=Path)
    p.add_argument("destination", type=Path)
    p.add_argument("--ots", type=Path, default=Path("ots-sanitize"))
    p.add_argument("--variable", action="store_true")
    p.add_argument("--terms", type=Path)
    build(**vars(p.parse_args()))
