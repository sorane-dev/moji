"""Second pass over a frozen crown_search run. No labels are used to propose a body."""

import argparse
import json
from html import escape
from pathlib import Path

import numpy as np
from crown_report import clean, hit, holds, points, report, stats
from crown_search import Corpus, descriptor, fit_all, part, rank, unwrap
from PIL import Image


def isolate(ink, bar):
    """Follow runs descending from the crossbar, preserving ink between the stems.

    Return no hypothesis if a stem runs into a wide line or continues too far.
    A horizontal crop is still available through the first-pass shortlist.
    """
    mask = ink > 102
    body = ink.copy()
    body[: bar + 4] = 0
    above = mask[bar]
    for y in range(bar + 1, bar + 24):
        near = above.copy()
        near[1:] |= above[:-1]
        near[:-1] |= above[1:]
        above = np.zeros_like(near)
        edges = np.flatnonzero(np.diff(np.r_[False, mask[y], False]))
        for a, b in edges.reshape(-1, 2):
            if near[a:b].any():
                if y > bar + 5 and b - a > 20:
                    return None
                above[a:b] = True
        if not above.any():
            return body if (body > 102).any() else None
        body[y, above] = 0
    return None


def crossings(ink):
    """Number of ink runs per scanline, averaged over ten strips on each axis."""
    ys, xs = np.nonzero(ink > 102)
    if not len(xs):
        return np.zeros((2, 10))
    core = ink[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]
    mask = (
        np.asarray(Image.fromarray(core).resize((80, 80), Image.Resampling.BOX)) > 102
    )
    runs = [
        np.count_nonzero(m & ~np.pad(m[:, :-1], ((0, 0), (1, 0))), axis=1)
        for m in (mask, mask.T)
    ]
    return np.asarray(runs).reshape(2, 10, 8).mean(axis=2)


def combine(row, projected, query, cache):
    # The two searches can return different IVSes of a single character.
    # Only count the strongest version of each base toward the margin.
    by_char = {}
    for pick in projected:
        distance = float(np.abs(query - cache[pick["slot"]]).mean())
        score = pick["score"] - 2 * distance
        prev = by_char.get(pick["char"])
        if not prev or score > prev["structure"]:
            by_char[pick["char"]] = {**pick, "distance": distance, "structure": score}
    row["ranked"] = sorted(by_char.values(), key=lambda p: -p["structure"])


def propose(c, rows):
    matrix = np.stack([descriptor(c.ink(i)) for i in c.ids])
    reverse = {idx: j for j, idx in enumerate(c.ids)}
    candidates = {}
    needed = set()
    for start in range(0, len(rows), 64):
        batch = []
        for r in rows[start : start + 64]:
            ink = isolate(c.ink(r["slot"]), r["bar"])
            if ink is not None:
                batch.append((r, ink))
        if not batch:
            continue
        scores = np.stack([descriptor(ink) for _, ink in batch]) @ matrix.T
        for (r, ink), s in zip(batch, scores):
            cut = int(np.nonzero(ink > 102)[0].min())
            fresh = rank(c.rows, c.ids, c.rows[r["slot"]], s[None, :])
            # The newly isolated body has a measured top, not a fixed cut.
            picks = {x["slot"]: {**x, "cut": cut} for x in fresh}
            for x in r["choices"][:5]:
                i = x["slot"]
                picks[i] = {**x, "score": float(s[reverse[i]]), "cut": cut}
            needed.update(picks)
            candidates[r["id"]] = (list(picks.values()), crossings(ink))
    cache = {i: crossings(c.ink(i)) for i in sorted(needed)}
    for row in rows:
        if row["id"] in candidates:
            combine(row, *candidates[row["id"]], cache)


def comparisons(rows):
    """Replay the old winner and fit challengers only when the evidence is contested."""
    for row in rows:
        if not row.get("ranked"):
            continue
        first, second = row["ranked"][:2]
        original, old_second = row["choices"][:2]
        picks = [first]
        if (
            first["structure"] - second["structure"] < 0.10
            or original["score"] - old_second["score"] < 0.02
        ):
            picks.append(second)
        for pick in picks:
            if pick["slot"] != original["slot"]:
                yield {k: row[k] for k in ("id", "slot", "bar", "crown")} | {
                    "choices": [pick]
                }


def prepare(args):
    c = Corpus(args.data)
    run = json.loads((args.baseline / "run.json").read_text())
    if run.get("refined"):
        raise ValueError("use an original crown_search result for --baseline")
    if c.index_hash != run["index_sha256"] or c.preset != run["preset"]:
        raise ValueError("Fit-Gap data changed since first pass")
    with (args.baseline / "cases.jsonl").open() as f:
        rows = [row for row in map(json.loads, f) if row["choices"]]
    if any(c.rows[r["slot"]]["kage"] != r["id"] for r in rows):
        raise ValueError("inconsistent query order")
    propose(c, rows)
    args.out.mkdir(parents=True, exist_ok=True)
    with (args.out / "shortlist.jsonl").open("w") as f:
        for r in rows:
            print(
                json.dumps(
                    {"id": r["id"], "ranked": r.get("ranked", [])}, ensure_ascii=False
                ),
                file=f,
            )
    jobs = list(comparisons(rows))
    print(f"{len(rows)} queries, {len(jobs)} challenger fits", flush=True)
    extra = args.out / "alternatives"
    extra.mkdir(exist_ok=True)
    fit_all(c, jobs, args.fitter.resolve(), extra)


def samples(args):
    for source in (args.baseline, args.out / "alternatives"):
        with (source / "cases.jsonl").open() as f:
            for row in map(json.loads, f):
                if row["choices"]:
                    yield row


def spacing(args):
    c = Corpus(args.data)
    pending = []
    for row in samples(args):
        fit = row.get("fit")
        if fit and fit["quality"]["connectivity"]["joins"]:
            item = {k: row[k] for k in ("id", "slot", "bar", "crown", "choices")}
            item["prior"] = fit["kage"]
            pending.append(item)
    path = args.out / "spacing"
    path.mkdir(exist_ok=True)
    pending.sort(key=lambda r: r["slot"])
    print(f"Testing local spacing for {len(pending)} drafts", flush=True)
    fit_all(c, pending, args.fitter.resolve(), path)


def read_cases(path):
    with path.open() as f:
        return [json.loads(line) for line in f]


def key(row):
    return row["id"], row["choices"][0]["slot"]


def only_strokes_below(row):
    # This is an upper-level inventory, not a claim about the exact stroke
    # responsible for the connection. Unresolved dependencies do not count.
    names = [part(e) for e in row["fit"]["kage"].split("$")[1:]]
    deps = row["deps"]
    if not names or any(not deps.get(name) for name in names):
        return False
    return all(
        not part(e) for name in names for e in unwrap(deps[name], deps).split("$")
    )


def compare_group(old, revised, spacing_results, drafts):
    # Evaluation only. No labels enter the hypotheses, fitting or holds.
    before = stats(old)
    after = stats(revised)
    results = {
        "baseline": before,
        "revised": after,
        "gained": 0,
        "lost": 0,
        "old_top1_with_joins": 0,
        "inside_only": 0,
        "inside_strokes_only": 0,
        "involves_crown": 0,
        "fewer_joins": 0,
        "resolved_by_spacing": 0,
        "near_tie_rescues": 0,
        "near_tie_mistakes": 0,
    }
    for a, b in zip(old, revised):
        if not a["choices"]:
            continue
        was, now = hit(a, 1), hit(b, 1)
        results["gained"] += int(now and not was)
        results["lost"] += int(was and not now)
        if was and key(a) in spacing_results:
            q = spacing_results[key(a)]
            results["old_top1_with_joins"] += 1
            results["inside_only"] += int(q["sources"] == ["inside"])
            if q["sources"] == ["inside"] and only_strokes_below(a):
                results["inside_strokes_only"] += 1
            results["involves_crown"] += int("crown" in q["sources"])
            results["fewer_joins"] += int(
                q["quality"]["connectivity"]["joins"]
                < q["before"]["connectivity"]["joins"]
            )
        if now and key(b) in spacing_results and clean(b["fit"]["quality"]):
            results["resolved_by_spacing"] += 1
        # Counterfactual: in close races, how often would promoting the
        # runner-up solely because it renders cleanly help or hurt?
        top, second = b["choices"][:2]
        if "structure" in top and points(top) - points(second) < 0.10:
            alt = drafts[b["id"], second["slot"]]["fit"]
            if (
                alt
                and clean(alt["quality"])
                and b["fit"]
                and not clean(b["fit"]["quality"])
            ):
                if second["char"] == b["target"]:
                    results["near_tie_rescues"] += 1
                else:
                    results["near_tie_mistakes"] += 1
    return results


def comparison(old, revised, drafts, results):
    table = ""
    for group, title in [
        ("grass", "前回の標本"),
        ("split", "追加標本"),
        ("distinct", "うち親字が異なる字"),
    ]:
        if group not in results:
            continue
        info = results[group]
        a, b = info["baseline"], info["revised"]
        table += f"""<tr><td>{title}（{a["total"]}）</td><td>{a["top1"]} → {b["top1"]}</td>
        <td>{info["gained"]} / {info["lost"]}</td>
        <td>{a["clean_top1"]} → {b["clean_top1"]}</td>
        <td>{a["kept"]} → {b["kept"]}</td><td>{a["wrong_kept"]} → {b["wrong_kept"]}</td></tr>"""
    text = """<h2>草の間に入り込む一画を残す</h2>
    <p>横画から続く草の縦画をたどり、間の点などを残して下部を検索した。従来の候補も合わせて、横と縦の走査線が墨を何回横切るかを10区画ずつ比べた。類似度から交差数の平均差の2倍を引いた点数で並べた。分離できない場合は前回の順位を使った。</p>"""
    if table:
        text += f"""<div class="scroll"><table><tr><th>前回 → 今回</th><th>下部が首位</th><th>改善 / 悪化</th><th>首位一致・検査通過</th><th>候補</th><th>うち不一致</th></tr>{table}</table></div>"""
    if "grass" in results:
        g = results["grass"]
        text += f"""<p>前回、下部が合っていて誤接続のあった{g["old_top1_with_joins"]}字を調査した。{g["inside_only"]}字では同じ部品の内側だけに問題があり、{g["involves_crown"]}字は草が関わった。部品の配置枠の調整で誤接続が減ったのは{g["fewer_joins"]}字。同じ部品の内側だけでつながった字のうち{g["inside_strokes_only"]}字は下部がすべて直接の筆画で、さらに展開できる部品参照がない。部品の所属は原字の領域との重なりから推定した。</p>"""
    cases = []
    spacing_shown = False
    for a, b in zip(old, revised):
        if not a.get("fit") or not b.get("fit"):
            continue
        first, second = b["choices"][:2]
        if a["id"] == "jgj-007223":
            alt = drafts.get((a["id"], second["slot"]))
            if not alt or not alt["fit"]:
                continue
            other = alt["fit"]
            label = "別案 " + second["char"]
            note = "日と目の横画の本数が異なる。下部の正解は未確認。"
        else:
            other = a["fit"]
            label = "前回 " + a["choices"][0]["char"]
            if a["id"] in ("jmj-046324", "jmj-022011"):
                note = "下部の定義は " + b["target"] + "。"
            elif a["id"] == "jmj-046872" and first["char"] == "頇":
                note = "定義上の下部は項。左の工が干に変わる誤りが残る。"
            elif (
                a["id"] == "jmj-022278" and b["fit"]["quality"]["connectivity"]["joins"]
            ):
                note = "下部は音。既存部品の内側で画がつながる例。"
            elif (
                a["group"] == "grass"
                and hit(a, 1)
                and key(a) == key(b)
                and not clean(a["fit"]["quality"])
                and clean(b["fit"]["quality"])
                and not spacing_shown
            ):
                spacing_shown = True
                note = "同じ部品を使い、配置枠の変更で誤接続が解消した例。"
            else:
                continue

        def figure(caption, src):
            return f'<figure><figcaption>{escape(caption)}</figcaption><img alt="{escape(caption)}" src="{src}"></figure>'

        f = b["fit"]
        status = "保留" if holds(b) else "候補"
        content = f"""<article><div class="line"><b>{escape(b["id"])}</b>{status}</div>
        <div class="images">{figure("原字", f["reference"])}{figure(label, other["image"])}{figure("今回 " + first["char"], f["image"])}</div>
        <p>{escape(note)}</p><small>IoU　{other["quality"]["iou"]:.3f} → {f["quality"]["iou"]:.3f}</small></article>"""
        cases.append(content)
    return text + '<div class="grid">' + "".join(cases) + "</div>"


def summarize(args):
    old = read_cases(args.baseline / "cases.jsonl")
    ranks = {r["id"]: r["ranked"] for r in read_cases(args.out / "shortlist.jsonl")}
    alternatives = read_cases(args.out / "alternatives/cases.jsonl")
    drafts = {key(r): r for r in old + alternatives if r["choices"]}
    spaced = {}
    for item in read_cases(args.out / "spacing/cases.jsonl"):
        k = key(item)
        fit = drafts[k]["fit"]
        trial = item["fit"]
        if (
            not trial
            or trial["before"] != fit["quality"]
            or item["prior"] != fit["kage"]
        ):
            raise ValueError(f"cannot reproduce original fit: {k}")
        spaced[k] = trial
        if trial["kage"] != fit["kage"]:
            drafts[k] = {**drafts[k], "fit": {**fit, **trial, "before": fit["before"]}}
    revised = []
    for r in old:
        if not r["choices"]:
            revised.append(r)
            continue
        choices = ranks[r["id"]] or r["choices"]
        source = drafts[r["id"], choices[0]["slot"]]
        revised.append(
            {**r, "choices": choices, "fit": source["fit"], "deps": source["deps"]}
        )
    results = {}
    for group in ("grass", "split"):
        a = [r for r in old if r["group"] == group]
        if a:
            results[group] = compare_group(
                a, [r for r in revised if r["group"] == group], spaced, drafts
            )
    seen = {r["cp"].split("_")[0] for r in old if r["group"] == "grass"}

    def distinct(rows):
        return [
            r
            for r in rows
            if r["group"] == "split" and r["cp"].split("_")[0] not in seen
        ]

    if distinct(old):
        results["distinct"] = compare_group(
            distinct(old), distinct(revised), spaced, drafts
        )
    results["challengers"] = len(alternatives)
    results["spacing_trials"] = len(spaced)
    results["isolated"] = sum(bool(v) for v in ranks.values())
    run = json.loads((args.baseline / "run.json").read_text())
    (args.out / "run.json").write_text(
        json.dumps({**run, "refined": True}, indent=2) + "\n"
    )
    (args.out / "changes.json").write_text(json.dumps(results, indent=2) + "\n")
    (args.out / "comparison.inc.html").write_text(
        comparison(old, revised, drafts, results)
    )
    with (args.out / "cases.jsonl").open("w") as f:
        for r in revised:
            print(json.dumps(r, ensure_ascii=False), file=f)
    report(args.out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--data", type=Path, default=Path("site/public/fit-gap/data"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--fitter", type=Path, default=Path("target/release/examples/crown_fit")
    )
    args = parser.parse_args()
    if args.out.resolve() == args.baseline.resolve():
        parser.error("choose a separate output directory")
    prepare(args)
    spacing(args)
    summarize(args)


if __name__ == "__main__":
    main()
