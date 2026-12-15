"""Combine print error counts without pooling model selection and external panels."""

from collections import Counter

import numpy as np

from kana_data import PANEL
from kana_rules import groups
from metrics import interval
from proof_bank import FOLDER, Inventory, fresh_files
from proof_bench import SCREENS
from proof_press import PLANS, stamp
from sources import hash_of

RELEASE = ("display", "book", "fine")
INDICES = {
    "centers": slice(0, 3),
    "shift": slice(3, 10),
    "other": slice(10, 16),
    "smaller": slice(16, 20),
}


def summarize(data, names, records):
    rows = [r for k in names for r in data.config[k]["glyphs"]]
    roles = Counter(r["role"] for r in rows)
    base = np.array([r["role"] == "base" for r in rows])
    assert len(rows) == 369 * len(names)
    methods = {}
    origin = None
    for mode, details in records.items():
        errors = []
        cropped = []
        stats = []
        mass = []
        density = []
        failures = {}
        angles = {}
        for name in names:
            result = details[name]
            p = data.folder / mode
            for ext, key in [(".otf", "sha"), (".npy", "curves"), (".npz", "data")]:
                assert hash_of(p / (name + ext)) == result[key]
            with np.load(p / (name + ".npz")) as z:
                q = np.any(z["full"] != 0, axis=-1)
                c = np.any(z["error"] != 0, axis=-1)
                t = z["info"]
                stats.append(t)
                mass.append(z["weight"])
                density.append(z["change"])
            assert q.sum(1).tolist() == result["unclipped"]
            assert c.sum(1).tolist() == result["fail"]
            assert len(t) == result["n"]
            errors.append(q)
            cropped.append(c)
            if mode in RELEASE:
                n = RELEASE.index(mode) + 1

                def identify(i):
                    r = data.config[name]["glyphs"][i]
                    return [r["c"], r["gid"], r["role"]]

                for i in np.flatnonzero(q[:n].any(0)):
                    fails = [SCREENS[j][0] for j in range(n) if q[j, i]]
                    failures.setdefault(name, []).append([*identify(i), fails])
                for i in np.flatnonzero(t[:, 11] > 1e-8):
                    angles.setdefault(name, []).append([*identify(i), float(t[i, 11])])
        q = np.stack(errors)
        if mode == "raw":
            origin = q
        assert origin is not None
        sq = np.hstack(cropped)
        tall = np.hstack(mass)
        inc = np.hstack(density)
        info = np.vstack(stats)
        flags = np.hstack(errors)
        report = dict(
            changed=int((info[:, 7] > 0).sum()),
            pathops=int(info[:, -1].sum()),
            crossings=int((info[:, 10] > 0).sum()),
            angle=angles,
            max_handle_delta=float(info[:, 11].max()),
            max_knot_shift=float(info[:, 7].max()),
            rms=float(np.sqrt(np.mean(info[:, 8] ** 2))),
            clipped=sq.sum(1).tolist(),
            base=flags[:, base].sum(1).tolist(),
            total=flags.sum(1).tolist(),
            new=(q & ~origin).sum((0, 2)).tolist(),
            mean_abs_coverage=inc.mean(1).tolist(),
            weight_abs_relative=np.abs(tall).mean(1).tolist(),
            weight_max_relative=np.abs(tall).max(1).tolist(),
            failures=failures,
        )
        # Paired mean of per-cut rates, grouped by related family.
        paired = {}
        g = groups(names)
        for tag, ix in INDICES.items():
            before = origin[:, ix].mean((1, 2))
            after = q[:, ix].mean((1, 2))
            if len(g) > 1:
                delta = np.array([(after[v] - before[v]).mean() for v in g])
                paired[tag] = dict(mean=float(delta.mean()), ci=interval(delta))
        report["groups"] = len(g)
        report["paired_rate_change"] = paired
        methods[mode] = report
    return dict(names=names, slots=len(rows), roles=roles, methods=methods)


def audit(root, location, labels, take, code, reference):
    data = Inventory(root / location)
    assert reference == data.page
    panels = {}
    combined = {}
    names = []
    for label in labels:
        path = location + FOLDER + "/" + label
        report = take(path)
        assert data.sha == report["bank"] and report["code"]["rust"] == code["rust"]
        assert report["plans"] == PLANS
        assert report["screens"] == list(map(list, SCREENS))
        keys = list(fresh_files(root)) if label == "fresh" else PANEL[label]
        for k in keys:
            assert data.config[k]["part"] == label
            data.read(k)
        names += keys
        for mode, block in report["results"].items():
            assert list(block.keys()) and set(block) == set(keys)
            combined.setdefault(mode, {}).update(block)
        panels[label] = summarize(data, keys, report["results"])
    if len(labels) > 1:
        panels["combined"] = summarize(data, names, combined)
    return panels


def record(root, take):
    prefix = FOLDER + "/"
    folder = root / FOLDER
    src = take(prefix + "code")
    assert stamp() == src["rust"]
    for name, digest in src["binary"].items():
        assert hash_of(folder / name) == digest
    original = hash_of(root / "syllables/syllables.html")
    page = hash_of(folder / "syllables.html")
    out = dict(source=original, page=page, code=src, screens=SCREENS, plans=PLANS)
    labels = ["val", "test", "final"]
    panels = audit(root, "", labels, take, src, original)
    if (root / "proof-extra" / FOLDER / "extra.json").exists():
        panels.update(audit(root, "proof-extra/", ["extra"], take, src, original))
    if (root / "proof-fresh" / FOLDER / "fresh.json").exists():
        panels.update(audit(root, "proof-fresh/", ["fresh"], take, src, original))
    out["panels"] = panels
    ui = take(prefix + "ui")
    assert (
        page == ui["page"]
        and not any(ui["print"]["overflow"])
        and not any(ui["source"]["overflow"])
    )
    out["ui"] = ui
    books = {}
    for m in RELEASE:
        doc = take(prefix + "browser-" + m)
        assert doc["page"] == page and doc["mode"] == m
        entries = doc["results"]
        assert set(entries) == set(panels["combined"]["names"])
        report = panels["combined"]["methods"][m]
        assert not report["crossings"] and not report["pathops"]
        counts = [sum(len(item["errors"][j]) for item in entries.values()) for j in range(3)]
        assert counts == report["total"][:3]
        summary = {
            k: sum(item[k] for item in entries.values())
            for k in ["substitutions", "glyphs", "slots"]
        }
        worst = {k: max(item[k] for item in entries.values()) for k in ["native", "otf"]}
        assert worst["native"] < 1e-7 and worst["otf"] < 1e-6
        books[m] = dict(full=counts, worst=worst, **summary)
    out["browser"] = books
    return out
