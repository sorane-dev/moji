"""Try observed GlyphWiki placements on unresolved contacts in the crown benchmark."""

import argparse
import base64
import csv
import io
import json
import re
import sqlite3
import subprocess
import tempfile
from collections import Counter, defaultdict
from functools import lru_cache
from html import escape
from pathlib import Path

import numpy as np
from build_part_usage import family
from crown_refine import crossings, read_cases
from crown_report import clean, hit, holds
from crown_search import Corpus, part, unwrap
from PIL import Image

# Include split forms and the inverted variant used in e.g. u82cf-var-002.
GRASS = {
    "u8278",
    "u8279",
    "ufa5d",
    "ufa5e",
    "u4491",
    "u2ebe",
    "u2ebf",
    "u2ec0",
    "u2f8b",
}
ENCODED = re.compile(r"^(u[0-9a-f]{4,5})(?:[-@]|$)")
ROLE = {"01": "left", "02": "right", "03": "top", "04": "bottom"}


def unicode_base(name):
    m = ENCODED.match(name)
    if m and family(m[1]):
        return m[1]
    return None


def tasks(row):
    """Hold the chosen base fixed. Try the complete lower body and its named children."""
    yield (
        None,
        f"u{ord(row['choices'][0]['char']):x}",
        "bottom",
        row["choices"][0]["donor"],
    )
    entries = row["fit"]["kage"].split("$")
    if len(entries) > 2:
        for i, raw in enumerate(entries[1:], 1):
            name = part(raw)
            m = re.match(r"^(u[0-9a-f]{4,5})-[a-z]?(0[1234])(?:[-@]|$)", name)
            if m and unicode_base(name):
                yield i, m[1], ROLE[m[2]], name


class Dictionary:
    def __init__(self, db, excluded):
        self.db = db
        self.excluded = excluded
        self.definition = lru_cache(maxsize=120000)(self.definition)
        self.donors = lru_cache(maxsize=8192)(self.donors)
        self.tree = lru_cache(maxsize=60000)(self.tree)

    def definition(self, name):
        return self.db.execute(
            "SELECT raw,related FROM glyph WHERE name=?", (name,)
        ).fetchone()

    def tree(self, name, path=()):
        """Resolve the exact version. Reject crowns, cycles and missing dependencies."""
        if (
            name in path
            or len(path) >= 12
            or unicode_base(name) in GRASS
            or name.startswith(("jgj-", "jmj-"))
        ):
            return None
        record = self.definition(name)
        if not record or not record[0] or record[1] in GRASS:
            return None
        raw = record[0]
        deps = {name: raw}
        for entry in raw.split("$"):
            child = part(entry)
            if child:
                nested = self.tree(child, path + (name,))
                if not nested:
                    return None
                deps.update(nested)
        return deps

    def donors(self, base, role):
        groups = defaultdict(list)
        for parent, part_name, entry, width, height in self.db.execute(
            """
            SELECT p.parent,p.part,p.entry,p.x2-p.x1,p.y2-p.y1
            FROM glyph AS g JOIN placement AS p ON p.part=g.name
            WHERE g.family=? AND p.role=?
            ORDER BY p.parent,p.ordinal
        """,
            (base, role),
        ):
            host = unicode_base(parent)
            if (
                not host
                or host == base
                or host in self.excluded
                or unicode_base(part_name) != base
                or 0x8278 <= int(host[1:], 16) < 0x864D
            ):
                continue
            # A canonical Unicode host can also carry an alternative related code.
            if self.definition(parent)[1] in self.excluded or not self.tree(parent):
                continue
            groups[part_name].append((host, parent, entry, width, height))
        found = []
        for name, examples in groups.items():
            # Prefer broad use in distinct parent characters over repeated IVS copies.
            support = len({x[0] for x in examples})
            desired = {
                "bottom": (160, 120),
                "top": (150, 70),
                "left": (70, 160),
                "right": (100, 160),
            }[role]
            _, parent, entry, _, _ = min(
                examples, key=lambda x: abs(x[3] - desired[0]) + abs(x[4] - desired[1])
            )
            found.append(
                {"name": name, "support": support, "parent": parent, "entry": entry}
            )
        return sorted(found, key=lambda d: (-d["support"], d["name"]))

    def offers(self, row):
        target = "u" + row["cp"].split("_")[0][2:].lower()
        for index, base, role, old in tasks(row):
            if base in GRASS:
                continue
            original = row["deps"]
            previous = unwrap(original[old], original) if old in original else None
            used = {previous}
            limit = 3 if index is None else 2
            for donor in self.donors(base, role):
                name = donor["name"]
                deps = self.tree(name)
                if not deps or name == old:
                    continue
                if any(unicode_base(n) == target for n in deps):
                    continue
                if any(
                    known in original and original[known] != raw
                    for known, raw in deps.items()
                ):
                    continue
                body = unwrap(deps[name], deps)
                if body in used:
                    continue
                used.add(body)
                yield (
                    {**donor, "index": index, "family": base, "role": role, "old": old},
                    deps,
                )
                limit -= 1
                if not limit:
                    break


def prepare(args):
    rows = read_cases(args.baseline / "cases.jsonl")
    meta = json.loads((args.baseline / "run.json").read_text())
    c = Corpus(args.data)
    if meta["index_sha256"] != c.index_hash or meta["preset"] != c.preset:
        raise ValueError("Fit-Gap input changed since baseline")
    db = sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True)
    db.execute("PRAGMA mmap_size=805306368")
    sha = db.execute("SELECT value FROM metadata WHERE key='dump_sha256'").fetchone()[0]
    note = json.loads((args.data / "meta.json").read_text())["build_info"]["dump_note"]
    if not re.fullmatch(
        r"glyphwiki-sha256:[0-9a-f]{12,64}", note
    ) or not sha.startswith(note.split(":")[-1]):
        raise ValueError("dictionary and Fit-Gap dump versions differ")
    excluded = GRASS | {
        "u" + r["cp"].split("_")[0][2:].lower() for r in rows if r["group"] != "gj"
    }
    d = Dictionary(db, excluded)
    pending = []
    controls = set()
    args.out.mkdir(parents=True, exist_ok=True)
    with (
        tempfile.TemporaryFile(mode="w+") as inputs,
        tempfile.TemporaryFile(mode="w+") as outputs,
    ):
        for row in rows:
            if row["group"] not in ("grass", "split", "gj") or not row.get("fit"):
                continue
            if not row["fit"]["quality"]["connectivity"]["joins"]:
                continue
            base = {
                "bar": row["bar"],
                "crown": row["crown"],
                "ink": c.ink(row["slot"]).ravel().tolist(),
                "cut": row["choices"][0]["cut"],
                "body": row["choices"][0]["donor"],
                "prior": row["fit"]["kage"],
            }
            for offer, deps in d.offers(row):
                key = row["id"], offer["index"]
                # Only one matched control per position, regardless of donor count.
                for control in [False] if key in controls else [True, False]:
                    extra = {} if control else deps
                    trial = {
                        **base,
                        "id": str(len(pending)),
                        "transfer": {
                            "entry": None if control else offer["entry"],
                            "index": offer["index"],
                        },
                        "deps": {**row["deps"], **extra},
                    }
                    pending.append(
                        {
                            "id": row["id"],
                            "offer": {"index": offer["index"]} if control else offer,
                            "deps": extra,
                        }
                    )
                    print(json.dumps(trial, separators=(",", ":")), file=inputs)
                controls.add(key)
        print(
            f"{len(pending) - len(controls)} alternatives and {len(controls)} controls for {len({p['id'] for p in pending})} drafts",
            flush=True,
        )
        inputs.seek(0)
        subprocess.run(
            [args.fitter.resolve()], stdin=inputs, stdout=outputs, check=True
        )
        outputs.seek(0)
        with (
            (args.out / "trials.jsonl").open("w") as f,
            (args.out / "controls.jsonl").open("w") as ctrl,
        ):
            for i, test in enumerate(pending):
                result = json.loads(outputs.readline())
                if result["id"] != str(i):
                    raise ValueError("mismatched result")
                print(
                    json.dumps({**test, "fit": result["fit"]}, ensure_ascii=False),
                    file=f if "entry" in test["offer"] else ctrl,
                )
            if outputs.readline():
                raise ValueError("extra result")
    db.close()


def ink_crossings(url):
    with Image.open(io.BytesIO(base64.b64decode(url.split(",", 1)[1]))) as img:
        return crossings(np.asarray(img.getchannel("A")))


def screen(row, trial):
    """Only use the reference image and the two renderings. Never use the hidden target."""
    fit = trial["fit"]
    if not fit:
        return "invalid"
    a, b = row["fit"]["quality"], fit["quality"]
    if not fit["subset"] or b["connectivity"]["joins"] >= a["connectivity"]["joins"]:
        return "links"
    if b["connectivity"]["breaks"] > a["connectivity"]["breaks"] or any(
        b["topology"][k] > v for k, v in a["topology"].items()
    ):
        return "structure"
    if b["iou"] < a["iou"] - 0.02:
        return "overlap"
    if fit["strokes"][0] != fit["strokes"][1]:
        return "stroke_count"
    target = ink_crossings(row["fit"]["reference"])
    before = float(abs(ink_crossings(row["fit"]["image"]) - target).mean())
    after = float(abs(ink_crossings(fit["image"]) - target).mean())
    if after > before + 0.05:
        return "crossings"
    return "pass"


def priority(trial):
    q = trial["fit"]["quality"]
    return (
        q["connectivity"]["joins"]
        + q["connectivity"]["breaks"]
        + sum(q["topology"].values()),
        -q["iou"],
    )


def evaluate(args):
    rows = {
        r["id"]: r
        for r in read_cases(args.baseline / "cases.jsonl")
        if r["group"] in ("grass", "split", "gj")
        and r.get("fit")
        and r["fit"]["quality"]["connectivity"]["joins"]
    }
    tests = defaultdict(list)
    counts = Counter()
    for t in read_cases(args.out / "trials.jsonl"):
        t["result"] = screen(rows[t["id"]], t)
        counts[t["result"]] += 1
        tests[t["id"]].append(t)
    controls = {}
    for t in read_cases(args.out / "controls.jsonl"):
        key = t["id"], t["offer"]["index"]
        controls[key] = screen(rows[t["id"]], t)
    if controls.keys() != {
        (n, t["offer"]["index"]) for n, ts in tests.items() for t in ts
    }:
        raise ValueError("control positions differ from the tested positions")
    result = {}
    picks = {}
    with (args.out / "changes.jsonl").open("w") as f:
        for name, row in rows.items():
            passed = [t for t in tests[name] if t["result"] == "pass"]
            if not passed:
                continue
            t = min(passed, key=priority)
            picks[name] = t
            proposal = {
                **row,
                "fit": {
                    **t["fit"],
                    "reference": row["fit"]["reference"],
                    "before": row["fit"]["quality"],
                },
                "deps": {**row["deps"], **t["deps"]},
                "usage": t["offer"],
            }
            t["holds"] = holds(proposal)
            proposal["holds"] = t["holds"]
            print(json.dumps(proposal, ensure_ascii=False), file=f)
    for group in ("grass", "split", "gj"):
        keys = [n for n, r in rows.items() if r["group"] == group]
        improved = [n for n in keys if n in picks]
        retained = [n for n in improved if not picks[n]["holds"]]
        result[group] = {
            "joins_before": len(keys),
            "offered": sum(bool(tests[n]) for n in keys),
            "tried": sum(len(tests[n]) for n in keys),
            "improved": len(improved),
            "clean": sum(clean(picks[n]["fit"]["quality"]) for n in improved),
            "kept": len(retained),
            "wrong_kept": None
            if group == "gj"
            else sum(not hit(rows[n], 1) for n in retained),
        }

    def frequent(ts):
        # Rank by support within each replaceable position independently.
        seen = set()
        for t in ts:
            i = t["offer"]["index"]
            if i not in seen:
                seen.add(i)
                yield t

    result["screen"] = dict(counts)
    result["one_per_position"] = sum(
        any(t["result"] == "pass" for t in frequent(ts)) for ts in tests.values()
    )
    placed = {n for (n, _), status in controls.items() if status == "pass"}
    result["control"] = {
        "positions": len(controls),
        "invalid": sum(v == "invalid" for v in controls.values()),
        "improved": len(placed),
        "both": len(placed & picks.keys()),
        "only_replaced": len(picks.keys() - placed),
        "only_repositioned": len(placed - picks.keys()),
    }
    result["by_role"] = dict(
        Counter(
            "whole" if t["offer"]["index"] is None else "child" for t in picks.values()
        )
    )
    result["lower_mismatch"] = sum(
        rows[n]["target"] is not None and not hit(rows[n], 1) for n in picks
    )
    result["known_kept_bases"] = len(
        {
            rows[n]["cp"].split("_")[0]
            for n, t in picks.items()
            if rows[n]["target"] is not None and not t["holds"]
        }
    )
    with (args.out / "trials.tsv").open("w", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(
            [
                "id",
                "group",
                "lower",
                "role",
                "replaced",
                "part",
                "host",
                "hosts",
                "placement",
                "position_index",
                "control_screen",
                "screen",
                "selected",
                "joins_before",
                "joins_after",
                "iou_before",
                "iou_after",
                "hold",
            ]
        )
        for n, r in rows.items():
            for t in tests[n]:
                v = t["offer"]
                a = r["fit"]["quality"]
                b = t["fit"]["quality"] if t["fit"] else None
                w.writerow(
                    [
                        n,
                        r["group"],
                        r["choices"][0]["char"],
                        v["role"],
                        v["old"],
                        v["name"],
                        v["parent"],
                        v["support"],
                        v["entry"],
                        v["index"],
                        controls[n, v["index"]],
                        t["result"],
                        t is picks.get(n),
                        a["connectivity"]["joins"],
                        b and b["connectivity"]["joins"],
                        a["iou"],
                        b and b["iou"],
                        "、".join(t.get("holds", [])),
                    ]
                )
    (args.out / "summary.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))
    write_report(args.out, result, rows, picks, tests)


def write_report(out, summary, rows, picks, tests):
    labels = {"grass": "前回の標本", "split": "追加標本", "gj": "GJ"}
    metrics = ("joins_before", "offered", "improved", "clean", "kept")
    table = ""
    for g, title in labels.items():
        cells = "".join(f"<td>{summary[g][m]}</td>" for m in metrics)
        table += f"<tr><td>{title}</td>{cells}</tr>"

    def card(n, t, example=False):
        row = rows[n]
        a, b = row["fit"], t["fit"]
        qa, qb = a["quality"], b["quality"]
        offer = t["offer"]
        status = "見送り" if example else ("保留" if t["holds"] else "候補")
        reason = "" if example else "、".join(t["holds"])
        if example:
            reason = {
                "links": "誤接続を減らす条件を満たさず",
                "structure": "切断・穴・点に悪化あり",
                "overlap": "原字との重なりが低下",
                "stroke_count": "展開後の筆画数に差",
                "crossings": "縦横の走査線で墨の区間数に差",
            }.get(t["result"], "")
        note = f'<p class="reason">{escape(reason)}</p>' if reason else ""
        label = n.replace("jgj-", "GJ").replace("jmj-", "MJ")

        def tile(label, url):
            return f'<figure><figcaption>{label}</figcaption><img src="{url}" alt="{label}"></figure>'

        images = (
            tile("原字", a["reference"])
            + tile("前回", a["image"])
            + tile("置換案", b["image"])
        )
        body = escape(row["choices"][0]["char"])
        target = escape(row["target"]) if row["target"] else "未確認"
        return f"""<article id="{escape(n)}"><header><b>{escape(label)}</b><span>{status}</span></header>{images}
        <p>誤接続　{qa["connectivity"]["joins"]} → {qb["connectivity"]["joins"]}　IoU　{qa["iou"]:.3f} → {qb["iou"]:.3f}</p>
        <p>下部の仮説は {body}　定義上の下部は {target}</p>
        <code>{escape(offer["old"])} → {escape(offer["name"])}</code>{note}
        <details><summary>用例・置換後の定義</summary>代表例 {escape(offer["parent"])}　親字 {offer["support"]} 種類
        <pre>{escape(b["kage"].replace("$", chr(10)))}</pre></details></article>"""

    order = sorted(
        picks, key=lambda n: (bool(picks[n]["holds"]), rows[n]["group"] != "gj", n)
    )
    cards = "".join(card(n, picks[n]) for n in order)
    rejected = ""
    for n in ("jmj-022278", "jmj-021708", "jmj-022072"):
        if n in tests and n not in picks:
            t = next((x for x in tests[n] if x["fit"]), None)
            if t:
                rejected += card(n, t, True)
    template = Path(__file__).with_name("crown_usage.html").read_text()
    html = (
        template.replace("{{table}}", table)
        .replace("{{cards}}", cards)
        .replace("{{rejected}}", rejected)
    )
    html = html.replace("{{first}}", str(summary["one_per_position"])).replace(
        "{{total}}", str(len(picks))
    )
    html = html.replace("{{mismatch}}", str(summary["lower_mismatch"]))
    for key, value in summary["control"].items():
        html = html.replace("{{control_" + key + "}}", f"{value:,}")
    html = html.replace("{{child}}", str(summary["by_role"].get("child", 0)))
    html = html.replace("{{bases}}", str(summary["known_kept_bases"]))
    html = html.replace("{{whole}}", str(summary["by_role"].get("whole", 0)))
    html = html.replace("{{runs}}", f"{sum(summary['screen'].values()):,}")
    (out / "index.html").write_text(html)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--data", type=Path, default=Path("site/public/fit-gap/data"))
    parser.add_argument(
        "--fitter", type=Path, default=Path("target/release/examples/crown_fit")
    )
    args = parser.parse_args()
    if args.out.resolve() == args.baseline.resolve():
        parser.error("choose a separate output directory")
    prepare(args)
    evaluate(args)


if __name__ == "__main__":
    main()
