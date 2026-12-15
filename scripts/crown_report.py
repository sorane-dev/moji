"""Summarize the offline experiment. Reference labels never drive the decision."""

import argparse
import csv
import json
from html import escape
from pathlib import Path

EXAMPLES = ("jgj-007461", "jgj-007223", "jgj-007140")


def clean(q):
    return not any(q["connectivity"].values()) and not any(q["topology"].values())


def points(pick):
    return pick.get("structure", pick["score"])


def holds(row):
    if not row["crown"]:
        return ["冠を検出せず"]
    if not row["choices"]:
        return ["検索対象外"]
    reasons = []
    if not row["separated"]:
        reasons.append("冠の縦画が続く")
    first, *rest = row["choices"]
    if first["score"] < 0.80:
        reasons.append("下部の類似度が低い")
    if first.get("distance", 0) > 0.35:
        reasons.append("縦横の画数に差")
    margin = 0.10 if "structure" in first else 0.05
    if not rest or points(first) - points(rest[0]) < margin:
        reasons.append("次点と僅差")
    if not row["fit"]:
        reasons.append("展開失敗")
    else:
        q = row["fit"]["quality"]
        if not clean(q):
            reasons.append("接続・穴・点に差")
        if q["iou"] < 0.60:
            reasons.append("全体の一致度が低い")
    return reasons


def hit(row, k):
    # If a tie straddles the cut-off, don't count the hit.
    choices = row["choices"]
    for candidate in choices[:k]:
        if candidate["char"] == row["target"]:
            return len(choices) <= k or points(candidate) > points(choices[k])
    return False


def stats(rows):
    kept = [r for r in rows if not holds(r)]
    fits = [r["fit"] for r in rows if r.get("fit")]
    s = {
        "total": len(rows),
        "detected": sum(bool(r["crown"]) for r in rows),
        "separated": sum(r["separated"] for r in rows),
        "fitted": len(fits),
        "clean_before": sum(clean(f["before"]) for f in fits),
        "clean_after": sum(clean(f["quality"]) for f in fits),
        "kept": len(kept),
    }
    if rows and all(r["target"] for r in rows):
        s.update(
            top1=sum(hit(r, 1) for r in rows),
            top5=sum(hit(r, 5) for r in rows),
            wrong_kept=sum(not hit(r, 1) for r in kept),
            clean_top1=sum(
                hit(r, 1) and bool(r.get("fit")) and clean(r["fit"]["quality"])
                for r in rows
            ),
        )
    return s


def card(row):
    if not row.get("fit"):
        return ""
    fit = row["fit"]
    q = fit["quality"]
    best = row["choices"][0]
    second = row["choices"][1] if len(row["choices"]) > 1 else None
    runner = (
        f"次点 {escape(second['char'])} {points(second):.3f}" if second else "次点なし"
    )
    label = row["id"].replace("jgj-", "GJ").replace("jmj-", "MJ")
    reasons = holds(row)
    note = "保留（" + "、".join(reasons) + "）" if reasons else "候補に残す"
    target = (
        f"定義上の下部は {row['target']}" if row["target"] else "下部の正解は未確認"
    )
    return f"""<article>
    <div class="line"><b>{escape(label)}</b><span>{escape(note)}</span></div>
    <div class="images"><figure><figcaption>原字</figcaption><img src="{fit["reference"]}" alt="原字"></figure>
    <figure><figcaption>再構成</figcaption><img src="{fit["image"]}" alt="試作"></figure></div>
    <h3>艹 ＋ {escape(best["char"])}</h3>
    <div>首位 {escape(best["char"])} {points(best):.3f}　{runner}</div>
    <small>{"縦横の交差数を反映" if "structure" in best else "画像の類似度"}</small>
    <div>誤接続 {q["connectivity"]["joins"]}　切断 {q["connectivity"]["breaks"]}　IoU {q["iou"]:.3f}</div>
    <small>{escape(target)}</small>
    <details><summary>部品と配置</summary>{escape(best["donor"])}　上から {best["cut"]} px
    <pre>{escape(fit["kage"].replace("$", chr(10)))}</pre></details></article>"""


def benchmark(totals, rows):
    header = [
        "対象",
        "字形数",
        "冠を検出",
        "下部が首位",
        "上位5件",
        "首位一致・構造検査通過",
        "残した候補",
        "うち下部が不一致",
    ]
    table = "<tr>" + "".join(f"<th>{h}</th>" for h in header) + "</tr>"
    for g, title in [
        ("grass", "前回の標本"),
        ("split", "追加標本"),
        ("control", "別の冠"),
        ("lookalike", "紛らわしい形"),
        ("gj", "GJ"),
    ]:
        s = totals[g]
        fields = (
            "total",
            "detected",
            "top1",
            "top5",
            "clean_top1",
            "kept",
            "wrong_kept",
        )
        table += (
            f"<tr><td>{title}</td>"
            + "".join(f"<td>{s.get(f, '—')}</td>" for f in fields)
            + "</tr>"
        )
    mismatches = [r for r in rows if r["target"] and not holds(r) and not hit(r, 1)]
    examples = "".join(card(r) for r in mismatches[:9])
    return f"""<h2>検索と絞り込み</h2><div class="scroll"><table>{table}</table></div>
    <p>前回の標本は先頭部品が u8279-03 系、追加標本は ufa5e-03・ufa5d-03 系。各群で親字の重複を除き、下部の基底文字を検索できる字を使った。未検出も分母に含む。両群間には同じ親字の異体がある。</p>
    <p>構造検査は誤接続・切断・穴の開閉・点の欠落の検出数で判定する。下部は基底文字で比較した。異体や部品の版の正しさは未検証。</p>
    <p>別の冠は竹・宀など11系統。紛らわしい形は禁・彗など、試作中に選んだ事例。GJ は正解未確認。いずれも下部の正解率は集計していない。</p>
    <h2>検査を通っても下部が定義と違った例</h2>
    <p>最大9件を掲載。字の取り違えも、同形の別名や異体も含み得る。機械判定だけでは確定できない。</p>
    <div class="grid">{examples}</div>"""


def gallery(rows, head):
    cards = []
    for r in rows:
        if r["group"] != "gj" or not r.get("fit"):
            continue
        key = r["id"].replace("jgj-", "GJ") + " " + r["choices"][0]["char"]
        state = "hold" if holds(r) else "keep"
        cards.append(f'<div class="{state}" data-key="{escape(key)}">{card(r)}</div>')
    return (
        head
        + """<main>
    <a href="index.html">← 実験のまとめ</a>
    <h1>草の形を検出した GJ</h1>
    <p>原字と機械で組み直した字を並べた。下部の文字は検索首位の仮説で、いずれも未承認。</p>
    <div class="filters">
    <label>絞り込み <input type="search" placeholder="GJ番号または下部の字" id="query"></label>
    <label>表示 <select id="state"><option value="keep">候補</option>
    <option value="hold">保留</option><option value="">すべて</option></select></label>
    <output id="count" aria-live="polite"></output></div>
    <div class="grid">"""
        + "".join(cards)
        + """</div></main>
    <script>
    const query=document.querySelector('#query'), state=document.querySelector('#state');
    const rows=document.querySelectorAll('[data-key]');
    function show(){
      let n=0;
      const value=query.value.trim().normalize('NFKC').toUpperCase();
      for(const row of rows){
        row.hidden=(state.value && !row.classList.contains(state.value)) || !row.dataset.key.includes(value);
        if(!row.hidden) n++;
      }
      document.querySelector('#count').textContent=n+' 件';
    }
    state.addEventListener('change',show);
    query.addEventListener('input',show);
    show();
    </script></html>"""
    )


def report(out):
    run = json.loads((out / "run.json").read_text())
    with (out / "cases.jsonl").open() as f:
        rows = [json.loads(line) for line in f]
    totals = {
        g: stats([r for r in rows if r["group"] == g])
        for g in sorted({r["group"] for r in rows})
    }
    (out / "summary.json").write_text(json.dumps(totals, indent=2) + "\n")
    with (out / "ranks.tsv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(
            [
                "id",
                "group",
                "cp",
                "crown",
                "separated",
                "target",
                "top5",
                "best_MJ",
                "cut",
                "score",
                "crossing_error",
                "structure",
                "margin",
                "joins",
                "breaks",
                "iou",
                "decision",
            ]
        )
        for r in rows:
            picks = r["choices"]
            top = picks[0] if picks else {}
            q = (r.get("fit") or {}).get("quality", {})
            conn = q.get("connectivity", {})
            w.writerow(
                [
                    r["id"],
                    r["group"],
                    r["cp"],
                    r["crown"],
                    r["separated"],
                    r["target"],
                    " ".join(x["char"] for x in picks[:5]),
                    top.get("donor"),
                    top.get("cut"),
                    top.get("score"),
                    top.get("distance"),
                    top.get("structure"),
                    points(top) - points(picks[1]) if len(picks) > 1 else None,
                    conn.get("joins"),
                    conn.get("breaks"),
                    q.get("iou"),
                    "、".join(holds(r)) or "候補",
                ]
            )

    keyed = {r["id"]: r for r in rows}
    examples = "".join(card(keyed[i]) for i in EXAMPLES if i in keyed)
    page = Path(__file__).with_name("crown_report.html").read_text()
    if run.get("refined"):
        page = page.replace("{{analysis}}", (out / "comparison.inc.html").read_text())
        page = page.replace(
            "{{thresholds}}",
            "画の交差数を使う場合は次点との差を0.10以上、交差数の平均差を0.35以下とする。",
        )
    else:
        page = page.replace("{{analysis}}", "").replace("{{thresholds}}", "")
    results = "" if run["examples_only"] else benchmark(totals, rows)
    link = ""
    if not run["examples_only"]:
        head = page.split("<main>")[0]
        (out / "gj.html").write_text(gallery(rows, head))
        link = '<p><a href="gj.html">GJ の候補と保留を見比べる →</a></p>'
    page = page.replace("{{gallerylink}}", link)
    html = page.replace("{{examples}}", examples).replace("{{summary}}", results)
    (out / "index.html").write_text(html.replace("{{count}}", f"{run['donors']:,}"))
    print(json.dumps(totals, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    report(parser.parse_args().out)
