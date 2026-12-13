"""Extract a reviewed GJ sample and package offline fit-cursive decisions."""

import argparse
import csv
import json
from collections import Counter
from html import escape
from pathlib import Path

# GJI 001 remarks explicitly mark these seven as 戸籍統一文字（変体仮名）.
RECORDED = set(range(541, 548))
# Visual screening of acgjm 20260818. These IDs describe shapes, not readings or identity.
VISUAL = (set(range(555, 692)) - {617, 665}) | {
    693,
    694,
    698,
    825,
    830,
    831,
    832,
    1931,
    1985,
    2097,
    2149,
    2314,
    3316,
    4600,
    5802,
    6000,
    6302,
    9163,
    9164,
}


def extract(data, out, *, all_gj=False):
    size = json.loads((data / "meta.json").read_text())["sprite"]["detail_shard_size"]
    sample = {f"gj{i:06d}": "recorded" if i in RECORDED else "visual" for i in RECORDED | VISUAL}
    if all_gj:
        sample = {f"gj{i:06d}": "other" for i in range(1, 9421)} | sample
    rows = []
    shard = None
    with (data / "index.tsv").open() as f:
        for i, row in enumerate(csv.DictReader(f, delimiter="\t")):
            name = row["ref_diff"]
            if row["src"] != "1" or name not in sample:
                continue
            n, j = divmod(i, size)
            if n != shard:
                details = json.loads((data / f"details/d{n:03d}.json").read_text())
                shard = n
            d = details[j]
            deps = {r["name"]: r["kage"] for r in d["direct_refs"]}
            deps.update(d.get("nested_refs", {}))
            rows.append(
                {
                    "kage": "jgj-" + name[2:],
                    "cp": row["cp"],
                    "gid": row["gid"],
                    "raw": d["raw_kage"],
                    "deps": deps,
                    "group": sample.pop(name),
                    "original": row["kage"],
                    "mk": row["mk"],
                }
            )
    if sample:
        raise ValueError(f"missing GJ rows {sorted(sample)}")
    rows.sort(key=lambda r: r["kage"])
    out.mkdir(parents=True, exist_ok=True)
    (out / "inputs.json").write_text(json.dumps(rows, sort_keys=True))
    print(Counter((r["group"], r["mk"]) for r in rows))


LABELS = {
    "source": "標準KAGE",
    "width_only": "線幅のみ",
    "variable": "曲線調整",
    "fine": "曲線細分",
    "fill": "部分補完",
    "trace": "中心線再抽出",
}


def package(row, result):
    standard = {"raw": row["raw"], "deps": row["deps"]}
    if (row["kage"], row["cp"], int(row["gid"]), standard) != (
        result["id"],
        result["cp"],
        result["gid"],
        result["standard"],
    ):
        raise ValueError(f"stale fit for {row['kage']}")
    decision = result["selection"]
    mode = decision["mode"]
    m = result["metrics"]
    selected = m[mode]
    flags = []
    if selected["iou256"] < m["source"]["iou256"]:
        flags.append("256px低下")
    if selected["iou256"] < 0.90:
        flags.append("一致度不足")
    if decision["structure_errors"]:
        flags.append("構造差")
    data = {k: row[k] for k in ("kage", "cp", "gid", "group", "original", "mk")}
    data.update(standard=standard, selection=decision, flags=flags)
    if mode != "source":
        data["brush"] = result["brush" if mode == "variable" else mode + "_brush"]
        if not data["brush"]["paths"]:
            raise ValueError(f"missing brush for {row['kage']}")
    metrics = {
        "id": row["kage"],
        "group": row["group"],
        "mk": row["mk"],
        "mode": mode,
        "flags": " ".join(flags),
        "selected128": selected["iou"],
        "selected256": selected["iou256"],
        "delta256": selected["iou256"] - m["source"]["iou256"],
    }
    metrics.update({k: m[k]["iou256"] if k in m else None for k in LABELS})
    metrics.update(
        components=selected["cc_diff"],
        holes=selected["holes"] - result["holes"],
        **selected["topology"],
        **selected["connectivity"],
    )
    return data, metrics


def report(out):
    rows = json.loads((out / "inputs.json").read_text())
    results = json.loads((out / "results.json").read_text())
    if not rows or len(rows) != len(results):
        raise ValueError("empty or incomplete run")
    packets = [package(row, results[i]) for i, row in enumerate(rows)]
    packets.sort(key=lambda pair: (not pair[0]["flags"], pair[1]["selected256"]))
    with (out / "metrics.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=packets[0][1].keys())
        writer.writeheader()
        writer.writerows(m for _, m in packets)
    (out / "selected.json").write_text(json.dumps([p for p, _ in packets], ensure_ascii=False))
    cards = []
    for item, m in packets:
        preview = json.loads((out / "previews" / (item["cp"][2:] + ".json")).read_text())
        mode = m["mode"]
        label = "GJI変体仮名" if item["group"] == "recorded" else "目視候補"
        codes = m["id"][4:]
        if len(codes) != 6 or not codes.isdigit():
            raise ValueError(m["id"])
        flags = " ・ ".join(item["flags"])
        tags = " ".join([item["group"], mode, "priority" if flags else ""])
        cards.append(
            f'<article data-tags="{tags}"><h2>GJ{codes}　{label}　<span>{LABELS[mode]} {m["selected256"]:.3f}</span>　<b>{flags}</b></h2><div>'
        )
        for key in ["reference", *LABELS]:
            if key not in preview:
                continue
            caption = "原字" if key == "reference" else f"{LABELS[key]} {m[key]:.3f}"
            active = ' class="pick"' if key == mode else ""
            cards.append(
                f'<figure{active}><img loading="lazy" alt="{caption}" src="{escape(preview[key])}"><figcaption>{caption}</figcaption></figure>'
            )
        cards.append("</div></article>")
    count = sum(bool(p["flags"]) for p, _ in packets)
    options = {
        "": "すべて",
        "priority": f"優先検査 {count}字",
        "recorded": "GJI変体仮名",
        "visual": "目視候補",
        **LABELS,
    }
    menu = "".join(f'<option value="{k}">{v}</option>' for k, v in options.items())
    page = PAGE.replace("MENU", menu).replace("CARDS", "".join(cards))
    (out / "comparison.html").write_text(page)
    print(f"{len(packets)} glyphs, {count} priority", Counter(m["mode"] for _, m in packets))


PAGE = """<!doctype html><html lang="ja"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>GJ 筆跡の比較</title>
<style>
body{margin:0;background:#f5f4ef;color:#182630;font:15px system-ui}
header{position:sticky;top:0;padding:12px 3%;background:#172e39;color:white;z-index:1}
select,input{font:inherit;margin:4px;padding:4px;width:10em}
main{max-width:1350px;margin:auto;padding:0 2%}
article{background:white;margin:14px 0;padding:12px;border-radius:8px}
h2{font-size:16px;margin:0 0 10px}b{color:#b64419}span{color:#08735c}
article div{display:flex;flex-wrap:wrap;gap:5px}
figure{margin:0;width:clamp(132px,12.6vw,180px);text-align:center;font-size:13px;
border:2px solid #eee;padding-bottom:5px;border-radius:6px}
.pick{border-color:#08735c;background:#e8f8f3}img{display:block;width:100%;aspect-ratio:1}
</style>
<header>GJ 筆跡の比較　<select aria-label="対象">MENU</select>
<input type="search" placeholder="GJ番号で検索" aria-label="GJ番号"><output></output></header>
<main><p>追加文字行政事務標準明朝と各案の重なり（IoU・256px）。緑枠は128pxで自動選択した案です。
優先検査は一致度0.90未満、標準からの低下、または構造差の残る字です。全案が人手検査前です。</p>
CARDS</main>
<script>
const select=document.querySelector("select"),input=document.querySelector("input");
function filter(){
 let n=0;
 for(const card of document.querySelectorAll("article")){
 const tags=card.dataset.tags.split(" ");
 card.hidden=!!(select.value&&!tags.includes(select.value))||
 !card.querySelector("h2").textContent.slice(0,8).includes(input.value.trim().toUpperCase());
 if(!card.hidden)n++;
 }
 document.querySelector("output").textContent=n+"字";
}
select.onchange=input.oninput=filter;filter();
</script></html>"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--extract", type=Path)
    args = parser.parse_args()
    if args.extract:
        extract(args.extract, args.out)
    else:
        report(args.out)
