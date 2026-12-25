"""Package the reviewed experimental VF separately from the two release candidates.

The contour model does not replace the conservative KAGE edition. Include
a per-glyph record of which deformations survived and which were rejected.
"""

import argparse
import json
import subprocess
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from fontTools.ttLib import TTFont
from pan_direct import GID
from pan_flow_check import files
from pan_full import selection
from pan_open import KAGE
from pan_package import archive, check_axis, guard, licenses, metadata, notices
from pan_plan import digest, reach, read, store, vertical

NAME = "BunsenMinchoFlow-MJ-VF"
MODEL = "ef731942af66d2d4763a91bc7f49ed2cd0ba079656ff671ac72c30a54fd27d39"
FONT = "3e48be0e53e97f6bdcbf507fa69991f7c943b8e8a0fefda88878626113dc2be5"
OVERLAY = "9591ed9dac01eebcfffcfe988f8d12f4065167c4ad6ebc22dbecfa4af511b06b"


def annotated(raw, changes, skipped):
    lines = raw.decode().splitlines()
    out = [lines[0] + "\tcorrection_scale\tresult\n"]
    guard(set(changes).isdisjoint(skipped), "overlapping passes")
    for i, line in enumerate(lines[1:]):
        parts = line.split("\t")
        guard(len(parts) == 5 and int(parts[0]) == i, "different source mapping")
        key = str(i)
        amt = changes.get(key, 0)
        if key in changes:
            guard(
                i not in (0, GID) and parts[3] == "Bunsen-0.9.0-MJ" and amt in (0.18, 0.36, 0.66, 1.0),
                "unexpected moved glyph",
            )
        state = "accepted" if amt else skipped.get(key, "protected")
        out.append(f"{line}\t{amt}\t{state}\n")
    guard(set(changes).union(skipped) <= {str(i) for i in range(1, len(lines) - 1)}, "unknown GID")
    return "".join(out).encode()


def build(root, ots):
    regular, file, index, cfg = files(root)
    parent, font, base_map = metadata(root / "kage", True)
    proof = file.with_stem(file.stem + "-VF")
    info = read(proof.with_suffix(".json"))
    model = selection(root)
    guard(
        digest(regular) == font["regular"]
        and font["edition"] == KAGE
        and info["sha"] == FONT == digest(proof)
        and cfg["edits"] == info["edits"]["flow"] == OVERLAY
        and model["checkpoint"] == MODEL == index["config"]["checkpoint"]
        and index["config"]["axis"] == digest(parent)
        and index["config"]["base_edits"] == font["edits"]
        and info["plan"] == font["plan"]
        and info["count"] == 65471
        and info["variable"]
        and list(info["edits"]) == ["direct", "flow"]
        and info["edits"]["direct"] == font["edits"]["direct"],
        "unreviewed experimental VF",
    )
    with TTFont(proof, lazy=True) as f, TTFont(parent, lazy=True) as base:
        table = f["name"]
        guard(
            table.getDebugName(1) == "Bunsen Mincho Flow MJ"
            and "Noto Serif" in table.getDebugName(10)
            and "SIL OPEN FONT LICENSE" in table.getDebugName(13)
            and "CFF2" in f
            and len(f.getGlyphOrder()) == 65471
            and f["OS/2"].fsType == 0
            and reach(f) == reach(base)
            and vertical(f) == vertical(base),
            "incorrect experimental names or sequences",
        )
    measure = read(file.with_suffix(".holdout.json"))
    guard(
        measure["config"].items() >= cfg.items()
        and measure["changed"] == len(index["changed"]) == 45539
        and measure["preserved"] + measure["changed"] == 65471
        and len(index["skipped"]) == 63238 - 45539
        and len(measure["overlap"]) == 1280
        and all(not m["defects"] and m["n"] == 45539 for m in measure["reading"].values()),
        "wrong learned proof",
    )
    axis = root / "flow/pan/Mincho/MJ/passed"
    report = read(axis / "report.json")
    check_axis(report, FONT, cfg["font"])
    guard(
        report["config"]["tool"] == digest(root / "flow/pan/pan_verify")
        and report["slices"]
        and all(digest(axis / path) == token for path, token in report["slices"].items()),
        "changed proof check",
    )
    ivd = read(file.with_suffix(".ivd.json"))
    variants = read(proof.with_suffix(".variants.json"))
    layout = read(proof.with_suffix(".layout.json"))
    guard(
        variants["font"] == layout["sha256"] == FONT
        and not variants["collapsed"]
        and variants["same128"] == font["evidence"]["same128"]
        and ivd["font"] == cfg["font"]
        and ivd["registration"] == font["evidence"]["registration"]
        and not layout["changed"]
        and not layout["unresolved"],
        "changed variants",
    )
    with TemporaryDirectory() as tmp:
        subprocess.run([ots, proof, Path(tmp) / "checked.otf"], check=True)
    files_out = licenses(
        root / "source/BunsenMincho-PanCJK-OTC-v0.9.0.zip", root.parent / "lab2/motion/teacher/LICENSE"
    )
    files_out[NAME + ".otf"] = proof.read_bytes()
    files_out[NAME + ".woff2"] = proof.with_suffix(".woff2").read_bytes()
    web = read(proof.with_suffix(".web.json"))
    guard(
        web["source"] == FONT and web["desktop"] == sha256(files_out[NAME + ".woff2"]).hexdigest(),
        "unexpected web source",
    )
    files_out["sources.tsv"] = annotated(base_map, index["changed"], index["skipped"])
    notice = notices(font)["NOTICE.txt"].decode().replace("Bunsen Mincho Kage MJ", "Bunsen Mincho Flow MJ")
    files_out["NOTICE.txt"] = (
        notice
        + "\nExperimental variant. 45,539 KAGE-based drawings were adjusted by a model trained with Noto Serif CJK JP. See sources.tsv.\n"
    ).encode()
    stat = measure["test"][1]
    desc = f"""文選明朝 輪郭補正試作 MJ
Bunsen Mincho Flow MJ

見本用の可変フォントです。wght 300〜700、標準400。
OTFとウェブ用WOFF2は同じ内容です。
KAGE版を基に、Noto Serif CJK JPとの対応を学習したモデルで45,539字形を補正しました。
標準と可変化の検査を通過した字形にのみ適用し、それ以外はKAGE版を維持しています。
モデルへの入力はKAGEの画像です。IPAmjの画像やUnicodeのPDFから取得した字形は含みません。
保守的なKAGE版、3面収録のOTCとは別の試作品です。

学習に使わなかった20部首・1,280字を標準400、128 pxで描き、Noto Serif CJK JPと比較しました。
濃淡の重なりはKAGE版 {stat["old"]:.2%}、補正版 {stat["new"]:.2%} でした。
改善{stat["better"]}字、低下{stat["worse"]}字。正しい字体であることを示す数値ではありません。
異体字の49組はKAGE版と同じく標準400、128 pxで同形です。
整数ウェイトの検査では、曲線を細分化して交差、輪郭の向きなどを検査しました。
小さなステップにおける墨面積の逆転や、太字の増分が小さい場合は別途集計しています。

字形別の出典、補正の適用倍率、維持の理由は sources.tsv にあります。
検査の集計は manifest.json、著作権表示と利用条件は NOTICE.txt、OFL.txt、LICENSES にあります。
"""
    files_out["README.txt"] = desc.encode()
    evidence = dict(
        family="Bunsen Mincho Flow MJ",
        font=FONT,
        regular=cfg["font"],
        base=font["font"],
        recipe=index["config"],
        summary=index["summary"],
        registration=ivd["registration"],
        same128=variants["same128"],
        coverage=layout["counts"],
        positions=report["positions"],
        cosmetic=report["flags"],
        test=measure["test"],
        structure=measure["reading"],
        model=model,
    )
    files_out["manifest.json"] = (json.dumps(evidence, indent=2, ensure_ascii=False) + "\n").encode()
    dest = root / "collections/Flow" / (NAME + ".zip")
    tokens = archive(dest, files_out)
    guard(tokens[NAME + ".otf"] == FONT, "changed experimental archive")
    meta = dict(name=dest.name, font=FONT, sha256=digest(dest), bytes=dest.stat().st_size, files=tokens)
    store(dest.with_suffix(".package.json"), meta)
    print("checked", meta["name"], meta["sha256"], meta["bytes"], flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--ots", type=Path, default=Path("ots-sanitize"))
    build(**vars(p.parse_args()))
