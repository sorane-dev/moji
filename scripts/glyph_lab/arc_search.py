"""Full fitting recipe for Pan-CJK Compact. No shape data from Duo is used.

The short labels below are stable identifiers in choice.tsv and
assembly.json. Use --masters in arc_recipe.py to skip this search.
"""

from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

import numpy as np
from arc_adjust import apply_motion, resolve_motion
from arc_batch import compute
from arc_build import GROUPS, PEAK, SOURCE, UPM, VERSION
from arc_preflight import check, eliminate
from arc_recipe import assemble, fingerprints, run
from arc_retry import retry
from arc_review import MARGIN
from arc_stage import prepare, select
from duo_otc import install
from fit_roster import require
from pan_plan import digest, read, store

# Default and moving tolerances at 2048 per em, area penalty, maximum
# controls per span, number of geometric fits, fitting profile. Profiles
# combine motion-aware scoring (1), short coordinates (2), robust
# reweighting (4) and estimated serialized control cost (16).
PRESETS = {
    "Mincho": {
        "m64a": (3.5, 4.75, 0.018, 3, 3, 7),
        "m66a": (3.6, 5.4, 0.012, 3, 3, 7),
        "m65a": (4.4, 5.55, 0.026, 3, 3, 7),
        "m45a": (2.85, 4.2, 0.003, 3, 3, 0),
        "m67a": (4.1, 5.6, 0.004, 3, 3, 7),
        "m80a": (3.91, 5.18, 0.014, 4, 4, 23),
        "m81a": (5.15, 6.18, 0.010, 3, 4, 23),
    },
    "Gothic": {
        "g62a": (2.35, 3.15, 0.055, 3, 3, 7),
        "g64a": (2.25, 2.96, 0.035, 3, 3, 7),
        "g65a": (2.1, 2.75, 0.070, 3, 3, 7),
        "g44a": (1.7, 2.25, 0.003, 3, 3, 0),
        "g67a": (2.95, 3.5, 0.018, 3, 3, 7),
        "g80a": (2.7, 3.43, 0.045, 4, 4, 23),
        "g81a": (3.1, 3.85, 0.029, 3, 4, 23),
    },
}

# First tighten unusually poor outlines, then retry only unresolved
# cases with up to four alternative local parameter sets.
EXCEPTIONS = {
    "Mincho": {
        "m70": (1.25, 1.7, 0.018, 3, 3, 7),
        "m71": (0.62, 0.88, 0.014, 4, 3, 5),
        "m72": (0.75, 1.15, 0.018, 2, 0, 1),
        "m73": (1.05, 1.42, 0.04, 2, 3, 7),
        "m74": (0.35, 0.65, 0.005, 4, 2, 7),
    },
    "Gothic": {
        "g70": (0.90, 1.32, 0.025, 3, 3, 7),
        "g71": (0.47, 0.74, 0.011, 4, 3, 5),
        "g72": (0.61, 1.03, 0.014, 2, 0, 1),
        "g73": (0.87, 1.23, 0.04, 3, 3, 7),
        "g74": (0.31, 0.54, 0.005, 4, 0, 0),
    },
}
# Each mix uses the specified refined candidates first, then every
# original fit in insertion order. The numeric keys in each tuple are
# indices into the style's PRESETS, in tie-breaking order.
JOINT = 261980
FINAL_PROFILE = JOINT | 128 | 524288
FINAL_PASSES = 3
MIX = {
    "Mincho": {"mqj0a": (1.10, (0, 2, 6, 5)), "mqj3a": (1.65, (0, 2, 6, 5))},
    "Gothic": {"gqj0a": (0.49, (0, 2, 6, 5)), "gqj3a": (0.75, (0, 2, 6, 4, 5))},
}
# A final pass over subpaths. Costs are in coverage units per byte.
SPLICE = {
    "Mincho": {"ms0": 0.90, "ms1": 1.46},
    "Gothic": {"gs0": 0.385, "gs1": 0.71},
}
SPLICE_PROFILE = FINAL_PROFILE | 1048576
SPLICE_PASSES = 2
BUDGET = {"Mincho": 124_200_000, "Gothic": 118_500_000}
PACKING = 31


def refined(style):
    primary = list(PRESETS[style])
    chosen = dict.fromkeys(i for _, ids in MIX[style].values() for i in ids)
    return [primary[i] + "j" for i in chosen]


def mix_inputs(style, indices):
    primary = list(PRESETS[style])
    return [primary[i] + "j" for i in indices] + primary


def splice_inputs(style):
    primary = list(PRESETS[style])
    order = (0, 2, 5, 6) if style == "Mincho" else (0, 2, 5, 6, 4)
    return [*MIX[style], *[primary[i] + "j" for i in order]]


def inputs(style):
    primary = list(PRESETS[style])
    rare = list(EXCEPTIONS[style])
    return [
        primary[0] + "r",
        *[x + "r" for x in rare],
        primary[3],
        primary[1] + "r",
        *refined(style),
        *MIX[style],
        *SPLICE[style],
    ]


def resolve(style, old, root, folder, tools, budget=None, tags=None):
    """Close the loop on the serialized collection. All retries use the
    same score, rate optimizer and byte ceiling as the initial selection.
    """
    folder.mkdir(parents=True, exist_ok=True)
    # Only the approved round is an output. A rejected trial collection
    # must neither overwrite a release nor block the next iteration.
    with TemporaryDirectory(dir=folder) as temp:
        plan, collection = _resolve(style, old, root, folder, tools, budget, tags, Path(temp))
        publish_fonts(collection.parent, folder / "fonts")
        return plan


def publish_fonts(trial, output):
    files = sorted(trial.iterdir(), key=lambda p: (p.suffix == ".otc", p.name))
    for p in files:
        target = output / p.name
        if target.exists():
            require(digest(target) == digest(p), f"refusing to replace {target}")
    for p in files:
        install(p, output / p.name)


def _resolve(style, old, root, folder, tools, budget, tags, temp):
    used = tags or inputs(style)
    data = prepare(root, style, used)
    qa = folder / "preflight"
    qa.mkdir(parents=True, exist_ok=True)
    previous = {}
    repairs = {g: {} for g in GROUPS}
    rejected = []
    rounds = []
    while True:
        plan = assemble_selection(
            style, folder, tools, data, used, rejected, budget or BUDGET[style], repairs
        )
        file = assemble(folder, tools, style, old, folder / "masters", temp / str(len(rounds)))
        record = dict(sha256=digest(file), bytes=file.stat().st_size, scanned={}, failures={})
        rounds.append(record)
        retrying = False
        for idx, group in enumerate(GROUPS):
            pool = data[group]
            bank = np.loadtxt(folder / "masters" / group / "choice.tsv", skiprows=1, dtype=int, usecols=1)
            # Fitting, protection and packing are independent per glyph.
            # Subsequent rounds need to rescan every changed selection,
            # including swaps due to a different global rate.
            changed = bank != previous.get(group, -1)
            previous[group] = bank
            report = qa / f"{len(rounds)}-{group}.tsv"
            bad = check(file, idx, tools, report, changed, folder / "masters" / group, MARGIN)
            record["scanned"][group] = int(changed.sum())
            record["failures"][group] = bad.tolist()
            if not len(bad):
                continue
            veto = eliminate(style, pool, bad, bank, tools, qa, MARGIN, PACKING)
            for j, gid in veto:
                pool.error[j, gid] = np.inf
            # A nearly stationary mark can fail for every fit. Retain its
            # chosen base and audit a bounded local repair in the next round.
            for gid in np.flatnonzero(pool.misses()).tolist():
                require(gid not in repairs[group], "repeated motion repair")
                repairs[group][gid] = resolve_motion(
                    folder / "masters" / group, style, old, idx, gid, tools, qa, MARGIN
                )
                pool.error[bank[gid], gid] = 0.0
                previous[group][gid] = -1
            rejected.extend([group, gid, used[j]] for j, gid in veto if not np.isfinite(pool.error[j, gid]))
            retrying = True
        if not retrying:
            break
    plan["preflight"] = rounds
    store(folder / "masters" / "assembly.json", plan)
    return plan, file


def assemble_selection(style, folder, tools, data, used, rejected, budget, repairs):
    """Resolve the global budget, then protect and losslessly repack each member."""
    qa = folder / "qa"
    masters = folder / "masters"
    chosen = folder / "selected"
    qa.mkdir(parents=True, exist_ok=True)
    while True:
        plan = select(data, style, chosen, budget)
        retrying = False
        for group, p in data.items():
            d = chosen / group
            report = qa / (group + "-guard.tsv")
            run(
                tools / "arc_guard",
                d / "source.bgv",
                d / "mid.keep",
                PEAK[style],
                MARGIN,
                d / "protected.bgv",
                report,
            )
            scan = np.loadtxt(report, dtype=np.int32, skiprows=1, ndmin=2)
            require(np.array_equal(scan[:, 0], p.ids), "incomplete margin pass")
            if (scan[:, 1] >= 0).all():
                continue
            bank = np.loadtxt(d / "choice.tsv", skiprows=1, dtype=int, usecols=1)
            for gid in np.flatnonzero(scan[:, 1] < 0):
                j = bank[gid]
                require(np.isfinite(p.error[j, gid]), "repeated exclusion")
                rejected.append([group, int(gid), used[j]])
                p.error[j, gid] = np.inf
                retrying = True
        if not retrying:
            break
    plan["rejected"] = rejected
    plan["margin"] = MARGIN
    plan["packing"] = PACKING
    for group in GROUPS:
        d = chosen / group
        dest = masters / group
        dest.mkdir(parents=True, exist_ok=True)
        for f in ("choice.tsv", "mid.keep"):
            copyfile(d / f, dest / f)
        log = qa / (group + "-order.tsv")
        run(
            tools / "arc_order",
            d / "protected.bgv",
            d / "mid.keep",
            PEAK[style],
            PACKING,
            dest / "source.bgv",
            log,
        )
        order = np.loadtxt(log, dtype=int, skiprows=1, ndmin=2)
        require(
            np.array_equal(order[:, 0], data[group].ids) and np.all(order[:, 1] >= order[:, 2]),
            "packing regression",
        )
        table = plan["groups"][group]
        safety = np.loadtxt(qa / (group + "-guard.tsv"), dtype=int, skiprows=1, ndmin=2)
        table["margin_edits"] = int((safety[:, 1] > 0).sum())
        table["largest_grid_edit"] = int(safety[:, 3].max())
        table["bytes_saved_by_order"] = int((order[:, 1] - order[:, 2]).sum())
        table["unordered_hashes"] = table.pop("hashes")
        table["motion_edits"] = apply_motion(dest, repairs[group])
        table["final_hashes"] = fingerprints(dest)
    store(masters / "assembly.json", plan)
    return plan


class Search:
    def __init__(self, style, old, folder, tools, resume, batch=12000):
        self.batch = batch if resume else 0
        self.style = style
        self.source = old
        self.root = folder / "candidates"
        self.tools = tools
        self.peak = PEAK[style]
        self.resume = resume
        self.root.mkdir(parents=True, exist_ok=True)

    def path(self, tag, g):
        return self.root / tag / (self.style + "-" + g)

    def candidate(self, tag, g, program, args, scan):
        out = self.path(tag, g)
        done = out / "done.json"
        tool = self.tools / program
        setting = dict(
            version=VERSION,
            program=digest(tool),
            source=SOURCE[self.style],
            args=list(map(str, args)),
            sweep=scan,
        )
        # A partial rerun can regenerate a candidate at the same path.
        # Always bind downstream caches to actual input bytes.
        dependencies = []
        for value in args[2:]:
            if not isinstance(value, Path) or value == out:
                continue
            if value.is_dir():
                dependencies.extend(value / k for k in ("source.bgv", "mid.keep", "fit.tsv"))
            else:
                dependencies.append(value)
        if scan:
            dependencies.extend(self.tools / k for k in ("compact_sfnt", "arc_sweep"))
        setting["dependencies"] = {str(p): digest(p) for p in dependencies}
        files = ["source.bgv", "mid.keep", "fit.tsv"]
        if program != "arc_make":
            files += ["counters.tsv"]
        if scan:
            files += ["sweep.tsv", "tables/boxes.tsv", "tables/glyf", "tables/loca", "tables/gvar"]
        if self.resume and done.exists():
            prior = read(done)
            if (
                prior.get("setting") == setting
                and set(prior.get("output", {})) == set(files)
                and all((out / k).is_file() and digest(out / k) == v for k, v in prior["output"].items())
            ):
                return
        done.unlink(missing_ok=True)
        compute(run, tool, args, out, setting, self.batch)
        if scan:
            run(
                self.tools / "compact_sfnt",
                out / "source.bgv",
                out / "tables",
                self.peak,
                0,
                out / "mid.keep",
            )
            run(self.tools / "arc_sweep", out / "source.bgv", out / "mid.keep", out / "sweep.tsv")
        store(done, dict(setting=setting, output={k: digest(out / k) for k in files}))

    def make(self, tag, settings, mask=None, *, fallback=False):
        rest, moving, penalty, controls, steps, profile = settings
        for i, g in enumerate(GROUPS):
            take = 1 if mask is None else self.root / mask / (g + ".mask")
            self.candidate(
                tag,
                g,
                "arc_make",
                [
                    self.source,
                    i,
                    self.path(tag, g),
                    UPM,
                    self.peak,
                    take,
                    10,
                    rest,
                    moving,
                    controls,
                    penalty,
                    steps,
                    profile,
                ],
                fallback,
            )

    def refine(self, tag, suffix="r", profile=92, passes=2):
        for i, g in enumerate(GROUPS):
            self.candidate(
                tag + suffix,
                g,
                "arc_polish",
                [
                    self.source,
                    i,
                    self.path(tag, g),
                    self.path(tag + suffix, g),
                    self.peak,
                    profile,
                    passes,
                    10,
                ],
                True,
            )

    def mix(self, tag, settings, raw):
        for i, g in enumerate(GROUPS):
            self.candidate(
                tag,
                g,
                "arc_mix",
                [self.source, i, self.path(tag, g), self.peak, *settings, *[self.path(k, g) for k in raw]],
                True,
            )


def search(style, old, folder, tools, resume=False, batch=12000):
    require(digest(old) == SOURCE[style], "wrong reference")
    job = Search(style, old, folder, tools, resume, batch)
    primary = PRESETS[style]
    a, b, _, fallback, *_ = primary
    for tag, row in primary.items():
        job.make(tag, row, fallback=tag == fallback)
    for tag in (a, b):
        job.refine(tag)
    for label in refined(style):
        job.refine(label[:-1], "j", JOINT, 4)
    first, second, *_ = EXCEPTIONS[style]
    for label, params in EXCEPTIONS[style].items():
        if label == first:
            retry(job.root, style, [a + "r"], job.root / first, "exception")
        elif label == second:
            retry(job.root, style, [a + "r", first + "r"], job.root / second, "miss")
        job.make(label, params, first if label == first else second)
        job.refine(label)
    for label, (penalty, indices) in MIX[style].items():
        job.mix(label, (penalty, FINAL_PROFILE, FINAL_PASSES), mix_inputs(style, indices))
    for label, penalty in SPLICE[style].items():
        job.mix(label, (penalty, SPLICE_PROFILE, SPLICE_PASSES), splice_inputs(style))
    return resolve(style, old, job.root, folder, tools)
