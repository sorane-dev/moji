"""Generate an offline, GJ-number aligned proof from the serialized Civic build."""

from __future__ import annotations

import csv
import hashlib
import json
import shutil
from collections import Counter
from pathlib import Path

import cv2
import freetype as ft
import numpy as np
from noto_parts import check, sha

from ..__main__ import archive
from ..mincho.civic import OFF, REGISTRY, TTC, target
from ..mincho.inspection.catalog import emit
from ..mincho.quickproof.run import impression
from . import font, gj_archive, gj_match, gj_team, records

ASSETS = Path(__file__).resolve().parent
PPM = 320
SIZE = PPM + 2 * round(PPM / 40)
GRID = 6


class Images:
    """Small numbered atlases. Reference, proposal and actual stay independently addressable."""

    def __init__(self, folder):
        self.folder = folder / "tiles"
        self.folder.mkdir()
        self.tiles = {}
        self.image = np.full((SIZE * GRID, SIZE * GRID), 255, np.uint8)

    def flush(self):
        i = len(self.tiles)
        if i:
            name = self.folder / f"{(i - 1) // (GRID * GRID)}.png"
            if not name.exists():
                check(
                    cv2.imwrite(
                        str(name), self.image, [cv2.IMWRITE_PNG_COMPRESSION, 3]
                    ),
                    "Cannot write image",
                )
            self.image.fill(255)

    def add(self, mask):
        check(mask.shape == (SIZE, SIZE) and mask.any(), "Missing GJ drawing")
        h = hashlib.sha256(mask.tobytes()).digest()
        if h in self.tiles:
            return self.tiles[h]
        i = len(self.tiles)
        y, x = divmod(i % (GRID * GRID), GRID)
        self.image[y * SIZE : (y + 1) * SIZE, x * SIZE : (x + 1) * SIZE] = 255 - mask
        self.tiles[h] = i
        if not (i + 1) % (GRID * GRID):
            self.flush()
        return i


def registry(package, args):
    qa = json.loads((package / "QA.json").read_text(encoding="utf8"))
    check(
        qa["proof"] == sha(args.proof / "summary.json")
        and sha(package / "DATA" / REGISTRY) == qa["registry"]
        and all(sha(package / f) == qa["fonts"][f]["sha256"] for f in (TTC, OFF))
        and qa["verified"],
        "Proof and package do not match",
    )
    with (package / "DATA" / REGISTRY).open(encoding="utf8", newline="") as f:
        regs = {
            r["id"]: r
            for r in csv.DictReader(f, delimiter="\t")
            if r["id"].startswith("GJ")
        }
    return qa, regs


def legend(r):
    data = {f: r[f] for f in ("state", "seq", "gid")}
    if "recipe" not in r:
        return data
    data.update(
        {
            f: r[f]
            for f in (
                "signature",
                "proof_gid",
                "nearest",
                "other",
                "distance",
                "alternative",
                "ink_per_mille",
                "gap",
                "axis",
                "warnings",
                "scores",
            )
        }
    )
    data["source"] = [
        f"{p['donor']} {p['region']} {p['cid']} ({int(p['x']):+}, {int(p['y']):+})"
        for p in r["recipe"]
    ]
    changes = []
    if "refit" in r:
        data["refit"] = True
        changes.append("部品の再配置")
    if "patch" in r:
        data["patched"] = True
        patch = r["patch"]
        changes.append(patch["label"])
        if "donor" in patch:
            data["source"].append(f"{patch['donor']} {patch['region']} {patch['cid']}")
    if "post" in r:
        data["upright"] = True
        changes.append("縦画を復元")
        data["source"].append("庭 JP cid16981")
    if changes:
        data["change"] = "、".join(changes)
    return data


def guide(out, groups, rows, qa):
    ranges = []
    for part, keys in groups.items():
        passed = sum(rows[k]["state"] == "candidate" for k in keys)
        ranges.append(
            f"{part}　{keys[0]} 〜 {keys[-1]}　通過 {passed} 案、警告 {len(keys) - passed} 案"
        )
    header = "\n".join(ranges)
    text = f"""文選明朝 OFL　自治体試作 {qa["version"]}　GJ 字形校正

この資料は自治体の帳票や行政事務標準文字の表示を検証するための校正用見本です。
判定は試作用で、AIによる画像照合を含みます。正式な校了を示すものではありません。
フォントのインストールやネットワーク接続は不要です。

1. ZIPを展開して index.html をブラウザで開き、担当を選んでください。
{header}

2. 「検査通過」「検査保留」を順に確認します。左右の矢印で移動できます。
同じGJ文字図形名の原字、初案、校正案、実収録を見比べ、点や払い、連結を確認してください。
類似字の欄だけは別番号です。実収録は現在の2面版の字形で、判定を変えても変化しません。
画面には校正用画像のみを収録しています。受け渡しには私用符号とともに文字図形名を使います。

3. 判定は 1 採用、2 要修正、3 原字維持、4 保留です。警告が残る案は採用できません。
修正箇所はメモに残し、個人情報は書かないでください。変更がなければ初期判定を残せます。
担当内の判定済みの行をTSVに保存して、ファイル名を変えずに管理者に返してください。
初期判定が残っている行や無記入の行から、担当者が目視確認したとは判断できません。
assignments 内のTSVは担当範囲の照合用です。返送には画面から保存したファイルを使います。

OFF5 SHA-256　{qa["fonts"][OFF]["sha256"]}
校正案 SHA-256　{qa["proof"]}
初期判定 SHA-256　{qa["decision_sheet"]}
由来は NOTICE.txt と LICENSES、書体の利用条件は OFL.txt を参照してください。
"""
    (out / "README.txt").write_text(text, encoding="utf8")


def generate(args, out, images):
    entries = gj_match.registry(args.reference)
    qa, regs = registry(args.package, args)
    rows = gj_archive.read(args.proof, entries)
    start = gj_archive.read(args.initial, entries, "gj-compose")
    check(
        regs.keys() == rows.keys() == start.keys() == entries.keys()
        and records.report(args.proof, "gj-refine")["proof"]
        == sha(args.initial / "summary.json"),
        "Expected a complete set of paired reports",
    )
    votes = gj_archive.decisions(args.decisions, rows)
    check(
        sha(args.decisions) == qa["decision_sheet"],
        "This is a different decision sheet",
    )
    admin = ft.Face(str(args.reference))
    actual = ft.Face(str(args.package / TTC), index=1)
    proposed = ft.Face(str(args.proof / font.PROOF))
    initial = ft.Face(str(args.initial / font.PROOF))
    result = {}
    for label, r in rows.items():
        info = regs[label]
        cp = entries[label]["inputs"][0][0]
        gid = int(info["gid"])
        check(
            admin.get_char_index(cp) == r["gid"]
            and actual.get_char_index(cp) == gid
            and target(1, gid) == int(info["off5_gid"])
            and info["sequence"] == r["seq"],
            "Incorrect GJ crosswalk " + label,
        )
        item = legend(r)
        item.update(
            reference=images.add(impression(admin, r["gid"], PPM)),
            actual=images.add(impression(actual, gid, PPM)),
            member=gid,
            off5=int(info["off5_gid"]),
            sample=entries[label]["sample"],
        )
        if "recipe" in r:
            old = start[label]
            check(
                r["initial"]["signature"] == old["signature"]
                and old["proof_gid"] == r["proof_gid"],
                "Mismatched initial proof " + label,
            )
            item.update(
                initial=images.add(impression(initial, old["proof_gid"], PPM)),
                proposal=images.add(impression(proposed, r["proof_gid"], PPM)),
            )
        vote = votes.get(label)
        included = info["method"] == "gj-noto-parts"
        check(
            included == bool(vote and vote["decision"] == "採用")
            and (not included or item["actual"] == item["proposal"]),
            "Different published choice " + label,
        )
        if vote:
            item["vote"] = [vote["decision"], vote["memo"]]
        result[label] = item
    images.flush()
    seats = gj_team.assignments(rows, args.groups)
    gj_team.distribute(out, rows, seats)
    guide(out, seats, rows, qa)
    emit(
        out / "figures.js",
        "GJ",
        {
            "rows": result,
            "groups": seats,
            "base": qa["decision_sheet"],
            "size": SIZE,
            "grid": GRID,
            "sha": qa["fonts"][OFF]["sha256"],
            "edition": qa["version"],
            "choices": gj_archive.DECISIONS,
            "fields": gj_archive.FIELDS,
            "hash": qa["proof"],
        },
    )
    return result


def run(args):
    if args.zip:
        check(
            not args.dest.with_name(args.dest.name + ".zip").exists(),
            "Choose a new archive",
        )
    with records.destination(args.dest, "gj-review") as (out, meta):
        images = Images(out)
        rows = generate(args, out, images)
        for src, dest in (
            ("gj_review.html", "index.html"),
            ("gj_review.js", "review.js"),
            ("gj_review.css", "review.css"),
        ):
            shutil.copyfile(ASSETS / src, out / dest)
        for f in ("OFL.txt", "NOTICE.txt"):
            shutil.copyfile(args.package / f, out / f)
        shutil.copytree(args.package / "LICENSES", out / "LICENSES")
        meta.update(
            total=len(rows),
            states=dict(Counter(r["state"] for r in rows.values())),
            images=len(images.tiles),
            decision_sheet=sha(args.decisions),
            groups=args.groups,
            proof=sha(args.proof / "summary.json"),
            off5=sha(args.package / OFF),
        )
    if args.zip:
        archive(args.dest)
    print("Offline GJ proofs", len(rows), args.dest / "index.html")
