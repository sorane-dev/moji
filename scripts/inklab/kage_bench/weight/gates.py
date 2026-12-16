"""Route draft edits after changing the engine. No inherited approvals."""

from argparse import ArgumentParser
from collections import Counter

from sources import hash_of
from ..probe import LAB, PIN
from ..signals import single, PROFILES
from ..hires import FORMATS, matches, unmatched
from ..review import JOBS, normalized
from ..report import write
from .build import HOME
from .challenge import GRIDS, OUTPUT
from .audit import original


def held(method):
    docs = []
    grids = []
    tests = HOME / "shadows" / method / "evidence.json"
    post = single(tests)
    plan = single(LAB / "kage-review.json")
    control = {}
    for name in ["stable", "selective"]:
        root = JOBS / name
        first, second = [single(root / key)["checks"] for key in ("high.json", "challenge.json")]
        for key, value in first.items():
            control[key] = value["grids"] + second[key]["grids"]
    groups = Counter()
    for item in plan["items"]:
        key = item["gj"]
        text = post["quick"][key]
        merged = [(128, text)]
        for trial, extra in zip(control[key], post["high"][key], strict=True):
            assert (trial["side"], trial["phase"]) == (extra["side"], extra["phase"])
            merged.append((trial["side"], {**trial["test"], **extra["test"]}))
        risk = []
        for i, (_, glyph) in enumerate(merged):
            for label in PROFILES:
                for suffix in FORMATS:
                    failure = glyph[label][suffix]["added"]
                    if failure:
                        risk.append([i, label, suffix, len(failure)])
        evidence = item["evidence"][0]
        profile = evidence["profile"]
        patch = dict(kind=evidence["kind"], rect=[q * 128 / 200 for q in evidence["box"]])
        check = []
        for side, glyph in merged:
            used = glyph[profile]

            def count(k):
                return sum(
                    any(matches(patch, normalized(v, side)) for v in used[m][k]) for m in FORMATS
                )

            check.append([count("before"), count("fixed"), count("after")])
        matched = all(f == 2 for a, f, b in check)
        absent = not any(a for a, f, b in check)
        clear = not any(r["before"] for r in text[profile].values())
        clean = not any(r["before"] for _, s in merged for r in s[profile].values())
        action = (
            "regression"
            if risk
            else "reproducible"
            if matched
            else "already"
            if absent
            else "variable"
        )
        groups[action] += 1
        docs.append(
            dict(
                gj=key,
                profile=profile,
                action=action,
                clearAt128=clear,
                clearThroughout=clean,
                strict=item["accept"] and action == "reproducible",
                sites=check,
                warnings=risk,
            )
        )
    grids = [[128, 0.0]] + [[g["side"], g["phase"]] for g in next(iter(post["high"].values()))]
    return dict(
        profile=method,
        grids=grids,
        changed=post["changed"],
        freetype=post["freetype"],
        groups=dict(groups),
        drafts=docs,
    )


def urls(model, label, mode):
    if model == "uniform":
        from ..readback import pair

        return pair(label, "GJ", mode)
    return original(model, label, mode)


def compare_control(a, b):
    gone, new = unmatched(a, b)
    return dict(
        before=bool(a),
        after=bool(b),
        clear=bool(a) and not b,
        new=not a and bool(b),
        fewer=len(a) > len(b),
        more=len(b) > len(a),
        fixedSite=bool(gone),
        addedSite=bool(new),
    )


def summarize(trials):
    v = Counter()
    for row in trials:
        v.update(row)
    return dict(v)


def independent(names):
    results = {}
    for side, phase in GRIDS:
        checks = {}
        hashes = {}
        for file in ["controls", *names]:
            data = single(OUTPUT / f"{file}.{side}.json")
            assert data["grid"] == [side, phase] and data["freetype"] == [2, 14, 2]
            for k, digest in data["sha"].items():
                assert k not in hashes and hash_of(urls(*k.split("/"))) == digest
                hashes[k] = digest
            assert len(data["checks"]) == 2706
            for key, cell in data["checks"].items():
                checks.setdefault(key, {}).update(cell)
        assert len(checks) == 2706
        frame = {}
        for key in hashes:
            name, label, mode = key.split("/")
            base = ("stock/regular/" if label == "regular" else "uniform/" + label + "/") + mode
            ctrl = "stock/regular/" + mode
            record = summarize(
                compare_control(doc.get(base, []), doc.get(key, [])) for doc in checks.values()
            )
            reg = summarize(
                compare_control(doc.get(ctrl, []), doc.get(key, [])) for doc in checks.values()
            )
            frame[key] = dict(uniform=record, regular=reg)
        results[str(side)] = dict(phase=phase, models=frame)
    return results


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("method")
    p.add_argument("--files", nargs="+", default=["clear"])
    o = p.parse_args()
    outcomes = held(o.method)
    print(outcomes["groups"])
    print(Counter((r["profile"], r["action"]) for r in outcomes["drafts"]))
    for k in ("clearAt128", "clearThroughout", "strict"):
        print(k, Counter(r["profile"] for r in outcomes["drafts"] if r[k]))
    print([r["gj"] for r in outcomes["drafts"] if r["strict"]])
    write(
        HOME / (o.method + "-routing.json"),
        dict(
            pin=PIN,
            reviewSha=hash_of(LAB / "kage-review.json"),
            comparisons=independent(o.files),
            decision=outcomes,
        ),
    )
