"""Post-hoc comparison of the actual browser policy on the frozen matches.

Pass only a hand and a list of letters to the page. Measure the final arcs,
including all reversions to the original contour and integer rounding. The
extra hands are extracted from exactly the same 16 probes as built-ins.
This is not an independent test of reader preference.
"""

from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
from shutil import which
import json
import numpy as np
from playwright.sync_api import sync_playwright

from sources import ROOT, hash_of
from tip_arcs import FRAME
from tip_corner_score import FLAT
from tip_harvest import FAMILIES, STYLE, open_data
from tip_labels import CHARS
from tip_report import paired
from tip_reference import builtin
from tip_web import OUT
from traces import sample_line


RENDER = """async ([name,letters])=>{
  await book.need(letters);
  state.key=name; state.soft=true;
  const rows=[];
  for(const c of letters){
    state.protect=false;
    const a=renderPlan(c);
    state.protect=true;
    const b=renderPlan(c);
    for(const [i,t] of b.cuts.entries()){
      const p=a.cuts[i];
      rows.push([c.codePointAt(0),t.layer,t.kind,t.f.slice(0,2),t.end,
         p.ok?p.alt:p.end,t.ok?t.alt:t.end,t.reason||(t.ok?'center':'guard'),Array.from(p.base.code)]);
    }
  }
  return JSON.stringify(rows);
}"""


def render(o, letters):
    records = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=o.browser, args=["--disable-gpu"])
        try:
            page = browser.new_page()
            page.goto(o.page.resolve().as_uri())
            page.wait_for_selector("#workspace")
            if o.practice:
                page.evaluate(
                    "async()=>{await ensurePractice();state.transfer=true;state.practice=true}"
                )
            elif o.transfer:
                page.evaluate("async()=>{await ensureTransfer();state.transfer=true}")
            model = page.evaluate("typeof chosenModel==='function'?chosenModel():tipsData.weights")
            for j, name in enumerate(FAMILIES):
                if not STYLE[j]:
                    continue
                s = dict(id=name, **builtin(o.root, name, name, j >= 14))
                page.evaluate("async h=>{await pen.add(h)}", s)
                for n in range(0, len(letters), 90):
                    chunk = json.loads(page.evaluate(RENDER, [name, letters[n : n + 90]]))
                    for cp, ring, role, anchor, *data in chunk:
                        key = (j, cp, ring)
                        assert key not in records
                        records[key] = (role, anchor, data)
                print(name, len(records), flush=True)
        finally:
            browser.close()
    return records, model


def samples(arc, anchor, k):
    # As for the earlier endpoint comparison, sample each cubic at 25
    # parameters, then resample by arc length at 97 equal fractions.
    points = [arc[:2]]
    starts = [0]
    j = 2
    while j < len(arc):
        m = arc[j]
        assert m in (1, 3)
        j += 1
        if m == 1:
            points.append(arc[j : j + 2])
        else:
            points.extend([arc[j + i : j + i + 2] for i in (0, 2, 4)])
        starts.append(starts[-1] + m)
        j += 2 * m
    points = np.array(points)

    def convert(x):
        dense = [x[:1]]
        for a, b in zip(starts, starts[1:]):
            if b - a == 1:
                dense.append(x[b : b + 1])
            else:
                dense.append((FLAT @ x[a : b + 1])[1:])
        return sample_line((np.concatenate(dense) - anchor) @ FRAME[k], 97)

    return convert(points), convert(np.floor(points + 0.5))


def read(p):
    if hash_of(p) != json.loads(p.with_suffix(".json").read_text())["stats"]:
        raise ValueError("frozen comparison changed")
    with np.load(p) as z:
        return dict(z)


def run(o):
    base = o.root / "nibs"
    source = base / "held"
    letters = list(CHARS["test"])
    data, model = render(o, letters)
    ref = read(source / "engine2.npz")
    other = read(source / "choices2.npz")
    assert np.array_equal(ref["labels"], other["labels"])
    with np.load(base / "cast.npz") as z:
        tags, feat = z["tags"], z["feat"]
    keep = np.array(STYLE)[ref["labels"][:, 0]]
    labels = ref["labels"][keep]
    scores = {
        "engine": ref["native"][keep, 0],
        "tuned": other["tuned"][keep, 0],
        "nearest": ref["nearest"][keep, 0],
        "oracle": other["oracle"][keep, 0],
    }
    results = []
    generated = []
    final_arcs = []
    reasons = []
    face = None
    for j, cp, split, k, i, target in labels:
        if face != j:
            goal = open_data(o.root, j)[0]["target"]
            face = j
        tag = tags[i]
        assert tag[0] == cp and tag[1] == split == 2 and tag[-1] == k
        role, anchor, (a, b, c, reason, code) = data.pop((j, cp, tag[3]))
        assert role == k and np.linalg.norm(anchor - feat[i, :2]) < 0.0001
        s = np.stack([samples(p, anchor, k) for p in [a, b, c]])
        results.append(np.linalg.norm(s - goal[target], axis=-1).mean(-1).ravel())
        reasons.append(reason)
        generated.append(code)
        final_arcs.append(s[2])
    for name, x in zip(
        (
            "original",
            "originalRounded",
            "unrestricted",
            "unrestrictedRounded",
            "editor",
            "editorRounded",
        ),
        np.array(results).T,
        strict=True,
    ):
        scores[name] = x
    if o.series:
        np.savez(
            o.series,
            tags=labels,
            weights=model,
            arcs=np.stack(final_arcs).astype("f"),
            prediction=np.array(generated, "f"),
            action=np.array(reasons),
            **scores,
        )
    if o.reference:
        with np.load(o.reference) as q:
            assert np.array_equal(labels, q["tags"])
            scores.update(reconstruction=q["editorRounded"], reconstructionCurve=q["editor"])
    info, _ = paired(
        labels, {k: v.astype(float) for k, v in scores.items()}, "editorRounded", letters
    )
    outcomes = {}
    for key, v in Counter(reasons).items():
        use = np.array(reasons) == key
        outcomes[key] = dict(
            n=v, mean={name: round(float(arr[use].mean()), 5) for name, arr in scores.items()}
        )
    info.update(
        page=hash_of(o.page),
        model=model,
        actions=outcomes,
        comparison=hash_of(source / "engine2.npz"),
        selection=hash_of(source / "choices2.npz"),
        bootstrap=4000,
        seed=91346,
    )
    for key, val in info["scores"].items():
        print(key, val["types"], val["mean"], val["improvement95"][-1])
    print(Counter(reasons))
    o.out.write_text(json.dumps(info, ensure_ascii=False, indent=1, allow_nan=False) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--page", type=Path, default=OUT)
    p.add_argument("--out", type=Path, default=OUT.with_name("nibs-editor.json"))
    p.add_argument("--browser", default=which("google-chrome") or which("chromium"))
    p.add_argument("--series", type=Path)
    p.add_argument("--reference", type=Path)
    choice = p.add_mutually_exclusive_group()
    choice.add_argument("--transfer", action="store_true")
    choice.add_argument("--practice", action="store_true")
    run(p.parse_args())
