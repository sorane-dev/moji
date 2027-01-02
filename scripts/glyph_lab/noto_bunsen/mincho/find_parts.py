"""Screen all MJ figures of a component, including unregistered checks.

The IDS selects a *population* only. A regional decomposition does not specify
an MJ shape. Compare categorical observations for each registered figure
independently; a fixed target on the probe does not decide the desired form.
This tool never writes a source manifest or a review decision.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
from noto_parts import check, sha

from .. import figure_checks as fc
from .. import plates
from ..repertoire import sequence
from .inspection.__main__ import KAGE
from .quickproof.scope import registry

HEAD = (
    "figure",
    "sequence",
    "population",
    "probe",
    "prior_probes",
    "status",
    "ipa",
    "kage",
    "ofl",
    "ipa_gid",
    "kage_gid",
    "ofl_gid",
)
LABELS = {
    "candidate": "参照二書体と差",
    "inspect": "IPAmjと差。KAGEは判別保留",
    "split": "参照二書体で差",
    "uncertain": "判別保留",
    "same": "測定値が一致",
}


def populations(path, prefixes):
    """Consider every supplied regional IDS, without copying its diagrams."""
    check(all(prefixes), "Empty IDS prefix")
    found = defaultdict(set)
    with path.open(encoding="utf-8-sig") as fp:
        for line in fp:
            if not line.startswith("U+"):
                continue
            code, char, *recipes = line.rstrip().split("\t")
            check(
                int(code.removeprefix("U+"), 16) == ord(char), f"Invalid IDS row {code}"
            )
            for prefix in prefixes:
                if any(r.startswith("^" + prefix) for r in recipes):
                    found[ord(char)].add(prefix)
    absent = set(prefixes) - {p for group in found.values() for p in group}
    check(not absent, f"Unmatched IDS prefixes {sorted(absent)}")
    return found


def classify(a, k, b):
    if a is None or b is None:
        return "uncertain"
    if k is None:
        return "inspect" if a != b else "uncertain"
    if a != k:
        return "split"
    return "candidate" if a != b else "same"


@dataclass(frozen=True)
class Result:
    item: fc.Form
    prefix: str
    probe: str
    observed: tuple
    gids: tuple

    @property
    def status(self):
        return classify(*self.observed)

    def fields(self):
        return (
            self.item.figure,
            sequence(self.item.codes),
            self.prefix,
            self.probe,
            self.item.probe,
            self.status,
            *self.observed,
            *self.gids,
        )

    def card(self):
        def text(value):
            return (
                fc.description(self.probe, str(value)) if value is not None else "保留"
            )

        values = "　".join(
            name + " " + text(v)
            for name, v in zip(("IPAmj", "KAGE", "OFL"), self.observed, strict=True)
        )
        return fc.Form(
            self.item.figure,
            self.item.codes,
            self.prefix,
            LABELS[self.status] + "。" + values,
        )


def scan(entries, groups, probe, part, samples):
    for entry in entries.values():
        item = entry.item
        if entry.member != "MJ" or item.codes[0] not in groups:
            continue
        prefix = " / ".join(sorted(groups[item.codes[0]]))
        values, gids = [], []
        for j, sample in enumerate(samples):
            gid, via, image = sample.get(item)
            check(
                image is not None and image.any() and (j or via == "post"),
                f"Cannot identify {item.figure} in {sample.name}: {via}",
            )
            check(j != 2 or gid == entry.gid, "Wrong OFL registry for " + item.figure)
            observed, _ = fc.observation(probe, part, image)
            values.append(observed)
            gids.append(gid)
        yield Result(item, prefix, probe, tuple(values), tuple(gids))


def write(path, rows):
    with path.open("w", encoding="utf8", newline="") as f:
        writer = csv.writer(f, delimiter="\t", lineterminator="\n")
        writer.writerow(HEAD)
        writer.writerows(r.fields() for r in rows)


def run(args):
    check(not args.dest.exists(), "Choose a new parts report directory")
    check(args.probe in fc.PROBES, "Unknown checklist probe")
    if args.probe in ("left-branch", "no-left-branch"):
        check(
            args.component in fc.extra.BRANCHES, "Specify the component for this probe"
        )
    groups = populations(args.ids, args.prefix)
    entries = registry(args.registry, fc.forms())
    samples = [fc.Sample(path, 0, 400) for path in (args.ipa, args.kage, args.ofl)]
    check(
        samples[0].digest == plates.IPA and samples[1].digest == KAGE,
        "Expected IPAmj 006.01 and Bunsen KAGE Mincho 0.14.0",
    )
    rows = list(scan(entries, groups, args.probe, args.component, samples))
    check(rows, "No matching MJ figures")
    order = list(LABELS)
    rows.sort(key=lambda r: (order.index(r.status), r.prefix, r.item.figure))
    queue = [r for r in rows if r.status != "same"]
    report = {
        "probe": args.probe,
        "component": args.component,
        "prefixes": sorted(set(args.prefix)),
        "sha256": dict(
            zip(("ipa", "kage", "ofl"), (s.digest for s in samples), strict=True)
        )
        | {
            "ids": sha(args.ids),
            "registry": sha(args.registry),
            "checks": sha(fc.TABLE),
        },
        "figures": len(rows),
        "characters": len({r.item.codes[0] for r in rows}),
        "results": dict(Counter(r.status for r in rows)),
        "without_prior_probe": dict(
            Counter(r.status for r in rows if not r.item.probe)
        ),
        "groups": {
            prefix: dict(Counter(r.status for r in rows if r.prefix == prefix))
            for prefix in sorted({r.prefix for r in rows})
        },
    }
    args.dest.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=args.dest.parent) as tmp:
        out = Path(tmp) / "report"
        out.mkdir()
        write(out / "all.tsv", rows)
        write(out / "candidates.tsv", queue)
        fc.proof([r.card() for r in (rows if args.show_all else queue)], samples, out)
        report["files"] = {p.name: sha(p) for p in sorted(out.iterdir())}
        (out / "summary.json").write_text(
            json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf8",
        )
        out.rename(args.dest)
    print("MJ", len(rows), report["results"], args.dest / "index.html")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("ofl", "registry", "ipa", "kage", "ids", "dest"):
        parser.add_argument(name, type=Path)
    parser.add_argument(
        "--prefix",
        action="append",
        required=True,
        help="Direct IDS prefix, e.g. ⿰衤 (repeatable)",
    )
    parser.add_argument(
        "--probe",
        required=True,
        help="Use the observation of an existing probe, e.g. left-post",
    )
    parser.add_argument(
        "--component", default="", help="Location name for a component-specific probe"
    )
    parser.add_argument("--show-all", action="store_true")
    cv2.setNumThreads(1)
    run(parser.parse_args())


if __name__ == "__main__":
    main()
