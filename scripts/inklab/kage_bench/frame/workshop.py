"""Offline workshop assembled from overlap-checked, matched KAGE trial fonts.

Requires the companion feat/kage-proof scripts on PYTHONPATH. The two
original government documents are checked for every row, but are never
packaged. The browser receives only KAGE outputs and scalar comparisons.
"""

import argparse
import base64
import gzip
import json
import logging
from pathlib import Path

from sources import hash_of

from ..parts_lab import HOME as PARTS
from .atlas import check, read
from .teacher import HOME

WEB = Path(__file__).with_name("web")
OUT = HOME / "export"
FOCUS = {
    "GJ006632": (
        [17, 105, 49],
        "左の「口」の底を閉じる",
        "左の縦画と横画の間を拡大すると、画の端に小さなすき間が見えます。両端の役割も変える案と、左端だけを動かす案を比べてください。",
    ),
    "GJ006562": (
        [30, 124, 66],
        "縦画の先に白を残す",
        "下の囲みの左足と、真下の横画を見てください。「囲み」の描画だけでも白が残ります。上部の「羽」を組み直す判断は別に必要です。",
    ),
    "GJ007595": (
        [6, 15, 80],
        "「波」を手がかりに画を整理する",
        "左のさんずいと右上の折れに注目。元から警告がなく、作業量や線の乱れの改善は現行の採否検査だけでは拾えません。",
    ),
    "GJ008988": (
        [60, 83, 99],
        "「馬」の縦画はどこを通るか",
        "下の横画を貫く縦画の位置が大きく変わります。構成そのものの疑いです。原図と照合してから判断してください。",
    ),
    "GJ008518": (
        [9, 28, 83],
        "金偏の点を取り戻す",
        "上左の点と払いが別の画に触れていないか、下の「友」の始まりと合わせて見てください。組み直しても別の条件で警告が残ります。",
    ),
    "GJ008371": (
        [77, 116, 55],
        "小さな囲みのすき間を埋める",
        "中央寄りの横画が左の縦画へ届くか、ゴシックで拡大してください。推定した部品が丸ごと正しいかは別の問題です。",
    ),
    "GJ006613": (
        [99, 23, 85],
        "「邑」の口を閉じる",
        "右上の囲みの左下に注目。左側の部品の推定が外れても、右側が横画を直す手がかりになる例です。",
    ),
    "GJ003737": (
        [109, 46, 76],
        "縦画の付け根の白を確かめる",
        "上の右半分にある縦画の接触を見てください。局所の警告は減りますが、上の左半分には字形の課題が残ります。",
    ),
    "GJ006644": (
        [27, 0, 72],
        "上端の短い縦画を見直す",
        "草冠の右の縦画に注目。直線の下端が少しずれるだけで、ゴシックでは下の画と接触することがあります。",
    ),
    "GJ007393": (
        [18, 110, 85],
        "下の「取」だけを組み直す",
        "ゴシックの「耳」の中が閉じるかを見てください。白いすき間で分け、学習した特徴で部品を探す対照実験で見つけた案です。原稿の10行が変わるため、比較にとどめています。",
    ),
    "GJ006127": (
        [85, 92, 78],
        "部品からは修正を提案できなかった例",
        "端点だけを探索した校正台では改善案が残りました。二部品の推定が、すべての接合の問題を拾えるわけではありません。",
    ),
    "GJ006533": (
        [1, 26, 90],
        "重なりが増えても残る問題",
        "全体の原図との一致度が大きく伸びた例です。小さく組んだ時の白の数には注意が必要です。",
    ),
    "GJ005499": (
        [4, 74, 86],
        "既存の原稿がよく合うとき",
        "部品の配置を学習した候補にも、従来の原稿を超える根拠がない場合があります。",
    ),
    "GJ007246": (
        [26, 10, 100],
        "草冠と下の部分の釣り合い",
        "上下の部品の間隔を比べてください。元の形に対する改善がすべての書体に及ぶとは限りません。",
    ),
    "GJ007858": (
        [60, 24, 105],
        "左右で大きく異なる画の密度",
        "画の多い側の内白が残るか、細字と中太で見比べてください。",
    ),
    "GJ008478": (
        [75, 34, 103],
        "金偏と右側の横画の間隔",
        "重なりと線の接続を合わせて見てください。原図との一致度が上がっても、書体を替えると白が失われる場合があります。",
    ),
}


def origin(catalog, pdf, archive, out):
    from proof_origins import pages

    meta, loc = pages(read(catalog), pdf, archive)
    save(out, {"source": hash_of(catalog), "meta": meta, "locations": loc})


def encoded(data):
    return base64.b64encode(
        gzip.compress(
            json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode(),
            compresslevel=9,
            mtime=0,
        )
    ).decode()


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n")


def measure(q):
    return {
        "seen": q["passes_existing_rule"],
        "iou": q["score"]["iou"],
        "delta": q["proof"]["worst_iou24"],
        "up": q["proof"]["improvements"],
        "worse": q["proof"]["regressions"],
        "counts": q["proof"]["counts"],
        "alerts": q["proof"]["warnings"],
    }


def trial_set(root, row):
    from check_definition_prints import FRAMES, STYLES
    from definition_sheet import digest, volume

    labels = (*STYLES, *FRAMES)
    tiles = [v["tile"] for v in row["composition"]["alternatives"]]
    check(tiles == list(range(57345, 57345 + len(tiles))), "wrong private tile")
    check(len(row["proof_files"]) == len(labels) * 2, "incomplete proof")
    out = {}
    for fmt in ("ttf", "otf"):
        for label in labels:
            file = digest(row["name"]) + "-" + label + "." + fmt
            check(file in row["proof_files"], "missing style")
            data = volume(root / "fonts" / file, tiles, row["proof_files"][file])
            out[label + "/" + fmt] = [
                data["em"],
                data["asc"],
                *[data["paths"][i] for i in (57344, *tiles)],
            ]
    return out


def case(row, rect, sheet, catalog, location, count, trace, folder, boxes):
    name = row["figure"]
    check(name == rect["figure"] == catalog["figure_name"], "different GJ")
    for k in ("original", "expanded", "baseline", "cp", "name"):
        check(row[k] == rect[k], k)
    main = trial_set(folder, row)
    first = trial_set(boxes, rect)
    base = row["composition"]["alternatives"]
    affine = rect["composition"]["alternatives"]
    cases = []
    matches = {int(t["tile"]): t for t in sheet.checks["items"] if t["figure"] == name}
    for j, q in enumerate(base):
        source = q["fit"]
        k = next(i for i, a in enumerate(affine) if a["fit"] == source)
        check(base[k]["fit"] == source, "unmatched full candidate")
        spacing = q["spacing"]
        check(spacing == base[k]["spacing"], "different candidate")
        info = matches.pop(q["tile"], None)
        required = bool(
            q["passes_existing_rule"]
            and not q["proof"]["regressions"]
            and q["proof"]["improvements"]
        )
        check(required == (info is not None), "missing or unexpected proof")
        link = None
        if (
            info
            and info["result"] == "stable"
            and (q.get("graft") or {}).get("kind") in ("role", "stroke", "along")
        ):
            d = sheet.draft(name, q["tile"])
            link = {k: d[k] for k in ("edit", "url", "stable")}
        role = q.get("graft")
        if role:
            # Replay even held alternatives, preserving every other source entry.
            parts = catalog["kage"].split("$")
            at = role["remove"]
            check(
                at == sorted(set(at)) and 0 <= at[0] <= at[-1] < len(parts),
                "candidate entry indices",
            )
            parts[at[0]] = role["insert"]
            check(
                role["kage"]
                == "$".join(v for j, v in enumerate(parts) if j not in at[1:]),
                "unverified patch",
            )
        proof = measure(q)
        cases.append(
            {
                "fitIndex": k,
                "measure": proof,
                "tile": q["tile"],
                "affine": measure(affine[k]),
                "program": source["kage"],
                "after": spacing["kage"],
                "patch": role,
                "parts": [p["name"] for p in source["draft"]["parts"]],
                "id": source["draft"]["id"],
                "link": link,
                "extra": None if not info else [info["result"], len(info["added"])],
            }
        )
    check(not matches, "unrecognized FreeType result")
    for fmt, a in main.items():
        v = first[fmt]
        check(a[:3] == v[:3], "base contour mismatch")
        a.extend(v[3:])
    layout = trace["search"][0]
    return {
        "figure": name,
        "origin": location,
        "frames": main,
        "initial": row["baseline"]["iou"],
        "choices": cases,
        "affineStart": len(cases) + 1,
        "sourceText": catalog["kage"],
        "strokes": count,
        "focus": FOCUS[name][0],
        "axis": layout["axis"],
        "regions": layout["box"],
    }


def collect(catalog, series, rectangles, method):
    from check_definition_prints import EXTRA, GRIDS
    from definition_draft import Review

    logging.getLogger("fontTools").setLevel(logging.ERROR)
    folder = PARTS / series
    boxes = PARTS / rectangles
    sheet = Review(
        catalog.read_bytes(),
        (folder / "review.json").read_bytes(),
        (folder / "free.json").read_bytes(),
    )
    check(
        sheet.checks["scope"] == "eligible-improvements"
        and tuple(map(tuple, sheet.checks["grids"])) == GRIDS + EXTRA
        and "figures" not in sheet.checks,
        "need full independent evidence",
    )
    original = read(OUT / "locations.json")
    check(original["source"] == hash_of(catalog), "old locations")
    cat = {t["figure_name"]: t for t in sheet.src["items"]}
    before = read(boxes / "review.json")
    check(before["frame_checks"] and sheet.report["frame_checks"], "missing style")
    for k in (
        "source",
        "reference",
        "mincho",
        "gothic",
        "fit_count",
        "print_count",
        "component_proposals",
    ):
        check(before[k] == sheet.report[k], k)
    check(
        before["component_proposals"]
        == hash_of(folder / "queries.jsonl")
        == hash_of(boxes / "queries.jsonl"),
        "different search",
    )
    stems = {
        c: len(lines)
        for c, n, lines in map(json.loads, (HOME / "data.jsonl").open())
        if c in FOCUS
    }
    searches = {
        r["figure"]: r
        for r in map(json.loads, (PARTS / method / "search.jsonl").open())
        if r["figure"] in FOCUS
    }
    pairs = {}
    for r, v in zip(sheet.report["rows"], before["rows"], strict=True):
        c = r["figure"]
        pairs[c] = case(
            r,
            v,
            sheet,
            cat[c],
            original["locations"][c],
            stems[c],
            searches[c],
            folder,
            boxes,
        )
        print(
            c,
            len(pairs[c]["choices"]),
            sum(bool(t["link"]) for t in pairs[c]["choices"]),
            flush=True,
        )
    return sheet, pairs, original


def package(catalog):
    sheet, pairs, original = collect(catalog, "group15", "rect15", "all")
    branch, trial, _ = collect(catalog, "region", "region-rect", "seam-blend")
    check(
        set(trial) == {"GJ007393"} and set(pairs).isdisjoint(trial),
        "alternative selection",
    )
    check(
        branch.checks["grids"] == sheet.checks["grids"]
        and branch.checks["freetype"] == sheet.checks["freetype"],
        "unmatched extra checks",
    )
    pairs.update(trial)
    check(set(pairs) == set(FOCUS), "case selection")
    other = read(PARTS / "ablation.json")
    note = read(PARTS / "reading.json")
    result = {
        "phase": sheet.report["phase"],
        "docs": original["meta"],
        "report": sheet.checks["report"],
        "region": {"report": branch.checks["report"], "checks": branch.checksum},
        "checks": sheet.checksum,
        "natives": other["totals"]["copy"]["byFigure"],
        "reading": {
            k: data["groups"]["all"]["threeCorrect"]
            for k, data in note["groups"].items()
            if k != "val"
        },
        "grid": sheet.checks["grids"],
        "freetype": sheet.checks["freetype"],
        "single": sum(bool(p["link"]) for q in pairs.values() for p in q["choices"]),
    }
    save(OUT / "programs.json", {"cases": pairs, "stats": result})


def assemble(out):
    data = read(OUT / "programs.json")
    index = {k: list(f[1:]) for k, f in FOCUS.items()}
    files = {c: encoded(q) for c, q in data["cases"].items()}
    stats = data["stats"]
    if (OUT / "grafts.json").is_file():
        stats["population"] = read(OUT / "grafts.json")
    payload = {
        "cases": index,
        "reports": stats,
        "programs": files,
        "atlas": encoded(read(OUT / "atlas.json")),
    }
    js = (
        (WEB / "workshop.js")
        .read_text()
        .replace(
            "/*DATA*/null",
            json.dumps(payload, separators=(",", ":"), ensure_ascii=False).replace(
                "<", "\\u003c"
            ),
        )
    )
    head = (
        (WEB / "index.html")
        .read_text()
        .replace("/*STYLE*/", (WEB / "workshop.css").read_text())
    )
    check("</script>" not in js and "/*DATA*/null" not in js, "bad data")
    html = head.replace("<!--JS-->", "<script>" + js + "</script>")
    check(
        html.count("<script>") == html.count("</script>") == 1,
        "single inline application",
    )
    out.write_text(html)
    print(out, out.stat().st_size)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["locate", "proofs", "page"])
    p.add_argument("--catalog", type=Path)
    p.add_argument(
        "--pdf", type=Path, default=HOME.parent / "sources/character-specification.pdf"
    )
    p.add_argument("--reference", type=Path)
    p.add_argument("--out", type=Path, default=OUT / "workshop.html")
    args = p.parse_args()
    OUT.mkdir(exist_ok=True)
    if args.action == "locate":
        origin(args.catalog, args.pdf, args.reference, OUT / "locations.json")
    if args.action == "proofs":
        package(args.catalog)
    if args.action == "page":
        assemble(args.out)


if __name__ == "__main__":
    main()
