"""Validate local masked-reading records and count judgments. No participant IDs.

All assignment variables can be recomputed from seed, allocation and size.
There is no upload. This is a descriptive pilot, not a significance test.
"""

from argparse import ArgumentParser
from collections import Counter, defaultdict
import json
from pathlib import Path

from sources import CHARS

PAGE = Path("presets/ink-lab/comparison.html")


def allocation(seed, group, count, text):
    state = seed

    def shuffle(items):
        nonlocal state
        a = list(items)
        for i in range(len(a) - 1, 0, -1):
            state = (1664525 * state + 1013904223) % (1 << 32)
            j = (state * (i + 1)) >> 32
            a[i], a[j] = a[j], a[i]
        return a

    available = iter(shuffle(range(len(text))))
    sequence = []
    for kind in ("read", "style"):
        section = []
        for block in range(count // 32):
            faces = shuffle(range(4))
            pairs = shuffle(["kage", "press", "simple", "target"])
            tests = shuffle(["draw", "press", "kage", "target"])
            for i, face in enumerate(faces):
                for j in range(4):
                    index = next(available)
                    if kind == "read":
                        methods = [tests[(j + group) % 4]]
                    else:
                        methods = ["draw", pairs[j]]
                        if (i + j + group + block) % 2:
                            methods.reverse()
                    section.append(
                        dict(type=kind, face=face, index=index, methods=methods, char=text[index])
                    )
        sequence.extend(shuffle(section))
    return sequence


def check(record, digest, text=CHARS["test"]):
    if record.get("format") != "ink-lab-comparison/1" or record.get("digest") != digest:
        raise ValueError("異なる版の記録です")
    seed = record["seed"]
    group = record["group"]
    size = record["size"]
    total = record["count"]
    if not (
        type(seed) is int
        and 1 <= seed <= 999999999
        and type(group) is int
        and group in range(4)
        and size in (24, 48, 72, 96, 128)
        and total in (32, 64, 96)
        and type(record["viewed"]) is bool
    ):
        raise ValueError("出題条件に誤りがあります")
    schedule = allocation(seed, group, total, text)
    for k, (q, ref) in enumerate(zip(record["answers"], schedule, strict=True)):
        response = q["answer"]
        ok = all(q.get(z) == v for z, v in ref.items())
        if q["type"] == "read":
            ok = ok and (response is None or (isinstance(response, str) and len(response) == 1))
        else:
            ok = ok and response in ("left", "right", "unknown", "same")
        if not ok:
            raise ValueError(f"問題 {k + 1} の出題条件か回答に誤りがあります")
    return record


def combine(rows):
    letters = defaultdict(Counter)
    choices = defaultdict(Counter)
    order = Counter()
    assigned = defaultdict(Counter)
    for record in rows:
        key = (record["seed"], record["count"])
        assigned[key][record["group"]] += 1
        for case in record["answers"]:
            ans = case["answer"]
            if case["type"] == "read":
                k = case["methods"][0]
                letters[k]["total"] += 1
                letters[k][
                    "unknown" if ans is None else "correct" if ans == case["char"] else "different"
                ] += 1
            else:
                order[ans] += 1
                names = case["methods"]
                rival = next(x for x in names if x != "draw")
                vote = names[ans == "right"] if ans in ("left", "right") else ans
                choices[rival][
                    "draw" if vote == "draw" else "rival" if vote == rival else vote
                ] += 1
                choices[rival]["total"] += 1
    panels = [
        dict(seed=s, questions=n, groups=[v[j] for j in range(4)])
        for (s, n), v in sorted(assigned.items())
    ]
    return dict(sessions=len(rows), panels=panels, letter=letters, style=choices, position=order)


def tally(files, page):
    import re

    match = re.search(r'"digest":"([a-f0-9]{64})","chars":', page.read_text())
    if not match:
        raise ValueError("比較用ファイルが見つかりません")
    fingerprint = match[1]
    groups = defaultdict(list)
    warnings = []
    seen = set()
    for i, path in enumerate(files):
        record = check(json.loads(path.read_text()), fingerprint)
        key = json.dumps(record, sort_keys=True, ensure_ascii=False)
        if key in seen:
            warnings.append(i + 1)
        seen.add(key)
        groups[record["size"], record["viewed"]].append(record)
    return dict(
        version=1,
        digest=fingerprint,
        possible_repeats=warnings,
        groups=[
            dict(px=px, opened_comparison=flag, **combine(rows))
            for (px, flag), rows in sorted(groups.items())
        ],
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--page", type=Path, default=PAGE)
    p.add_argument("files", nargs="+", type=Path)
    a = p.parse_args()
    print(json.dumps(tally(a.files, a.page), ensure_ascii=False, indent=1))
